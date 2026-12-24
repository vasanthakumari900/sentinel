# SENTINEL ID — PostgreSQL, Redis, Alembic, OCR & Docker Verification Guide

This runbook documents exact verification commands for infrastructure components that were not installed in the local Windows environment (`docker`, `psql`, `redis-server`, `tesseract`, `redis` Python client, `psycopg2`, `onnxruntime`, and Playwright Chromium). Note: `alembic` **is** installed locally and `0001_initial_schema` has been live-validated (`upgrade head` -> drift check -> `downgrade base` -> `upgrade head` -> drift check) against an isolated SQLite database; `EasyOCR` offline inference has been live-validated on host weights (`10.8s` cold CPU); `backup_verify.py` isolated backup/verify/restore drill has been live-validated on SQLite (`17/17` tables, `0` drift, skips `.env`/`.dev_*`).

## 1. PostgreSQL 16 Verification

```bash
# Start isolated PostgreSQL 16 test instance
docker run --rm -d \
  --name sentinel_pg_test \
  -e POSTGRES_USER=sentinel_test \
  -e POSTGRES_PASSWORD=replace_with_random_pw \
  -e POSTGRES_DB=sentinel_test \
  -p 127.0.0.1:54329:5432 \
  postgres:16-alpine

# Export test URL and run the complete suite (executes both previously skipped PG tests)
export SENTINEL_TEST_POSTGRES_URL="postgresql+asyncpg://sentinel_test:<replace_with_random_pw>@127.0.0.1:54329/sentinel_test"
cd backend
pytest -v
```
Expected: `test_postgresql_concurrent_audit_appends_serialize_on_chain_head` and `test_postgresql_legacy_audit_migration_is_concurrent_and_idempotent` both execute and pass.

## 2. Alembic Migrations & Schema Drift

Install updated dependencies (`alembic>=1.13.0`, `redis>=5.0.0`, and `psycopg2-binary` for sync Alembic CLI runs against PostgreSQL):

```bash
cd backend
pip install -r requirements.txt psycopg2-binary

# Fresh disposable database
export ALEMBIC_DATABASE_URL="postgresql+psycopg2://sentinel_test:<replace_with_random_pw>@127.0.0.1:54329/sentinel_test"
alembic upgrade head
python scripts/check_schema_drift.py --database-url "$ALEMBIC_DATABASE_URL"

# Rollback verification (ONLY on disposable test database!)
alembic downgrade base
alembic upgrade head

# Pre-existing database created via Base.metadata.create_all:
# Verify zero drift first, then stamp without destroying tables/rows:
python scripts/check_schema_drift.py --database-url "$ALEMBIC_DATABASE_URL"
alembic stamp 0001_initial_schema
```

## 3. Redis Distributed Rate Limiting

```bash
docker run --rm -d --name sentinel_redis_test -p 127.0.0.1:63799:6379 redis:7-alpine redis-server --requirepass replace_with_redis_pw

export REDIS_URL="redis://:replace_with_redis_pw@127.0.0.1:63799/0"
export RATE_LIMIT_BACKEND="redis"
export RATE_LIMIT_FAIL_CLOSED="true" # or false for degraded bounded in-memory fallback
```
Verify multi-worker enforcement by running two uvicorn processes against the same `REDIS_URL`, sending 10+ requests across both ports to `/api/v1/auth/login`, confirming shared HTTP `429` enforcement and `X-RateLimit-Backend: redis`, and checking `GET /health/ready`.

## 4. OCR Runtime Weights (Offline / Read-Only Container Mount)

`backend/Dockerfile` installs `tesseract-ocr` and `tesseract-ocr-eng` and configures:
- `EASYOCR_MODULE_PATH=/app/models/easyocr`
- `TORCH_HOME=/app/models/torch`
- `EASYOCR_MODEL_DIR=/app/models/easyocr`
- `EASYOCR_DOWNLOAD_ENABLED=false`

Populate the `sentinel_models` Docker volume once during controlled image/volume provisioning with verified EasyOCR weights (`craft_mlt_25k.pth`, `english_g2.pth`), then mount read-only (`:ro`) in production (`docker-compose.yml`). Confirm readiness via:
- `GET /health/ready` (`ocr_runtime.image_ocr_ready == true`)
- `GET /api/v1/settings/runtime-health` (Administrator only)

## 5. Docker Compose Production Smoke Run

```bash
cp .env.example .env
# Fill strong independent random values for:
# POSTGRES_PASSWORD, REDIS_PASSWORD, SECRET_KEY, DATA_ENCRYPTION_KEY, AUDIT_HMAC_KEY
# Set BACKEND_CORS_ORIGINS=["https://your-domain.example"] and COOKIE_SECURE=true
docker compose config
docker compose up --build -d
docker compose ps
curl -fsS http://127.0.0.1:8000/health/ready
```

## 6. Playwright End-to-End Tests

Install Playwright in `frontend/` (requires network access outside sandbox):
```bash
cd frontend
npm install -D @playwright/test
npx playwright install chromium

# Start isolated test backend (with disposable SQLite DB) and frontend on localhost:3000, then:
E2E_BASE_URL="http://127.0.0.1:3000" \
E2E_ADMIN_EMAIL="admin@sentinel.test" \
E2E_ADMIN_PASSWORD="<test-admin-password>" \
npx playwright test
```

## 7. Explicitly Unimplemented External / ML Capabilities

The following remain `NOT_IMPLEMENTED` pending licensed models, authorized datasets, PKI trust anchors, or blockchain credentials:
- **ONNX synthetic-media inference** (fail-closed `ONNXSyntheticMediaAdapter` with SHA-256 pinning implemented; awaiting `onnxruntime` + licensed weights; currently uncalibrated 2D FFT heuristic only)
- **Calibrated biometric face verification** (face-crop quality & empirical FAR/FRR/EER helper implemented; awaiting licensed embedding model + authorized dataset; currently uncalibrated HOG similarity only)
- **Issuer PKI / ICAO Passive Authentication** (fail-closed `StandardPKIPassiveAuthVerifier` X.509/signed-manifest verifier implemented; awaiting official CSCA Master List, CRL/OCSP & binary ASN.1/CMS `EF.SOD` parser)
- **External blockchain anchoring** (internal SHA-256 / HMAC-SHA256 database hash chain only)

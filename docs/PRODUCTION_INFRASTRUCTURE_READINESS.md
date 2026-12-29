# SENTINEL ID — Production Infrastructure Readiness (Area 7)

**Date:** `2026-12-29`  
**Status:** **`ENGINEERING READY`** *(pending live Linux production-host validation, Docker daemon startup, and off-site restore drill)*

---

## 1. Component Readiness Matrix
| Component | Configuration Verified | Status |
| :--- | :--- | :---: |
| **Backend container** (`backend/Dockerfile`) | `python:3.11-slim`, non-root `USER sentinel` (UID `1001`), CPU-only PyTorch, `tesseract-ocr`, `EASYOCR_DOWNLOAD_ENABLED=false`, `HEALTHCHECK` on `/health/ready` | **Verified in file** |
| **Frontend container** (`frontend/Dockerfile`) | Multi-stage `node:20-alpine`, non-root `USER nextjs` (UID `1001`), `npm ci && npm run build && npm prune --omit=dev`, `HEALTHCHECK` on `:3000` | **Verified in file** |
| **Orchestration** (`docker-compose.yml`) | PG 16 + Redis 7 (`user: 999:999`, `read_only: true`, `/tmp` tmpfs, secret-file `redis_password`), `cap_drop: ALL`, `no-new-privileges:true`, `mem_limit`, `pids_limit`, `127.0.0.1` ports | **Verified in file** |
| **HTTPS reverse proxy** (`infra/nginx/sentinel.conf.example`) | TLS 1.2/1.3, HSTS, XFO/XCTO, `client_max_body_size 15m`, auth/API rate limits, zero embedded certs | **Template created & tested** |
| **PostgreSQL 16 compatibility** (`infra/postgres/verify_pg_compatibility.sql`) | Alembic revisions `0001`–`0007` present; read-only inspection SQL (zero DDL/DML) | **Template created & tested** |
| **Live Docker build / container run** | **Docker Desktop Engine unreachable** (`npipe:////./pipe/dockerDesktopLinuxEngine`: pipe not found) | **`PENDING`** *(start Docker Desktop / Linux host)* |
| **Backups / RTO / RPO** | Documented in `docs/BACKUP_AND_RECOVERY.md` (DB + encryption-key + storage encrypted backups) | **Documented** *(prod restore drill pending)* |
| **Observability & logging** | Health/readiness endpoints (`/health/ready`), HMAC audit chain, redacted structured logging | **Ready** *(centralized SIEM/APM pending)* |

## 2. Existing Alembic Revisions (`backend/alembic/versions/`)
`0001_initial_schema.py`, `0002_phase_b_case_decisions.py`, `0003_phase_b1_decision_hardening.py`, `0004_phase_c_trust_assessments.py`, `0005_phase_d_immutability_and_pages.py`, `0006_enterprise_email_otp.py`, `0007_public_auth_and_customer_accounts.py`.

*(Neither local SQLite database was migrated or modified.)*

## 3. Target Production Host Checklist (Remaining)
1. Provision hardened Linux host with Docker Engine, firewall (`443` only public), and NTP clock sync.
2. Run `docker compose build` + `alembic upgrade head` against a **fresh** PostgreSQL 16 instance, then execute `infra/postgres/verify_pg_compatibility.sql`.
3. Provision real TLS certificates and adapt `infra/nginx/sentinel.conf.example` with actual domain name.
4. Set Linux `0400` permissions on `/run/secrets/redis_password` and inject `SECRET_KEY`, `DATA_ENCRYPTION_KEY`, `AUDIT_HMAC_KEY`, `POSTGRES_PASSWORD` from a secrets manager.
5. Configure centralized log aggregation, alerting, error tracking, off-site encrypted backup scheduling, and periodic restore drills (target initial RTO `< 4h`, RPO `< 1h` — validate empirically).
6. Run load/soak tests with concurrent EasyOCR image uploads, Redis-backed rate limiting, and PostgreSQL 16 connection pooling.

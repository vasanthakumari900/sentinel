# SENTINEL ID

> **Intelligence for a Safer Tomorrow**  
> **Problem Statement:** SIH26188 | **Organization:** Ministry of Home Affairs | **Domain:** Cybersecurity & Internal Integrity | **Event:** Smart India Hackathon 2026

---

## 1. Project Overview

**SENTINEL ID** is a modular document screening and case-investigation platform designed around **conservative, evidence-based verification**, privacy protection, and auditability. It processes uploaded identity documents (Aadhaar, PAN, Passport, Driving Licence, supporting documents, and consent-gated optional live selfies) and outputs:

- A **non-probabilistic Identity Trust Score** (technical assessment index — **not** an authenticity probability or proof of issuer authenticity)
- An explicit **Authenticity Assurance Level** (`CRYPTOGRAPHICALLY_VERIFIED`, `CONSISTENCY_CORROBORATED`, `SYNTACTIC_AND_HEURISTIC_ONLY`, `UNVERIFIED_INSUFFICIENT`, `COMPROMISED_OR_CONTRADICTORY`)
- An **Evidence Sufficiency State** separating missing baseline execution from insufficient assurance
- Per-check evidence ledger entries distinguishing scoring-eligible checks from zero-weight diagnostic telemetry

> **Zero Fabricated Data & Honest Boundaries:** No dummy data, fake verification results, or simulated blockchain transactions are generated. Unconfigured models, unreadable weights, missing PKI trust anchors, and unimplemented external anchoring are explicitly reported (`NOT_IMPLEMENTED`, `NOT_CONFIGURED`, `NOT_PRESENT`, or `INCONCLUSIVE`).

---

## 2. Technology Stack

- **Frontend:** Next.js `16.5.1` (App Router, Turbopack), React `19.3.1`, TypeScript `5.5`, Tailwind CSS `3.4`, Lucide Icons.
- **Backend:** Python `3.11+` (tested locally on `3.14.2`), FastAPI, Pydantic v2, SQLAlchemy `2.x` (async).
- **Database:** SQLite (`aiosqlite`) for local evaluation; PostgreSQL 16 (`asyncpg`) target configuration with Alembic scaffolding (`backend/alembic/`).
- **Rate Limiting:** Redis 7 atomic sliding-window Lua adapter (`RATE_LIMIT_BACKEND=redis|auto|memory`) with fail-closed (`503`) or bounded in-memory degraded fallback (`4096` bucket cap).
- **Document & Vision Libraries:** PyPDF, PyMuPDF, OpenCV (`opencv-python-headless`), Pillow, SciPy, NumPy, EasyOCR / PyTesseract adapters, ReportLab (PDF dossiers), `qrcode`.
- **Security:** bcrypt password hashing, PyJWT (`HS256`, short-lived access + rotating refresh tokens), TOTP MFA (`RFC 6238`), versioned AES-256-GCM encryption (`DATA_ENCRYPTION_KEY` / `DATA_ENCRYPTION_KEYS_JSON`), independent `AUDIT_HMAC_KEY`, HttpOnly cookies + double-submit CSRF (`hmac.compare_digest`), strict CORS allowlist, per-request **nonce-based production CSP** (`'nonce-...' 'strict-dynamic'`, eliminating `'unsafe-inline'` and `'unsafe-eval'` from `script-src`), HSTS, COOP, and CORP headers.

---

## 3. Architecture & Screening Pipeline

1. **Authentication & Session Layer:** Login with account lockout and optional TOTP MFA, HttpOnly access/refresh cookies, CSRF enforcement on mutations and `/api/v1/auth/refresh`, token revocation (`RevokedToken` + `token_version`), and RBAC (`ADMINISTRATOR`, `INVESTIGATOR`, `VERIFICATION_OFFICER`).
2. **File Validation & Encrypted Storage:** Extension + magic-byte parity (`.jpg`, `.jpeg`, `.png`, `.webp`, `.pdf`), 15 MB / 8000 px / 25 MP limits, PIL decompression-bomb protection, encrypted/password-protected PDF rejection, PDF active-content blocking (`/JavaScript`, `/JS`, `/OpenAction`, `/AA`, `/XFA`, `/Launch`, `/RichMedia`, `/EmbeddedFiles`), SHA-256 fingerprinting, AES-256-GCM encryption at rest, and symlink-resolved (`os.path.realpath`) storage boundary enforcement.
3. **Document Screening & Verification:**
   - **Preprocessing & Quality (`document_preprocessor.py`):** PyMuPDF context-managed rasterization plus deterministic blur, brightness, contrast, noise, resolution, overexposure/glare, and underexposure quality checks.
   - **OCR (`ocr_service.py`):** Native PDF text extraction (`PyPDF`/`PyMuPDF`) and `EasyOCR`/`Tesseract` adapters with readability-verified runtime health checks (offline EasyOCR validated on synthetic image in `~10.8s` cold CPU). OCR confidence is an extraction readability metric, **not** authenticity proof.
   - **QR (`qr_service.py`):** Bounded multi-stage decoding and strict identifier consistency checks (masked UIDs return `MASKED_PARTIAL_MATCH` / `INCONCLUSIVE`, never `VERIFIED`).
   - **MRZ (`mrz_service.py`):** ICAO Doc 9303 TD1/TD2/TD3 parsing, modulus-10 check digits (**non-cryptographic** syntax checks only), strict normalized OCR reconciliation, and calendar-validated document expiry status (`EXPIRED`, `VALID_DATE`, `INVALID_DATE`).
   - **Image Forensics (`image_forensics.py`):** ELA heuristic (`NO_ELA_ANOMALY_DETECTED` naming); Noise inconsistency and ORB copy-move are **diagnostic telemetry only (`weight 0.0`)**.
   - **Biometrics & Synthetic Media (`face_service.py`, `synthetic_media_service.py`):** Strictly gated behind explicit biometric consent (`BiometricConsentEvent` append-only lifecycle, withdrawal + erasure + legal-hold preservation). Includes deterministic face-crop quality checks, multi-face flags, and an empirical FAR/FRR/TAR/EER evaluator (`evaluate_threshold_metrics`). HOG face similarity and 2D FFT spectral checks remain **uncalibrated heuristics**.
   - **Risk Engine (`risk_engine.py`):** Deterministic caps on critical contradictions, no phantom points for missing checks, append-only `CaseAnalysisRun` history, evidence-tamper/removal downgrade guard, and two-person manual risk overrides (`requested_by != approved_by`).
4. **Investigation & Audit Integrity:**
   - Full case lifecycle: create, list/search/filter, edit (encrypted `title`/`summary_notes`), assign/reassign, close (`CLOSED` retains evidence and blocks mutation), reopen (admin-only), legal hold, retention purge, and two-phase tombstone deletion.
   - Privacy-preserving cross-case SHA-256 duplicate fingerprint detection (`GET /api/v1/documents/{document_id}/duplicates` — redacts unauthorized case/document IDs).
   - Separate HMAC-SHA256 chained `audit_logs` (with legacy anchor pinning + admin CSV/JSON export with spreadsheet formula neutralization) and internal sequential SHA-256/HMAC `blockchain_records` ledger.

---

## 4. Key API Route Groups (`/api/v1`)

| Prefix | Purpose |
| --- | --- |
| `/auth` | `login`, `register` (admin when public disabled), `refresh` (CSRF-protected), `logout`, `logout-all`, `me`, `change-password`, `mfa/{setup,enable,disable}` |
| `/cases` | `POST/GET /cases`, `GET/PATCH/DELETE /cases/{id}`, `PATCH /cases/{id}/assign`, `POST /cases/{id}/{close,reopen}`, `GET /cases/{id}/analysis-runs`, `GET/POST /cases/{id}/risk-overrides`, `GET /cases/risk-overrides/pending`, `POST /cases/risk-overrides/{id}/{approve,reject}` |
| `/consent` | Biometric consent status, history, withdrawal, and authorized admin retained-evidence disclosure |
| `/documents` | `POST /upload`, `GET /{id}/file` (decrypted stream), `GET /{id}/duplicates` |
| `/screening` | `POST /process/{case_id}` (consent-snapshot protected pipeline) |
| `/reports` | `GET /{case_id}/download` (ReportLab PDF dossier) |
| `/blockchain` | `GET /records`, `GET /status`, `GET /verify-chain`, `POST /verify-hash`, `POST /verify-file` (cross-case redacted) |
| `/analytics` | `GET /summary` (real DB counts incl. `closed_cases`, `inconclusive_cases`, nullable `average_trust_score`) |
| `/audit` | `GET /audit`, `GET /audit/verify-chain`, `GET /audit/export?format=csv|json` (admin-only) |
| `/retention` | `GET /status`, `POST /purge` (dry-run / execute), `POST /{cases,documents}/{id}/legal-hold` (admin-only) |
| `/security` | `GET /keys/status`, `POST /keys/reencrypt` (admin-only, never returns key material) |
| `/users` | `GET /users`, `PATCH /{id}/{role,status}`, `POST /{id}/unlock` (admin-only) |
| `/settings` | `GET/PUT /settings`, `GET /settings/runtime-health` (admin-only) |
| `/health` & `/health/ready` | Liveness and readiness probes (DB, rate limiter, OCR runtime) |

---

## 5. Local Development & Testing

```powershell
# Backend tests (from backend/)
.\.venv\Scripts\python.exe -m pytest -q

# Read-only schema drift check & offline backup verification
.\.venv\Scripts\python.exe scripts\check_schema_drift.py --database-url "sqlite:///sentinel.db"
.\.venv\Scripts\python.exe scripts\backup_verify.py backup --db <path> --storage <path> --out <dir>

# Frontend checks (from frontend/)
npx tsc --noEmit
npm run lint
npm test
npm run build
```

---

## 6. Explicitly Unimplemented / External Capabilities

Defined as fail-closed integration contracts and adapters in `backend/app/services/ai/integration_interfaces.py`:
- **ONNX synthetic-media inference** (`NOT_IMPLEMENTED` — fail-closed `ONNXSyntheticMediaAdapter` with SHA-256 pinning implemented; awaiting `onnxruntime`, licensed model & evaluated dataset)
- **Calibrated biometric face verification** (`NOT_IMPLEMENTED` — face quality checks & empirical `evaluate_threshold_metrics` FAR/FRR/EER helper implemented; awaiting licensed embeddings & authorized calibration dataset)
- **Issuer PKI / ICAO Passive Authentication** (`NOT_IMPLEMENTED` in production — fail-closed `StandardPKIPassiveAuthVerifier` X.509 DS-to-CSCA chain & signed-manifest DG hash verifier implemented and tested with ephemeral synthetic certs; awaiting official CSCA Master List, CRL/OCSP, and binary CMS `EF.SOD` parser)
- **External blockchain anchoring** (`NOT_IMPLEMENTED` — internal DB hash chain only)

---

## 7. Operational Documentation

- [Security Architecture & Operations](docs/SECURITY_ARCHITECTURE_OPERATIONS.md)
- [Backup & Recovery Runbook](docs/BACKUP_AND_RECOVERY.md)
- [PostgreSQL, Redis, Alembic, OCR & Docker Guide](docs/DEPLOYMENT_AND_POSTGRES_REDIS_GUIDE.md)
- [Playwright E2E Suite Guide](frontend/e2e/README.md)
- [User Guide & Workflow PDF](docs/SENTINEL_ID_User_Guide_and_Workflow.pdf)

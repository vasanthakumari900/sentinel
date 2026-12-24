# SENTINEL ID — Demonstration Readiness Report

**Date:** `2026-12-24`  
**Project:** `C:\Users\USER\Music\sentinel`  
**Branch / Checkpoint:** `phase-5-evidence-based-trust-score` @ `e9323bc4c1a1f264e5b6b83a7cf7318d26806b2e`  
**Verified Security Score (from V8):** **`96/100`** *(not `100/100`; commercial production deployment remains **ON HOLD** pending Gates A, B, and C)*  
**Live Local Website:** **`http://127.0.0.1:3000`** *(production Next.js build running via daemon outside sandbox)*  
**Live Backend API:** **`http://127.0.0.1:8000`** *(FastAPI/Uvicorn running via daemon outside sandbox against isolated demo DB copy)*

---

## 1. Features Verified Today

| Area | Verification Method | Result |
| :--- | :--- | :---: |
| Backend startup & readiness | Live `GET /health` & `GET /health/ready` | **`200 OK`** (`database: HEALTHY`, `rate_limiter: HEALTHY`, `pdf_native_extraction_ready: true`, `image_ocr_ready: true`) |
| Frontend startup & landing / login | Live `GET /` & `GET /login` + Playwright (`1440×900` & `412×915`) | **`200 OK`**, `overflow: false`, `brokenImgs: 0`, `consoleErrors: 0`, `pageErrors: 0`, `badResp: []` |
| Route protection (9 authenticated pages) | Live HTTP probe without cookies | All `9` routes (`/dashboard`, `/analytics`, `/audit`, `/forensics`, `/history`, `/ledger`, `/screening/new`, `/settings`, `/verify`) → **`307` → `/login?callbackUrl=...`** |
| API proxy & auth error handling | Live `/api/v1/auth/me` & invalid `POST /api/v1/auth/login` | **`401 Unauthorized`** with clean JSON (`"Authentication required."` / `"Incorrect email or password."`, zero stack trace) |
| Isolated demo DB & evidence integrity | Read-only check + remapped copy (`scratch/demo_env/`) | `22` cases (`14 COMPLETED`, `8 PENDING`; `11 REQUIRES_REVIEW`, `9 INCONCLUSIVE`, `2 SUSPICIOUS`), `16/16` evidence files present, `7/7` PDF reports present |
| HMAC audit-log chain on demo DB | Live `audit_service.verify_audit_chain()` | **`VERIFIED`** (`129/129` chained entries valid; `12` pre-hardening legacy records honestly marked `ANCHORED_UNVERIFIED`) |
| Demo-blocking log traceback fix | Fixed `PIIRedactionFilter` preserving Uvicorn's 5-tuple access log args (`logging_utils.py`) + restarted backend | Clean `INFO: 127.0.0.1:... "GET /health HTTP/1.1" 200 OK` — **zero tracebacks**; PII redaction preserved |
| Targeted security/logging regression | `pytest test_stage4c1b_hardening.py test_config.py test_security_controls.py` | **`31 passed, 2 skipped, 3 warnings`** (`19.57s`, `EXIT=0`) |

*(Authenticated end-to-end UI workflows — case creation, upload, screening, governance, audit export, admin user management, TOTP MFA prompt — were previously verified in V6 Playwright E2E `22 passed, 0 failed`, `UX_EXIT=0`; today's live check did **not** log into existing user accounts because plaintext passwords are not stored or guessed.)*

---

## 2. Features That Work (Safe to Demonstrate Live)

- **Landing Page (`/`) & Login (`/login`)** with dark theme, CSRF/HttpOnly cookie session flow, clean error handling, and mobile/desktop responsiveness.
- **Role-Based Dashboard (`/dashboard`) & Analytics (`/analytics`)** displaying real aggregated counts (`COMPLETED`, `PENDING`, `INCONCLUSIVE`, `REQUIRES_REVIEW`, `SUSPICIOUS`) with honest non-probabilistic terminology (`LOW INDICATIVE RISK`, nullable averages).
- **New Screening (`/screening/new`)** — upload PDF/image documents (`image_ocr_ready: true`, `pdf_native_extraction_ready: true`), optional selfie toggle gated by explicit biometric consent (`require_selfie=true`).
- **Case Dossier (`/screening/[caseId]`)** — evidence-based `TrustScoreGauge` (non-probabilistic disclaimer), score dimensions, individual evidence checks, per-document QR/MRZ results, ELA heatmaps, consent-withdrawal UI, governance / two-person override panel, and **PDF report download** (`7` pre-generated reports ready in demo DB copy).
- **Screening History (`/history`)** — searchable case list distinguishing workflow states from risk outcomes, safe nullable scores, and soft-delete retention notices.
- **Internal Ledger (`/ledger`) & File Hash Verify (`/verify`)** — honest SHA-256 fingerprint & HMAC-SHA256 internal integrity ledger lookup (explicitly distinguished from external public blockchain anchoring).
- **Audit Logs (`/audit`)** — admin-only HMAC-chained audit trail (`129` verified entries + `12` legacy `ANCHORED_UNVERIFIED`) with CSV/JSON export.
- **Settings / Admin Operations (`/settings`)** — user management, TOTP MFA setup, runtime readiness, retention policy, and key status panels.
- **Forensics Reference Hub (`/forensics`)** — accurate descriptions of ICAO check-digit syntax (non-cryptographic), diagnostic-only Noise/ORB signals, and uncalibrated ELA/FFT heuristics.

---

## 3. Features That Are Incomplete / Not Production-Certified

- **Biometric PAD / Liveness (ISO/IEC 30107-3):** **`NOT_IMPLEMENTED`** (disclosed truthfully in UI and API).
- **Commercial 1:1 Face Matching & Deepfake/ID-Tampering ONNX Models:** Fail-closed foundations exist; **no commercial ONNX weights are loaded** (existing open-weight candidates remain on `HOLD`/`REJECTED` pending license/provenance approval). Unexecuted checks report `null` / `NOT_CONFIGURED` / `NOT_APPLICABLE`, never fabricated scores.
- **ICAO Doc 9303 eMRTD Passive Authentication:** Strict parser/verifier implemented (`12/12` synthetic tests); **no official CSCA Master List, CRLs, or genuine `EF.SOD` specimens are loaded** — optical-only documents stay `EF_SOD_NOT_PRESENT`.
- **Real-World Calibration Probabilities:** Evaluation pipeline exists; **no authorized real-world paired ID↔selfie dataset has been calibrated** — trust scores are non-probabilistic technical assessment scores.
- **External Blockchain Anchoring:** Internal HMAC/SHA-256 integrity ledger only (no external RPC anchor claim).
- **External Scanners & Native Linux Host Secret Permissions:** Gates A, B, and C from [`V8`](file:///c:/Users/USER/Music/sentinel/docs/FINAL_VERIFICATION_AND_SECURITY_REPORT_V8.md) remain open.

---

## 4. Startup Instructions (Already Running Right Now)

Both servers are **currently running** outside the sandbox on `127.0.0.1` using an **isolated copy** of `backend/sentinel.db` and `backend/storage` under the conversation's scratch directory so **neither original SQLite database nor `backend/storage` is modified**:

- **Website URL:** **`http://127.0.0.1:3000`**
- **API URL:** **`http://127.0.0.1:8000`** (health: `http://127.0.0.1:8000/health/ready`, dev docs: `http://127.0.0.1:8000/docs`)
- **Manual Restart Scripts (if needed after reboot):**
  - Backend: `C:\Users\USER\.gemini\antigravity\brain\305877b0-8e13-42b6-b53a-f4269cbc94f1\scratch\start_demo_backend.ps1`
  - Frontend: `C:\Users\USER\.gemini\antigravity\brain\305877b0-8e13-42b6-b53a-f4269cbc94f1\scratch\start_demo_frontend.ps1`

*(Note: new cases/uploads created during today's demo are written strictly to the scratch demo copy and will NOT alter `backend/sentinel.db` or `sentinel.db`.)*

---

## 5. Login Instructions (No Passwords Revealed)

Three active accounts exist in the demo database copy (`mfa_enabled = 0` on all three):

| Role | Email | Capabilities |
| :--- | :--- | :--- |
| **Administrator** | `admin@sentinel.gov.in` | Full demo: Dashboard, Analytics, Screening, Dossiers, PDF reports, Audit Logs, Ledger, Settings / Admin panel |
| **Investigator** | `investigator@sentinel.gov.in` | Case screening, assigned-case review, override requests, consent withdrawal (blocked from Admin/Audit) |
| **Verification Officer** | `officer@sentinel.gov.in` | Document upload & screening intake, read-only review (blocked from Admin/Audit/Overrides) |

Sign in at **`http://127.0.0.1:3000/login`** using the existing password you previously configured for these accounts. *(Passwords are bcrypt-hashed in the database and are never printed or exposed.)* If a password is forgotten, you can run `backend/seed.py` against a **separate** disposable DB with `SEED_ADMIN_PASSWORD` or approve resetting only the scratch demo copy — never touch `backend/sentinel.db`.

---

## 6. Recommended Live Demonstration Sequence (8–10 Minutes)

1. **Landing Page (`/`):** Introduce SENTINEL ID's evidence-based positioning (non-probabilistic technical assessment, transparent limitations, no fake issuer/blockchain claims).
2. **Sign In (`/login`):** Log in as `admin@sentinel.gov.in` (briefly mention HttpOnly cookies, CSRF, lockout, and optional TOTP MFA).
3. **Dashboard (`/dashboard`) & Analytics (`/analytics`):** Show the `22` cases (`14 COMPLETED`, `8 PENDING`), honest outcome buckets (`REQUIRES_REVIEW`, `INCONCLUSIVE`, `SUSPICIOUS`), and separate workflow vs outcome counts.
4. **Case Dossier (`/screening/[caseId]`):** Open a completed case from `/history`; walk through the `TrustScoreGauge` disclaimer, score dimensions, evidence checks (Noise/ORB diagnostic `0.0`, ELA uncalibrated heuristic, QR/MRZ non-cryptographic checks), ELA heatmap, consent panel, and **PDF report download**.
5. **New Screening (`/screening/new`):** Upload a synthetic sample document (keep `LIVE_SELFIE` off unless demonstrating the explicit biometric-consent gate); show live screening completing and appearing immediately in `/history`.
6. **File Hash Verify (`/verify`) & Internal Ledger (`/ledger`):** Verify a SHA-256 hash against the internal HMAC-SHA256 ledger (explicitly explaining internal integrity chain ≠ public blockchain).
7. **Audit Logs (`/audit`):** Show `129` HMAC-verified entries alongside `12` honestly labeled `ANCHORED_UNVERIFIED` legacy entries, and export controls.
8. **Settings (`/settings`) & RBAC:** Briefly show User Management, Retention Policy, Key Status, and Runtime Readiness (and optionally show `/audit` denied to `officer@sentinel.gov.in` or `investigator@sentinel.gov.in`).

---

## 7. API Status Summary

- `GET /health` → **`200 OK`** (`HEALTHY`)
- `GET /health/ready` → **`200 OK`** (`READY`; DB healthy, memory RL healthy, PDF native extraction + image OCR ready)
- `GET /api/v1/auth/me` (via Next.js proxy) → **`401 Unauthorized`** (expected unauthenticated)
- `POST /api/v1/auth/login` (invalid credentials, via Next.js proxy) → **`401 Unauthorized`** (clean JSON)
- Backend `uvicorn.access` logging → **Clean** (zero `ValueError` tracebacks after fix)

---

## 8. Fix Applied & Test Results

- **Fix applied:** [`backend/app/core/logging_utils.py`](file:///c:/Users/USER/Music/sentinel/backend/app/core/logging_utils.py#L23-L45) — `PIIRedactionFilter.filter()` previously cleared `record.args = ()` on every logger including `uvicorn.access`, causing `ValueError: not enough values to unpack (expected 5, got 0)` tracebacks on every HTTP request. Preserved the 5-tuple arity for `uvicorn.access` while still redacting every element via `_redact_arg()`.
- **Regression test added:** `test_pii_redactor_preserves_uvicorn_access_5_tuple` in [`backend/app/tests/test_stage4c1b_hardening.py`](file:///c:/Users/USER/Music/sentinel/backend/app/tests/test_stage4c1b_hardening.py#L507-L526).
- **Executed today:**
  - `pytest test_stage4c1b_hardening.py test_config.py test_security_controls.py -v` → **`31 passed, 2 skipped, 3 warnings`**, `EXIT=0` (`19.57s`).
  - Live Playwright smoke check (`/` & `/login`, desktop `1440×900` & mobile `412×915`) → **`0` console errors, `0` page errors, `0` bad responses, `0` broken images, `overflow: false`**.
  - Live `audit_service.verify_audit_chain()` on demo DB copy → **`VERIFIED` (`129/129`)**.
  - `git diff --check` → **`EXIT=0`**.
- **Reused unchanged evidence (zero frontend edits since V6):** V6 `tsc=0`, `eslint=0`, `20/20` frontend unit tests, Next.js `16.5.1` production build (`13/13` dynamic routes), and V6 Playwright E2E `22/22` (`UX_EXIT=0`).

---

## 9. Known Limitations & Preservation Confirmation

- **Demo limitations:** Uses `RATE_LIMIT_BACKEND=memory` (single local worker; Redis/Docker not required for today's demo), `COOKIE_SECURE=false` for local HTTP `127.0.0.1`, and `backend/sentinel.db` snapshot copy (`scratch/demo_env/`). Do **not** present local HTTP dev mode or synthetic/uncalibrated checks as production-ready or `100/100`.
- **Preservation confirmed:**
  - [`backend/sentinel.db`](file:///c:/Users/USER/Music/sentinel/backend/sentinel.db): SHA-256 `75E108338BB0B77A93BB0F6737AA3C8E86CFCCEB8EF564EDA5E2B6F697BD1E3F` — **Unchanged**.
  - [`sentinel.db`](file:///c:/Users/USER/Music/sentinel/sentinel.db): SHA-256 `45887393FA788628AAB89811A79781F257C531DAD5E7DE5AC7D3988F78EA044F` — **Unchanged**.
  - Reports V1–V8 and Phase 1 report: **Untouched**.
  - Git branch `phase-5-evidence-based-trust-score` @ `e9323bc4c1a1f264e5b6b83a7cf7318d26806b2e`; zero commits, pushes, deployments, installs, or secret exposures.

---

## 10. Remaining Demonstration Blockers

- **None for starting and navigating the live demo.**
- **Only operator input needed:** Use the existing password for `admin@sentinel.gov.in` (or `investigator@sentinel.gov.in` / `officer@sentinel.gov.in`) to log in at **`http://127.0.0.1:3000/login`**, and have one synthetic sample ID image/PDF ready if demonstrating live upload during `/screening/new`.

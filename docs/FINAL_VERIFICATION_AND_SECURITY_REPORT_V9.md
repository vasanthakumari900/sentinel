# SENTINEL ID — Final Verification & Security Report (V9)

**Generated:** `2026-12-25`  
**Supersedes (without overwriting):** [`V1`](file:///c:/Users/USER/Music/sentinel/docs/FINAL_VERIFICATION_AND_SECURITY_REPORT.md), [`V2`](file:///c:/Users/USER/Music/sentinel/docs/FINAL_VERIFICATION_AND_SECURITY_REPORT_V2.md), [`V3`](file:///c:/Users/USER/Music/sentinel/docs/FINAL_VERIFICATION_AND_SECURITY_REPORT_V3.md), [`V4`](file:///c:/Users/USER/Music/sentinel/docs/FINAL_VERIFICATION_AND_SECURITY_REPORT_V4.md), [`V5`](file:///c:/Users/USER/Music/sentinel/docs/FINAL_VERIFICATION_AND_SECURITY_REPORT_V5.md), [`V6`](file:///c:/Users/USER/Music/sentinel/docs/FINAL_VERIFICATION_AND_SECURITY_REPORT_V6.md), [`V7`](file:///c:/Users/USER/Music/sentinel/docs/FINAL_VERIFICATION_AND_SECURITY_REPORT_V7.md), [`V8`](file:///c:/Users/USER/Music/sentinel/docs/FINAL_VERIFICATION_AND_SECURITY_REPORT_V8.md), & [`SECURITY_REMEDIATION_PHASE_1_REPORT.md`](file:///c:/Users/USER/Music/sentinel/docs/SECURITY_REMEDIATION_PHASE_1_REPORT.md)  
**Repository:** `https://github.com/vasanthakumari900/sentinel.git`  
**Branch:** `phase-5-evidence-based-trust-score`  
**HEAD Commit:** `f86988d9172f62979cb5ffdde0c9f271924e0170` (`f86988d`, synchronized with `origin/phase-5-evidence-based-trust-score`)  
**Initial Score:** `96/100`  
**Final Verified Score:** **`96/100`** (`12 / 14 / 13 / 13 / 12 / 12 / 10 / 10`) — **NOT `100/100`**  
**Production Deployment Readiness:** **NO — ON HOLD** *(local/controlled demonstration ready with disclosed limitations)*

---

## 1. Executive Summary

This V9 verification independently re-audited the repository at commit `f86988d9172f62979cb5ffdde0c9f271924e0170`, checked all three open gates (A, B, and C), executed fresh backend and frontend regression suites, inspected the backend Python codebase for genuine security defects, fixed one real symlink/TOCTOU defense-in-depth gap in `backend/evaluation/risk_calibration.py`, and preserved both original SQLite databases and all prior reports untouched.

- **Gate A (`+1`, Cat 2):** **`BLOCKED BY INFRASTRUCTURE` / `NOT VERIFIED`** — `pip-audit`, `bandit`, `gitleaks`, `safety`, `semgrep`, `trivy`, and `syft` are **NOT installed** (`PATH=False`, `VENV=False`). Live GitHub Actions REST API returned **`TOTAL_RUNS=0`** (workflow has never executed remotely). Live PyPI check on `2026-12-25` confirmed **`pillow 13.0.0` is still the latest release** (`pillow 13.1.0` does not exist on PyPI yet). `npm audit --audit-level=high` passed with **`0` vulnerabilities**.
- **Gate B (`+1`, Cat 8):** **`BLOCKED BY INFRASTRUCTURE`** — Only stopped `docker-desktop` WSL 2 exists locally; Docker Engine is stopped (`npipe:////./pipe/dockerDesktopLinuxEngine` absent). No genuine native Linux production/staging host is available. Offline `docker compose config -q` passed (`EXIT=0`) with required dummy env vars and failed closed when `BACKEND_CORS_ORIGINS` was omitted.
- **Gate C (`+2`, Cat 3):** **`BLOCKED BY LICENSING OR PROCUREMENT`** / **`NOT IMPLEMENTED`** — `backend/models/` and `backend/trust/` do not exist. No commercial biometric SDK, ISO/IEC 30107-3 PAD implementation, commercially cleared deepfake/forgery ONNX weights, official CSCA Master List/CRLs/genuine `EF.SOD` vectors, or authorized real-world paired calibration dataset exist.
- **Code Fix Completed:** Remediated a genuine symlink-following and check-then-open TOCTOU gap in `compute_file_sha256()` (`backend/evaluation/risk_calibration.py:52-66`) with regression tests (`backend/app/tests/test_stage4a_foundations.py:375-394`) — **`FIXED AND VERIFIED`**.
- **Honest Final Score:** Remains **`96/100`**. All 4 missing points are genuinely blocked by missing external scanners/CI execution (`+1`), missing native Linux host (`+1`), and missing commercial assets/datasets (`+2`). No points were awarded for unexecuted, simulated, or unlicensed items.

---

## 2. Initial Score vs. Updated Scorecard

| Category | Max | Initial | Updated | Status | Evidence Basis |
| :--- | :---: | :---: | :---: | :---: | :--- |
| Backend functionality | `12` | `12` | **`12`** | `VERIFIED` | Fresh Windows full pytest `372 passed, 5 skipped, 6 warnings` (`EXIT=0`); FastAPI routes, screening pipeline, PDF reports, RBAC, consent withdrawal working. |
| Authentication & cybersecurity | `15` | `14` | **`14`** | `NOT VERIFIED` *(Gate A open, `-1`)* | JWT/MFA/CSRF/RBAC/AES-256-GCM/PII redaction/rate limiter/upload validation `VERIFIED` via tests + fresh AST audit (`0` high/medium/prod-low). Official `pip-audit`/`bandit`/`gitleaks` & CI run remain `NOT VERIFIED`. |
| Document verification & risk engine | `15` | `13` | **`13`** | `BLOCKED BY LICENSING OR PROCUREMENT` *(Gate C open, `-2`)* | Fail-closed architecture, OCR/ELA/QR/MRZ heuristics, `icao_passive_auth.py` (12 synthetic tests), `onnx_providers.py`, and calibration frameworks `VERIFIED`. Commercial biometric+PAD SDK, licensed weights, official CSCA/CRL/EF.SOD, and real-world calibration datasets remain absent. |
| Case management & audit integrity | `13` | `13` | **`13`** | `VERIFIED` | Immutable HMAC audit chain, internal ledger chain, soft-delete integrity, legal holds, retention policies, consent withdrawal lifecycle verified in full pytest suite. |
| Frontend & UX | `12` | `12` | **`12`** | `VERIFIED` | Midnight Security theme + self-hosted `Inter`/`JetBrains Mono` CSP-compliant; fresh `tsc=0`, `eslint=0`, `20/20` unit tests, `next build` `13/13` routes (`EXIT=0`). *(Playwright live E2E not re-run in V9.)* |
| Automated testing | `12` | `12` | **`12`** | `VERIFIED` | Fresh backend `372 passed, 5 skipped, 0 failed`; post-fix targeted `41 passed, 2 skipped`; frontend `20/20`. *(Linux live-PG suite not re-run in V9 due to stopped Docker Engine.)* |
| Database & concurrency | `10` | `10` | **`10`** | `VERIFIED` | Audit/ledger concurrency, optimistic screening consent locking, and stale-result rejection passed inside fresh backend pytest suite. *(PG 16.16 live cycle previously verified in V6, not re-run in V9.)* |
| Deployment, backup & recovery | `11` | `10` | **`10`** | `BLOCKED BY INFRASTRUCTURE` *(Gate B open, `-1`)* | Offline `docker compose config -q` `EXIT=0` + fail-closed env check verified. Native Linux `0400`/`0440` host secret mounts, unauthorized-user denial, and live credential rotation remain unverified on a genuine Linux host. |
| **Total** | **`100`** | **`96`** | **`96`** | **HOLD** | **`-1` Gate A + `-1` Gate B + `-2` Gate C = `4` points strictly withheld.** |

---

## 3. Gate A — Security Scanner Verification (`-1`, Cat 2)

**Status:** **`BLOCKED BY INFRASTRUCTURE`** / **`NOT VERIFIED`** *(packages cannot be installed without explicit approval)*

| Check / Tool | Status | Availability | Fresh Result (`2026-12-25`) |
| :--- | :---: | :--- | :--- |
| `pip-audit` | `NOT VERIFIED` | `PATH=False`, `VENV=False`, `TEMP_VENV=False`, `TEMP_BIN=False` | **NOT RUN** (not installed; no approval to install). |
| `bandit` | `NOT VERIFIED` | `PATH=False`, `VENV=False`, `TEMP_VENV=False`, `TEMP_BIN=False` | **NOT RUN** (not installed; no approval to install). |
| `gitleaks` | `NOT VERIFIED` | `PATH=False`, `VENV=False`, `TEMP_VENV=False`, `TEMP_BIN=False` | **NOT RUN** (not installed; no approval to install). |
| `safety` / `semgrep` / `trivy` / `syft` | `NOT VERIFIED` | All `PATH=False`, `VENV=False` | **NOT RUN** (not installed). |
| `npm audit --audit-level=high` | `VERIFIED` | Installed via `npm` | **`found 0 vulnerabilities`**, `NPM_AUDIT_EXIT=0` (`BypassSandbox: true`). |
| `.github/workflows/security-ci.yml` YAML | `VERIFIED` *(static only)* | PyYAML (`backend\.venv`) | `CI_YAML_OK=True`, `JOBS=['secret-and-asset-guard', 'backend-checks', 'frontend-checks']`, `PERMS={'contents': 'read'}`. Pins 4/4 immutable commit SHAs (`actions/checkout@v4.2.2`, `gitleaks-action@v3.0.0`, `setup-python@v5.6.0`, `setup-node@v4.4.0`). |
| GitHub Actions Remote Execution | `NOT VERIFIED` | Public REST API (`vasanthakumari900/sentinel`) | **`TOTAL_RUNS=0`** — workflow triggers on `pull_request` to `[main, phase-5-evidence-based-trust-score]` and `push` to `[main]`; **never executed remotely**. `gh` CLI not installed (`GH_CLI=False`). |
| Internal AST Pattern Audit (NOT a substitute for Bandit) | `VERIFIED` *(heuristic)* | `scratch/v9_ast_audit.py` | `82` non-test Python files scanned; `20` raw pattern hits (`0` high/medium, `0` genuine prod low — see Section 8). |

---

## 4. Gate B — Native Linux Security Verification (`-1`, Cat 8)

**Status:** **`BLOCKED BY INFRASTRUCTURE`**

Fresh host inspection (`2026-12-25`, outside sandbox):
- `wsl --list --verbose`: only `* docker-desktop` (**`Stopped`**, WSL version `2`). `WSL_EXIT=0`.
- `docker info`: `Client=29.10.2`, `Server=` empty — `npipe:////./pipe/dockerDesktopLinuxEngine` not found (`DOCKER_EXIT=1`).
- Offline Compose syntax verification (`docker compose config -q`):
  - Without `BACKEND_CORS_ORIGINS`: failed closed (`COMPOSE_CONFIG_EXIT=1`, `required variable BACKEND_CORS_ORIGINS is missing a value`).
  - With dummy `POSTGRES_PASSWORD`, `SECRET_KEY`, `DATA_ENCRYPTION_KEY`, `AUDIT_HMAC_KEY`, and `BACKEND_CORS_ORIGINS='["https://example.com"]'`: **`COMPOSE_CONFIG_EXIT=0`**.
- **Missing native Linux evidence (must NOT be simulated on Windows/DrvFs/WSL2):**
  - `0400` / `0440` file permissions and UID/GID ownership on `/run/secrets/redis_password`.
  - Unauthorized-user (`uid=1002`) read denial (`Permission denied`).
  - Live credential rotation (`CONFIG SET` + atomic file swap + `CLIENT KILL`/reload) and zero-leak check across `ps`, `docker inspect`, logs, and `docker history --no-trunc`.
  - Live Redis authentication (`NOAUTH`/`PONG`), AOF persistence & restart recovery, and fail-closed `503` on outage.
  - Post-Phase-1 / post-V9 full backend pytest suite running natively on Linux (including POSIX `test_dev_key_chmod_failure_fails_closed_on_posix` and symlink tests with live PostgreSQL 16).

---

## 5. Gate C — Commercial Assets & Real-World Calibration (`-2`, Cat 3)

**Status:** **`BLOCKED BY LICENSING OR PROCUREMENT`** *(actual paths verified; prompt references to `backend/app/services/ai/{icao_passive_auth,biometric_calibration,risk_calibration}.py` correspond to the actual paths listed below)*

| Component | Actual Repository Path | On-Disk Asset State | Status |
| :--- | :--- | :--- | :---: |
| Biometric 1:1 Face Verification | `backend/app/services/ai/face_service.py`, `backend/app/services/ai/onnx_providers.py` | OpenCV Haar + HOG/intensity cosine heuristic only; `backend/models/` **absent**; zero licensed commercial SDK. | `BLOCKED BY LICENSING OR PROCUREMENT` |
| Presentation Attack Detection (ISO/IEC 30107-3 PAD) | `backend/app/services/ai/onnx_providers.py`, `backend/evaluation/biometric_calibration.py` | Explicitly reports `pad_status="NOT_IMPLEMENTED"`; zero iBeta/ISO 30107-3 lab LoC. | `NOT IMPLEMENTED` |
| Deepfake / Synthetic Media & Document Forgery | `backend/app/services/ai/synthetic_media_service.py`, `backend/app/services/ai/onnx_providers.py` | Uncalibrated 2D FFT heuristic only (`onnx_inference_executed=False`); `backend/models/deepfake_detector.onnx` **absent**; zero commercial weights or licenses. | `BLOCKED BY LICENSING OR PROCUREMENT` |
| ICAO Doc 9303 eMRTD Passive Authentication | `backend/app/services/security/icao_passive_auth.py` | Strict DER CMS `SignedData`, `LDSSecurityObject`, `CscaMasterList`, CRL, and DG hash verifier implemented (`12` synthetic tests); `backend/trust/` **absent**; zero official CSCA Master Lists, CRLs, or genuine `EF.SOD`/`DG1` specimens. Optical-only documents remain `EF_SOD_NOT_PRESENT`. | `BLOCKED BY LICENSING OR PROCUREMENT` |
| Real-World Calibration & Fairness Datasets | `backend/evaluation/metrics.py`, `backend/evaluation/biometric_calibration.py`, `backend/evaluation/risk_calibration.py` | Disjoint-group split, Wilson CI, EER, ROC/PR/Brier/ECE, and SHA-256 manifest validation implemented; synthetic data is strictly blocked from `VALIDATED_ON_LABELED_DATASET`. Zero authorized real-world paired datasets present; zero operational accuracy/fairness metrics claimed. | `BLOCKED BY LICENSING OR PROCUREMENT` |
| Secrets Directory Check | `secrets/`, `backend/secrets/`, `frontend/secrets/` | `secrets/redis_password` (`48 B`, untouched, never read/printed); `backend/secrets/` and `frontend/secrets/` **absent**. | `VERIFIED` |

### Procurement & Integration Readiness Checklist (Required Before Closing Gate C)
1. **Commercial 1:1 Face + ISO/IEC 30107-3 PAD SDK** (e.g., Neurotechnology MegaMatcher ID, Idemia, Facephi, or Cognitec): written commercial license, DPA/DPDP/GDPR addendum, independent lab ISO/IEC 30107-3 Level 1/2 PDF report, zero raw-embedding persistence, on-prem adapter behind `BiometricVerifierProvider`.
2. **Commercial Deepfake / Forgery Model or API** (e.g., Reality Defender, Sensity AI, Hive, or approved SHA-256-pinned commercial ONNX): written commercial training-data provenance, zero-retention addendum, ROC-AUC/PR-AUC/Brier/ECE evaluation on authorized real data.
3. **Official ICAO Trust Material & Specimens**: German BSI CSCA Master List + `DE_CRL.crl` (commercial use allowed under BSI terms: no advertising / no implied endorsement) verified via out-of-band anchor fingerprint and mounted `:ro` under `backend/trust/`; separate foreign CRL strategy; authorized genuine `EF.SOD` + `DG1` conformity vectors stored outside Git.
4. **Authorized Real-World Calibration Dataset**: consented/DPA-cleared paired ID↔selfie set (plus CC BY 4.0 `FantasyID 17063366` / `FairFace` for benchmark/fairness slices if legally cleared), disjoint splits (`identity_id`, `source_document_id`, `case_id`), integrity-hashed `calibration_manifest.json`.

---

## 6. Code Fixes Made in V9

### Finding V9-01 — Symlink-Following & TOCTOU Gap in `compute_file_sha256()` — **`FIXED AND VERIFIED`**
- **Location:** [`backend/evaluation/risk_calibration.py`](file:///c:/Users/USER/Music/sentinel/backend/evaluation/risk_calibration.py#L52-L66)
- **Problem:** Although `open_regular_file_no_follow` was already imported on line `22` (and used in `load_and_validate_calibration_manifest`), `compute_file_sha256()` called `os.path.isfile(filepath)` followed by raw `open(filepath, "rb")`. That followed symlinks/NTFS reparse points, accepted `..` traversal segments, and left a check-then-open TOCTOU race.
- **Minimal Fix:** Replaced `os.path.isfile` + `open` with `open_regular_file_no_follow(filepath, mode="rb")`. Preserved `FileNotFoundError` for missing/empty paths (checking `isinstance(exc.__cause__, FileNotFoundError)`), while raising `UnsafePathError` for symlinks, reparse points, `..` traversal, and non-regular files.
- **Regression Tests Added:** [`backend/app/tests/test_stage4a_foundations.py`](file:///c:/Users/USER/Music/sentinel/backend/app/tests/test_stage4a_foundations.py#L375-L394)
  - Missing-file raises `FileNotFoundError`.
  - Parent-directory traversal (`../`) raises `UnsafePathError`.
  - `test_compute_file_sha256_rejects_symlink` rejects symlink targets (OS-privilege gated; skipped on unprivileged Windows).
- **Verification:** `pytest -q app/tests/test_stage4a_foundations.py app/tests/test_stage4c1b_hardening.py` → **`41 passed, 2 skipped in 2.05s` (`TARGETED_PYTEST_EXIT=0`)**. `git diff --check` → **`DIFFCHECK_EXIT=0`**. *(Note: full 372-test suite ran immediately prior to this 2-file edit; targeted affected suites re-ran after.)*

---

## 7. Fresh Regression Test Results (`2026-12-25`)

| Suite | Command | Exit | Passed | Failed | Skipped | Warnings | Duration | Status |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| Backend full suite *(pre-V9-01 edit)* | `.\.venv\Scripts\python.exe -m pytest -q` (in `backend/`) | `0` | **`372`** | `0` | `5` | `6` | `245.34s` | `VERIFIED` |
| Backend targeted *(post-V9-01 edit)* | `pytest -q app/tests/test_stage4a_foundations.py app/tests/test_stage4c1b_hardening.py` | `0` | **`41`** | `0` | `2` | `0` | `2.05s` | `FIXED AND VERIFIED` |
| Frontend TypeScript | `npx tsc --noEmit` (in `frontend/`) | `0` | — | `0` | — | — | — | `VERIFIED` |
| Frontend ESLint | `npm run lint` (in `frontend/`) | `0` | — | `0` | — | — | — | `VERIFIED` |
| Frontend unit tests | `npm test` (in `frontend/`) | `0` | **`20`** | `0` | `0` | `0` | `203.91 ms` | `VERIFIED` |
| Frontend production build | `npm run build` (in `frontend/`, `BypassSandbox: true`) | `0` | `13/13` routes | `0` | — | — | `12s` | `VERIFIED` |
| Frontend `npm audit` | `npm audit --audit-level=high` (`BypassSandbox: true`) | `0` | `0` vulns | `0` | — | — | — | `VERIFIED` |
| Docker Compose offline | `docker compose config -q` (dummy required vars) | `0` | — | `0` | — | — | — | `VERIFIED` |
| Playwright E2E | *Not re-run in V9* *(V6 historical: `22/22`; Dec 24 Midnight Security `/` & `/login` probe: `0` errors)* | — | — | — | — | — | — | `NOT VERIFIED` *(in V9)* |
| Live PostgreSQL 16 / Redis 7 | *Not re-run in V9 (Docker Engine stopped; V6 historical passed)* | — | — | — | — | — | — | `BLOCKED BY INFRASTRUCTURE` |

*Backend warning note:* all `6` warnings are `aiosqlite/core.py:63` Python 3.12 default datetime adapter `DeprecationWarning`.  
*Backend skip note:* `5` Windows skips = `2` PG-gated (`SENTINEL_TEST_POSTGRES_URL`), `2` OS symlink-privilege-gated, `1` POSIX `os.fchmod` test.

---

## 8. Dependency Vulnerability Analysis (`2026-12-25`)

- **Pillow `13.0.0` (`GHSA-rr9w-vmjp-9cg9` / `CVE-2026-137940`):**
  - **Advisory:** `CWE-190` integer overflow in `ImageMath` `DIV_I` / `MOD_I` (`INT32_MIN / -1` → `SIGFPE` DoS via crafted signed 32-bit mode-`I` TIFF). Advisories list `< 13.1.0` as affected.
  - **Direct PyPI Check (`2026-12-25`, `https://pypi.org/pypi/pillow/json`):** **`PILLOW_PYPI_LATEST=13.0.0`**, **`PILLOW_13_RELEASES=13.0.0`**. No patched upstream PyPI wheel (`13.1.0`) is available yet.
  - **Dependency Constraint (`[V9-FRESH]`):** `reportlab=5.1.3` requires **`['pillow>=13.0.0']`**, preventing downgrade.
  - **Project Exposure / Mitigations (`[V9-FRESH]`):**
    1. `ImageMath` / `DIV_I` / `MOD_I` hits across `backend/app` and `backend/evaluation` = **`0`**.
    2. Upload gate (`backend/app/core/config.py:67`, `backend/app/services/security/file_validator.py:14-20`) allows **only** `.jpg`, `.jpeg`, `.png`, `.webp`, `.pdf` with magic-byte enforcement — **`.tif` / `.tiff` (`image/tiff`) are rejected**.
  - **Disposition:** **NOT fixed, NOT downgraded, NOT suppressed.** Monitor PyPI for `pillow >= 13.1.0`, test compatibility across `reportlab`/`easyocr`/`pytesseract`/`qrcode`/`scikit-image`, and re-run full regression once published (or document a time-bounded risk exception).
- **Frontend `npm` Dependencies:** `npm audit --audit-level=high` → **`found 0 vulnerabilities` (`EXIT=0`)**.
- **Full Python Transitive Dependency Audit (`pip-audit`):** **`NOT RUN`** (Gate A blocker).

---

## 9. Security Findings & AST Audit Classification

Fresh `scratch/v9_ast_audit.py` over **`82` non-test Python files** reported `20` raw pattern hits (`0` `eval`/`exec`/`pickle`/`yaml.load`/`shell=True`/`md5`/`sha1`/`os.system`/`ImageMath`):

| Location | Pattern | Classification | Reasoning |
| :--- | :--- | :--- | :--- |
| `backend/app/database/session.py:581,585,590,764` | `SQL_FSTRING` (`text(f"...")`) | False positive | Hardcoded constant tuples (`_COLUMN_MIGRATIONS`, `_TEXT_COLUMN_TYPE_UPGRADES`), zero user input. |
| `backend/app/api/v1/auth.py:363` | `except HTTPException: pass` | False positive | Best-effort logout token revocation when cookie token is expired/invalid. |
| `backend/app/core/crypto.py:173,238` | `except InvalidTag: continue` | False positive | Iterating legacy keyring candidates for V1 decryption compatibility; raises if none match. |
| `backend/app/core/rate_limiter.py:202` | `except Exception: pass` | False positive | Closing superseded Redis client after credential reload. |
| `backend/app/services/ai/integration_interfaces.py:355,363` | `except ...: continue` | False positive | Iterating CSCA candidates; fails closed if none match. |
| `backend/app/services/ai/mrz_service.py:136` | `except ValueError: continue` | False positive | Trying `1900`/`2000` centuries for `YYMMDD` calendar validation. |
| `backend/app/services/ai/ocr_service.py:70` | `except OSError: continue` | False positive | Checking readability of candidate EasyOCR `.pth` weight files. |
| `backend/app/services/security/icao_passive_auth.py:462,509,687,1057,1137` | `except ...: pass/continue` | False positive | Fail-closed DER/extension/CRL-symlink skipping; missing required CRLs still yield `REVOCATION_UNKNOWN`. |
| `backend/app/services/security/retention_service.py:91` | `except IntegrityError: pass` | False positive | Idempotent lock-row initialization race handled via nested savepoint. |
| `backend/app/services/storage/storage_service.py:41` | `except OSError: pass` | False positive | Best-effort temp-file cleanup before re-raising original error. |
| `backend/evaluation/dataset_generator.py:489` | `assert` | Non-production | Synthetic evaluation generator only, never imported in production runtime. |
| `backend/evaluation/risk_calibration.py:52-66` *(manual review)* | Raw `open()` after `os.path.isfile()` | **`FIXED AND VERIFIED`** (V9-01) | Now uses `open_regular_file_no_follow` with regression tests. |

---

## 10. Database Integrity Confirmation

Both protected SQLite databases remain **byte-for-byte unchanged** before and after all V9 checks and edits:

| Path | SHA-256 | Status |
| :--- | :--- | :---: |
| `backend\sentinel.db` | `75E108338BB0B77A93BB0F6737AA3C8E86CFCCEB8EF564EDA5E2B6F697BD1E3F` | `VERIFIED` *(Unchanged)* |
| `sentinel.db` | `45887393FA788628AAB89811A79781F257C531DAD5E7DE5AC7D3988F78EA044F` | `VERIFIED` *(Unchanged)* |

---

## 11. Git Working-Tree & Branch Status

- **Branch:** `phase-5-evidence-based-trust-score` (unchanged)
- **HEAD:** `f86988d9172f62979cb5ffdde0c9f271924e0170` (no commit, push, PR, rebase, reset, stash, or branch switch performed)
- **Modified in V9 (uncommitted, awaiting user review):**
  - `backend/evaluation/risk_calibration.py` (V9-01 symlink/TOCTOU fix)
  - `backend/app/tests/test_stage4a_foundations.py` (V9-01 regression tests)
- **New report created:** `docs/FINAL_VERIFICATION_AND_SECURITY_REPORT_V9.md` (this file)
- **Preserved untracked files (untouched, NOT staged):** `docs/PROJECT_CHECKPOINT_96_100.md`, `backend/evaluation/datasets/` (`210` files), `frontend/AGENTS.md`, `SENTINEL_VSCODE_HANDOVER.md`, `STAGE_A_INVESTIGATION_REPORT.md`, and `"e 2C security hardening\357\200\242"`.
- **Preserved prior reports (untouched):** `V1`–`V8`, `SECURITY_REMEDIATION_PHASE_1_REPORT.md`, `NEXT_SESSION_CONTINUATION.md`.

---

## 12. Remaining Blockers & Deployment Decision

- **Production Deployment Decision:** **NO — ON HOLD.** Do not deploy to production until:
  1. **Gate A** (`+1`): `pip-audit`, `bandit`, and `gitleaks` actually execute (via approved isolated install or GitHub Actions PR run), and `pillow 13.0.0` advisory is patched or formally exception-approved.
  2. **Gate B** (`+1`): Native Linux staging/production host verifies `0400`/`0440` secret mounts, unauthorized-user denial, rotation, zero leaks, Redis AOF/`503`, and post-Phase-1/V9 full Linux pytest suite with live PostgreSQL 16.
  3. **Gate C** (`+2`): Licensed commercial biometric + ISO/IEC 30107-3 PAD SDK, commercial/cleared deepfake+forgery models, official CSCA/CRL/genuine `EF.SOD` vectors, and authorized real-world calibration/fairness datasets are procured, integrated, and evaluated.
- **Controlled / Staff Demonstration Decision:** **READY** (using isolated demo copy, clearly disclosing heuristic/uncalibrated scope and `NOT_IMPLEMENTED` controls).

---

## 13. Reproducible Commands for Outstanding External Verification

### Gate A — Option 1: GitHub Actions PR Run (No Local Installs)
Open a Pull Request on GitHub targeting `main` or `phase-5-evidence-based-trust-score` from a topic branch to trigger [`.github/workflows/security-ci.yml`](file:///c:/Users/USER/Music/sentinel/.github/workflows/security-ci.yml) (`gitleaks`, `pip-audit`, `bandit`, `pytest`, `tsc`, `lint`, `npm test`, `npm run build`, `npm audit`). Record exact run URL and conclusion.

### Gate A — Option 2: Approved Local Isolated Scanners
```powershell
python -m venv $env:TEMP\sentinel-scanners
& "$env:TEMP\sentinel-scanners\Scripts\pip.exe" install --no-cache-dir "pip-audit~=2.10" "bandit~=1.9"
& "$env:TEMP\sentinel-scanners\Scripts\pip-audit.exe" -r backend\requirements.txt
& "$env:TEMP\sentinel-scanners\Scripts\bandit.exe" -r backend\app -x backend\app\tests -ll -ii --format screen
# Install checksum-verified gitleaks 8.30.x binary into $env:TEMP\sentinel-scanners\, then:
& "$env:TEMP\sentinel-scanners\gitleaks.exe" detect --source . --no-git
& "$env:TEMP\sentinel-scanners\gitleaks.exe" detect --source .
```

### Gate B — Native Linux Production/Staging Host
```bash
sudo chown 0:1050 ./secrets/redis_password && sudo chmod 0440 ./secrets/redis_password
docker exec sentinel_redis stat -c '%a %u:%g %s' /run/secrets/redis_password      # expect 440 0:1050
docker exec sentinel_backend stat -c '%a %u:%g %s' /run/secrets/redis_password    # expect 440 0:1050
docker run --rm --user 1002:1002 -v "$(pwd)/secrets/redis_password:/s:ro" alpine cat /s >/dev/null  # expect Permission denied
docker exec sentinel_redis sh -c 'ls -la /tmp && ps aux'
docker exec sentinel_redis redis-cli ping                                          # expect NOAUTH
docker exec sentinel_redis sh -c 'REDISCLI_AUTH="$(cat /run/secrets/redis_password)" redis-cli ping' # expect PONG
# Run full backend pytest suite against disposable PostgreSQL 16 (covers POSIX fchmod & symlinks):
SENTINEL_TEST_POSTGRES_URL="postgresql+asyncpg://<user>:<pw>@<host>:<port>/<disposable_db>" pytest -q
```

### Gate C — After Commercial Procurement & Official Asset Provisioning
```bash
# Place approved read-only assets in gitignored /backend/models/ and /backend/trust/ (never commit!)
# Verify SHA-256 pins out-of-band, then run:
#   - backend/evaluation/risk_calibration.py  (disjoint splits + calibration_manifest.json)
#   - backend/evaluation/biometric_calibration.py (FAR/FRR/TAR/EER/Wilson CIs + slice metrics)
#   - backend/app/services/security/icao_passive_auth.py (genuine EF.SOD + DG1 + official CSCA/CRL)
```

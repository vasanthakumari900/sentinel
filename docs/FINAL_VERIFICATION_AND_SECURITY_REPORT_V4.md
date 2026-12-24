# SENTINEL ID — Final Verification & Security Report (V4)

**Generated:** `2026-12-22`  
**Supersedes (without overwriting):** [`V1`](file:///c:/Users/USER/Music/sentinel/docs/FINAL_VERIFICATION_AND_SECURITY_REPORT.md), [`V2`](file:///c:/Users/USER/Music/sentinel/docs/FINAL_VERIFICATION_AND_SECURITY_REPORT_V2.md), & [`V3`](file:///c:/Users/USER/Music/sentinel/docs/FINAL_VERIFICATION_AND_SECURITY_REPORT_V3.md)  
**Branch:** `phase-5-evidence-based-trust-score`  
**HEAD Commit:** `e9323bc4c1a1f264e5b6b83a7cf7318d26806b2e` (`10` commits total)  
**Previous Verified Score:** `97/100`  
**Updated Evidence-Based Score:** **`97/100`** *(unchanged — zero unverified points awarded; live Linux re-run and disposable container Redis mount test blocked while Docker Desktop Engine is stopped; Python/Git scanners not installed)*  
**Deployment-Readiness Verdict:** **NO — NOT ready for commercial production deployment** until: (1) full Linux backend regression (`371/371`) and Linux-host secret-mount permissions (`0400`/`0440`) are verified, (2) `pip-audit`, `gitleaks`, `bandit`, and `safety` execute (via CI or approved local installation), and (3) approved commercial ML/biometric+PAD/PKI assets and real-world calibration datasets are integrated.

---

## 1. Executive Summary

This V4 cycle re-verified all runnable Windows checks, audited Redis secret-mount permission behavior, audited security-scanner availability, and confirmed repository and database integrity **without modifying application code, `docker-compose.yml`, existing databases, or prior reports**:

- **Task 1 — Complete Linux Backend Regression:** **`BLOCKED` (Docker Desktop Engine stopped).** The read-only `/app/.dev_secret` fixture fix (`BASE_DIR=str(tmp_path)`) is confirmed in [`test_stage4c1b_hardening.py:318-320`](file:///c:/Users/USER/Music/sentinel/backend/app/tests/test_stage4c1b_hardening.py#L318-L320) and passes on Windows, but rebuilding and re-running the full Linux suite with live PostgreSQL 16 and real POSIX symlinks cannot run while `npipe:////./pipe/dockerDesktopLinuxEngine` is absent. **No V4 Linux `371/371` pass is claimed.**
- **Task 2 — Redis Secret Permissions:** **Root cause documented; live Linux container test `BLOCKED` (Docker Desktop Engine stopped).** Host NTFS ACL on `secrets\redis_password` is strictly restricted (`SYSTEM`, `Administrators`, `DESKTOP-THARUN\USER`). Windows Docker Desktop's DrvFs/9p bind-mount semantics expose `/run/secrets/redis_password` as `0777` inside containers regardless of NTFS ACLs. [`docker-compose.yml`](file:///c:/Users/USER/Music/sentinel/docker-compose.yml) is preserved unchanged because no strictly safer improvement can be live-proven offline; **Linux production permission compliance is NOT claimed from Windows Docker Desktop.**
- **Task 3 — Security Scanners:** **`pip-audit`, `gitleaks`, `bandit`, and `safety` are ALL `NOT RUN`** (absent from both system `PATH` and `backend\.venv`; no unapproved installation performed). `npm audit --audit-level=high` **`PASSED`** (`0` vulnerabilities, `EXIT=0`).
- **Task 4 — Final Regression:**
  - Full Windows backend pytest (`task-5844`): **`367 passed, 4 skipped, 6 warnings, EXIT=0`** (`6m27s`).
  - Targeted hardening + config pytest (`task-5830`): **`23 passed, 1 skipped, EXIT=0`** (`2.86s`).
  - Frontend (`task-5828`): **`tsc=0`, `eslint=0`, `npm test` `20/20` (`435.5167 ms`), `next build=0` (`13/13` routes)**.
  - `npm audit --audit-level=high`: **`0` vulnerabilities (`EXIT=0`)**.
  - `git diff --check`: **`EXIT=0`** (LF→CRLF notices only).
  - Playwright E2E: Not re-run in V4 (zero edits under `frontend/` since V3's live desktop + mobile **`22 passed, 0 failed`**, `UX_EXIT=0`).
- **Task 5 — Integrity & Safety:** Both SQLite DBs byte-for-byte timestamp/size unchanged; V1, V2, and V3 reports preserved untouched; zero commits, pushes, deployments, installs, downloads, or secret exposures.

---

## 2. Task 1 — Linux Backend Regression Status

### 2.1 Fixture Fix Verification & Dev-Settings Audit

- Confirmed [`backend/app/tests/test_stage4c1b_hardening.py:318-320`](file:///c:/Users/USER/Music/sentinel/backend/app/tests/test_stage4c1b_hardening.py#L318-L320) passes `BASE_DIR=str(tmp_path)` to both `Settings(ENVIRONMENT="development", ...)` calls in `test_rate_limit_fail_closed_defaults_and_overrides`, eliminating the write to read-only `/app/.dev_secret` seen in V3 (`task-5793`).
- Audit across `backend/app/tests/*.py` confirmed only two test files instantiate `Settings(ENVIRONMENT="development")`:
  - `test_config.py:61,70` (explicitly supplies `_base_env()` keys).
  - `test_stage4c1b_hardening.py:318,320` (now supplies `BASE_DIR=str(tmp_path)`).

### 2.2 Live Linux Execution Attempt

- **Command:** `docker version --format 'Client={{.Client.Version}} Server={{.Server.Version}}'` (`BypassSandbox: true`)
- **Result:** `EXIT=1` — `Client=29.10.2 Server=` / `failed to connect to the docker API at npipe:////./pipe/dockerDesktopLinuxEngine; check if the path is correct and if the daemon is running: open //./pipe/dockerDesktopLinuxEngine: The system cannot find the file specified.`
- **Status:** **`BLOCKED — Docker Desktop Engine not running.`** Rebuilding `sentinel_verify_v4` and re-running the full Linux suite against live PostgreSQL 16 with real POSIX symlinks and isolated `RATE_LIMIT_BACKEND=memory` could not be executed in V4.
- **Historical V3 Reference (unchanged, NOT a V4 pass):** V3 `task-5793` achieved `370 passed, 1 failed, 0 skipped in 156.17s` (both live PostgreSQL 16 tests and `test_path_safety_real_os_symlink_if_supported` passed; sole failure was `PermissionError: '/app/.dev_secret'`, fixed afterward).

### 2.3 Fresh V4 Windows Verification

- **Targeted run (`task-5830`):** `test_stage4c1b_hardening.py` + `test_config.py` → **`23 passed, 1 skipped in 2.86s` (`EXIT=0`)**.
- **Full suite (`task-5844`):** `backend\.venv\Scripts\python.exe -m pytest -v` → **`367 passed, 4 skipped, 6 warnings in 387.85s (0:06:27)` (`EXIT=0`)**.
  - **Skipped (4 expected Windows/no-PG skips):**
    1. `app/tests/test_audit_concurrency.py::test_postgresql_concurrent_audit_appends_serialize_on_chain_head`
    2. `app/tests/test_audit_legacy_anchor.py::test_postgresql_legacy_audit_migration_is_concurrent_and_idempotent`
    3. `app/tests/test_completion_hardening.py::test_storage_ensure_safe_path_blocks_symlinks`
    4. `app/tests/test_stage4c1b_hardening.py::test_path_safety_real_os_symlink_if_supported`
  - **Warnings (6 non-fatal):** `aiosqlite/core.py:63` Python 3.12+ `sqlite3` default datetime adapter `DeprecationWarning`.

---

## 3. Task 2 — Redis Secret Permissions Investigation

### 3.1 Current Implementation & Host ACL Verification

- **Compose config ([`docker-compose.yml:22-54,67-73,131-133`](file:///c:/Users/USER/Music/sentinel/docker-compose.yml#L22-L133)):**
  - `redis` runs as `user: "999:999"`, `cap_drop: [ALL]`, `no-new-privileges:true`, sets `umask 077`, writes `/tmp/redis.conf` (mode `0600`, verified `-rw------- 1 redis ping 121` in V3), and executes `exec redis-server /tmp/redis.conf` (no `--requirepass` in argv, no `REDIS_PASSWORD` env var).
  - `backend` mounts `/run/secrets/redis_password` alongside credential-free `REDIS_URL=redis://redis:6379/0` and `REDIS_PASSWORD_FILE=/run/secrets/redis_password`.
  - [`Settings.resolved_redis_url()`](file:///c:/Users/USER/Music/sentinel/backend/app/core/config.py#L355-L383) reads the file via `open_regular_file_no_follow` (rejecting symlinks, traversal, NUL bytes, and TOCTOU swaps) without mutating `REDIS_URL` or logging the secret.
- **Host NTFS ACL (`icacls secrets\redis_password`, secret content never read or printed):**
  - `NT AUTHORITY\SYSTEM:(I)(F)`
  - `BUILTIN\Administrators:(I)(F)`
  - `DESKTOP-THARUN\USER:(I)(F)`
  - Inherited strictly; zero `Everyone`/`Users` read permissions. Host NTFS ACLs were **not** modified.

### 3.2 Why Containers on Windows Docker Desktop Show `0777`

- Docker Desktop on Windows mounts host NTFS files (`file: ./secrets/redis_password`) into WSL2 Linux containers through DrvFs/9p bind-mount translation, which synthesizes POSIX `0777` (`-rwxrwxrwx 1 root root`) bits regardless of host NTFS ACL restrictions.
- Standalone `docker compose` ignores Swarm-style `mode:`, `uid:`, and `gid:` long-syntax fields on local `file:` bind mounts.
- Therefore, **`0777` observed in V3 inside containers is a Windows Docker Desktop bind-mount artifact, NOT a host NTFS exposure — and conversely, Windows Docker Desktop CANNOT validate Linux production secret-file permissions.**

### 3.3 Disposable Container Testing & Safer Linux Production Design

- **Live disposable Linux container tests (Compose `mode: 0440`, `redis-server -` stdin delivery, tmpfs-backed config):** **`BLOCKED — Docker Desktop Engine not running.`**
- **Configuration decision:** [`docker-compose.yml`](file:///c:/Users/USER/Music/sentinel/docker-compose.yml) is **preserved unchanged** because no strictly safer alternative could be tested live in this environment.
- **Required Linux production posture (not yet verified on a native Linux host):**
  1. **Native Linux Compose:** A single secret file cannot be `0400` owned by `uid=999` (`redis`) and simultaneously readable by `uid=1001` (`backend`). Set host file mode `0440` owned by `root:<shared-gid>` with `group_add: ["<shared-gid>"]` on both services — **or prefer option 2 or 3 below**.
  2. **Docker Swarm / Kubernetes Secrets:** Mount via `tmpfs`-backed secret driver enforcing `mode: 0440` (or `0400` per-consumer).
  3. **Strongest least-privilege:** Split into two `0400` secrets paired with a dedicated Redis ACL user (`redis` reads `0400` ACL config owned by `999`; `backend` reads `0400` `REDIS_ACL_USER` password owned by `1001` restricted to rate-limit commands).
- **Documentation drift observed (read-only, untouched):** [`docs/REDIS_SECRETS_PROVISIONING.md`](file:///c:/Users/USER/Music/sentinel/docs/REDIS_SECRETS_PROVISIONING.md) still marks `F-06` as "held pending operator secret provisioning" and illustrates `exec redis-server - <<EOF` stdin delivery rather than the live-verified `/tmp/redis.conf` (`umask 077`) pattern in `docker-compose.yml`.

---

## 4. Task 3 — Security Scanner Availability & Results

| Scanner / Check | Host `PATH` | `backend\.venv` | Status | Notes |
| :--- | :---: | :---: | :---: | :--- |
| **`pip-audit`** | `False` | `False` | **`NOT RUN`** | Not installed (installation not approved). Wired into [`.github/workflows/security-ci.yml:46-48`](file:///c:/Users/USER/Music/sentinel/.github/workflows/security-ci.yml#L46-L48). |
| **`gitleaks`** | `False` | `False` | **`NOT RUN`** | Not installed (installation not approved). Wired into [`.github/workflows/security-ci.yml:20-23`](file:///c:/Users/USER/Music/sentinel/.github/workflows/security-ci.yml#L20-L23) (`v3.0.0`, pinned SHA). |
| **`bandit`** | `False` | `False` | **`NOT RUN`** | Not installed (installation not approved). Not yet wired into CI. |
| **`safety`** | `False` | `False` | **`NOT RUN`** | Not installed (installation not approved). Not yet wired into CI. |
| **`npm audit --audit-level=high`** | `npm` | N/A | **`PASS`** | **`found 0 vulnerabilities` (`EXIT=0`)**. |

- **In-container scanner check:** Blocked while Docker Desktop Engine is stopped (none of the four Python/Git scanners are listed in `backend/requirements.txt`).
- **CI trigger note (read-only finding):** [`.github/workflows/security-ci.yml:3-7`](file:///c:/Users/USER/Music/sentinel/.github/workflows/security-ci.yml#L3-L7) triggers on `pull_request` to `[main, phase-5-evidence-based-trust-score]` and `push` to `[main]` only. Pushing directly to `phase-5-evidence-based-trust-score` will not run CI unless a PR is opened or `push.branches` includes the branch.

---

## 5. Task 4 — Final Regression Summary

| Check | Result | Exact Evidence |
| :--- | :---: | :--- |
| Backend full suite (Windows, `task-5844`) | **`PASS`** | `367 passed, 4 skipped, 6 warnings in 387.85s (0:06:27)`, `EXIT=0` |
| Backend hardening + config (Windows, `task-5830`) | **`PASS`** | `23 passed, 1 skipped in 2.86s`, `EXIT=0` |
| Backend full suite (Linux container + live PG 16) | **`BLOCKED`** | Docker Desktop Engine stopped *(V3 prior run: `370/371`, fix applied afterward)* |
| Frontend `npx tsc --noEmit` (`task-5828`) | **`PASS`** | `TSC_EXIT=0` |
| Frontend `npm run lint` (`task-5828`) | **`PASS`** | `LINT_EXIT=0` |
| Frontend `npm test` (`task-5828`) | **`PASS`** | `20/20` passed, `0` failed (`435.5167 ms`), `TEST_EXIT=0` |
| Frontend `npm run build` (`task-5828`) | **`PASS`** | Next.js `16.5.1` Turbopack, `13/13` dynamic routes, `BUILD_EXIT=0` |
| `npm audit --audit-level=high` | **`PASS`** | `found 0 vulnerabilities`, `EXIT=0` |
| `git diff --check` | **`PASS`** | `DIFF_CHECK_EXIT=0` (LF→CRLF notices only) |
| Playwright desktop & mobile E2E | **Not re-run in V4** | Zero `frontend/` edits since V3 live run (`task-5804`: `22 passed, 0 failed`, `UX_EXIT=0`) |

---

## 6. Existing Database & Report Integrity Confirmation

| Path | Size (bytes) | `LastWriteTimeUtc` | Status |
| :--- | :---: | :---: | :---: |
| [`backend/sentinel.db`](file:///c:/Users/USER/Music/sentinel/backend/sentinel.db) | `745,472` | `17-12-2026 03:24:55` | **Unchanged** (re-checked after `task-5844`) |
| [`sentinel.db`](file:///c:/Users/USER/Music/sentinel/sentinel.db) | `135,168` | `04-09-2026 11:55:55` | **Unchanged** (re-checked after `task-5844`) |
| [`FINAL_VERIFICATION_AND_SECURITY_REPORT.md`](file:///c:/Users/USER/Music/sentinel/docs/FINAL_VERIFICATION_AND_SECURITY_REPORT.md) (V1) | `22,177` | `22-12-2026 02:51:36` | **Preserved untouched** |
| [`FINAL_VERIFICATION_AND_SECURITY_REPORT_V2.md`](file:///c:/Users/USER/Music/sentinel/docs/FINAL_VERIFICATION_AND_SECURITY_REPORT_V2.md) (V2) | `11,566` | `22-12-2026 02:57:00` | **Preserved untouched** |
| [`FINAL_VERIFICATION_AND_SECURITY_REPORT_V3.md`](file:///c:/Users/USER/Music/sentinel/docs/FINAL_VERIFICATION_AND_SECURITY_REPORT_V3.md) (V3) | `18,165` | `22-12-2026 03:51:52` | **Preserved untouched** |

---

## 7. Git Safety & Working-Tree Status

- **Branch:** `phase-5-evidence-based-trust-score`
- **HEAD:** `e9323bc4c1a1f264e5b6b83a7cf7318d26806b2e`
- **Working-tree counts:** `37` modified tracked files; `61` `git status --short` entries prior to writing V4 (`62` after adding V4); `229` untracked individual files via `git ls-files --others --exclude-standard` prior to V4 (`230` after adding V4; includes `210` files under `backend/evaluation/datasets/`).
- **Zero prohibited actions:** No `git reset`, `clean`, `stash`, `rebase`, `checkout`, branch switching, commit, push, deploy, or history rewrite (`HIST-01`/`HIST-02` kept as-is per user decision). Zero packages/scanners installed. Zero assets downloaded. Zero secret values printed or modified. `secrets/` remains gitignored and absent from `git status`.

---

## 8. Remaining Commercial Asset, Model, Biometric, PAD, PKI & Specimen Requirements

Unchanged from V3 (zero downloads performed; see [`ASSET_MANIFEST_AND_PROVENANCE.md`](file:///c:/Users/USER/Music/sentinel/docs/ASSET_MANIFEST_AND_PROVENANCE.md)):

- **`CommunityForensics-DeepfakeDet-ViT-ONNX`:** `HOLD` (`CC-BY-NC-SA-4.0` base dataset restriction).
- **`Deep-Fake-Detector-v2-Model-ONNX`:** `HOLD` (`Deepfake-vs-Real-v2` / ImageNet-21k licensing review).
- **`YuNet`:** `HOLD` (`WIDER FACE CC BY-NC-ND 4.0`).
- **`SFace`:** `HOLD` (undisclosed training dataset).
- **`BSI CSCA Master List + DE CRL`:** `CONDITIONAL` (official source/fingerprint/terms review; foreign CRL gap remains).
- **`FantasyID 17063366` (`2.6 GB`, `CC BY 4.0`):** `CONDITIONAL` (synthetic ID forgery eval only; `17063494` rejected).
- **`FairFace` (`CC BY 4.0`):** `CONDITIONAL` (fairness slice audit only).
- **Biometric PAD / liveness:** `NOT_IMPLEMENTED` (requires ISO/IEC 30107-3 commercial SDK or separately validated solution).
- **Genuine eMRTD specimen `EF.SOD` + `DG1` vectors:** Not acquired (synthetic test vectors only; ICAO PA hardened `12/12` synthetic).
- **Real-world calibration manifest:** Absent (no authorized paired Indian ID–selfie or modern deepfake evaluation dataset).

---

## 9. Updated Evidence-Based Scorecard (`97/100`)

| # | Category | Max | V3 | **V4** | Supporting Evidence / Remaining Deduction |
| :-: | :--- | :-: | :-: | :-: | :--- |
| 1 | Backend functionality | 12 | 12 | **12** | V3 live `/health` `200`, `/health/ready` `200`, outage `503` + recovery `200`, `REDIS_PASSWORD_FILE` verified; Windows full suite `367/367` runnable pass. |
| 2 | Authentication & cybersecurity | 15 | 14 | **14** | `F-06` live verified (V3), `F-13` CI file active, `npm audit` `0` vulns, NTFS ACL restricted. **`-1`:** `pip-audit`, `gitleaks`, `bandit`, `safety` **`NOT RUN`** (not installed); Linux production secret-mount mode (`0400`/`0440`) unverified on native Linux (Windows Docker Desktop shows `0777`; live V4 container test blocked while Docker stopped). |
| 3 | Document verification & risk engine | 15 | 13 | **13** | Evidence-based scoring (Noise/ORB `0.0`), Stage 4A foundations, hardened ICAO PA (`12/12` synthetic). **`-2`:** No approved commercial deepfake/biometric+PAD models, real calibration manifest, or real CSCA/CRL + specimen `EF.SOD`. |
| 4 | Case management & audit integrity | 13 | 13 | **13** | V3 live PostgreSQL 16 row-lock audit serialization & concurrent legacy-migration idempotency passed; Windows regression green. |
| 5 | Frontend & UX | 12 | 12 | **12** | V4 `tsc=0`, `eslint=0`, `20/20`, `next build=0`; V3 live **`22/22` Playwright** + **`UX_EXIT=0`** (zero `frontend/` edits since V3). |
| 6 | Automated testing | 12 | 12 | **12** | V4 Windows `367 passed, 4 skipped` (`0` failed) + `23/24` targeted (`1` Win symlink skip) + `20/20` FE; V3 Linux `370/371` (`0` skipped) + `22/22` Playwright. *(Fresh V4 Linux `371/371` `BLOCKED` by Docker Desktop offline.)* |
| 7 | Database & concurrency | 10 | 10 | **10** | V3 live PostgreSQL `16.16` Alembic `upgrade`/`downgrade`/`upgrade`, `0` drift (`17/17`), concurrency tests passed. |
| 8 | Deployment, backup & recovery | 11 | 11 | **11** | V3 live Docker build (`EXIT=0`), 4/4 `healthy`, `CapEff=0`, `NoNewPrivs=1`, non-root, localhost-only ports, `0` layer/file leaks, `pg_dump` SHA-256 + `pg_restore` `17/17` match. |
| | **TOTAL** | **100** | `97` | **`97`** | **No new points claimed; final `3` points strictly withheld pending blockers below.** |

---

## 10. Exact Blockers Preventing `100/100`

1. **Docker Desktop Engine offline (temporary local blocker for V4 Tasks 1 & 2):** Start Docker Desktop to rebuild `sentinel_verify_v4` and record a clean single-run Linux `371 passed, 0 failed, 0 skipped` result (with live PG 16 + real POSIX symlink + the `BASE_DIR=str(tmp_path)` fix), and to test `mode: 0440` / stdin `redis-server -` delivery in a disposable Linux container. *(Native Linux host testing is still required to claim Linux production `0400`/`0440` compliance.)*
2. **Category 2 (`-1`, scanners & Linux secret mode):** Execute `pip-audit` and `gitleaks` (either by approving commit/PR push to trigger `.github/workflows/security-ci.yml` — adding `bandit`/`safety` if desired — or approving local installation), verify `0400`/`0440` or Swarm/K8s secret mounts on a native Linux host, and update [`docs/REDIS_SECRETS_PROVISIONING.md`](file:///c:/Users/USER/Music/sentinel/docs/REDIS_SECRETS_PROVISIONING.md) to match the chosen production pattern.
3. **Category 3 (`-2`, commercial ML/biometric/PAD/PKI & calibration):** Approve and procure/integrate commercially licensed deepfake/ID-forgery models, calibrated 1:1 biometric + ISO/IEC 30107-3 PAD SDK, official CSCA Master List + CRLs + genuine specimen `EF.SOD` vectors, and authorized real-world calibration datasets, then execute Stages 6–9 evaluation.

# SENTINEL ID — Final Verification & Security Report (V5)

**Generated:** `2026-12-22`  
**Supersedes (without overwriting):** [`V1`](file:///c:/Users/USER/Music/sentinel/docs/FINAL_VERIFICATION_AND_SECURITY_REPORT.md), [`V2`](file:///c:/Users/USER/Music/sentinel/docs/FINAL_VERIFICATION_AND_SECURITY_REPORT_V2.md), [`V3`](file:///c:/Users/USER/Music/sentinel/docs/FINAL_VERIFICATION_AND_SECURITY_REPORT_V3.md), & [`V4`](file:///c:/Users/USER/Music/sentinel/docs/FINAL_VERIFICATION_AND_SECURITY_REPORT_V4.md)  
**Branch:** `phase-5-evidence-based-trust-score`  
**HEAD Commit:** `e9323bc4c1a1f264e5b6b83a7cf7318d26806b2e` (`10` commits total)  
**Previous Accepted Score:** `97/100`  
**Updated Evidence-Based Score:** **`97/100`** *(unchanged — zero unverified points awarded; the Linux `371/371` regression gap and Redis mount behavior investigation are now closed with live evidence, while the final `3` points remain strictly withheld for uninstalled Python/Git scanners, native Linux production secret-mount enforcement, and unapproved commercial ML/biometric+PAD/PKI assets)*  
**Deployment-Readiness Verdict:** **NO — NOT ready for commercial production deployment** until: (1) `pip-audit`, `gitleaks`, `bandit`, and `safety` execute (via CI or approved local installation), (2) native Linux host / Swarm / Kubernetes secret-mount permissions (`0400`/`0440`) are verified in the target deployment environment, and (3) approved commercial ML/biometric+PAD/PKI assets and real-world calibration datasets are integrated.

---

## 1. Executive Summary

With Docker Engine `29.10.2` running (WSL2 Linux/amd64, Compose `5.8.1`), all previously blocked live Linux checks executed inside isolated disposable containers and networks with zero changes to project source code, `docker-compose.yml`, existing SQLite databases, pre-existing Docker volumes, or reports V1–V4:

- **Task 1 — Full Linux Backend Regression:** **`PASS — 371 passed, 0 failed, 0 skipped in 214.02s (0:03:34), EXIT=0`** against live disposable **`PostgreSQL 16.16`** inside a hardened non-root container (`uid=1001(sentinel)`, `cap_drop=ALL`, `no-new-privileges:true`, clean test env, `RATE_LIMIT_BACKEND=memory`). **Both live PostgreSQL 16 tests, both real POSIX symlink tests, and the `BASE_DIR=str(tmp_path)` fix passed in one clean run.**
- **Task 2 — Redis Secret Permissions Investigation:**
  - Host NTFS ACL on `secrets\redis_password` confirmed strictly restricted (`NT AUTHORITY\SYSTEM`, `BUILTIN\Administrators`, `DESKTOP-THARUN\USER`).
  - Existing pattern verified live: `/run/secrets/redis_password` shows `0777` (`root:root`, `48 B`) due to Windows Docker Desktop DrvFs/9p bind-mount translation; `/tmp/redis.conf` is `0600` (`redis:ping`, `119 B`); `ps aux`, `Config.Env`, `Config.Cmd`, container logs, and backend output contain zero secrets; unauth `PING` returns `NOAUTH`; auth `PING` returns `PONG`; backend (`uid=1001`) authenticates via `Settings.resolved_redis_url()` (`RC=0`).
  - Compose long-syntax `uid: "999"`, `gid: "999"`, `mode: 0440` was **empirically proven ignored outside Swarm** (3 exact Compose warnings emitted; mounted file stayed `777 0:0 48`).
  - Alternative **`redis-server -` stdin delivery** with `--read-only` rootfs verified live (`TEST_C1_HEALTHY=True`, `/tmp` completely empty — zero `/tmp/redis.conf` left on disk, `NOAUTH` unauth, `PONG` auth, backend `uid=1001` `PING` `True`, `0` secret leaks). Preserved [`docker-compose.yml`](file:///c:/Users/USER/Music/sentinel/docker-compose.yml) unchanged pending full Compose AOF/persistence testing.
  - Native Linux filesystem (`tmpfs`) permission simulation using synthetic dummy content confirmed `0400` (`999:999`) restricts reads to `redis` only, and `0440` (`0:1050`) allows `redis` + `backend` (`uid=1001`) while denying `uid=1002`. **Linux production permission compliance is NOT claimed from Windows Docker Desktop.**
  - Newly built V5 backend image history (`24` lines) contained **`0` secret leaks** and **`0` sensitive files**.
- **Task 3 — Security Scanners:** **`pip-audit`, `gitleaks`, `bandit`, and `safety` are all `NOT RUN`** (absent from host `PATH`, `backend\.venv`, and backend container image; no unapproved installs performed). `npm audit --audit-level=high`: **`found 0 vulnerabilities` (`EXIT=0`)**.
- **Task 4 — Final Regression:** Linux pytest **`371/371` (`EXIT=0`)**; frontend **`tsc=0`, `eslint=0`, `20/20` unit tests (`221.3524 ms`), Next.js build `13/13` routes (`EXIT=0`)**; `npm audit` **`0` vulns (`EXIT=0`)**; `git diff --check` **`EXIT=0`**.
- **Task 5 — Cleanup & Preservation:** All V5 containers, networks, image, and V5-created anonymous volumes removed; pre-existing `sentinel_stage2_*` volumes, images, 4 prior anonymous volumes, both SQLite DBs, V1–V4 reports, and Git state confirmed untouched.

---

## 2. Task 1 — Full Linux Backend Regression (`371/371 PASSED`)

### 2.1 Environment & Container Hardening

- **Image:** `sentinel_verify_v5-backend:latest` (built cleanly from [`backend/Dockerfile`](file:///c:/Users/USER/Music/sentinel/backend/Dockerfile) reusing cached layers to include the updated [`test_stage4c1b_hardening.py`](file:///c:/Users/USER/Music/sentinel/backend/app/tests/test_stage4c1b_hardening.py#L318-L320); removed after verification).
- **Database:** Disposable `postgres:16-alpine` (`PostgreSQL 16.16 on x86_64-pc-linux-musl, compiled by gcc (Alpine 15.2.0) 15.2.0, 64-bit`) on isolated network `sentinel_verify_v5_net` with ephemeral random credentials passed via temp `--env-file` (deleted immediately after container start).
- **Test container:** `uid=1001(sentinel) gid=1001(sentinel)`, `--cap-drop ALL`, `--security-opt no-new-privileges:true`, clean env (`ENVIRONMENT=test`, `RATE_LIMIT_BACKEND=memory`, `DATABASE_URL=sqlite+aiosqlite:////tmp/pytest_v5.db`, `SENTINEL_TEST_POSTGRES_URL=...`, `EASYOCR_DOWNLOAD_ENABLED=false`).
- **Root-cause confirmation of V3's `/app/.dev_secret` error:** `ls -ld /app /app/storage` inside container confirmed:
  - `/app`: `drwxr-xr-x 1 root root 4096` (non-writable by `uid=1001`, explaining V3's `PermissionError`).
  - `/app/storage`: `drwxr-xr-x 5 sentinel sentinel 4096`.
- **In-container sensitive file scan:** `0` matches for `.env*`, `.dev_*`, `*.db`, `*.onnx`, `*.crl`, `*.der`, `*.ml`, `secrets`, or `trust`.

### 2.2 Exact Pytest Result (`task-5889`)

- **Command:** `pytest -o cache_dir=/tmp/pytest_cache -o asyncio_default_fixture_loop_scope=session -o asyncio_default_test_loop_scope=session -v`
- **Platform:** `linux -- Python 3.11.18, pytest-9.2.0, pluggy-1.7.0`
- **Collected:** `371 items`
- **Result:** **`371 passed, 0 failed, 0 skipped in 214.02s (0:03:34)`** — **`LINUX_PYTEST_EXIT=0`**
- **Key previously skipped/failed tests verified `PASSED`:**
  - `app/tests/test_audit_concurrency.py::test_postgresql_concurrent_audit_appends_serialize_on_chain_head` — **`PASSED`**
  - `app/tests/test_audit_legacy_anchor.py::test_postgresql_legacy_audit_migration_is_concurrent_and_idempotent` — **`PASSED`**
  - `app/tests/test_completion_hardening.py::test_storage_ensure_safe_path_blocks_symlinks` — **`PASSED`**
  - `app/tests/test_stage4c1b_hardening.py::test_path_safety_real_os_symlink_if_supported` — **`PASSED`**
  - `app/tests/test_stage4c1b_hardening.py::test_rate_limit_fail_closed_defaults_and_overrides` — **`PASSED`** (`BASE_DIR=str(tmp_path)` verified in Linux non-root container!)

*(Zero code/test defects occurred; no test fixes or reruns were needed.)*

---

## 3. Task 2 — Redis Secret Permissions Investigation (`task-5896` + follow-up)

### 3.1 Host NTFS ACL & Image Layer Check

- **Host NTFS ACL (`icacls secrets\redis_password`, secret content never printed):**
  - `NT AUTHORITY\SYSTEM:(I)(F)`
  - `BUILTIN\Administrators:(I)(F)`
  - `DESKTOP-THARUN\USER:(I)(F)`
  - Restricted strictly; zero `Everyone`/`Users` permissions; host ACLs untouched.
- **V5 Backend Image History Scan:** `V5_BACKEND_HISTORY_LINES=24`, **`SECRET_LEAK_IN_HISTORY=False`**.

### 3.2 Experimental Matrix (Disposable Containers Only)

| Experiment | Mounted Secret Mode | Config File On Disk | Unauth `PING` | Auth `PING` | Backend (`uid=1001`) `PING` | Secret Leaks (`ps`/`env`/`cmd`/`logs`/out) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **A. Existing pattern** (`umask 077`, `/tmp/redis.conf`, `user: 999:999`, `cap_drop=ALL`) | `777 0:0 48` *(DrvFs/9p artifact)* | `/tmp/redis.conf`: **`600 999:999 119`** (`-rw------- redis ping`) | `NOAUTH` (`RC=0`) | `PONG` (`RC=0`) | **`True` (`RC=0`)** *(re-run after quoting fix in launcher)* | **`False` (0 leaks)** |
| **B. Compose long-syntax** (`uid: "999"`, `gid: "999"`, `mode: 0440`) | **`777 0:0 48`** *(ignored)* | N/A (probe) | N/A | N/A | N/A | N/A |
| **C1. Alternative `redis-server -` stdin** (`--read-only` rootfs, `--tmpfs /tmp` & `/data` mode `0700`) | `777 0:0 48` *(DrvFs/9p artifact)* | **NONE** (`/tmp` empty, `NO_REDIS_CONF=True`) | `NOAUTH` (`RC=0`) | `PONG` (`RC=0`) | **`True` (`RC=0`)** | **`False` (0 leaks)** |

- **Exact Compose warnings emitted in Test B** (proving standalone Compose cannot enforce `uid`/`gid`/`mode` on local bind-mounted files):
  - `secrets.redis_password.uid: uid is not supported outside Swarm mode and will be ignored`
  - `secrets.redis_password.gid: gid is not supported outside Swarm mode and will be ignored`
  - `secrets.redis_password.mode: mode is not supported outside Swarm mode and will be ignored`
- **Alpine UID/GID note discovered in Test C2:** Inside `redis:7-alpine`, user `redis` is **`uid=999(redis) gid=1000(redis)`**, whereas `docker-compose.yml` explicitly runs `user: "999:999"` (where GID `999` is `ping` in Alpine). Linux production deployments must use an explicit shared group GID (or per-consumer `0400` files) rather than assuming the `redis` group is GID `999`.
- **Native Linux filesystem (`tmpfs`) permission simulation (Test C2, synthetic dummy value only):**
  - `0400` owned by `999:999`: `redis` → **`ALLOW`**, `uid=1001` → **`DENY`**, `uid=1002` → **`DENY`**.
  - `0440` owned by `0:1050` (shared `secgrp`): `redis` (in `1050`) → **`ALLOW`**, `uid=1001` (in `1050`) → **`ALLOW`**, `uid=1002` → **`DENY`**.
- **Initial Test A launcher note:** The first inline backend probe inside `task-5896` hit a Python escaping `SyntaxError` inside `sh -c`; re-running directly via `["python", "-c", py_code]` succeeded cleanly (`BACKEND_ID 1001 1001`, `RAW_REDIS_URL_CRED_FREE True`, `BACKEND_AUTH_PING True`, `TEST_A2_BACKEND_RC=0 LEAK=False`). Initial Test C2 failed to add `ruser` because `uid=999` (`redis`) already existed in `redis:7-alpine`; re-running with the existing `redis` user verified all 6 `ALLOW`/`DENY` assertions cleanly.

### 3.3 Configuration Decision & Windows-vs-Linux Boundary

- **[`docker-compose.yml`](file:///c:/Users/USER/Music/sentinel/docker-compose.yml) is preserved unchanged:** Test C1 (`redis-server -` stdin + `--read-only` rootfs) is a stronger config-delivery candidate because it leaves zero `/tmp/redis.conf` on disk, **but** it still requires full Compose stack AOF persistence verification before replacing the live-verified V3 Compose configuration, and it cannot fix Windows DrvFs/9p `0777` bind-mount bits.
- **Explicit boundary statement:** **Linux production secret-mount permission compliance is NOT proven by Windows Docker Desktop.** Test C2 demonstrates Linux `0400`/`0440` DAC mechanics on WSL2 `tmpfs` with a synthetic dummy token only. Native Linux host testing (with `0440 root:<shared-gid>` + `group_add`, Docker Swarm/Kubernetes Secrets, or separate `0400` ACL-user secret files per service) remains mandatory before production deployment.

---

## 4. Task 3 — Security Scanner Availability & Results

| Tool / Check | Host `PATH` | `backend\.venv` | V5 Backend Container | Status | Version / Exit / Findings |
| :--- | :---: | :---: | :---: | :---: | :--- |
| **`pip-audit`** | `False` | `False` | `MISSING` | **`NOT RUN`** | Not installed (installation not approved). Wired into [`.github/workflows/security-ci.yml:46-48`](file:///c:/Users/USER/Music/sentinel/.github/workflows/security-ci.yml#L46-L48). |
| **`gitleaks`** | `False` | `False` | `MISSING` | **`NOT RUN`** | Not installed (installation not approved). Wired into [`.github/workflows/security-ci.yml:20-23`](file:///c:/Users/USER/Music/sentinel/.github/workflows/security-ci.yml#L20-L23) (`v3.0.0`). |
| **`bandit`** | `False` | `False` | `MISSING` | **`NOT RUN`** | Not installed (installation not approved). Not yet wired into CI. |
| **`safety`** | `False` | `False` | `MISSING` | **`NOT RUN`** | Not installed (installation not approved). Not yet wired into CI. |
| **`npm audit --audit-level=high`** | `npm` | N/A | N/A | **`PASS`** | **`EXIT=0`**, **`found 0 vulnerabilities`**. |

*(CI trigger reminder from V4: [`.github/workflows/security-ci.yml:3-7`](file:///c:/Users/USER/Music/sentinel/.github/workflows/security-ci.yml#L3-L7) runs on `pull_request` to `[main, phase-5-evidence-based-trust-score]` and `push` to `[main]` only.)*

---

## 5. Task 4 — Final Regression Summary

| Check | Result | Exact Evidence |
| :--- | :---: | :--- |
| Backend full suite (Linux container + live PG `16.16`, `task-5889`) | **`PASS`** | **`371 passed, 0 failed, 0 skipped`** in `214.02s (0:03:34)`, `EXIT=0` |
| Backend full suite (Windows baseline, unchanged since V4) | **V4 `PASS`** | `367 passed, 4 skipped, 6 warnings`, `EXIT=0` *(zero code edits since V4)* |
| Frontend `npx tsc --noEmit` (`task-5890`) | **`PASS`** | `TSC_EXIT=0` |
| Frontend `npm run lint` (`task-5890`) | **`PASS`** | `LINT_EXIT=0` |
| Frontend `npm test` (`task-5890`) | **`PASS`** | `20/20` passed, `0` failed (`221.3524 ms`), `TEST_EXIT=0` |
| Frontend `npm run build` (`task-5890`) | **`PASS`** | Next.js `16.5.1` Turbopack, `13/13` dynamic routes, `BUILD_EXIT=0` |
| `npm audit --audit-level=high` | **`PASS`** | `found 0 vulnerabilities`, `EXIT=0` |
| `git diff --check` | **`PASS`** | `DIFF_CHECK_EXIT=0` (LF→CRLF notices only) |
| Playwright E2E | **Not re-run in V5** | Zero `frontend/` edits since V3 live run (`22 passed, 0 failed`, `UX_EXIT=0`) |

---

## 6. Task 5 — Cleanup & Preservation Confirmation

### 6.1 Docker Cleanup

- Removed V5 temporary containers (`sentinel_v5_pg`, `sentinel_v5_pytest`, `sentinel_v5_redis_a`, `sentinel_v5_redis_a2`, `sentinel_v5_redis_c`, `sentinel_verify_v5_b-probe-1`), networks (`sentinel_verify_v5_net`, `sentinel_verify_v5_redis_a_net`, `sentinel_verify_v5_a2_net`, `sentinel_verify_v5_redis_c_net`, `sentinel_verify_v5_b_default`), `sentinel_v5_pg_data`, image `sentinel_verify_v5-backend:latest` (`sha256:56db9d34...`), and the 2 V5-created anonymous Redis `/data` volumes (`1f1e5989adba...` created `14:14:28Z`, `86a40816af80...` created `14:13:48Z`).
- Confirmed post-cleanup state: **`0` running/stopped containers**, only default networks (`bridge`, `host`, `none`), all **8 pre-existing volumes intact** (`sentinel_stage2_*` + 4 prior anonymous volumes), and all **6 pre-existing images intact**.

### 6.2 Databases, Prior Reports & Git State

| Path / Item | Size / Value | `LastWriteTimeUtc` / Status |
| :--- | --- | --- |
| [`backend/sentinel.db`](file:///c:/Users/USER/Music/sentinel/backend/sentinel.db) | `745,472` B | `17-12-2026 03:24:55` — **Unchanged** |
| [`sentinel.db`](file:///c:/Users/USER/Music/sentinel/sentinel.db) | `135,168` B | `04-09-2026 11:55:55` — **Unchanged** |
| [`FINAL_VERIFICATION_AND_SECURITY_REPORT.md`](file:///c:/Users/USER/Music/sentinel/docs/FINAL_VERIFICATION_AND_SECURITY_REPORT.md) (V1) | `22,177` B | `22-12-2026 02:51:36` — **Untouched** |
| [`FINAL_VERIFICATION_AND_SECURITY_REPORT_V2.md`](file:///c:/Users/USER/Music/sentinel/docs/FINAL_VERIFICATION_AND_SECURITY_REPORT_V2.md) (V2) | `11,566` B | `22-12-2026 02:57:00` — **Untouched** |
| [`FINAL_VERIFICATION_AND_SECURITY_REPORT_V3.md`](file:///c:/Users/USER/Music/sentinel/docs/FINAL_VERIFICATION_AND_SECURITY_REPORT_V3.md) (V3) | `18,165` B | `22-12-2026 03:51:52` — **Untouched** |
| [`FINAL_VERIFICATION_AND_SECURITY_REPORT_V4.md`](file:///c:/Users/USER/Music/sentinel/docs/FINAL_VERIFICATION_AND_SECURITY_REPORT_V4.md) (V4) | `19,813` B | `22-12-2026 14:05:45` — **Untouched** |
| Git branch / HEAD | `phase-5-evidence-based-trust-score` @ `e9323bc4c1a1f264e5b6b83a7cf7318d26806b2e` | **Unchanged** (`62` `git status --short` entries / `230` untracked files prior to V5; `63` / `231` after adding V5) |

- Zero commits, pushes, deployments, resets, cleans, stashes, rebases, checkouts, branch switches, package installs, scanner installs, asset downloads, or secret exposures occurred.

---

## 7. Honest Evidence-Based Scorecard (`97/100`)

| # | Category | Max | V4 | **V5** | Supporting Evidence / Remaining Deduction |
| :-: | :--- | :-: | :-: | :-: | :--- |
| 1 | Backend functionality | 12 | 12 | **12** | V3 live `/health` `200`, `/health/ready` `200`, outage `503` + recovery `200`; V5 live Redis auth `PING` `True` on both patterns. |
| 2 | Authentication & cybersecurity | 15 | 14 | **14** | Host NTFS ACL restricted; `0` secret leaks in V5 image layers/`ps`/`env`/`cmd`/`logs`; `redis-server -` stdin & Linux `tmpfs` `0400`/`0440` DAC proven; `npm audit` `0` vulns. **`-1`:** `pip-audit`, `gitleaks`, `bandit`, `safety` **`NOT RUN`** (not installed); native Linux production secret-mount enforcement (`0400`/`0440` or Swarm/K8s) not yet verified on a real Linux host. |
| 3 | Document verification & risk engine | 15 | 13 | **13** | Evidence-based scoring (Noise/ORB `0.0`), Stage 4A foundations, hardened ICAO PA (`12/12` synthetic). **`-2`:** No approved commercial deepfake/biometric+PAD models, real calibration manifest, or official CSCA/CRL + genuine specimen `EF.SOD`. |
| 4 | Case management & audit integrity | 13 | 13 | **13** | V5 live PostgreSQL `16.16` audit serialization & concurrent legacy-migration idempotency both **`PASSED`**. |
| 5 | Frontend & UX | 12 | 12 | **12** | V5 `tsc=0`, `eslint=0`, `20/20`, `next build=0`; V3 live **`22/22` Playwright** + **`UX_EXIT=0`** (zero `frontend/` edits since V3). |
| 6 | Automated testing | 12 | 12 | **12** | **V5 spotless single-run Linux `371 passed, 0 failed, 0 skipped` (`EXIT=0`, live PG `16.16` + both POSIX symlinks + `BASE_DIR=str(tmp_path)` verified)** + V4 Windows `367/367` runnable + `20/20` FE + V3 `22/22` Playwright. |
| 7 | Database & concurrency | 10 | 10 | **10** | V3 Alembic `upgrade`/`downgrade`/`upgrade` + `0` drift (`17/17`); V5 live PG `16.16` concurrency pytest passed. |
| 8 | Deployment, backup & recovery | 11 | 11 | **11** | V3 live Compose build (`EXIT=0`), 4/4 `healthy`, `CapEff=0`, `NoNewPrivs=1`, non-root, localhost-only ports, `pg_dump` SHA-256 + `pg_restore` `17/17` match; V5 image history `0` leaks. |
| | **TOTAL** | **100** | `97` | **`97`** | **No unverified points awarded; final `3` points strictly withheld pending blockers below.** |

---

## 8. Remaining Blockers Preventing `100/100`

1. **Category 2 (`-1` → `98/100`):** Run `pip-audit` and `gitleaks` (either by approving commit/PR push to execute [`.github/workflows/security-ci.yml`](file:///c:/Users/USER/Music/sentinel/.github/workflows/security-ci.yml) — optionally adding `bandit`/`safety` — or approving local installation), verify `0440` shared-group / Swarm / K8s / per-consumer `0400` ACL-user secret mounts on a **native Linux production host**, and optionally adopt the verified `redis-server -` stdin + `--read-only` rootfs pattern in `docker-compose.yml` after Compose AOF/persistence testing (updating [`docs/REDIS_SECRETS_PROVISIONING.md`](file:///c:/Users/USER/Music/sentinel/docs/REDIS_SECRETS_PROVISIONING.md) to match).
2. **Category 3 (`-2` → `100/100`):** Approve and procure/integrate commercially licensed deepfake/ID-forgery models, calibrated 1:1 biometric + ISO/IEC 30107-3 PAD SDK, official CSCA Master List + CRLs + genuine specimen `EF.SOD` vectors, and authorized real-world calibration datasets, then execute Stages 6–9 evaluation.

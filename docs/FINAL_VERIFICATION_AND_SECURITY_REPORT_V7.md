# SENTINEL ID — Final Verification & Security Report (V7)

**Generated:** `2026-12-22`
**Supersedes (without overwriting):** [`V1`](file:///c:/Users/USER/Music/sentinel/docs/FINAL_VERIFICATION_AND_SECURITY_REPORT.md), [`V2`](file:///c:/Users/USER/Music/sentinel/docs/FINAL_VERIFICATION_AND_SECURITY_REPORT_V2.md), [`V3`](file:///c:/Users/USER/Music/sentinel/docs/FINAL_VERIFICATION_AND_SECURITY_REPORT_V3.md), [`V4`](file:///c:/Users/USER/Music/sentinel/docs/FINAL_VERIFICATION_AND_SECURITY_REPORT_V4.md), [`V5`](file:///c:/Users/USER/Music/sentinel/docs/FINAL_VERIFICATION_AND_SECURITY_REPORT_V5.md), & [`V6`](file:///c:/Users/USER/Music/sentinel/docs/FINAL_VERIFICATION_AND_SECURITY_REPORT_V6.md)
**Branch:** `phase-5-evidence-based-trust-score`
**HEAD Commit:** `e9323bc4c1a1f264e5b6b83a7cf7318d26806b2e` (unchanged; `10` commits total)
**Maximum Scorecard:** **`100/100`** (`12 / 15 / 15 / 13 / 12 / 12 / 10 / 11`)
**Previous Accepted Score:** `97/100` (V6)
**Final Evidence-Based Score:** **`97/100`** — **NOT claiming `100/100`**: Gate A (official security scanners), Gate B (native Linux secret-mount enforcement), and Gate C (commercial model/PAD/PKI/dataset procurement + real-world calibration) remain genuinely blocked by explicit approval/resource requirements.
**Deployment-Readiness Verdict:** **NO — DEPLOYMENT ON HOLD.** No commercial production deployment, no commit/push/PR, and no package/dataset/model purchases or downloads were performed.

---

## 1. Executive Summary

V7 performed a strictly evidence-based verification of every remaining gap against the V6 `97/100` baseline, without installing tools, downloading models/datasets/trust material, purchasing licenses, touching either SQLite database, modifying reports V1–V6, or performing any Git history operation:

- **Gate A (Security Scanners — PARTIAL / BLOCKED):** `pip-audit`, `bandit`, `gitleaks`, and `safety` remain **NOT INSTALLED / NOT RUN** after checking system Python, `backend\.venv`, pip cache, `PATH`, a `C:\` recursive search, and existing Docker images. Zero-install equivalents were executed and recorded: an AST-based high/medium-severity Bandit-class audit of `82` non-test Python files (`11` low-severity `B101`/`B110` findings, **`0` high/medium**), a read-only OSV `/v1/querybatch` check of `82` installed PyPI packages (**`1` genuine advisory**: `pillow 13.0.0`, `GHSA-rr9w-vmjp-9cg9` / `CVE-2026-137940`, non-exploitable in SENTINEL code paths, **not suppressed**), a fresh `npm audit --audit-level=high` (**`0` vulnerabilities**, `EXIT=0`), and `git diff --check` (`EXIT=0`). The untracked [`.github/workflows/security-ci.yml`](file:///c:/Users/USER/Music/sentinel/.github/workflows/security-ci.yml) is syntactically valid (`YAML_OK`) with all `4` third-party action SHAs verified against the GitHub API, but has **NEVER EXECUTED** (no commit/PR) and is **NOT claimed as passed**.
- **Gate B (Native Linux Redis Secret Handling — BLOCKED):** `wsl --list --verbose` confirms only the stopped `docker-desktop` (WSL 2) distro — **no native Linux host exists**. All V6 `0400`/`0440` DAC evidence remains explicitly simulated-only (WSL2 `tmpfs` with a synthetic token); Windows Docker Desktop DrvFs/9p reports `0777` inside containers and is **not** native Linux proof. `[V6-REUSED]` live Windows Compose evidence (stdin config, `ReadonlyRootfs=true`, `CapEff=0`, `NOAUTH`/`PONG`, AOF restart recovery, fail-closed `503`, zero secret leaks) remains valid for unchanged [`docker-compose.yml`](file:///c:/Users/USER/Music/sentinel/docker-compose.yml). V7 newly verified the post-V6 Redis credential-rotation reload path with a corrected synthetic unit test (`13 passed, 1 skipped`, `EXIT=0`).
- **Gate C (Commercial Assets & Real-World Calibration — BLOCKED):** Zero model weights, datasets, official CSCA Master Lists, CRLs, or genuine `EF.SOD`/`DG1` specimens were downloaded or purchased. Independent vendor/research due diligence was updated (Neurotechnology MegaMatcher brochure's BixeLab/ISO 30107-3 claim could **not** be corroborated by an obtainable confirmation letter; BSI German CSCA Master List commercial terms verified on `bsi.bund.de`, but direct HTTPS fetch failed on this host's TLS chain). All commercial assets remain `HOLD` / `CONDITIONAL` / `REJECTED`; no real-world metrics are fabricated.
- **Post-V6 Delta & Test Fix:** Three files were modified after the V6 report timestamp (`20:08:52`) at `20:12`: `.github/workflows/security-ci.yml`, `backend/app/core/rate_limiter.py` (Redis credential-rotation reload), and `backend/app/tests/test_stage4c1b_hardening.py` (new rotation test). The new test failed deterministically because its fake Redis stub compared a raw secret against the RFC 3986 percent-encoded URL produced by `Settings.resolved_redis_url()`. V7 applied a **test-only** fix so rotation is genuinely verified; no production code or security control was weakened.

---

## 2. Scope, Environment & Evidence Provenance

| Item | Exact Value |
| :--- | :--- |
| Project root | `C:\Users\USER\Music\sentinel` |
| Branch / HEAD | `phase-5-evidence-based-trust-score` / `e9323bc4c1a1f264e5b6b83a7cf7318d26806b2e` |
| System / venv Python | `3.14.2` (both; `backend\.venv\Scripts\python.exe`) |
| pytest / npm / Docker / Git | `9.2.0` / `11.17.0` / `29.10.2, build 57d3ebd` / `2.52.0.windows.1` |
| WSL distributions | `docker-desktop` only (`Stopped`, WSL version `2`) |
| Working-tree status | `64` `git status --short` entries (`39` modified + `25` untracked; `V7` report adds `1` untracked file) |

**Evidence labels used throughout this report:**
- `[V7-FRESH]` — executed live during V7 on the current working tree.
- `[V6-REUSED]` — V6 evidence reused **only** where code/config is byte-identical to the V6-verified state.
- `[STATIC-ONLY]` — config/source/repository inspection; not an executed runtime or CI proof.
- `[SIMULATED]` — synthetic-token/synthetic-fixture verification; never native production proof.
- `[BLOCKED]` — requires explicit approval/resources; deliberately not performed.

**Reuse boundary disclosure:** The V6 full-suite regressions were executed at/before `20:08:52`, while `rate_limiter.py`, `test_stage4c1b_hardening.py`, and `.github/workflows/security-ci.yml` were modified at `20:12:06–20:12:18`. Therefore V6 backend pytest results are **not** blanket-reused for the rotated rate-limiter path; V7 re-executed the full Windows backend suite and targeted security suites on the current tree (Section 15). Unrelated unchanged subsystems (PostgreSQL migrations/concurrency, Redis Compose architecture, frontend build/E2E, backup/restore) retain `[V6-REUSED]` status, explicitly labeled as such.

---

## 3. Implementation & Verification Changes Made in V7

| File | Change | Verification |
| :--- | :--- | :--- |
| [`backend/app/tests/test_stage4c1b_hardening.py`](file:///c:/Users/USER/Music/sentinel/backend/app/tests/test_stage4c1b_hardening.py#L424-L455) | **Test-only fix:** `_FakeRotatedRedis` now compares `quote(new_secret, safe="")` against the URL received from `Settings.resolved_redis_url()`, matching the RFC 3986 percent-encoding used by the production code (`!` → `%21`). Test intent, secret-absence log assertions, and cooldown assertions are unchanged. | `[V7-FRESH]` Before fix: `test_redis_secret_file_rotation_reloads_on_auth_error_without_leaking_secret` `FAILED` (`AssertionError: (False, 0, 'redis_unavailable', True) != (True, 3, 'redis', False)`, log confirmed `Reloaded Redis client credentials...` followed by fake-stub `AuthenticationError`). After fix: `app/tests/test_stage4c1b_hardening.py` → **`13 passed, 1 skipped`**, `EXIT=0`. |
| [`docs/FINAL_VERIFICATION_AND_SECURITY_REPORT_V7.md`](file:///c:/Users/USER/Music/sentinel/docs/FINAL_VERIFICATION_AND_SECURITY_REPORT_V7.md) | New V7 evidence report (this file); reports V1–V6 left untouched. | `17` sections; `97/100` honest scorecard. |

**Post-V6 production delta verified in V7 (not authored in V7):** `backend/app/core/rate_limiter.py` now reloads Redis credentials from `REDIS_PASSWORD_FILE` once after `redis.exceptions.AuthenticationError` with a `2.0 s` cooldown, closes the stale client, resets the Lua script SHA, and logs only `"Reloaded Redis client credentials from REDIS_PASSWORD_FILE after authentication error."` — **no credential material in logs**. The V7 corrected test verifies reload, closed-client count, zero secret leakage in logs, and cooldown behavior with synthetic fixtures only.

*(Zero changes to application `.py` production modules, database schemas, Alembic migrations, `.env` files, Docker Compose, reports V1–V6, or installed packages.)*

---

## 4. Gate A — Security Scanner Inventory & Installation Prerequisites

**Status:** `[BLOCKED]` — approval required; **zero installs performed**.

Inventory search covered: system Python `3.14.2`, `backend\.venv`, pip cache, `PATH`, a recursive `C:\` search for the four binaries, and existing local Docker images (`sentinel_verify_v3-backend:latest`, `sentinel_stage2-backend:latest`, etc.).

| Tool | Latest Series | License / Commercial Use | Local Presence | CI Wiring | Approval Needed to Run |
| :--- | :---: | :--- | :---: | :--- | :--- |
| **`pip-audit`** (PyPA) | `2.10.x` | `Apache-2.0` / free | **NOT INSTALLED** | [`.github/workflows/security-ci.yml:47-49`](file:///c:/Users/USER/Music/sentinel/.github/workflows/security-ci.yml#L47-L49) | Approve install into an isolated dev venv (or `backend\.venv`), **or** approve commit + PR to execute CI |
| **`bandit`** (PyCQA) | `1.9.x` | `Apache-2.0` / free | **NOT INSTALLED** | [`.github/workflows/security-ci.yml:47,50-51`](file:///c:/Users/USER/Music/sentinel/.github/workflows/security-ci.yml#L47-L51) | Same as above |
| **`gitleaks`** | `8.30.x` (`action v3.0.0`) | `MIT` / free (CLI + CI) | **NOT INSTALLED** | [`.github/workflows/security-ci.yml:20-24`](file:///c:/Users/USER/Music/sentinel/.github/workflows/security-ci.yml#L20-L24) | Approve standalone Go binary install, **or** approve commit + PR to execute CI |
| **`safety`** (PyUp) | `3.8.x` | Dual / commercial tier required for full DB & CI policy | **NOT INSTALLED** | Intentionally omitted | Not recommended; use `pip-audit` + `bandit` + `gitleaks` unless a paid Safety subscription is approved |

**Exact local-install approval request (Option 2):** `pip install --no-cache-dir pip-audit~=2.10 bandit~=1.9` into a newly created isolated venv under `C:\Users\USER\AppData\Local\Temp\opencode\` (zero mutation of `backend\.venv` or `requirements.txt`), plus download of the standalone `gitleaks` Windows binary into the same temp directory; then execute `pip-audit -r backend/requirements.txt`, `bandit -r backend/app -x backend/app/tests -ll -ii --format screen`, and `gitleaks detect --source . --no-git` / `gitleaks detect --source .` on the working tree and Git history. **None of this was executed without approval.**

---

## 5. Gate A — Zero-Install Equivalent Checks Executed

| Check | Label | Exact Scope / Command | Exit Code | Result |
| :--- | :---: | :--- | :---: | :--- |
| AST Bandit-class SAST heuristic (`sentinel_v7_static_audit.py`) | `[V7-FRESH]` | `82` non-test `.py` files under `backend/app` + `backend/evaluation`, excluding `tests`; mirrors `B1xx/B2xx/B3xx/B4xx/B5xx/B6xx` dangerous calls, `shell=True`, `verify=False`, `B101`, `B110`, `B105` | `0` | **`11` low-severity findings (`3 × B101`, `8 × B110`), `0` high/medium, `0` hardcoded-secret literals, `0` dangerous calls.** Detailed classification below. **Not a substitute for Bandit.** |
| OSV read-only advisory batch query (`sentinel_v7_osv_check.py`) | `[V7-FRESH]` | `POST https://api.osv.dev/v1/querybatch` for `82` installed `backend\.venv` PyPI packages; zero installs/changes | `0` | **`82` queried, `1` vulnerable (`pillow 13.0.0`)** — see Section 6. **Not a substitute for `pip-audit`.** |
| `npm audit --audit-level=high` | `[V7-FRESH]` | `cd frontend; npm audit --audit-level=high` | `0` | **`found 0 vulnerabilities`** |
| `git diff --check` | `[V7-FRESH]` | `cd repository; git diff --check` | `0` | Clean (LF→CRLF notices only) |
| Working-tree secret scan | `[V6-REUSED]` | `211` tracked/untracked non-dataset text files (`stage4c1_scan.py`) | `0` | `7` placeholder/test/doc matches; **`0` real secrets**; only `.env.example` tracked |
| Git history secret scan | `[V6-REUSED]` | All `10` commits (`--no-textconv`, `git_history_secret_scan_v2.py`) | `0` | `7` unique hits, `0` new leaks (`HIST-01`/`HIST-02` at `2ff5658` previously accepted keep-as-is) |
| Docker image-layer secret scan | `[V6-REUSED]` | `sentinel_verify_v6-backend` (`24` lines), `sentinel_verify_v6-frontend` (`22` lines) | `0` | `[]` leaks on both images |

**Complete `11`-finding low-severity AST classification (`3` genuine low-severity issues, `8` Bandit false positives; none suppressed, zero high/medium findings, so `bandit -ll -ii` would be expected to pass — but Bandit has NOT actually run):**

| # | Check | Exact Location | Genuine vs False Positive | Code-Context Justification / Disposition |
| :-: | :---: | :--- | :--- | :--- |
| 1 | `B101` | `backend/app/services/ai/face_service.py:139` (`assert best_eer_entry is not None`) | **Genuine (low-severity robustness)** | An `assert` is stripped under `python -O`, leaving `None` to raise `TypeError` when computing EER; input list is validated upstream in normal runs. No security control bypass; no code change made pending approval. |
| 2 | `B101` | `backend/app/services/security/consent_service.py:1825` (`assert case is not None`) | **Genuine (low-severity robustness)** | Same `python -O` stripping concern for a post-commit reload invariant; consent enforcement is performed by explicit checks elsewhere. No security control bypass; no code change made pending approval. |
| 3 | `B101` | `backend/evaluation/dataset_generator.py:489` (`assert ok`) | **False positive (non-production)** | Synthetic evaluation-data generator only (`cv2.imencode` invariant); never imported by the production API or runtime. |
| 4 | `B110` | `backend/app/api/v1/auth.py:363` (`except HTTPException: pass`) | **False positive** | Logout intentionally ignores invalid/expired bearer or refresh tokens (lines `346–367`) so all tokens are still revoked and cookies cleared; `decode_token` fails closed for authentication. |
| 5 | `B110` | `backend/app/core/config.py:186` (`except OSError: pass`) | **Genuine (low-severity hardening gap)** | After writing a secret file, `os.chmod(filepath, 0o600)` failure is silently ignored. On Windows chmod is unreliable, but on POSIX a failure could leave a broader umask-derived mode. Recommend logging/raising on POSIX; no code change made pending approval. |
| 6 | `B110` | `backend/app/core/rate_limiter.py:202` (`except Exception: pass`) | **False positive** | Best-effort `aclose()` of a stale Redis client during credential rotation; the replacement client is already constructed and active. |
| 7 | `B110` | `backend/app/services/security/icao_passive_auth.py:462` (`except x509.ExtensionNotFound: pass`) | **False positive** | Standard `cryptography` idiom for an optional `BasicConstraints` extension; Document Signer CA-ness is rejected immediately when present, and `KeyUsage` is checked next. |
| 8 | `B110` | `backend/app/services/security/icao_passive_auth.py:509` (`except x509.ExtensionNotFound: pass`) | **False positive** | Standard idiom confirming absence of `DELTA_CRL_INDICATOR` before `IssuingDistributionPoint` CRL scope checks; parser stays fail-closed (`12/12` synthetic tests). |
| 9 | `B110` | `backend/app/services/security/icao_passive_auth.py:1137` (`except x509.ExtensionNotFound: pass`) | **False positive** | Standard idiom for a CSCA anchor without `pathLenConstraint`; path-length rejection occurs when the extension exists. |
| 10 | `B110` | `backend/app/services/security/retention_service.py:91` (`except IntegrityError: pass`) | **False positive** | Expected concurrent `SchedulerLock` insert race; actual lock acquisition is performed by `acquire_scheduler_lock()` immediately afterward. |
| 11 | `B110` | `backend/app/services/storage/storage_service.py:41` (`except OSError: pass`) | **False positive** | Best-effort removal of a temporary file inside an exception handler that re-raises the original storage error on line `43`. |

---

## 6. Gate A — Python Dependency Advisory Triage (`pillow 13.0.0`)

**Genuine dependency advisory — NOT suppressed; non-exploitable in current SENTINEL code paths; fix requires approval.**

| Field | Exact Evidence |
| :--- | :--- |
| Advisory / Alias | `GHSA-rr9w-vmjp-9cg9` / `CVE-2026-137940` |
| Published / Modified | `2026-12-22T00:26:04Z` / `2026-12-22T00:45:13.627279936Z` |
| Summary / Affected Functionality | *Pillow: ImageMath integer division and modulo can trigger a hardware exception* — `src/_imagingmath.c:86,89,125-126` `DIV_I`/`MOD_I` guard only `v2 != 0`, not `INT32_MIN / -1` (SIGFPE crash / availability-only DoS); a mode-`I` signed-32-bit image is obtainable from a crafted TIFF (`SampleFormat=2`, `BitsPerSample=32`, `src/PIL/TiffImagePlugin.py:198`), but exploitation additionally requires the application to invoke `ImageMath` divide/modulo with a `-1` operand. |
| CVSS v4.0 | `CVSS:4.0/AV:L/AC:H/AT:P/PR:N/UI:P/VC:N/VI:N/VA:H/SC:N/SI:N/SA:N` (availability-only, local, high attack complexity, passive user interaction) |
| Affected range / Fixed version | `pillow` `0` → `13.0.0` (`last_affected: "13.0.0"`); OSV **`fixed_in: []`** and `https://pypi.org/pypi/pillow/json` reports latest release **`13.0.0`** → **no fixed version is available as of `2026-12-22`**. |
| Source | `https://api.osv.dev/v1/vulns/GHSA-rr9w-vmjp-9cg9` (GitHub-reviewed advisory database) + PyPI JSON API (read-only) |
| Installed / resolved version | `[V7-FRESH]` `importlib.metadata.distribution('pillow').version` → **`13.0.0`** in `backend\.venv`; resolved from direct requirement `pillow>=10.2.0` (unpinned upper bound resolved to latest compatible `13.0.0`). |
| Direct vs transitive | **DIRECT dependency** — explicitly declared in [`backend/requirements.txt:19`](file:///c:/Users/USER/Music/sentinel/backend/requirements.txt#L19) as `pillow>=10.2.0`. Reverse-dependency inspection also shows `reportlab 5.1.3` requires `pillow>=13.0.0` (so downgrading below `13.0.0` is incompatible), plus `easyocr 1.7.2`, `pytesseract 0.3.13`, `qrcode 8.2`, `scikit-image 0.26.0`, `ImageIO 2.38.2`, `torchvision 0.29.2`, and optional `pypdf 7.3.1`. |
| Reachability in SENTINEL | **Not reachable.** `[V7-FRESH]` repository-wide grep confirms **zero** `ImageMath` imports or calls anywhere in SENTINEL application code (`backend/` uses `Image`, `ImageDraw`, etc.). A full `backend\.venv\Lib\site-packages` Python-file scan outside `PIL` itself found **zero executable `ImageMath` imports or calls** in any installed dependency; the sole textual match is a `TODO` comment in `qrcode/image/styles/colormasks.py:111` (`# TODO there's probably a way to use PIL.ImageMath instead of doing...`). The vulnerable operator is never invoked. |
| Disposition / Compatibility Assessment | **Genuine dependency advisory — NOT suppressed and NOT misrepresented.** No upgrade is possible today (`13.0.0` is both installed and latest; no `fixed_in`), and a downgrade conflicts with `reportlab 5.1.3` (`pillow>=13.0.0`). **Recommendation:** await an upstream `pillow > 13.0.0` fix, then assess compatibility of the full `backend/requirements.txt` graph (especially `reportlab`, `easyocr`, `torchvision`, `scikit-image`, `qrcode`) before approving an upgrade and re-running the backend suite. If no fix is published, approve a time-bounded documented risk exception with a narrowly scoped `pip-audit` ignore for `GHSA-rr9w-vmjp-9cg9` only. **No ignore rule or suppression was added.** |

---

## 7. Gate A — GitHub Actions Security Workflow Executability & Configuration

**Status:** `[STATIC-ONLY]` — configuration verified; **workflow has NEVER executed, and CI is NOT claimed as passed.**

| Check | Result | Exact Evidence |
| :--- | :---: | :--- |
| YAML parse | **`YAML_OK`** | `yaml.safe_load` of [`.github/workflows/security-ci.yml`](file:///c:/Users/USER/Music/sentinel/.github/workflows/security-ci.yml) → keys `['name', True, 'permissions', 'jobs']` |
| Triggers | Verified | `pull_request` → `[main, phase-5-evidence-based-trust-score]`; `push` → `[main]` |
| Permissions | Least privilege | `permissions: contents: read` |
| Jobs / Steps | Verified | `secret-and-asset-guard` (`ubuntu-latest`, `3` steps), `backend-checks` (`ubuntu-latest`, `6` steps), `frontend-checks` (`ubuntu-latest`, `8` steps) |
| Pinned action SHAs | **`4/4 VALID`** | GitHub API commit verification: `actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683` (v4.2.2, `2024-10-23`), `actions/setup-python@a26af69be951a213d495a4c3e4e4022e16d87065` (v5.6.0, `2025-04-24`), `actions/setup-node@49933ea5288caeca8642d1e84afbd3f7d6820020` (v4.4.0, `2025-04-02`), `gitleaks/gitleaks-action@e0c47f4f8be36e29cdc102c57e68cb5cbf0e8d1e` (**v3.0.0, Node 24, GPG-verified signed commit**, `2026-05-30`) |
| Backend commands | Verified | `pip install --no-cache-dir -r requirements.txt pip-audit bandit`; `pip-audit -r requirements.txt`; `bandit -r app -x app/tests -ll -ii --format screen`; `pytest -q` |
| Frontend commands | Verified | `npm ci`; `npx tsc --noEmit`; `npm run lint`; `npm test`; `npm run build`; `npm audit --audit-level=high` |
| Secret/asset guard | Verified | Rejects tracked `.env*`, `.dev_*`, `.onnx`, `.crl`, `.der`, `.ml`, `.pem`, `.key`, `.p12`, `.pfx`, `.jks`, `.keystore`, `.ldif`, `.db`, `.sqlite`, `backend/models/`, `backend/trust/`, `secrets/`, `backend/secrets/`, `frontend/secrets/` (except `.env.example`) |
| **Actual execution** | **`NEVER EXECUTED`** | `.github/` is untracked; no commit, push, or PR was created. No GitHub Actions run ID exists. |

**Static expectation (NOT a pass claim):** Given the `82`-file AST scan's `0` high/medium findings, `bandit -ll -ii` would be expected to pass; however `pip-audit -r requirements.txt` would likely fail on the `pillow 13.0.0` advisory (Section 6) until an approved upgrade or documented ignore rule is applied. Actual CI execution requires approving commit + PR (Gate A Option 1).

---

## 8. Gate B — Redis Secret Handling on Genuine Native Linux `[BLOCKED]`

**Status:** `[BLOCKED]` — **no genuine native Linux host available.** `wsl --list --verbose` returned only `docker-desktop` (`Stopped`, WSL version `2`). Windows Docker Desktop with DrvFs/9p bind mounts and isolated WSL2 `tmpfs` simulations are **explicitly disqualified** as native Linux production proof.

| Required Check | V7 Status | Evidence / Boundary |
| :--- | :---: | :--- |
| No secret in `redis-server` process args (`ps` / `/proc/cmdline`) | `[V6-REUSED]` (Windows Compose only) | `REDIS_PS_LEAKS=[]`, `REDIS_PS_HAS_REQUIREPASS=False`; native Linux `/proc` verification **pending** |
| No secret in backend env vars / `REDIS_URL` / `docker inspect` / healthcheck | `[V6-REUSED]` (Windows Compose only) | `REDIS_ENV_HAS_REDIS_PASSWORD=False`, `REDIS_INSPECT_LEAKS=[]`; native Linux pending |
| No secret in container logs or image history | `[V6-REUSED]` | `LOG_LEAKS=[]` on all `4` containers, `HISTORY_LEAKS=[]` on both images |
| `0400` / `0440` secret-file modes + ownership (`stat -c '%a %u:%g'`) | **`[SIMULATED]` / `[BLOCKED]`** | V5 WSL2 `tmpfs` synthetic-token test only (`0400 999:999` allows `redis` only; `0440 0:1050` allows `redis`+`1001`, denies `1002`). Windows bind mount reports `0777 0:0` inside container. **Zero native Linux `stat` evidence.** |
| Unauthorized user denial on secret file | **`[SIMULATED]` / `[BLOCKED]`** | WSL2 `tmpfs` synthetic token only; native Linux UID/GID denial not executed |
| Redis authentication (`NOAUTH` vs `PONG`) | `[V6-REUSED]` | Unauthenticated `NOAUTH Authentication required.`; authenticated `PONG` |
| AOF persistence & restart recovery | `[V6-REUSED]` | `appendonly=yes`, `BGREWRITEAOF`, `docker restart sentinel_redis` recovered `sentinel_v6_aof_probe == ok_v6` |
| Backend fail-closed on Redis outage | `[V6-REUSED]` | `/health/ready` `503` (`redis_reachable: false`), `/api/v1/auth/login` `503` (`redis_unavailable`); recovery `200` |
| Rotation without exposure | `[V7-FRESH]` **unit-level only** | Corrected test verifies reload on `AuthenticationError`, cooldown, stale-client close, and `0` secret occurrences in captured logs using synthetic fixtures — **not a live Linux credential rotation** |
| Stdin-based config functional | `[V6-REUSED]` | `exec redis-server - <<EOF`, `/tmp` empty (`REDIS_NO_TEMP_CONF=True`), `docker-compose config` `EXIT=0` |
| No secrets printed anywhere | `[V7-FRESH]` | `secrets/redis_password` listed as `48 B` (content never read/printed); all V7 logs and reports contain **zero** real secret values |

**Exact requirement to close Gate B:** Provision a native Linux host (or Swarm / Kubernetes cluster) and execute the [`REDIS_SECRETS_PROVISIONING.md`](file:///c:/Users/USER/Music/sentinel/docs/REDIS_SECRETS_PROVISIONING.md) checklist (Section "Verification Checklist"), including `stat -c '%a %u:%g' /run/secrets/redis_password` showing `0400` or `0440` (never `0777`), unauthorized-user denial, live rotation, and full `ps`/`env`/`inspect`/logs/image-history inspection.

---

## 9. Gate B — Live Windows Compose Evidence & Linux Boundary

All items below are **`[V6-REUSED]`** from isolated 4-service stack `sentinel_verify_v6` because [`docker-compose.yml`](file:///c:/Users/USER/Music/sentinel/docker-compose.yml#L22-L46) is byte-identical to the V6-verified version:

| Check | Result | Exact Evidence |
| :--- | :---: | :--- |
| Redis container hardening | `PASS` | `Privileged=false`, `ReadonlyRootfs=true`, `CapDrop=["ALL"]`, `CapEff=0`, `NoNewPrivs=1`, `uid=999(redis) gid=999(ping)` |
| No plaintext config file | `PASS` | `/tmp` empty (`REDIS_NO_TEMP_CONF=True`, zero `redis.conf`) |
| Zero secret leaks | `PASS` | `REDIS_PS_LEAKS=[]`, `REDIS_INSPECT_LEAKS=[]`, `REDIS_ENV_HAS_REDIS_PASSWORD=False`, `LOG_LEAKS=[]`, `HISTORY_LEAKS=[]` |
| Auth + AOF + restart | `PASS` | `NOAUTH` → `PONG`; `BGREWRITEAOF` (`230 B` base RDB + `88 B` manifest); `docker restart` recovered `ok_v6` |
| Shared rate limiting | `PASS` | `ALLOWED=[True, True, True, True, False]`, `REMAINING=[3,2,1,0,0]`, `BACKENDS=['redis']`, `HAS_PW_FILE=True`, `CRED_FREE_REDIS_URL=True` |
| Outage / recovery | `PASS` | Redis stopped → `503` on `/health/ready` and `/api/v1/auth/login`; Redis started → `200` / `401` (`redis`) |
| Windows bind-mount caveat | **DEV ARTIFACT** | `/run/secrets/redis_password` reports `777 0:0 48` on Windows Docker Desktop DrvFs/9p; host NTFS ACL strictly restricted to `SYSTEM`, `Administrators`, and operator account |

**Boundary statement:** These live checks prove functional stdin delivery, hardening, AOF, fail-closed behavior, and zero exposure on Windows Docker Desktop, **but they do not prove Linux DAC enforcement (`0400`/`0440`), ownership, or unauthorized-user denial** on a production Linux host.

---

## 10. Gate C — Biometric 1:1, Embeddings & ISO/IEC 30107-3 PAD Audit

**Status:** `[BLOCKED]` — fail-closed foundation verified; **no commercial biometric/PAD asset acquired or certified**.

- **Architecture `[V6-REUSED]` + `[V7-FRESH]` targeted tests:** [`backend/app/services/ai/onnx_providers.py`](file:///c:/Users/USER/Music/sentinel/backend/app/services/ai/onnx_providers.py) and `face_service.py` zero temporary embedding buffers, never persist raw embeddings, explicitly report `pad_status="NOT_IMPLEMENTED"`, and refuse to treat Haar detection or uncalibrated similarity as production identity proof.
- **Open-weight model licensing/provenance:** `YuNet` (`WIDER FACE CC BY-NC-ND 4.0`) → `HOLD`; `SFace` (undisclosed training lineage) → `HOLD`; `MobileFaceNet-ArcFace` / `EdgeFace-XXS` (NC research datasets) → `REJECTED`.
- **ISO/IEC 30107-3 PAD / liveness:** **`NOT_IMPLEMENTED`; no ISO 30107-3 certification or independent lab letter is held.** Research note `[V7-FRESH]`: the official Neurotechnology `MegaMatcher SDK Brochure (2026-03-26)` claims its face liveness algorithm was tested by BixeLab and found compliant with ISO 30107-3, but an attempted retrieval of the BixeLab confirmation letter (`LoC_25_BXL054_L2.pdf`) returned an HTML redirect page (`8,496 B`, not a PDF), so **independent confirmation could not be verified**. Vendor marketing claims are not treated as independent test evidence.
- **Commercial candidates evaluated (zero purchases/accounts):** `Idemia SmartBio/WebBioServer`, `Neurotechnology MegaMatcher` (strongest on-prem Docker fit), `Facephi`, `Cognitec FaceVACS`, `InsightFace Enterprise` (written commercial weights + separate PAD module warranty required).
- **Independent `model + dataset` licenses, pinned checksums, ONNX inference tests:** **NONE** — zero biometric weights downloaded (`PENDING_PIN` / `PENDING_LFS_VERIFY` in [`ASSET_MANIFEST_AND_PROVENANCE.md`](file:///c:/Users/USER/Music/sentinel/docs/ASSET_MANIFEST_AND_PROVENANCE.md)).

---

## 11. Gate C — Deepfake & Document-Forgery Models: Licenses, Provenance, Checksums & ONNX Tests

**Status:** `[BLOCKED]` — fail-closed ONNX runtime verified; **zero commercially cleared weights**.

- **Inference foundation `[V6-REUSED]`:** `onnx_providers.py` enforces `path_safety.py` symlink-free/TOCTOU-safe loading, `600 MiB` size cap, mandatory **64-character SHA-256 weight pin**, thread clamping `<= 4`, `CPUExecutionProvider` default, strict tensor I/O contract validation, non-finite output rejection, and calibration-manifest gating — `onnx_inference_executed=True` / `calibrated_probability=True` are never set without verified evidence.
- **Portrait deepfake candidates:**
  - `onnx-community/CommunityForensics-DeepfakeDet-ViT-ONNX`: code/weights `MIT`, **but base dataset `OwensLab/CommunityForensics` is `CC-BY-NC-SA-4.0` (non-commercial)** → `HOLD`, legal opinion required.
  - `onnx-community/Deep-Fake-Detector-v2-Model-ONNX`: weights `Apache-2.0`, upstream `Deepfake-vs-Real-v2` commercial terms unverified + `ImageNet-21k` NC research lineage → `HOLD`.
- **Independent research cross-check `[V7-FRESH]`:** `face-benchmark.org` open-source deepfake detector inventory (`2026-11-10`) confirms most publicly available detector weights are `CC BY-NC 4.0`, research-only, or have unstated weight licenses. **No commercially cleared pretrained open-weight ONNX model exists for full-resolution ID-card text-splicing/tampering detection** (downscaling a card to `224×224` destroys microprint, kerning, MRZ, and hologram cues).
- **Checksums / ONNX inference tests:** **NONE executed** — all `expected_sha256` and revision pins remain `PENDING_LFS_VERIFY` / `PENDING_PIN`; zero `.onnx` files present in `backend/models/`.
- **Commercial options (unpurchased):** `Regula Forensics` / `Keesing Technologies` document-forensics SDK, or an in-house `MIT-0` CV pipeline trained on authorized/licensed ID-forgery data.

---

## 12. Gate C — ICAO/PKI CSCA Trust Material, CRLs, CMS, EF.SOD & DG1

**Status:** `[BLOCKED]` — verifier code verified on synthetic vectors only; **zero official trust material downloaded**.

- **Verifier `[V6-REUSED]` + `[V7-FRESH]` targeted pytest:** [`backend/app/services/security/icao_passive_auth.py`](file:///c:/Users/USER/Music/sentinel/backend/app/services/security/icao_passive_auth.py) implements strict DER CMS `SignedData`, `LDSSecurityObject` (`2.23.136.1.1.1`, `1.3.27.1.1.1`), `CscaMasterList` (`2.23.136.1.1.2`) against an independently pinned anchor, CSCA link-cert chain & `pathLenConstraint`, Document Signer validation, RSA PKCS#1 v1.5 / RSA-PSS / ECDSA, CRL `AKI`↔`SKI` & freshness checks, constant-time DG hash verification, and `EF.DG1`↔MRZ reconciliation. `12/12` synthetic ICAO PA tests pass; optical-only documents remain `EF_SOD_NOT_PRESENT` (`verified=False`); missing CRLs fail closed as `REVOCATION_UNKNOWN`.
- **German BSI CSCA Master List `[V7-FRESH]` terms research:** Official `bsi.bund.de` page (dated `01.10.2026`, `609` CSCA/link certificates from `119` issuing authorities) states **commercial use is permitted subject to two mandatory rules:** (1) no advertising/marketing with the Master List; (2) use must not give the appearance of cooperation with BSI. Classified **`CONDITIONAL`** pending acceptance of those terms and direct HTTPS verification.
- **Direct HTTPS fetch attempt `[V7-FRESH]`:** Python `urllib` HEAD to `download.gsb.bund.de/BSI/crl/DE_CRL.crl` and `bsi.bund.de/.../GermanMasterList.zip` failed with `SSL: CERTIFICATE_VERIFY_FAILED (unable to get local issuer certificate)`; `curl.exe -I` failed with `schannel ... CRYPT_E_REVOCATION_OFFLINE`; a versioned Master List URL returned `HTTP/1.1 303` to `/error_path/400.html`. **No archive, CRL, anchor, checksum, or specimen was downloaded or fabricated.**
- **ICAO PKD Master List:** `REJECTED` — non-commercial public terms prohibit redistribution/derivatives without written ICAO agreement.
- **Genuine `EF.SOD` + `DG1` specimens:** `HOLD` — only synthetic vectors exist in the repository. Commercial sources: `Regula Forensics`, `Keesing Technologies`, or `BSI TR-03105` test-house vectors. Foreign CRL sources also require separate approval; none are provisioned.

---

## 13. Gate C — Real-World Calibration, Fairness & Leakage-Prevention Audit

**Status:** `[BLOCKED]` — pipeline code verified; **no real-world dataset, no real-world metrics**.

- **Pipeline `[V6-REUSED]` + `[V7-FRESH]` targeted pytest:**
  - [`backend/evaluation/metrics.py`](file:///c:/Users/USER/Music/sentinel/backend/evaluation/metrics.py): tie-aware `compute_roc_auc`, `compute_pr_auc`, `compute_brier_score`, `compute_ece` (+ MCE), `sweep_thresholds`, stratified `compute_bootstrap_ci`, `compute_cer`, `compute_wer`.
  - [`backend/evaluation/biometric_calibration.py`](file:///c:/Users/USER/Music/sentinel/backend/evaluation/biometric_calibration.py): `compute_wilson_interval`, `estimate_eer`, `evaluate_biometric_scores` (FAR/FRR/TAR/EER/ROC/DET/TAR@FAR with CIs; blocks raw embeddings/portraits), `evaluate_demographic_slices` (never certifies fairness).
  - [`backend/evaluation/risk_calibration.py`](file:///c:/Users/USER/Music/sentinel/backend/evaluation/risk_calibration.py): connected-component disjoint group splits over `identity_id` / `source_document_id` / `case_id`, `assert_no_group_leakage`, `select_threshold_with_fpr_constraint`, canonical SHA-256 `build_calibration_manifest`; hard-blocks synthetic/un-cleared/leaked datasets from `VALIDATED_ON_LABELED_DATASET` and `calibrated_probability=True`.
- **Real-world ROC-AUC / PR-AUC / Brier / ECE / FAR / FRR / EER / TAR@FAR / CIs / threshold / fairness results:** **NONE REPORTED (intentionally withheld).** Zero authorized real-world paired ID↔selfie, modern deepfake, or official specimen datasets are provisioned; no synthetic data is presented as real-world validation.
- **Dataset status `[V7-FRESH]` confirmation:** `FantasyID` (`zenodo.org/records/17063366`, `CC BY 4.0`, `2.6 GB`, synthetic fantasy IDs printed/recaptured, no real PII) → `CONDITIONAL` (covers synthetic printed/recaptured ID forgery only); `FantasyID-val` (`17063494`) → `REJECTED` (non-commercial EULA); `FairFace` (`CC BY 4.0`, ~108,501 images) → `CONDITIONAL` (demographic fairness slicing only, not paired ID↔selfie). No approved public dataset covers paired Indian ID↔selfie verification or 2025–2026 diffusion deepfakes; DPDP/GDPR-consented proprietary or vendor-licensed data is required.

---

## 14. Gate C — Procurement Readiness Per Asset

| Asset | Model + Dataset Licenses / Provenance | Checksum / Revision Pin | Runtime / ONNX Test | Procurement Readiness |
| :--- | :--- | :--- | :--- | :--- |
| 1:1 face verification + ISO/IEC 30107-3 PAD SDK | Vendor commercial contract required; open candidates NC/undisclosed; BixeLab ISO claim unverified | `N/A` (no asset) | `N/A` (`pad_status="NOT_IMPLEMENTED"`) | **`NOT READY`** — approve vendor procurement + independent PAD letter |
| Portrait deepfake ONNX detector | Repo licenses fine, upstream datasets `CC-BY-NC-SA-4.0` / unverified | `PENDING_PIN` / `PENDING_LFS_VERIFY` | **Not executed** (zero weights) | **`NOT READY`** — legal clearance or commercial SDK |
| ID-card forgery / tampering detector | No commercially cleared pretrained open weights | `N/A` | **Not executed** | **`NOT READY`** — Regula/Keesing SDK or licensed in-house data |
| BSI CSCA Master List + DE CRL + foreign CRLs | Commercial use **permitted with 2 BSI conditions**; anchor fingerprints documented in asset manifest; foreign CRL sources unacquired | `PENDING_SNAPSHOT_DATE`; direct HTTPS blocked by local TLS chain | Parser synthetic `12/12`; official bundle **not tested** | **`CONDITIONAL`** — approve terms + resolve TLS trust + direct download |
| Genuine `EF.SOD` + `DG1` specimens | Commercial test-suite licensing required | `N/A` | Synthetic vectors only | **`NOT READY`** — approve specimen provider |
| Real-world calibration / fairness datasets | `FantasyID 17063366` & `FairFace` `CC BY 4.0` (`CONDITIONAL`); paired ID↔selfie & 2025–2026 deepfakes unavailable openly | `PENDING_RECORD_CHECK` | Pipeline unit-tested; **no real calibration run** | **`NOT READY`** — approve authorized data + execute manifest |
| Forensic risk engine manual weights | Documented in `ASSET_MANIFEST_AND_PROVENANCE.md` §4; Noise/ORB weights `0.0`; ELA `0.40`, QR `0.30`, MRZ `0.20` uncalibrated heuristics capped `<= 49.0` | Code only | `[V6-REUSED]` Noise/ORB `0.0` | **`CODE ONLY`** — cannot claim calibrated probabilities |

**Zero purchases, external accounts, restricted downloads, non-commercial assets, fabricated metrics, fabricated certificates, or fabricated datasets were used.**

---

## 15. Regression Evidence & Preservation

### 15.1 `[V7-FRESH]` Executed Checks

| Check | Command / Scope | Result |
| :--- | :--- | :--- |
| Corrected rotation test file | `pytest -q app/tests/test_stage4c1b_hardening.py` | **`13 passed, 1 skipped`**, `EXIT=0` |
| Full Windows backend pytest (pre-fix baseline) | `pytest -q` (post-V6 rotation test stub, before Section 3 fix) | `1 failed, 367 passed, 4 skipped, 40 warnings in 306.84s (0:05:06)`, `EXIT=1` — sole failure `test_redis_secret_file_rotation_reloads_on_auth_error_without_leaking_secret` |
| **Full Windows backend pytest (final)** | `pytest -q` (current working tree, including post-fix test) | **`368 passed, 4 skipped, 40 warnings in 255.47s (0:04:15)`, `EXIT=0`** (`372` collected; `0` failed) |
| Targeted security/AI/ICAO/calibration suites | `pytest -q app/tests/test_icao_passive_auth.py app/tests/test_stage4a_foundations.py app/tests/test_stage4c1b_hardening.py app/tests/test_rate_limiting.py app/tests/test_security_controls.py` (pre-fix run) | `63 passed, 1 skipped, 1 failed` (`65` collected) — sole failure was the rotation test stub fixed in Section 3; post-fix full run above is authoritative |
| `npm audit --audit-level=high` | `cd frontend; npm audit --audit-level=high` | **`found 0 vulnerabilities`**, `EXIT=0` |
| `git diff --check` | repo root | `EXIT=0` (LF→CRLF notices only) |
| Docker state | `docker ps -a`, `docker volume ls`, `docker images` | **`0` containers**, exact **8 pre-existing volumes**, **6 pre-existing images** intact |

**Final Windows backend pytest detail (`EXIT=0`, `368 passed, 4 skipped, 40 warnings`):**
- **Skipped (`4`):** `2` PostgreSQL-gated tests (`test_audit_legacy_anchor.py:653`, `test_audit_concurrency.py:332` — `SENTINEL_TEST_POSTGRES_URL` not configured on this Windows run; both were exercised and passed in the V6 Linux live-PG `16.16` run) + `2` Windows symlink-privilege-gated tests (`test_stage4c1b_hardening.py:287`, `test_completion_hardening.py:291` — no OS symlink privilege; both were exercised and passed in the V6 Linux POSIX run).
- **Warnings (`40`, all third-party — `0` from SENTINEL application code):** `easyocr`/`torch` `torch.ao.quantization` `DeprecationWarning`s (`detection.py:81`, `quantize.py:570`, `recognition.py:177`), `torch.ao.nn.quantized.dynamic.modules.rnn.py:162` `torch.quantize_per_tensor` `UserWarning`, `torch.utils.data.dataloader.py:759` `pin_memory` `UserWarning` (`29` warnings across `10` test modules), and `aiosqlite/core.py:63` default datetime adapter `DeprecationWarning` (`7` warnings across `3` test modules).

### 15.2 `[V6-REUSED]` Evidence (Code/Config Unchanged)

- Linux backend pytest (live PG `16.16` + POSIX symlinks): **`371 passed, 0 failed, 0 skipped`** (`225.48s`, `EXIT=0`). *Caveat: predates the post-V6 `rate_limiter.py` + test change; a fresh Linux full run is required for complete Linux parity after the V7 test fix.*
- PG `16.16` Alembic full cycle `upgrade head` → `0` drift (`17/17 false`) → `downgrade base` → `upgrade head` → `0` drift (`17/17 false`): **`PASS`**.
- `pg_dump -Fc` `49,853 B`, SHA-256 `e4171b75829910e149b75586e5807b505165a014bf61eb79ba55c530e13d6c36` + `pg_restore --exit-on-error` `RC=0`, `stderr=0`, **`17/17` exact table match**.
- PG audit serialization, concurrent legacy-migration idempotency, auth/RBAC, document verification, and security control suites: **`PASS`** (embedded in full suites above).
- Redis stdin + `read_only` + AOF + RL + outage/recovery (Section 9), full-stack HTTP probes (`/health` `200`, `/health/ready` `200`, `/login` `200`, proxy `/api/v1/auth/me` `401`): **`PASS`**.
- Frontend `tsc=0`, `eslint=0`, `20/20` unit (`317.3715 ms`), Next.js `16.5.1` `13/13` dynamic routes (`BUILD_EXIT=0`); Playwright desktop + mobile **`22 passed, 0 failed`**, `UX_EXIT=0`: **`PASS`**.
- Zero-install secret scans (working tree `211` files, `10` commits, image layers) and `0` layer/log leaks: **`PASS`**.

### 15.3 Database, Report & Git Preservation

| Asset | Exact Size / Timestamp / Hash | Status |
| :--- | :--- | :--- |
| [`backend/sentinel.db`](file:///c:/Users/USER/Music/sentinel/backend/sentinel.db) | `745,472 B`, `17-12-2026 03:24:55 UTC`, SHA-256 `75E108338BB0B77A93BB0F6737AA3C8E86CFCCEB8EF564EDA5E2B6F697BD1E3F` | **Unchanged** |
| [`sentinel.db`](file:///c:/Users/USER/Music/sentinel/sentinel.db) | `135,168 B`, `04-09-2026 11:55:55 UTC`, SHA-256 `45887393FA788628AAB89811A79781F257C531DAD5E7DE5AC7D3988F78EA044F` | **Unchanged** |
| Reports V1–V5, V6 | `22,177` / `11,566` / `18,165` / `19,813` / `20,001` / `24,848` B (timestamps `08:21:36`, `08:27:00`, `09:21:52`, `19:35:45`, `19:46:22`, `20:08:52` on `2026-12-22`) | **Untouched** (`[V7-FRESH]` size/mtime re-verified) |
| `.env` files / `secrets/redis_password` | `secrets/redis_password` `48 B` (content never printed) | **Untouched** |
| Git | Branch `phase-5-evidence-based-trust-score`, HEAD `e9323bc4c1a1f264e5b6b83a7cf7318d26806b2e`, `65` `git status --short` entries (`64` preserved + new V7 report), `git diff --check` `EXIT=0` | **Zero** reset / clean / stash / rebase / checkout / branch switch / commit / push / PR / deploy / install / download / purchase |

---

## 16. Honest Evidence-Based Scorecard (`97/100` vs `100/100` Maximum)

| # | Category | Max | V6 | **V7** | Supporting Evidence / Remaining Deduction |
| :-: | :--- | :-: | :-: | :-: | :--- |
| 1 | Backend functionality | **12** | 12 | **12** | `[V6-REUSED]` live `/health` `200`, `/health/ready` `200`, Redis `503` fail-closed + `200` recovery; `[V7-FRESH]` corrected credential-rotation unit test `EXIT=0`. |
| 2 | Authentication & cybersecurity | **15** | 14 | **14** | `[V6-REUSED]` `read_only: true` stdin Redis (`0` `/tmp/redis.conf`, `0` leaks); `[V7-FRESH]` `82`-file AST audit `0` high/medium, `npm audit` `0`, `CI YAML_OK` + `4/4` pinned SHAs, `pillow` advisory triaged as non-exploitable. **`-1`:** official `pip-audit`/`bandit`/`gitleaks` **`NOT RUN`** (Gate A); native Linux `0400`/`0440` + unauthorized-user denial **`NOT VERIFIED`** (Gate B); `pillow` advisory unpatched (no fixed release published). |
| 3 | Document verification & risk engine | **15** | 13 | **13** | `[V6-REUSED]` + `[V7-FRESH]` fail-closed ONNX/ICAO/calibration foundations, `12/12` synthetic ICAO PA, Noise/ORB `0.0`. **`-2`:** no approved commercial 1:1 biometric + ISO/IEC 30107-3 PAD SDK, no commercially cleared deepfake/ID-forgery weights or ONNX inference tests, no official BSI CSCA ML/DE CRL or genuine `EF.SOD`+`DG1`, no real-world calibration or fairness dataset (Gate C). |
| 4 | Case management & audit integrity | **13** | 13 | **13** | `[V6-REUSED]` live PG `16.16` audit serialization & concurrent legacy-migration idempotency `PASS`; full suite green. |
| 5 | Frontend & UX | **12** | 12 | **12** | `[V6-REUSED]` `tsc=0`, `eslint=0`, `20/20`, `next build=0`, `22/22` Playwright + `UX_EXIT=0`; `[V7-FRESH]` `npm audit` `0`. |
| 6 | Automated testing | **12** | 12 | **12** | `[V7-FRESH]` full Windows backend suite **`368 passed, 4 skipped, 0 failed, 40 warnings`** (`EXIT=0`, `255.47s`) after test-only rotation fix (pre-fix baseline `1 failed, 367 passed, 4 skipped`, `EXIT=1`); corrected rotation file `13 passed, 1 skipped` (`EXIT=0`); `npm audit` `0`. `[V6-REUSED]` Linux `371/371` (`0` skipped), `20/20` FE unit, `22/22` Playwright. `4` Windows skips (`2` PG-gated, `2` symlink-privilege-gated) were all covered by the V6 Linux run. |
| 7 | Database & concurrency | **10** | 10 | **10** | `[V6-REUSED]` PG `16.16` Alembic full cycle + `0` drift (`17/17`) + `pg_dump`/`pg_restore` `17/17` exact match + concurrency suites. |
| 8 | Deployment, backup & recovery | **11** | 11 | **11** | `[V6-REUSED]` Compose build `EXIT=0`, 4/4 healthy, Redis `ReadonlyRootfs=true` + AOF restart recovery, `CapEff=0`, `NoNewPrivs=1`, `0` leaks, `pg_dump` SHA-256 + `pg_restore` `17/17` match; `[V7-FRESH]` `0` containers / `8` volumes / `6` images intact. |
| | **TOTAL** | **100** | `97` | **`97`** | **Highest genuinely defensible score; final `3` points require Gates A, B, and C below.** |

---

## 17. Exact Approval Gates Preventing `100/100`, Verdict & Next Actions

1. **Gate A — Official Security Scanners (closes Category 2 `-1` partially):**
   - *Option 1 (recommended, zero local installs):* Approve committing `phase-5-evidence-based-trust-score` and opening a PR targeting `main` (or `phase-5-evidence-based-trust-score`) so [`.github/workflows/security-ci.yml`](file:///c:/Users/USER/Music/sentinel/.github/workflows/security-ci.yml) executes `gitleaks`, `pip-audit`, `bandit`, `pytest`, and frontend checks on GitHub-hosted `ubuntu-latest`.
   - *Option 2 (local isolated env):* Explicitly approve installing `pip-audit~=2.10` + `bandit~=1.9` in a new isolated venv and downloading standalone `gitleaks` `8.30.x`, then executing all three with full command/exit-code/result logging. *(Do not install `safety` unless approving its commercial tier.)*
   - *Pillow advisory resolution:* No fixed release exists today (`pillow 13.0.0` is both installed and latest on PyPI; OSV `fixed_in: []`; downgrade blocked by `reportlab 5.1.3` requiring `pillow>=13.0.0`). Approve an upgrade only **after** a fixed `pillow > 13.0.0` release and a full dependency compatibility assessment + backend regression, **or** approve a time-bounded documented risk exception (non-exploitable: zero executable `ImageMath` usage in app or installed dependencies) plus a narrowly scoped `pip-audit` ignore that suppresses no other advisory. **No suppression was added.**
2. **Gate B — Native Linux Production Secret Verification (closes rest of Category 2 `-1`):**
   - Provision a genuine native Linux host (or Swarm / Kubernetes cluster) and execute the [`REDIS_SECRETS_PROVISIONING.md`](file:///c:/Users/USER/Music/sentinel/docs/REDIS_SECRETS_PROVISIONING.md) checklist: per-consumer `0400` ACL-user files or `0440 root:<shared-gid>` + `group_add` (or Swarm/K8s Secrets), `stat -c '%a %u:%g'` proof, unauthorized-user denial, Redis auth, AOF restart recovery, backend fail-closed `503`, live rotation without exposure, stdin config, and complete `ps`/`env`/`inspect`/logs/image-history secret inspection.
3. **Gate C — Commercial Assets & Real-World Calibration (closes Category 3 `-2` → `100/100`):**
   - Approve vendor procurement for 1:1 face verification + **ISO/IEC 30107-3 PAD/liveness** (`Neurotechnology MegaMatcher`, `Idemia`, `Facephi`, `Cognitec`, or `InsightFace Enterprise` with written PAD/provenance terms) and obtain an independent lab confirmation letter.
   - Approve commercially cleared deepfake and ID-document-forgery ONNX models/SDKs with independent model + dataset licenses, immutable revision pins, SHA-256 checksums, and executed ONNX inference tests.
   - Approve official BSI CSCA Master List + DE CRL (accepting BSI's no-advertising / no-implied-cooperation terms), foreign CRL sources, and genuine `EF.SOD`+`DG1` specimens (`Regula Forensics`, `Keesing`, or `BSI TR-03105`).
   - Approve authorized commercial-clean calibration datasets (`FantasyID 17063366` `CC BY 4.0`, `FairFace` `CC BY 4.0`, and DPDP/GDPR-consented proprietary paired ID↔selfie + modern deepfake data) and execute full calibration manifest generation with ROC-AUC, PR-AUC, Brier, ECE, FAR/FRR/EER/TAR@FAR, CIs, threshold, and fairness analyses.
   - Obtain legal counsel opinion before considering any model trained on NC-restricted research datasets (`CommunityForensics`, `Deep-Fake-Detector-v2`, `YuNet`, `SFace`).

**Final Verdict:** **Score `97/100` (not `100/100`); commercial production deployment remains ON HOLD** until Gates A, B, and C are genuinely executed and evidenced. All existing work, databases, Docker resources, dependencies, prior reports, and Git state were preserved.

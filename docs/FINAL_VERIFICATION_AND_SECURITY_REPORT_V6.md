# SENTINEL ID — Final Verification & Security Report (V6)

**Generated:** `2026-12-22`  
**Supersedes (without overwriting):** [`V1`](file:///c:/Users/USER/Music/sentinel/docs/FINAL_VERIFICATION_AND_SECURITY_REPORT.md), [`V2`](file:///c:/Users/USER/Music/sentinel/docs/FINAL_VERIFICATION_AND_SECURITY_REPORT_V2.md), [`V3`](file:///c:/Users/USER/Music/sentinel/docs/FINAL_VERIFICATION_AND_SECURITY_REPORT_V3.md), [`V4`](file:///c:/Users/USER/Music/sentinel/docs/FINAL_VERIFICATION_AND_SECURITY_REPORT_V4.md), & [`V5`](file:///c:/Users/USER/Music/sentinel/docs/FINAL_VERIFICATION_AND_SECURITY_REPORT_V5.md)  
**Branch:** `phase-5-evidence-based-trust-score`  
**HEAD Commit:** `e9323bc4c1a1f264e5b6b83a7cf7318d26806b2e` (`10` commits total)  
**Previous Accepted Score:** `97/100`  
**Final Evidence-Based Score:** **`97/100`** *(highest genuinely defensible score — **NOT claiming `100/100`** because external scanner execution, native Linux production secret-mount verification, and commercial ML/PAD/PKI/dataset procurement remain approval-gated)*  
**Deployment-Readiness Verdict:** **NO — Platform engineering & local verification are complete, but NOT ready for commercial production deployment** until the explicit Approval Gates in Section 12 are completed.

---

## 1. Executive Summary

All safe, locally executable work across Phases 1–7 was completed and **freshly verified in V6** without modifying either existing SQLite database, reports V1–V5, pre-existing Docker resources, or performing any unapproved installs, downloads, purchases, commits, pushes, or deployments:

- **Phase 1 (Security Scanners):** Researched current licenses/versions for `pip-audit`, `bandit`, `gitleaks`, and `safety`; added **`bandit`** SAST (`Apache-2.0`, `-r app -x app/tests -ll -ii --format screen`) to [`.github/workflows/security-ci.yml`](file:///c:/Users/USER/Music/sentinel/.github/workflows/security-ci.yml#L46-L52) (`CI_YAML_OK`); executed zero-install AST SAST heuristic check (`0` hits), working-tree secret scan (`211` files, `0` real secrets), Git history scan (`10` commits, `0` new leaks), and `npm audit --audit-level=high` (`0` vulnerabilities). Official `pip-audit`/`gitleaks`/`bandit`/`safety` binaries remain **`NOT RUN`** pending approval.
- **Phase 2 (Redis Production Secret Hardening):** Verified **`redis-server -` stdin config delivery + `read_only: true` + `tmpfs /tmp` + `appendonly yes` + `dir /data`** end-to-end inside an isolated 4-service Compose stack (`sentinel_verify_v6`), **including AOF persistence & restart recovery**, two-worker shared rate limiting, HTTP `503` fail-closed outage/recovery, and zero secret leaks across `ps`/`env`/`cmd`/logs/image history. **Promoted this verified hardened config into [`docker-compose.yml`](file:///c:/Users/USER/Music/sentinel/docker-compose.yml#L22-L46) (`COMPOSE_CONFIG_EXIT=0`)** and synchronized [`docs/REDIS_SECRETS_PROVISIONING.md`](file:///c:/Users/USER/Music/sentinel/docs/REDIS_SECRETS_PROVISIONING.md) with native Linux, Swarm, and Kubernetes options.
- **Phases 3–6 (AI, Biometrics/PAD, ICAO PKI & Calibration):** Audited existing fail-closed foundations (`onnx_providers.py`, `icao_passive_auth.py`, `evaluation/{metrics,biometric_calibration,risk_calibration}.py`) and updated commercial licensing due diligence (zero unapproved downloads, zero fabricated metrics, zero fake certificates).
- **Phase 7 (Fresh Full V6 System Regression):**
  - Linux backend pytest (live PG `16.16` + POSIX symlinks): **`371 passed, 0 failed, 0 skipped`** (`EXIT=0`, `225.48s`).
  - Windows backend pytest: **`367 passed, 4 skipped, 6 warnings`** (`EXIT=0`, `262.71s`).
  - PG `16.16` Alembic full cycle (`upgrade head` → drift `17/17` `false` → `downgrade base` → `upgrade head` → drift `17/17` `false`): **`PASS`**.
  - `pg_dump -Fc` (`49,853` B, SHA-256 verified) + `pg_restore --exit-on-error`: **`17/17` exact table match** (`RC=0`, `0` stderr).
  - Frontend: **`tsc=0`, `eslint=0`, `20/20` unit tests (`317.3715 ms`), Next.js build `13/13` routes (`EXIT=0`)**.
  - Playwright desktop & mobile E2E: **`22 passed, 0 failed`**, `UX_EXIT=0` (`0` console/page/network/a11y/overflow errors).
  - `git diff --check`: **`EXIT=0`**.
  - Cleanup spotless (`0` containers; exact `8` pre-existing volumes and `6` images intact).

---

## 2. Implementation Changes Made in V6

| File | Change | Verification |
| :--- | :--- | :--- |
| [`.github/workflows/security-ci.yml`](file:///c:/Users/USER/Music/sentinel/.github/workflows/security-ci.yml#L46-L52) | Added `bandit` (`Apache-2.0`) SAST step (`bandit -r app -x app/tests -ll -ii --format screen`) alongside `pip-audit` and `gitleaks`. | `yaml.safe_load` → `CI_YAML_OK` |
| [`docker-compose.yml`](file:///c:/Users/USER/Music/sentinel/docker-compose.yml#L22-L46) | Upgraded `redis` service from `/tmp/redis.conf` to stdin config (`exec redis-server - <<EOF`), `read_only: true`, `tmpfs /tmp` (`mode=0700,uid=999,gid=999`), preserving `appendonly yes`, `dir /data`, `cap_drop: [ALL]`, `no-new-privileges:true`. | Full V6 live Compose test (`task-5956`) + `COMPOSE_CONFIG_EXIT=0` |
| [`docs/REDIS_SECRETS_PROVISIONING.md`](file:///c:/Users/USER/Music/sentinel/docs/REDIS_SECRETS_PROVISIONING.md) | Updated from stale "held" draft to live-verified architecture; added Alpine `uid=999`/`gid=1000` note, native Linux `0440` shared-group, per-consumer `0400` ACL-user, Docker Swarm, and Kubernetes Secret/fsGroup guidance. | Reviewed; zero secrets included |

*(Zero changes made to application `.py` / `.ts` / `.tsx` source code, database schemas, migrations, or reports V1–V5.)*

---

## 3. Phase 1 — Security Scanner Evidence & Licensing Audit

### 3.1 Executed Checks (Zero Unapproved Installs)

| Check / Tool | Status | Command / Scope | Exit Code | Findings |
| :--- | :---: | :--- | :---: | :--- |
| `npm audit --audit-level=high` | **`PASS`** | `cd frontend; npm audit --audit-level=high` | `0` | `found 0 vulnerabilities` |
| Working-tree secret scan (`stage4c1_scan.py`) | **`PASS`** | `211` tracked/untracked non-dataset text files | `0` | `7` placeholder/test/doc matches; **`0` real secrets**; only `.env.example` tracked |
| Git history secret scan (`git_history_secret_scan_v2.py`) | **`PASS`** | All `10` commits (`--no-textconv`) | `0` | `7` unique hits (`0` new leaks; `HIST-01`/`HIST-02` at `2ff5658` previously accepted keep-as-is) |
| Zero-install AST SAST heuristic check | **`PASS`** | All non-test Python files under `backend/app/` | `0` | **`SAST_HEURISTIC_HITS=0`** (zero `eval`/`exec`/`pickle`/`yaml.load`/`md5`/`sha1`/`mktemp`/`shell=True`/`verify=False`/raw `subprocess`) |
| Docker image-layer history secret scan | **`PASS`** | `sentinel_verify_v6-backend` (`24` lines) & `sentinel_verify_v6-frontend` (`22` lines) | `0` | `[]` leaks on both images |

### 3.2 Outstanding External Scanners (Approval Required — NOT Installed Locally)

| Tool | Latest Series | License | Commercial Use | Status | CI Wiring | Install Impact (if run locally) |
| :--- | :---: | :---: | :---: | :---: | :--- | :--- |
| **`pip-audit`** (PyPA) | `2.10.x` | **Apache-2.0** | Free | **`NOT RUN`** | [`.github/workflows/security-ci.yml:47-48`](file:///c:/Users/USER/Music/sentinel/.github/workflows/security-ci.yml#L47-L48) | Pure-Python dev-only CLI (queries PyPI/OSV advisory DB; adds transitive `pip-api`, `cyclonedx-python-lib`, etc. if put in `backend\.venv`) |
| **`bandit`** (PyCQA) | `1.9.x` | **Apache-2.0** | Free | **`NOT RUN`** | [`.github/workflows/security-ci.yml:49-50`](file:///c:/Users/USER/Music/sentinel/.github/workflows/security-ci.yml#L49-L50) *(added in V6)* | Pure-Python AST SAST CLI (adds `stevedore`, `rich`, `pyyaml` deps) |
| **`gitleaks`** | `8.30.x` (`action v3.0.0`) | **MIT** | Free (CLI / CI) | **`NOT RUN`** | [`.github/workflows/security-ci.yml:20-23`](file:///c:/Users/USER/Music/sentinel/.github/workflows/security-ci.yml#L20-L23) *(pinned SHA)* | Standalone Go binary (zero Python venv impact) |
| **`safety`** (PyUp) | `3.8.x` | **Dual / Commercial** | Limited free tier; full DB/CI policy requires paid tier | **`NOT RUN`** | Intentionally omitted from free CI | Recommend using **`pip-audit` + `bandit` + `gitleaks`** instead unless a commercial Safety subscription is approved |

*(CI execution requires approving a commit + PR targeting `main` or `phase-5-evidence-based-trust-score`, because [`.github/workflows/security-ci.yml:3-7`](file:///c:/Users/USER/Music/sentinel/.github/workflows/security-ci.yml#L3-L7) runs on `pull_request` to those branches and `push` to `main`.)*

---

## 4. Phase 2 — Redis Production Secret Hardening Evidence (`task-5956`)

All tests executed against an isolated full 4-service Compose stack **`sentinel_verify_v6`**:

| Check | Result | Exact Evidence |
| :--- | :---: | :--- |
| Redis container hardening | **`PASS`** | `Privileged=false`, **`ReadonlyRootfs=true`**, `CapDrop=["ALL"]`, `CapEff=0`, `NoNewPrivs=1`, `uid=999(redis) gid=999(ping)` |
| No plaintext config file on disk | **`PASS`** | `/tmp` completely empty (`REDIS_NO_TEMP_CONF=True`, zero `redis.conf`) |
| No secrets in `ps`, `Env`, `Cmd`, logs, image history | **`PASS`** | `REDIS_PS_LEAKS=[]`, `REDIS_PS_HAS_REQUIREPASS=False`, `REDIS_INSPECT_LEAKS=[]`, `REDIS_ENV_HAS_REDIS_PASSWORD=False`, `LOG_LEAKS=[]` on all 4 containers, `HISTORY_LEAKS=[]` on both images |
| Unauthenticated `redis-cli ping` | **`PASS`** | `NOAUTH Authentication required.` |
| Authenticated `redis-cli ping` | **`PASS`** | `PONG` |
| **AOF persistence & restart recovery** | **`PASS`** | `appendonly=yes`, `BGREWRITEAOF` → `appendonlydir/` (`230 B` base RDB + `88 B` manifest), `docker restart sentinel_redis` recovered `sentinel_v6_aof_probe` == **`ok_v6`**, `/tmp` still empty (`AOF_RESTART_RECOVERY=True`) |
| Two-worker shared rate limiting | **`PASS`** | `ALLOWED=[True, True, True, True, False]`, `REMAINING=[3, 2, 1, 0, 0]`, `BACKENDS=['redis']`, `HAS_PW_FILE=True`, `CRED_FREE_REDIS_URL=True` |
| Redis outage fails closed (`HTTP 503`) | **`PASS`** | Pre-outage login `401` (`redis`); stopped Redis → `/health/ready` **`503`** (`redis_reachable: false`), `/api/v1/auth/login` **`503`** (`redis_unavailable`) |
| Automatic recovery (`HTTP 200`) | **`PASS`** | Started Redis → `/health/ready` **`200`**, `/api/v1/auth/login` **`401`** (`redis`) |
| Windows bind-mount mode (caveat) | **DEV ARTIFACT** | `/run/secrets/redis_password` reports `777 0:0 48` on Windows Docker Desktop DrvFs/9p; host NTFS ACL strictly restricted (`SYSTEM`, `Administrators`, `DESKTOP-THARUN\USER`). |
| Native Linux `0400`/`0440` DAC (V5 `tmpfs` proof) | **SIMULATED ONLY** | Synthetic dummy token: `0400` (`999:999`) allows `redis` only; `0440` (`0:1050`) allows `redis`+`1001`, denies `1002`. |

**Windows-vs-Linux Boundary Statement:** **Windows Docker Desktop does NOT prove Linux production secret-mount permissions.** Native Linux host verification (per-consumer `0400` ACL-user files, `0440 root:<shared-gid>` + `group_add`, Swarm Secrets, or Kubernetes Secrets with `fsGroup`) remains mandatory prior to production deployment.

---

## 5. Phase 3 — Deepfake & Document Forgery Detection Status

- **Architecture verified (`PASS`, fail-closed):** [`backend/app/services/ai/onnx_providers.py`](file:///c:/Users/USER/Music/sentinel/backend/app/services/ai/onnx_providers.py) enforces symlink-free/TOCTOU-safe paths (`path_safety.py`), `600 MiB` cap, mandatory 64-char SHA-256 weight pin, thread clamping (`<= 4`), `CPUExecutionProvider` default, strict tensor I/O contract checks, non-finite output rejection, and calibration-manifest gating (never reports `onnx_inference_executed=True` or `calibrated_probability=True` without verified evidence).
- **Commercial model clearance status (`HOLD` — ZERO weights downloaded):**
  - `CommunityForensics-DeepfakeDet-ViT-ONNX`: repo weights are `MIT`, **but base dataset `OwensLab/CommunityForensics` is `CC-BY-NC-SA-4.0` (non-commercial)** → **`HOLD`** (legal opinion required). *(Note: generic summaries frequently overlook the upstream dataset restriction.)*
  - `Deep-Fake-Detector-v2-Model-ONNX`: upstream `Deepfake-vs-Real-v2` commercial license unverified + ImageNet-21k lineage → **`HOLD`**.
  - **Document tampering vs portrait deepfake gap:** No commercially cleared pretrained open-weight ONNX model exists for full-resolution ID-card text-splicing/tampering detection. Options: (a) AWS-style `MIT-0` CV reference pipeline trained in-house on commercially cleared/proprietary ID data (e.g., `FantasyID 17063366`, `CC BY 4.0`, `2.6 GB`, pending approval), or (b) commercial document-forensics SDK (`Regula Forensics` / `Keesing`).

---

## 6. Phase 4 — Biometric Verification & PAD / Liveness Status

- **Architecture verified (`PASS`, fail-closed):** `onnx_providers.py` zeroes temporary embedding buffers, never persists raw embeddings, and explicitly returns `pad_status="NOT_IMPLEMENTED"`. Haar detection and uncalibrated similarity scores are **not** used as production identity proof.
- **Open-weight model status (`HOLD` / `REJECTED`):** `YuNet` (`WIDER FACE CC BY-NC-ND 4.0` → **`HOLD`**), `SFace` (undisclosed training dataset → **`HOLD`**), `MobileFaceNet-ArcFace` / `EdgeFace-XXS` (**`REJECTED`**).
- **PAD / liveness (ISO/IEC 30107-3 alignment):** **`NOT_IMPLEMENTED`.** No ISO compliance or certification is claimed.
- **Evaluated commercial SDK candidates** (details in [`ASSET_MANIFEST_AND_PROVENANCE.md`](file:///c:/Users/USER/Music/sentinel/docs/ASSET_MANIFEST_AND_PROVENANCE.md#L63-L75), zero purchases made): `Idemia` (`SmartBio`/`WebBioServer`), `Neurotechnology` (`MegaMatcher`, strong on-prem Docker fit), `Facephi`, `Cognitec` (`FaceVACS`), and `InsightFace Enterprise` (confirm written PAD module & training-data warranty).

---

## 7. Phase 5 — ICAO PKI & Document Authentication Status

- **Parser/verifier verified (`PASS`, synthetic only):** [`backend/app/services/security/icao_passive_auth.py`](file:///c:/Users/USER/Music/sentinel/backend/app/services/security/icao_passive_auth.py) implements strict DER CMS `SignedData`, `LDSSecurityObject`, `CscaMasterList` pinned anchor validation, `pathLenConstraint`, CRL `AKI`↔`SKI`, delta/indirect/reason-scoped/CA-vs-DS IDP rejection, MLSC CRL check, RSA PKCS#1 v1.5 / RSA-PSS / ECDSA, constant-time DG hash checks, and `EF.DG1`↔MRZ reconciliation (`12/12` synthetic tests passing; optical-only documents stay `EF_SOD_NOT_PRESENT`).
- **Official trust material status (ZERO downloads executed):**
  - **German BSI CSCA Master List + DE CRL:** Official source `bsi.bund.de` **permits commercial use** subject to 2 strict terms: **(1) no advertising/marketing use; (2) no implied official cooperation/endorsement with BSI**. Classified **`CONDITIONAL`** pending direct HTTPS fingerprint confirmation and download approval. Note: foreign issuers require separate CRL sources; missing CRLs continue to fail closed as `REVOCATION_UNKNOWN`.
  - **ICAO PKD Master List:** Non-commercial public terms prohibit redistribution/derivatives without written ICAO agreement → **`REJECTED`** without ICAO license.
  - **Genuine specimen `EF.SOD` + `DG1` vectors:** Not acquired (`HOLD`; synthetic vectors only). Commercial path: `Regula Forensics`, `Keesing Technologies`, or `BSI TR-03105` test-house vectors.

---

## 8. Phase 6 — Real-World Model Calibration Pipeline & Metrics Status

- **Pipeline code verified (`PASS`):**
  - [`backend/evaluation/metrics.py`](file:///c:/Users/USER/Music/sentinel/backend/evaluation/metrics.py): tie-aware `compute_roc_auc`, `compute_pr_auc`, `compute_brier_score`, `compute_ece` + MCE, `sweep_thresholds`, stratified `compute_bootstrap_ci`, `compute_cer`, `compute_wer`.
  - [`backend/evaluation/biometric_calibration.py`](file:///c:/Users/USER/Music/sentinel/backend/evaluation/biometric_calibration.py): `compute_wilson_interval`, `estimate_eer`, `evaluate_biometric_scores` (FAR/FRR/TAR/EER/ROC/DET/TAR@FAR with CIs; blocks raw embeddings/portraits), `evaluate_demographic_slices` (never certifies fairness).
  - [`backend/evaluation/risk_calibration.py`](file:///c:/Users/USER/Music/sentinel/backend/evaluation/risk_calibration.py): connected-component disjoint group splits (`validate_and_split_records` over `identity_id`, `source_document_id`, `case_id`), `assert_no_group_leakage`, `select_threshold_with_fpr_constraint`, canonical SHA-256 `build_calibration_manifest` (hard-blocks synthetic/un-cleared/leaked datasets from `VALIDATED_ON_LABELED_DATASET` or `calibrated_probability=True`).
- **Real-world evaluation metrics:** **NONE REPORTED (intentionally withheld).** Zero authorized real-world paired ID↔selfie, modern deepfake, or official specimen datasets are provisioned.
- **Dataset limitations documented:** `FantasyID 17063366` (`CC BY 4.0`, `2.6 GB`, `CONDITIONAL`) covers synthetic printed/recaptured ID forgery only (no real PII; `17063494` rejected). `FairFace` (`CC BY 4.0`, `CONDITIONAL`) covers demographic fairness slicing only (not paired ID↔selfie). No approved public dataset covers paired Indian ID↔selfie verification or 2025–2026 diffusion deepfakes; DPDP/GDPR-consented proprietary data or vendor licensing is required.

---

## 9. Phase 7 — Fresh Full V6 System Regression Results

| Check | Result | Exact Evidence |
| :--- | :---: | :--- |
| Full Linux backend pytest (`task-5956`, live PG `16.16`) | **`PASS`** | **`371 passed, 0 failed, 0 skipped`** in `225.48s (0:03:45)`, `EXIT=0` (all 5 key PG16/POSIX/fixture tests `PASSED`) |
| Full Windows backend pytest (`task-5957`) | **`PASS`** | **`367 passed, 4 skipped, 6 warnings`** in `262.71s (0:04:22)`, `EXIT=0` *(2 PG + 2 Win symlink skips; 6 `aiosqlite` datetime warnings)* |
| PG `16.16` Alembic full cycle & drift | **`PASS`** | `upgrade head` → drift `17/17 false` → `downgrade base` → `upgrade head` → drift `17/17 false` (`RC=0`) |
| PG `16.16` backup & restore | **`PASS`** | `pg_dump -Fc` `49,853 B`, SHA-256 `e4171b75829910e149b75586e5807b505165a014bf61eb79ba55c530e13d6c36`, `pg_restore --exit-on-error` `RC=0`, `stderr=0`, **`17/17` exact match** |
| Redis stdin + `read_only` + AOF + RL + outage/recovery | **`PASS`** | All Phase 2 checks `PASS`; updated `docker-compose.yml` validated `COMPOSE_CONFIG_EXIT=0` |
| Full-stack HTTP probes | **`PASS`** | `/health` `200`, `/health/ready` `200`, `/login` `200` (CSP nonce), proxy `/api/v1/auth/me` `401`; localhost-only `8000`/`3000`; PG/Redis internal only |
| Frontend `tsc` / ESLint / unit tests / build (`task-5958`) | **`PASS`** | `TSC_EXIT=0`, `LINT_EXIT=0`, **`20/20`** (`317.3715 ms`, `TEST_EXIT=0`), Next.js `16.5.1` **`13/13` dynamic routes** (`BUILD_EXIT=0`) |
| Playwright desktop & mobile E2E (`task-5974`) | **`PASS`** | **`22 passed, 0 failed`** (`7+4+7+4`), `ADMIN_USER_PROVISIONING=PASSED`, `LOGOUT_AND_PROTECTED_REDIRECT=PASSED`, `PROVISIONED_USER_LOGIN=PASSED`, **`UX_EXIT=0`** |
| `npm audit --audit-level=high` | **`PASS`** | `found 0 vulnerabilities`, `EXIT=0` |
| Docker image-layer & container-log secret scan | **`PASS`** | `0` leaks across all 4 container logs, `24` backend layers, and `22` frontend layers |
| Secret & AST SAST scans | **`PASS`** | Working tree `0` real secrets (`211` files); Git history `0` new leaks (`10` commits); AST SAST `0` hits |
| `git diff --check` | **`PASS`** | `DIFF_CHECK_EXIT=0` (LF→CRLF notices only) |

---

## 10. Database, Report, Docker & Git Preservation

- **Docker state after cleanup:** `0` running/stopped containers; only default networks (`bridge`, `host`, `none`); exact **8 pre-existing volumes** (`sentinel_stage2_*` + 4 prior anonymous volumes) and **6 pre-existing images** intact.
- **SQLite databases:**
  - [`backend/sentinel.db`](file:///c:/Users/USER/Music/sentinel/backend/sentinel.db): `745,472` B, `17-12-2026 03:24:55` UTC — **Unchanged**
  - [`sentinel.db`](file:///c:/Users/USER/Music/sentinel/sentinel.db): `135,168` B, `04-09-2026 11:55:55` UTC — **Unchanged**
- **Prior reports preserved untouched:** `V1` (`22,177` B), `V2` (`11,566` B), `V3` (`18,165` B), `V4` (`19,813` B), `V5` (`20,001` B).
- **Git safety:** Branch `phase-5-evidence-based-trust-score`, HEAD `e9323bc4c1a1f264e5b6b83a7cf7318d26806b2e` (`63` `git status --short` entries / `231` untracked individual files prior to adding V6; `64` / `232` after adding V6). Zero commits, pushes, deployments, resets, cleans, stashes, rebases, checkouts, branch switches, installs, downloads, or purchases occurred.

---

## 11. Honest Evidence-Based Scorecard (`97/100`)

| # | Category | Max | V5 | **V6** | Supporting Evidence / Remaining Deduction |
| :-: | :--- | :-: | :-: | :-: | :--- |
| 1 | Backend functionality | 12 | 12 | **12** | V6 live `/health` `200`, `/health/ready` `200`, Redis outage `503` + recovery `200`, `REDIS_PASSWORD_FILE` + stdin verified. |
| 2 | Authentication & cybersecurity | 15 | 14 | **14** | Promoted `read_only: true` stdin Redis (`0` `/tmp/redis.conf`, `0` leaks), added `bandit` to CI, `0` AST SAST hits, `0` `npm audit` vulns. **`-1`:** `pip-audit`, `gitleaks`, `bandit`, `safety` **`NOT RUN`** (awaiting approval); native Linux host secret-mount mode (`0400`/`0440` or Swarm/K8s) unverified on a real Linux host. |
| 3 | Document verification & risk engine | 15 | 13 | **13** | Fail-closed ONNX/ICAO/calibration foundations verified (`12/12` synthetic ICAO PA, Noise/ORB `0.0`). **`-2`:** No approved commercial deepfake/ID-tampering weights, no commercial 1:1 biometric + ISO/IEC 30107-3 PAD SDK, no real CSCA/CRL + genuine specimen `EF.SOD`, no real-world calibration dataset. |
| 4 | Case management & audit integrity | 13 | 13 | **13** | V6 live PG `16.16` audit serialization & concurrent legacy-migration idempotency both **`PASSED`**. |
| 5 | Frontend & UX | 12 | 12 | **12** | V6 `tsc=0`, `eslint=0`, `20/20`, `next build=0`, live **`22/22` Playwright** + **`UX_EXIT=0`**. |
| 6 | Automated testing | 12 | 12 | **12** | V6 Linux **`371/371` (`0` skipped)** + Windows **`367/367` runnable** + `20/20` FE + **`22/22` Playwright**. |
| 7 | Database & concurrency | 10 | 10 | **10** | V6 PG `16.16` Alembic `upgrade`/`downgrade`/`upgrade` + `0` drift (`17/17`) + concurrency tests passed. |
| 8 | Deployment, backup & recovery | 11 | 11 | **11** | V6 live Compose build (`EXIT=0`), 4/4 `healthy`, Redis **`ReadonlyRootfs=true` + AOF restart recovery**, `CapEff=0`, `NoNewPrivs=1`, `0` layer/log leaks, `pg_dump` SHA-256 + `pg_restore` **`17/17` match**. |
| | **TOTAL** | **100** | `97` | **`97`** | **Highest defensible score. Final `3` points require the external Approval Gates below.** |

---

## 12. Exact Approval Gates Preventing `100/100`

1. **Gate A — Official Security Scanners (closes part of Category 2 `-1`):**
   - *Option 1 (Recommended, zero local installs):* Approve committing `phase-5-evidence-based-trust-score` and opening a PR to `main` (or `phase-5-evidence-based-trust-score`) so [`.github/workflows/security-ci.yml`](file:///c:/Users/USER/Music/sentinel/.github/workflows/security-ci.yml) runs `gitleaks` (`MIT`), `pip-audit` (`Apache-2.0`), and `bandit` (`Apache-2.0`).
   - *Option 2 (Local run):* Explicitly approve installing `pip-audit` (`2.10.x`, Apache-2.0) and `bandit` (`1.9.x`, Apache-2.0) into `backend\.venv`, plus standalone `gitleaks` (`8.30.x`, MIT). *(Do not install `safety` `3.8.x` unless approving its commercial tier.)*
2. **Gate B — Native Linux Production Host Secret Verification (closes rest of Category 2 `-1`):**
   - Provision a native Linux host (or Swarm/Kubernetes cluster) and execute the [`REDIS_SECRETS_PROVISIONING.md`](file:///c:/Users/USER/Music/sentinel/docs/REDIS_SECRETS_PROVISIONING.md) checklist confirming `0400`/`0440` secret-file modes (never `0777`).
3. **Gate C — Commercial AI, Biometric+PAD, PKI & Dataset Procurement (closes Category 3 `-2` → `100/100`):**
   - Approve vendor procurement for 1:1 face verification + **ISO/IEC 30107-3 PAD/liveness** (e.g., `Neurotechnology MegaMatcher`, `Idemia`, `Facephi`, `Cognitec`, or `InsightFace Enterprise` with written PAD/provenance terms).
   - Approve commercial specimen/eMRTD verification source (`Regula Forensics`, `Keesing`, or `BSI TR-03105`) and direct HTTPS download of **BSI CSCA Master List + DE CRL** (confirming acceptance of BSI's no-advertising / no-endorsement terms) plus foreign CRL sources.
   - Approve authorized commercial-clean calibration datasets (optional `FantasyID 17063366` `2.6 GB` `CC BY 4.0` for synthetic ID forgery eval; `FairFace` `CC BY 4.0` for fairness slicing; DPDP/GDPR-consented proprietary paired ID↔selfie + modern deepfake data for real-world calibration) and execute full calibration manifest generation.
   - Approve legal counsel opinion if considering any model trained on NC-restricted research datasets (`CommunityForensics`, `Deep-Fake-Detector-v2`, `YuNet`, `SFace`).

# SENTINEL ID — Final Verification & Security Report (V8)

**Generated:** `2026-12-24`  
**Supersedes (without overwriting):** [`V1`](file:///c:/Users/USER/Music/sentinel/docs/FINAL_VERIFICATION_AND_SECURITY_REPORT.md), [`V2`](file:///c:/Users/USER/Music/sentinel/docs/FINAL_VERIFICATION_AND_SECURITY_REPORT_V2.md), [`V3`](file:///c:/Users/USER/Music/sentinel/docs/FINAL_VERIFICATION_AND_SECURITY_REPORT_V3.md), [`V4`](file:///c:/Users/USER/Music/sentinel/docs/FINAL_VERIFICATION_AND_SECURITY_REPORT_V4.md), [`V5`](file:///c:/Users/USER/Music/sentinel/docs/FINAL_VERIFICATION_AND_SECURITY_REPORT_V5.md), [`V6`](file:///c:/Users/USER/Music/sentinel/docs/FINAL_VERIFICATION_AND_SECURITY_REPORT_V6.md), [`V7`](file:///c:/Users/USER/Music/sentinel/docs/FINAL_VERIFICATION_AND_SECURITY_REPORT_V7.md), & [`SECURITY_REMEDIATION_PHASE_1_REPORT.md`](file:///c:/Users/USER/Music/sentinel/docs/SECURITY_REMEDIATION_PHASE_1_REPORT.md)  
**Branch:** `phase-5-evidence-based-trust-score`  
**HEAD Commit:** `e9323bc4c1a1f264e5b6b83a7cf7318d26806b2e` (unchanged; `10` commits total)  
**Previous Reported Score:** `97/100` *(carried an un-reconciled `3`-point deduction vs `4`-point remaining gate total)*  
**Reconciled Evidence-Based Score:** **`96/100`** *(`12 / 14 / 13 / 13 / 12 / 12 / 10 / 10` — **NOT a code regression**; Phase 1 actually hardened 3 files and added 4 tests. Reconciles the 4 remaining gated points 1-to-1: **Gate A `+1` (Cat 2)**, **Gate B `+1` (Cat 8)**, **Gate C `+2` (Cat 3)** = `100/100`.)*  
**Deployment-Readiness Verdict:** **NO — DEPLOYMENT STRICTLY ON HOLD** until Gates A, B, and C are genuinely executed and evidenced and final security sign-off is completed.

---

## 1. Executive Summary

V8 consolidates completed V7 + Phase 1 work, re-checks live status of external scanners and the `pillow 13.0.0` advisory, audits runtime HTTP/security configs (`main.py`, `next.config.mjs`, `requirements.txt`), reconciles the prior scoring-allocation inconsistency, and documents complete procurement & native-Linux verification procedures — **without** repeating already-passed expensive tests, overwriting V1–V7 or Phase 1 reports, modifying either SQLite database, installing packages, downloading restricted assets, purchasing SDKs, or executing Git history/publishing operations:

- **Gate A — Security Scanners (`BLOCKED`, `-1` Cat 2):** `pip-audit`, `bandit`, `gitleaks`, and `safety` re-checked on `2026-12-24` and remain **NOT installed** (`path=False`, `venv=False`). Zero-install equivalents passed (`0` high/medium AST findings, `0` genuine prod low after Phase 1, `npm audit` `0` vulns, `git diff --check` `EXIT=0`). **GitHub Actions CI has never executed and is NOT claimed passed.**
- **Pillow Advisory (`GHSA-rr9w-vmjp-9cg9` / `CVE-2026-137940`):** `backend\.venv` still runs `pillow 13.0.0` (affected `DIV_I`/`MOD_I` `INT32_MIN / -1` crash in `ImageMath`, unused in SENTINEL and dependencies). As of `2026-12-24`, downstream Linux distro patches (e.g., `SUSE-SU-2026:5892-1`) have appeared and vulnerability trackers scope `< 13.1.0`; **no upgrade or suppression was performed** (PyPI query not directly executed inside sandbox; downgrade blocked by `reportlab 5.1.3`).
- **Gate B — Native Linux Secret Permissions (`BLOCKED`, `-1` Cat 8):** No genuine native Linux production host is available; Docker Desktop Engine is currently stopped locally (`Client=29.10.2 Server=`). Reproducible native-Linux verification commands are provided in Section 6. Windows DrvFs/9p `0777` and WSL2 `tmpfs` simulations are **NOT** counted as native Linux proof.
- **Gate C — Commercial Assets & Real-World Calibration (`BLOCKED`, `-2` Cat 3):** Zero restricted/paid models, datasets, CSCA Master Lists, CRLs, or `EF.SOD`/`DG1` specimens were downloaded or purchased. Full vendor/licensing/pricing/integration/acceptance procurement matrix is documented in Section 7.
- **Score Reconciliation:** Corrected prior `97/100` (which deducted `-3` while holding `4` points of open gates) to **`96/100`** (`-1` Gate A, `-1` Gate B, `-2` Gate C) — zero double-counting, zero points awarded for unexecuted/simulated/unlicensed items.

---

## 2. Existing V7 and Phase 1 Evidence Reused

*(Verified intact on disk; no redundant re-execution performed.)*

| Prior Artifact | Key Verified Evidence Reused | Label |
| :--- | :--- | :---: |
| [`FINAL_VERIFICATION_AND_SECURITY_REPORT_V7.md`](file:///c:/Users/USER/Music/sentinel/docs/FINAL_VERIFICATION_AND_SECURITY_REPORT_V7.md) (`49,674 B`) | Redis credential-rotation reload fix (`rate_limiter.py`) + RFC 3986 URL-encoded test fix (`test_stage4c1b_hardening.py:424-455`, `13 passed, 1 skipped`, `EXIT=0`); `82`-file AST SAST; OSV batch check (`82` pkgs, `pillow 13.0.0` advisory); `npm audit` `0` vulns; `CI YAML_OK` (`4/4` pinned GitHub Action SHAs); BSI CSCA terms (`01.10.2026`, `609` certs / `119` authorities); BixeLab PDF unverified | `[V7-REUSED]` |
| [`SECURITY_REMEDIATION_PHASE_1_REPORT.md`](file:///c:/Users/USER/Music/sentinel/docs/SECURITY_REMEDIATION_PHASE_1_REPORT.md) (`17,630 B`) | Remediated 3 low-severity V7 findings (`face_service.py:120` explicit `ValueError`, `consent_service.py:1828` explicit `HTTPException(404)`, `config.py:181,198` `os.open(..., 0o600)` + fail-closed POSIX `fchmod`/`chmod`); added `4` regression tests; **Windows full backend suite: `371 passed, 5 skipped, 0 failed, 40 warnings` (`207.28s`, `EXIT=0`, `376` collected)**; AST re-check: `82` files, `8` findings (`0` high/medium, `0` genuine prod low) | `[PHASE1-REUSED]` |
| [`FINAL_VERIFICATION_AND_SECURITY_REPORT_V6.md`](file:///c:/Users/USER/Music/sentinel/docs/FINAL_VERIFICATION_AND_SECURITY_REPORT_V6.md) (`24,848 B`) | Live Compose `sentinel_verify_v6`: Redis stdin + `ReadonlyRootfs=true` + AOF restart recovery (`ok_v6`) + two-worker shared RL + outage `503` / recovery `200` + `0` log/image-layer leaks; PG `16.16` Alembic full cycle (`0` drift `17/17`); `pg_dump -Fc` (`49,853 B`, SHA-256 verified) + `pg_restore` `17/17` match; frontend `tsc=0`, `eslint=0`, `20/20`, Next.js `13/13` routes; Playwright `22/22` + `UX_EXIT=0`; Linux `371/371` *(predates post-V6 `rate_limiter.py` + Phase 1 changes)* | `[V6-REUSED]` |

---

## 3. New Implementation Changes in V8

- **Source / test / config / DB edits:** **NONE** (`0` files modified; `0` packages installed; `0` assets downloaded).
- **New report created:** [`docs/FINAL_VERIFICATION_AND_SECURITY_REPORT_V8.md`](file:///c:/Users/USER/Music/sentinel/docs/FINAL_VERIFICATION_AND_SECURITY_REPORT_V8.md) (this file).
- **Fresh read-only inspections performed `[V8-FRESH]`:**
  - Scanner presence check (`pip-audit`, `bandit`, `gitleaks`, `safety`).
  - [`backend/app/main.py`](file:///c:/Users/USER/Music/sentinel/backend/app/main.py), [`backend/requirements.txt`](file:///c:/Users/USER/Music/sentinel/backend/requirements.txt), and [`frontend/next.config.mjs`](file:///c:/Users/USER/Music/sentinel/frontend/next.config.mjs) security review:
    - Backend: strict CORS (no `*`), `RateLimitMiddleware` inside `CORSMiddleware`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy: camera=(self), microphone=(), geolocation=()`, `Cache-Control: no-store` on `/api/`, `HSTS` in prod, API docs disabled in prod, sanitized correlation-ID `500` handler.
    - Frontend: `poweredByHeader: false`, `X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy`, `Permissions-Policy`, `COOP: same-origin`, `CORP: same-origin`, `HSTS` in prod, `proxyTimeout: 180_000`.
    - Note on `backend/requirements.txt`: uses lower-bound specifiers (`>=`), which allows unpinned minor/major upgrades (e.g., `pillow>=10.2.0` → `13.0.0`); recommend generating a pinned lockfile (`pip-compile` / hashes) during a future approved hardening cycle.
  - Docker Engine check (`Client=29.10.2 Server=` — stopped locally).
  - `git diff --stat`, `git diff --check` (`EXIT=0`), SHA-256 DB hashes, `secrets/redis_password` size (`48 B`, never read/printed), and V1–V7 + Phase 1 report preservation checks.
  - Live `2026-12-24` web search for Pillow advisory status and commercial biometric/PAD vendor licensing.

---

## 4. Gate A — Security Scanner Results `[BLOCKED]`

| Tool | Local `PATH` | `backend\.venv` | License | Status | CI Workflow Wiring | Version / Exit / Result |
| :--- | :---: | :---: | :---: | :---: | :--- | :--- |
| **`pip-audit`** | `False` | `False` | `Apache-2.0` | **`NOT RUN`** | [`.github/workflows/security-ci.yml:47-48`](file:///c:/Users/USER/Music/sentinel/.github/workflows/security-ci.yml#L47-L48) | Not installed (approval required) |
| **`bandit`** | `False` | `False` | `Apache-2.0` | **`NOT RUN`** | [`.github/workflows/security-ci.yml:49-50`](file:///c:/Users/USER/Music/sentinel/.github/workflows/security-ci.yml#L49-L50) | Not installed (approval required) |
| **`gitleaks`** | `False` | `False` | `MIT` | **`NOT RUN`** | [`.github/workflows/security-ci.yml:20-24`](file:///c:/Users/USER/Music/sentinel/.github/workflows/security-ci.yml#L20-L24) (`v3.0.0`, explicit `GITHUB_TOKEN`) | Not installed (approval required) |
| **`safety`** | `False` | `False` | Dual / Commercial | **`NOT RUN`** | Intentionally omitted | Not recommended unless paid tier approved |
| `npm audit --audit-level=high` | `npm` | N/A | N/A | **`PASS`** `[V7-REUSED]` | [`.github/workflows/security-ci.yml:74`](file:///c:/Users/USER/Music/sentinel/.github/workflows/security-ci.yml#L74) | `EXIT=0`, `0` vulnerabilities |
| AST Bandit-class audit (`82` files) | Python | N/A | N/A | **`PASS`** `[PHASE1-REUSED]` | N/A (heuristic only) | `8` findings: `0` high/medium, **`0` genuine prod low** (false positives / eval-only) |
| Working-tree & Git-history secret scans | Python | N/A | N/A | **`PASS`** `[V6-REUSED]` | N/A (heuristic only) | `211` files (`0` real secrets); `10` commits (`0` new leaks; `HIST-01`/`02` at `2ff5658` accepted) |

**Exact CI workflow status (`[STATIC-ONLY]`):** [`.github/workflows/security-ci.yml`](file:///c:/Users/USER/Music/sentinel/.github/workflows/security-ci.yml) is syntactically valid (`YAML_OK`, `4/4` pinned commit SHAs, `permissions: contents: read`, explicit `GITHUB_TOKEN` on `gitleaks-action@v3.0.0`; personal repo needs no `GITLEAKS_LICENSE`, organization repos require it), triggering on `pull_request` to `[main, phase-5-evidence-based-trust-score]` and `push` to `[main]`. **It has NEVER executed — CI is NOT claimed passed.**

**Exact Installation Plan (if choosing Gate A Option 2 — awaiting approval, NOT executed):**
1. Create isolated temp venv (zero mutation of `backend\.venv` or `requirements.txt`):
   - `python -m venv C:\Users\USER\AppData\Local\Temp\sentinel-scanners`
   - `C:\Users\USER\AppData\Local\Temp\sentinel-scanners\Scripts\pip.exe install --no-cache-dir "pip-audit~=2.10" "bandit~=1.9"`
2. Download official standalone `gitleaks` Windows `8.30.x` release binary (verify SHA-256 checksum from GitHub Releases) into `C:\Users\USER\AppData\Local\Temp\sentinel-scanners\`.
3. Execute: `pip-audit -r backend/requirements.txt`, `bandit -r backend/app -x backend/app/tests -ll -ii --format screen`, `gitleaks detect --source . --no-git`, and `gitleaks detect --source .`.

---

## 5. Pillow Advisory Status (`GHSA-rr9w-vmjp-9cg9` / `CVE-2026-137940`)

- **Advisory:** `ImageMath` `DIV_I`/`MOD_I` missing `INT32_MIN / -1` guard → `SIGFPE` crash (availability-only DoS; crafted signed 32-bit mode-`I` TIFF + application calling `ImageMath` div/mod with `-1`).
- **Installed version:** `pillow 13.0.0` (direct dependency `pillow>=10.2.0` in [`backend/requirements.txt:19`](file:///c:/Users/USER/Music/sentinel/backend/requirements.txt#L19); downgrade blocked by `reportlab 5.1.3` requiring `pillow>=13.0.0`).
- **Reachability:** `[V7-REUSED]` **zero** executable `ImageMath` imports/calls anywhere in SENTINEL code or installed `site-packages` outside `PIL` (only a `TODO` comment in `qrcode/image/styles/colormasks.py:111`).
- **Status as of `2026-12-24`:** Downstream Linux distro backports have begun appearing (e.g., `SUSE-SU-2026:5892-1`), and vulnerability trackers scope `< 13.1.0`; PyPI was **not** directly queried from the sandbox during V8 (no live network in sandbox). Prior V7 direct OSV/PyPI check (`2026-12-22`) recorded `fixed_in: []` and latest PyPI `13.0.0`.
- **Disposition:** **NOT fixed, NOT downgraded, NOT suppressed.** Monitor for `pillow >= 13.1.0` on PyPI, verify compatibility across `reportlab`, `easyocr`, `pytesseract`, `qrcode`, `scikit-image`, `ImageIO`, `torchvision`, and `pypdf`, then run approved upgrade + backend regression — or approve a time-bounded scoped risk exception.

---

## 6. Gate B — Native Linux Secret Permissions `[BLOCKED]`

- **Host reality:** No genuine native Linux production host is accessible (`wsl --list --verbose` shows only stopped `docker-desktop` WSL2 VM per V7; Docker Desktop Engine is currently stopped locally).
- **Explicit disqualification:** Windows Docker Desktop DrvFs/9p (`0777 0:0` inside containers) and V5's WSL2 `tmpfs` synthetic-token simulation are **NOT** native Linux production proof.
- **Reused functional Windows Compose evidence (`[V6-REUSED]`):** `ReadonlyRootfs=true`, empty `/tmp` (no `redis.conf`), `NOAUTH`/`PONG`, AOF persistence & restart recovery (`ok_v6`), two-worker shared RL, outage `503` / recovery `200`, `0` leaks in `ps`/`Env`/`Cmd`/logs/image history. Rotation reload path verified by unit test `[V7-REUSED]`.
- **Alpine UID/GID caveat:** `redis:7-alpine` uses `uid=999(redis) gid=1000(redis)`; Compose sets `user: "999:999"` (GID `999` is `ping` in Alpine). Do **not** assume `redis` group equals GID `999`.

**Reproducible Native Linux Verification Commands (run on target Linux host / Swarm / K8s — NEVER print secret content):**
```bash
# 1. Host secret creation (per-consumer 0400 ACL recommended, OR shared-group 0440):
sudo chown 0:1050 ./secrets/redis_password && sudo chmod 0440 ./secrets/redis_password
# 2. Verify inside Redis (uid=999, group_add: ["1050"]) and backend (uid=1001, group_add: ["1050"]):
docker exec sentinel_redis stat -c '%a %u:%g %s' /run/secrets/redis_password      # expect 440 0:1050
docker exec sentinel_backend stat -c '%a %u:%g %s' /run/secrets/redis_password    # expect 440 0:1050
docker run --rm --user 1002:1002 -v "$(pwd)/secrets/redis_password:/s:ro" alpine cat /s >/dev/null # expect Permission denied
# 3. Verify empty /tmp, clean ps/env/inspect, auth, AOF restart, outage 503, recovery 200:
docker exec sentinel_redis sh -c 'ls -la /tmp && ps aux'
docker exec sentinel_redis redis-cli ping                                         # expect NOAUTH
docker exec sentinel_redis sh -c 'REDISCLI_AUTH="$(cat /run/secrets/redis_password)" redis-cli ping' # expect PONG
# 4. Rotate via stdin CONFIG SET + atomic mv; trigger reconnect/CLIENT KILL; verify backend reloads with 0 log leaks
# 5. Inspect docker history --no-trunc and docker logs for zero occurrences (compare via grep -F -f, do NOT echo)
```
*(Production Postgres note from V6: `sentinel_postgres` ran init as `uid=0` with `CapDrop=null`, standard for `postgres:16-alpine` entrypoint before dropping to `postgres`; consider explicit seccomp/read-only staging review during Linux prod hardening.)*

---

## 7. Gate C — Commercial Licensing & Procurement Readiness Matrix `[BLOCKED]`

*(Zero purchases, external accounts, restricted downloads, or non-commercial assets used.)*

| Missing Asset | Vendor / Official Source | Product / Model | Commercial License | Public Pricing (Estimate) | Integration Requirements | Data / Privacy Requirements | Security Implications | Acceptance Evidence Needed |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **1:1 Face Verification + ISO/IEC 30107-3 PAD SDK** | **Neurotechnology** | `MegaMatcher SDK` / `MegaMatcher ID` | Commercial per-node / accelerator / transaction | Accelerator dev ~**€3,000**, prod ~**€20,000**/engine; ID starter ~**€2,990** (1k tx, ~€0.69–€0.06/tx) | On-prem Linux Docker SDK or API adapter behind `BiometricVerifierProvider` | DPA + DPDP/GDPR consent; zero raw-embedding persistence | Verify container privilege needs, license-server network isolation, zero telemetry | Written license + **independent lab ISO/IEC 30107-3 LoC PDF** *(V7 could not retrieve BixeLab PDF)* + FAR/FRR/EER benchmark on authorized data |
| **Enterprise Biometrics + PAD (alt.)** | **Idemia** (`SmartBio`/`WebBioServer`), **Facephi**, **Cognitec** (`FaceVACS`) | Enterprise IDV / liveness / matching suite | Custom B2B contract | Quote-only (not published) | Mobile/web capture SDK + on-prem or VPC server API | GDPR Art. 9 / BIPA / DPDP DPA; zero-retention addendum | Injection-attack defense + virtual-camera detection alongside PAD | Signed SLA/DPA + independent iBeta/ISO 30107-3 Level 1/2 report + integration security review |
| **Offline Face Weights (alt., confirm PAD)** | **InsightFace Enterprise** | Commercial offline weights + server SDK *(NOT free `buffalo_l`)* | Direct B2B commercial agreement | Quote-only | ONNX/server runtime pinned via SHA-256 | Verify written training-data provenance warranty | Separate PAD module mandatory | Written dataset provenance warranty + separate ISO 30107-3 PAD solution + pinned checksums |
| **Document Reader / Forgery / eMRTD PA** | **Regula Forensics** | `Document Reader SDK` (`VizOCR`, `AAC`, RFID PA, Defect/Deviation Lists) | Perpetual (with hardware/tiers), server instance, or pay-per-tx | Basic SDK bundled with HW; advanced modules quote-only | On-prem Linux SDK wrapped behind document-verification adapter | Zero retention; PII redacted from vendor telemetry | Isolate native SDK worker; verify update-list signatures | Signed commercial terms + specimen accuracy test + genuine `EF.SOD` PA verification logs |
| **Reference Specimen Database** | **Keesing Technologies** | `DocumentChecker v2` / `Authenticator` | Annual SaaS / enterprise license | Quote-only | Back-office reviewer integration / reference API | No end-user PII sent unless contractually cleared | Access-controlled SSO + audit trail | Active commercial subscription + lawful specimen verification scope |
| **Commercial Deepfake / Media Detection** | **Reality Defender** / **Sensity AI** / **Hive** | Multimodal deepfake REST/SDK (portrait/video) | Volume-metered API / MAU / enterprise self-hosted | Quote-only | Backend HTTPS client or self-hosted container behind `SyntheticMediaProvider` | Zero-retention & no-training-on-customer-data addendum | Portrait-only scope (not full ID-card microprint forgery) | DPA + ROC-AUC/PR-AUC/Brier/ECE on authorized modern deepfake set + latency/SLA test |
| **Official CSCA Master List + DE CRL** | **German BSI** (`bsi.bund.de`) | German CSCA Master List (`01.10.2026`, `609` certs / `119` authorities) + `DE_CRL.crl` | **Commercial use permitted** (2 rules: no advertising; no implied BSI cooperation/endorsement) | Free (official public download) | `backend/trust/icao/` & `backend/trust/crl/` mounted `:ro`; resolve local TLS chain (`CERTIFICATE_VERIFY_FAILED` in V7) | Public PKI only (no PII) | Out-of-band anchor pinning (`20:84:AE:...`, link `5F:28:CB:...`), staged verify, atomic swap, weekly ML / daily CRL | Direct HTTPS fingerprint match + signed `CscaMasterList` load + `DE_CRL` verification; foreign CRLs still separate |
| **Genuine eMRTD Specimens** | **BSI TR-03105** / **Regula** / **Keesing** | Authorized `EF.SOD` + `DG1` conformity test vectors | Commercial test-suite / authorized acquisition | Quote-only | Offline external test vault (never committed) | Verify lawful specimen provenance | Never trust test roots in prod trust store | Passing `ICAOPassiveAuthVerifier` run on genuine signed vectors + tamper-rejection tests |
| **Evaluation / Calibration Datasets** | Zenodo `17063366` (`FantasyID`, `2.6 GB`) & `FairFace` (`~108,501` imgs); Proprietary | Synthetic ID forgery (`FantasyID`); fairness slices (`FairFace`); paired Indian ID↔selfie | `CC BY 4.0` (both open sets; `17063494` **REJECTED**); proprietary consent/DPA | Free (`CC BY 4.0` attribution) / internal collection cost | External gitignored dir + `evaluation/risk_calibration.py` + `biometric_calibration.py` | Explicit DPDP/GDPR consent; no raw embeddings stored | Disjoint group splits (`identity_id`, `source_document_id`, `case_id`) | Integrity-hashed `calibration_manifest.json` (`VALIDATED_ON_LABELED_DATASET`) |

*(Open-weight candidates **`CommunityForensics-DeepfakeDet-ViT-ONNX`**, **`Deep-Fake-Detector-v2-Model-ONNX`**, **`YuNet`**, **`SFace`** remain **`HOLD`**; **`MobileFaceNet-ArcFace`**, **`EdgeFace-XXS`**, **`ICAO PKD Master List`** without written ICAO license, **`FantasyID-val 17063494`**, and academic NC sets remain **`REJECTED`**.)*

---

## 8. Biometric and PAD Status `[BLOCKED]`

- Fail-closed architecture verified (`onnx_providers.py` + `face_service.py` Phase 1 `assert`→`ValueError` fix). Temporary embeddings zeroed, never persisted. `pad_status="NOT_IMPLEMENTED"`. Haar/HOG/uncalibrated cosine heuristics are **never** treated as production biometric proof. Zero ISO 30107-3 certification claimed.

## 9. Deepfake and Document Forgery Status `[BLOCKED]`

- Fail-closed ONNX runtime verified (`path_safety.py`, `600 MiB` cap, mandatory 64-char SHA-256 pin, CPU provider, `<= 4` threads, tensor contract validation, calibration-manifest gating). Zero `.onnx` weights downloaded; zero ONNX inference executed on real weights; portrait deepfake ≠ full-resolution ID-card text-splicing forgery.

## 10. ICAO/PKI Verification `[BLOCKED]`

- Parser/verifier verified on `12/12` synthetic tests (`icao_passive_auth.py`: strict DER CMS `SignedData`, `LDSSecurityObject`, `CscaMasterList` pinned anchor, `pathLenConstraint`, CRL `AKI`↔`SKI`, IDP checks, MLSC CRL check, RSA/RSA-PSS/ECDSA, constant-time DG hash checks, `EF.DG1`↔MRZ binding; missing CRLs fail closed as `REVOCATION_UNKNOWN`; optical-only docs stay `EF_SOD_NOT_PRESENT`). Official BSI archive fetch failed TLS chain validation in V7; zero official trust material or genuine `EF.SOD` vectors downloaded.

## 11. Calibration and Fairness Evidence `[BLOCKED]`

- Pipeline implemented & unit-tested: `evaluation/metrics.py` (`compute_roc_auc`, `compute_pr_auc`, `compute_brier_score`, `compute_ece`+MCE, `sweep_thresholds`, stratified `compute_bootstrap_ci`, `compute_cer`, `compute_wer`), `evaluation/biometric_calibration.py` (`compute_wilson_interval`, `estimate_eer`, FAR/FRR/TAR/EER/ROC/DET/TAR@FAR, demographic slicing never certifying fairness), `evaluation/risk_calibration.py` (connected-component disjoint splits, `assert_no_group_leakage`, FPR-constrained threshold selection, SHA-256 manifest blocking synthetic data from `VALIDATED_ON_LABELED_DATASET`).
- **Real-world metrics:** **NONE** (intentionally withheld; synthetic tests are strictly separated from real-world validation).

---

## 12. Backend Regression Results

| Check | Label | Result |
| :--- | :---: | :--- |
| Full Windows backend pytest (`376` collected) | `[PHASE1-REUSED]` | **`371 passed, 5 skipped, 0 failed, 40 third-party warnings`** (`207.28s`, `EXIT=0`) *(5 skips: 2 PG-gated, 2 Win symlink, 1 POSIX `fchmod`)* |
| Rotation test file (`test_stage4c1b_hardening.py`) | `[V7-REUSED]` | **`13 passed, 1 skipped`**, `EXIT=0` |
| Full Linux backend pytest (live PG `16.16` + POSIX symlinks) | `[V6-REUSED]` *(stale on Phase 1 delta)* | **`371 passed, 0 failed, 0 skipped`** (`225.48s`, `EXIT=0`). *Post-Phase-1 Linux re-run (`376` items, incl. POSIX `test_dev_key_chmod_failure_fails_closed_on_posix`) pending Docker Desktop / Linux host.* |
| Auth/RBAC, consent withdrawal, document verification, audit integrity, security | `[PHASE1-REUSED]` / `[V6-REUSED]` | All `PASS` inside full suites above |

## 13. Frontend Regression Results

| Check | Label | Result |
| :--- | :---: | :--- |
| `npx tsc --noEmit` / `npm run lint` / `npm test` / `npm run build` | `[V6-REUSED]` | `TSC_EXIT=0`, `LINT_EXIT=0`, **`20/20`** (`317.3715 ms`), Next.js `16.5.1` **`13/13` dynamic routes** (`BUILD_EXIT=0`) |
| Playwright desktop & mobile E2E | `[V6-REUSED]` | **`22 passed, 0 failed`** (`7+4+7+4`), `UX_EXIT=0` (`0` console/page/network/a11y/overflow errors) |
| `npm audit --audit-level=high` | `[V7-REUSED]` | `found 0 vulnerabilities`, `EXIT=0` |
| `frontend/next.config.mjs` security headers audit | `[V8-FRESH]` | `PASS` (`poweredByHeader: false`, `DENY`, `nosniff`, `Referrer`, `Permissions`, `COOP`, `CORP`, prod `HSTS`) |

## 14. Docker and PostgreSQL Evidence

- **Compose validation & live stack `[V6-REUSED]`:** `COMPOSE_CONFIG_EXIT=0`, 4/4 healthy, Redis `ReadonlyRootfs=true` + stdin + AOF restart recovery (`ok_v6`) + `503`/`200` + `0` leaks.
- **PG `16.16` `[V6-REUSED]`:** Alembic `upgrade head` → `0` drift (`17/17`) → `downgrade base` → `upgrade head` → `0` drift (`17/17`); `pg_dump -Fc` (`49,853 B`, SHA-256 `e4171b75829910e149b75586e5807b505165a014bf61eb79ba55c530e13d6c36`) + `pg_restore` `17/17` exact match (`RC=0`).
- **Current local Docker daemon `[V8-FRESH]`:** Stopped (`Client=29.10.2 Server=`).

## 15. Database Preservation Verification `[V8-FRESH]`

| Path | Size (B) | `LastWriteTimeUtc` | SHA-256 | Status |
| :--- | :---: | :---: | :--- | :---: |
| [`backend/sentinel.db`](file:///c:/Users/USER/Music/sentinel/backend/sentinel.db) | `745,472` | `17-12-2026 03:24:55` | `75E108338BB0B77A93BB0F6737AA3C8E86CFCCEB8EF564EDA5E2B6F697BD1E3F` | **Unchanged** |
| [`sentinel.db`](file:///c:/Users/USER/Music/sentinel/sentinel.db) | `135,168` | `04-09-2026 11:55:55` | `45887393FA788628AAB89811A79781F257C531DAD5E7DE5AC7D3988F78EA044F` | **Unchanged** |

- Reports `V1`–`V7` (`22,177` / `11,566` / `18,165` / `19,813` / `20,001` / `24,848` / `49,674` B) and `SECURITY_REMEDIATION_PHASE_1_REPORT.md` (`17,630` B) verified untouched.
- `secrets/redis_password` (`48` B) untouched; contents never read or printed.

## 16. Git Safety Verification `[V8-FRESH]`

- **Branch:** `phase-5-evidence-based-trust-score`
- **HEAD:** `e9323bc4c1a1f264e5b6b83a7cf7318d26806b2e` (`10` commits)
- **Status:** `72` `git status --short` entries prior to V8 (`42` modified + `30` untracked — exact match with `NEXT_SESSION_CONTINUATION.md`); `73` after adding V8 report.
- **`git diff --check`:** **`EXIT=0`** (LF→CRLF notices only).
- **Prohibited actions:** **ZERO** `reset`, `clean`, `stash`, `rebase`, `checkout`, branch switch, commit, push, PR, deploy, install, download, or purchase.

---

## 17. Reconciled Final 100-Point Scorecard (`96/100`)

**Reconciliation Note:** V3–V7 scored `97/100` (`-3` total: `-1` on Category 2, `-2` on Category 3) while simultaneously listing **4 points** of unresolved gates (`Gate A: 1`, `Gate B: 1`, `Gate C: 2`). To eliminate that arithmetic mismatch without double-counting or fabricating points, **Gate B (`-1`) is properly attributed to Category 8 (`Deployment, backup and recovery`)** where native Linux production secret-mount compliance belongs, yielding a strictly reconciled **`96/100`**:

| # | Category | Max | V7 | **V8** | Implementation & Test Evidence | Remaining Gap / Gate |
| :-: | :--- | :-: | :-: | :-: | :--- | :--- |
| 1 | Backend functionality | **12** | 12 | **12** | `[V6-REUSED]` live `/health` `200`, `/health/ready` `200`, `503`/`200`; `[V7-REUSED]` rotation reload; `[PHASE1-REUSED]` `face_service` + `consent_service` fixes; `[V8-FRESH]` `main.py` header/error audit | None |
| 2 | Authentication and cybersecurity | **15** | 14 | **14** | `[V6-REUSED]` `read_only` stdin Redis, `0` leaks; `[PHASE1-REUSED]` `0` high/med & `0` genuine prod low AST findings, `0600` dev-key enforcement; `[V7-REUSED]` `npm audit` `0`, `CI YAML_OK` | **`-1` (Gate A):** `pip-audit`, `bandit`, `gitleaks` **`NOT RUN`**; `pillow 13.0.0` advisory open |
| 3 | Document verification and risk engine | **15** | 13 | **13** | `[V6-REUSED]` / `[V7-REUSED]` fail-closed ONNX, ICAO PA (`12/12` synthetic), Noise/ORB `0.0`, calibration pipeline | **`-2` (Gate C):** no commercial 1:1 biometric + ISO 30107-3 PAD SDK, cleared deepfake/forgery weights, official BSI CSCA/CRL + genuine `EF.SOD`, or real-world calibration dataset |
| 4 | Case management and audit integrity | **13** | 13 | **13** | `[V6-REUSED]` PG `16.16` audit serialization & migration idempotency; `[PHASE1-REUSED]` `consent_service.py` post-commit guard | None |
| 5 | Frontend and UX | **12** | 12 | **12** | `[V6-REUSED]` `tsc=0`, `eslint=0`, `20/20`, Next.js `13/13`, Playwright `22/22` + `UX_EXIT=0`; `[V8-FRESH]` `next.config.mjs` audit | None |
| 6 | Automated testing | **12** | 12 | **12** | `[PHASE1-REUSED]` Windows **`371 passed, 5 skipped, 0 failed`** (`376` items); `[V6-REUSED]` Linux `371/371` *(note: post-Phase-1 Linux re-run of 376 items incl. 1 POSIX test pending Docker)*, `20/20` FE, `22/22` Playwright | Re-run Linux `376/376` when Docker/Linux host runs |
| 7 | Database and concurrency | **10** | 10 | **10** | `[V6-REUSED]` PG `16.16` Alembic full cycle + `0` drift (`17/17`) + concurrency tests | None |
| 8 | Deployment, backup and recovery | **11** | 11 | **`10`** | `[V6-REUSED]` Compose build, 4/4 healthy, Redis `ReadonlyRootfs=true` + AOF recovery, `pg_dump` SHA-256 + `pg_restore` `17/17` match | **`-1` (Gate B):** native Linux `0400`/`0440` secret-mount permissions, UID/GID denial & live native-host rotation **`NOT VERIFIED`** |
| | **TOTAL** | **100** | `97`* | **`96`** | **`96 + 1 (Gate A) + 1 (Gate B) + 2 (Gate C) = 100`** | **Exact 1-to-1 gate reconciliation** |

---

## 18. Remaining Blockers and Exact Approvals Required

1. **Gate A (`+1` → `97/100`):** Approve **either** (a) commit + PR to execute [`.github/workflows/security-ci.yml`](file:///c:/Users/USER/Music/sentinel/.github/workflows/security-ci.yml) (`gitleaks`, `pip-audit`, `bandit`), **or** (b) isolated temp install of `pip-audit~=2.10` + `bandit~=1.9` + standalone `gitleaks 8.30.x` (Section 4). Plus approve Pillow upgrade once `>= 13.1.0` lands on PyPI (or a time-bounded scoped risk exception).
2. **Gate B (`+1` → `98/100`):** Provision a genuine native Linux host (or Swarm/K8s cluster) and execute Section 6 commands (`0400`/`0440`, denial check, rotation, `ps`/`env`/`inspect`/logs/history, plus the post-Phase-1 `376`-test Linux pytest run).
3. **Gate C (`+2` → `100/100`):** Approve commercial vendor procurement (biometric + independent ISO/IEC 30107-3 PAD letter, document-forensics/eMRTD SDK, deepfake detection), BSI CSCA Master List + DE CRL terms acceptance (+ TLS fix & foreign CRLs), genuine `EF.SOD`/`DG1` specimens, and authorized real-world calibration/fairness datasets — then execute real inference, calibration manifests, and regression.

*(Optional engineering hygiene, non-blocking: generate hash-pinned `requirements.lock` and review `sentinel_postgres` runtime privileges on native Linux.)*

---

## 19. Deployment Readiness Assessment

**Verdict: `NOT PERMITTED — DEPLOYMENT ON HOLD`.** The platform codebase, security architecture, RBAC/MFA/CSRF/audit/consent/retention controls, frontend UX, PostgreSQL migrations/backup-restore, and Windows-hosted Docker Compose runtime are verified and solid. Commercial production deployment must remain blocked until **Gates A, B, and C** are completed with genuine evidence and a final security review signs off on **`100/100`**.

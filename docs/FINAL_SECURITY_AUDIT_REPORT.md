# SENTINEL ID — Final Security Audit Report (Area 3)

**Date:** `2026-12-29`  
**Status:** **`SCANS PENDING`** *(all executable local controls passed; external CLI scanners not installed)*

---

## 1. Security Scanners Matrix
| Tool | Scope | Status | Result |
| :--- | :--- | :---: | :--- |
| `npm audit --omit=dev` | Frontend production dependencies | **EXECUTED** | **`found 0 vulnerabilities`** |
| Extended Python AST scan (`95` `.py` files in `backend/app/`) | `eval`, `exec`, `pickle.load(s)`, `yaml.load`, `hashlib.md5`/`sha1`, `shell=True`, `verify=False`, raw SQL f-strings | **EXECUTED** | **`0` real vulnerabilities** *(2 Redis Lua `client.eval(_SLIDING_WINDOW_LUA, ...)` hits at `core/rate_limiter.py:246,259` verified safe)* |
| Live HTTP security headers | `:3000/login` & `:8000/health/ready` | **EXECUTED** | Nonce CSP (`True`), `HSTS: max-age=63072000; includeSubDomains`, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff` |
| Backend security regression tests | Auth, OTP, MFA, 4-role RBAC, IDOR, CSRF, file validation, AES-256-GCM, HMAC audit chain, retention, legal hold, consent withdrawal | **EXECUTED** | Verified in full pytest run (see `SENTINEL_FINAL_COMPLETION_REPORT.md`) |
| `pip-audit` | Python dependency CVEs | **`NOT EXECUTED`** | Not installed in `PATH` or `.venv` (awaiting approval) |
| `bandit` | Python SAST | **`NOT EXECUTED`** | Not installed in `PATH` or `.venv` |
| `gitleaks` | Git secret scan | **`NOT EXECUTED`** | Not installed locally |
| `trivy` | Container image & FS CVE scan | **`NOT EXECUTED`** | Not installed locally; Docker Engine daemon currently stopped |
| Remote GitHub Actions `security-ci.yml` | Full CI (`gitleaks`, `pip-audit`, `bandit`, `pytest`, `tsc`, `lint`, `npm test`, `build`, `npm audit`) | **`NOT RUN`** | Local edits not yet pushed (approval required) |

## 2. Findings & Risks
| ID | Severity | Component | Finding & Status |
| :--- | :---: | :--- | :--- |
| SEC-01 | **MEDIUM** | External Scanners | `pip-audit`, `bandit`, `gitleaks`, and `trivy` are not installed locally — must execute before pilot/production. |
| SEC-02 | **MEDIUM** | Remote CI | `.github/workflows/security-ci.yml` updated (active branch trigger, CPU PyTorch, runtime storage guard) with pinned SHAs; not yet executed on GitHub. |
| SEC-03 | **INFO** | `backend/sentinel.db` | Known historical audit-chain mismatch at sequence `129` preserved untouched per forensic-evidence policy. |
| SEC-04 | **LOW** | `image_forensics.py` | Uncalibrated ORB copy-move clustering flags repeated parallel text lines (diagnostic only, `weight = 0.0`). Recommend downgrading to `INCONCLUSIVE` in `correlate_evidence()` pending calibration. |
| SEC-05 | **LOW** | `rate_limiter.py:246,259` | Static AST flagged `client.eval` / `reloaded.eval`; verified as constant Redis Lua script calls (no user input interpolated into code). |
| SEC-06 | **HIGH (Prod Gate)** | Infrastructure / Legal | Native Linux production host, TLS termination, Redis `0400` secret permissions, third-party pen-test, and qualified Indian legal review remain pending. |

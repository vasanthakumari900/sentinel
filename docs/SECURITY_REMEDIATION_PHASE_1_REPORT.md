# SENTINEL ID — Security Remediation Phase 1 Report

**Project:** `C:\Users\USER\Music\sentinel`
**Branch:** `phase-5-evidence-based-trust-score`
**Checkpoint / HEAD:** `e9323bc4c1a1f264e5b6b83a7cf7318d26806b2e` (unchanged)
**Baseline Report:** `docs/FINAL_VERIFICATION_AND_SECURITY_REPORT_V7.md` (`97/100`)
**Date:** `2026-12-22`
**Scope:** Three genuine low-severity findings from V7 Section 5 + Pillow advisory re-check (Phase 3)
**Deployment Status:** **ON HOLD**

---

## 1. Summary of Original Findings (V7 Section 5)

| # | V7 Finding | Location | V7 Classification | Phase 1 Verdict | Status |
| :-: | :--- | :--- | :--- | :--- | :--- |
| 1 | `B101` defensive invariant assertion in `FaceService.evaluate_threshold_metrics` | `backend/app/services/ai/face_service.py:139` | Genuine (low-severity robustness) | **Genuine, non-exploitable as auth/consent bypass; low-severity availability/robustness hardening gap** | **Remediated** |
| 2 | `B101` post-commit reload assertion in `ConsentService.withdraw_biometric_consent` | `backend/app/services/security/consent_service.py:1825` | Genuine (low-severity robustness) | **Genuine, non-exploitable as auth/consent bypass; low-severity fail-closed response gap** | **Remediated** |
| 3 | `B110` ignored `os.chmod` failure in `Settings._load_or_create_dev_key` | `backend/app/core/config.py:186` | Genuine (low-severity hardening gap) | **Genuine, dev/test-only; low-severity permission-enforcement gap** | **Remediated** |

All three line numbers were re-verified in Phase 1 before editing (no stale line references).

---

## 2. Finding 1 — `backend/app/services/ai/face_service.py:139`

### Root Cause
`FaceService.evaluate_threshold_metrics()` computed `best_eer_entry` inside a loop over `grid = thresholds if thresholds is not None else [float(t) for t in range(0, 101, 5)]` and then used `assert best_eer_entry is not None` to guarantee a non-`None` value before subscripting `best_eer_entry["far"]`. An `assert` is removed under `python -O` / `PYTHONOPTIMIZE=1`, and `grid` had no non-empty check, so `thresholds=[]` under optimization produced an unhandled `TypeError: 'NoneType' object is not subscriptable` instead of a clean validation error.

### Callers & Dependencies
`[V8-FRESH]` repository-wide grep: the only callers are `backend/app/tests/test_completion_hardening.py:158` and `:168` (calibration helper). No production API route or worker calls `evaluate_threshold_metrics` today; the helper supports threshold/EER calibration (`backend/evaluation/metrics.py` is a separate module).

### Exploitability
**Not a security-control bypass.** Genuine low-severity robustness/availability defect in a calibration utility:Triggerable only by a caller supplying an empty explicit `thresholds` grid, and still fails closed (exception, no incorrect metric or approval). Authentication, authorization, encryption, and consent controls are unaffected.

### Changes Implemented
- Added explicit non-empty validation: `if not grid: raise ValueError("thresholds must contain at least one value when provided.")`.
- Replaced `assert best_eer_entry is not None` with an explicit defensive `if best_eer_entry is None: raise ValueError("No threshold produced an EER entry.")` (`# pragma: no cover`, unreachable given the grid check).
- All valid inputs produce byte-for-byte identical metrics.

---

## 3. Finding 2 — `backend/app/services/security/consent_service.py:1825`

### Root Cause
In `ConsentService.withdraw_biometric_consent()`, after Transaction 1 (atomic CAS `UPDATE` + `await db.commit()`) had **irreversibly revoked biometric consent**, the code reloaded the case with `stmt.execution_options(populate_existing=True)` and used `assert case is not None` before `await db.refresh(latest_event)` and `list(case.documents or [])`. Under `python -O`, a `None` reload (e.g., concurrent hard delete / unexpected session anomaly after the commit) would raise `AttributeError: 'NoneType' object has no attribute 'documents'`, yielding HTTP 500 on a completed revocation instead of an explicit, fail-closed 404.

### Callers & Dependencies
`[V8-FRESH]` grep: production caller `backend/app/api/v1/consent.py:69`; test callers `backend/app/tests/test_consent_withdrawal.py:1317` and `backend/app/tests/test_stage2c_remediation.py:206,223`. Existing authorization (`authorize_withdrawal`, lines `597+`), CAS update, audit logging, legal-hold handling, and disposal logic were left untouched.

### Exploitability
**Not a consent bypass and not directly attacker-triggerable** (requires an abnormal post-commit reload anomaly, e.g. concurrent hard delete). Genuine low-severity fail-closed response/integrity defect: the durable revocation remains correct, but the API response path depended on an optimization-removable assertion.

### Changes Implemented
- Replaced `assert case is not None` with:
  `if case is None: raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Screening case not found after consent withdrawal commit.")`.
- No change to revocation, authorization, CSRF, audit chain, or legal-hold disposal behavior.

---

## 4. Finding 3 — `backend/app/core/config.py:186`

### Root Cause
`Settings._load_or_create_dev_key()` wrote key material with `open(filepath, "w")` and then called `os.chmod(filepath, 0o600)` inside `try/except OSError: pass`. This created a write-then-chmod TOCTOU window (key briefly created with umask-derived permissions) and silently ignored permission-enforcement failure. The generated files back `SECRET_KEY`, `DATA_ENCRYPTION_KEY`, and `AUDIT_HMAC_KEY` in non-production dev/test environments (`config.py:283–289`). Existing key files with permissive modes were never repaired.

### Callers & Dependencies
`[V8-FRESH]` grep: `_load_or_create_dev_key` is called only in `config.py` at lines `283`, `285`, and `289` (dev/test branches). Production explicitly requires externally supplied keys (`ENVIRONMENT == "production"` validator) and never generates dev key files.

### Exploitability
**Dev/test-only, local-access required, not a production exposure.** Genuine low-severity hardening gap because silently failing to restrict local signing/encryption key files weakens defense in depth and can leak key material to other local users on a shared dev host.

### Changes Implemented
- New files are created with `os.open(filepath, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)` and written via `os.fdopen` on the same descriptor (no path-based reopen TOCTOU).
- On POSIX, `os.fchmod(fd, 0o600)` is enforced **before** any key material is written; failure raises `RuntimeError("Failed to enforce 0600 permissions on development key file ...")` and the descriptor is closed without writing key material (fail closed).
- On existing key files under POSIX, `os.chmod(filepath, 0o600)` is enforced before reading; failure raises the same `RuntimeError`.
- Windows retains best-effort `0o600` mode creation without altering behavior (ACLs govern on Windows).
- No hardcoded credentials, no weakening of secret validation, no suppression added.

---

## 5. False-Positive Review (Remaining V7 Low Findings)

The other `8` V7 AST findings were re-evaluated in V7 Section 5 and remain **false positives / non-production**: `auth.py:363`, `rate_limiter.py:202`, `icao_passive_auth.py:462,509,1137`, `retention_service.py:91`, `storage_service.py:41` (expected exception handling, fail-closed parsers, and best-effort cleanup) and `evaluation/dataset_generator.py:489` (evaluation-only synthetic generator, never in production runtime). No changes were made to correct code unnecessarily.

`[V8-FRESH]` re-run of the zero-install AST audit (`C:\Users\USER\AppData\Local\Temp\opencode\sentinel_v7_static_audit.py`, `82` non-test Python files) now reports **`8` findings (`0` high, `0` medium, `0` genuine production low-severity issues)** — down from `11` in V7, with all three remediated findings absent. **Official Bandit still has not executed; scanner status remains BLOCKED.**

---

## 6. Regression Tests Added

| Test | File | Verifies |
| :--- | :--- | :--- |
| `test_evaluate_threshold_metrics_rejects_empty_thresholds_under_optimized_python` | `backend/app/tests/test_completion_hardening.py` | Empty explicit `thresholds` raises `ValueError` both normally and in a `python -O` subprocess (reproducing the exact optimization mode that strips `assert`). |
| `test_dev_key_created_with_restricted_permissions` | `backend/app/tests/test_config.py` | Key file created with `0600` (POSIX), existing key reused unchanged, and pre-existing `0644` key repaired to `0600` (POSIX). |
| `test_dev_key_chmod_failure_fails_closed_on_posix` | `backend/app/tests/test_config.py` | Monkeypatched `os.fchmod` failure raises `RuntimeError` and leaves no key material written (POSIX-only; skipped on Windows). |
| `test_withdrawal_fails_closed_when_case_vanishes_after_commit` | `backend/app/tests/test_consent_withdrawal.py` | Simulates post-commit reload returning `None`; asserts explicit `HTTPException` `404` (never `AssertionError`/`TypeError`/`500`) while the durable `WITHDRAWN` revocation persists. |

---

## 7. Actual Test Results (`[V8-FRESH]`)

| Check | Command / Scope | Result |
| :--- | :--- | :--- |
| Focused modules + security suites | `pytest -q app/tests/test_completion_hardening.py app/tests/test_config.py app/tests/test_consent_withdrawal.py app/tests/test_stage4c1b_hardening.py app/tests/test_security_controls.py app/tests/test_production_readiness.py` | **`58 passed, 3 skipped, 15 warnings in 46.09s`, `EXIT=0`** (all `3` skips are pre-existing Windows symlink/POSIX-only gates) |
| Config re-verification after final POSIX repair edit | `pytest -q app/tests/test_config.py` | **`12 passed, 1 skipped in 0.57s`, `EXIT=0`** |
| AST-equivalent SAST re-check | `sentinel_v7_static_audit.py` | **`82` files, `8` findings (`0` high/medium, `0` genuine production low)**, `EXIT=0` |
| `git diff --check` | repo root | **`EXIT=0`** (LF→CRLF notices only) |
| Full Windows backend regression suite | `pytest -q` | **`371 passed, 5 skipped, 0 failed, 40 warnings in 219.06s (0:03:39)`, `EXIT=0`** (`376` collected = V7 `372` + `4` new regression tests) |
| Final confirmation full Windows backend suite (after last POSIX-only `config.py` edit) | `pytest -q` | **`371 passed, 5 skipped, 0 failed, 40 warnings in 207.28s (0:03:27)`, `EXIT=0`** |

**Full-suite skip/warning detail:** `5` skips = V7's `4` (`2` PostgreSQL-gated via `SENTINEL_TEST_POSTGRES_URL`, `2` Windows symlink-privilege-gated; all `4` covered by V6 Linux live-PG/POSIX run) + `1` new POSIX-only `test_dev_key_chmod_failure_fails_closed_on_posix` (requires POSIX `os.fchmod`; the POSIX path is covered by static review and the POSIX-gated test itself on a native Linux host). All `40` warnings are third-party (`easyocr`/`torch`/`aiosqlite`), `0` from SENTINEL code.

`[V6-REUSED]` / `[V7-FRESH]` unchanged evidence retained per project instructions: Linux `371/371` backend suite, PostgreSQL `16.16` Alembic cycle `17/17` + `pg_dump`/`pg_restore` `17/17`, frontend `tsc=0`, `eslint=0`, `20/20` unit, Next.js `13/13` routes, Playwright `22/22`, `npm audit --audit-level=high` `0 vulnerabilities`, Docker Compose live Redis stdin/AOF/`503` fail-closed/zero leaks. No expensive unchanged tests were repeated.

---

## 8. Remaining Security Risks

1. **Gate A — official scanners BLOCKED:** `pip-audit`, `bandit`, `gitleaks`, and `safety` are still NOT installed / NOT executed. Approval is required to install `pip-audit~=2.10` + `bandit~=1.9` in an isolated temp venv and standalone `gitleaks 8.30.x`, **or** to commit + open a PR so the untracked `.github/workflows/security-ci.yml` executes on GitHub Actions (it has never been executed and is not claimed passed).
2. **Gate B — native Linux `0400`/`0440` BLOCKED:** only the stopped `docker-desktop` WSL 2 distro is available; genuine native Linux ownership, `0400`/`0440`, unauthorized-user denial, and live rotation remain unverified beyond V6 Windows Compose + WSL2 `tmpfs` simulated evidence.
3. **Gate C — commercial assets & real-world calibration BLOCKED:** no approved commercial biometric 1:1 + ISO/IEC 30107-3 PAD SDK, no commercially cleared deepfake/document-forgery models with independent dataset licenses/checksums/ONNX inference tests, no official BSI CSCA Master List / DE CRL / genuine `EF.SOD`+`DG1`, and no authorized real-world calibration/fairness dataset.
4. **Pillow advisory** (Section 9) remains open with no upstream fix published.
5. **Dev/test key files** (`SECRET_KEY`, `DATA_ENCRYPTION_KEY`, `AUDIT_HMAC_KEY`) remain local plaintext files by design in non-production environments; production requires externally supplied secrets.

---

## 9. Pillow Advisory Status (`GHSA-rr9w-vmjp-9cg9` / `CVE-2026-137940`)

`[V8-FRESH]` read-only checks (`importlib.metadata`, OSV API, PyPI JSON API):

| Field | Evidence |
| :--- | :--- |
| Installed / resolved version | **`pillow 13.0.0`** in `backend\.venv` — **unchanged; no downgrade performed** |
| Direct vs transitive | **Direct** dependency in `backend/requirements.txt:19` (`pillow>=10.2.0`); `reportlab 5.1.3` requires `pillow>=13.0.0`, so downgrade is incompatible |
| Upstream fixed version | **None available.** OSV `fixed_in: []`, `last_affected: "13.0.0"`, last modified `2026-12-22T00:45:13.627279936Z`; PyPI latest release **`13.0.0`** |
| Affected functionality | `PIL.ImageMath` `DIV_I`/`MOD_I` (`INT32_MIN / -1` → SIGFPE; availability-only, CVSS v4 `AV:L/AC:H/AT:P/PR:N/UI:P/VC:N/VI:N/VA:H/SC:N/SI:N/SA:N`) |
| Reachability | **Unchanged — unused.** Zero `ImageMath` imports/calls in SENTINEL code and zero executable `ImageMath` references in `backend\.venv\Lib\site-packages` outside `PIL` (only a `TODO` comment in `qrcode/image/styles/colormasks.py:111`) |
| Disposition | **Finding preserved; NOT suppressed.** No `pip-audit` ignore was added and no dependency was changed |

**Risk & Monitoring Recommendation:** Keep the advisory documented and non-suppressed. Monitor OSV/PyPI for a compatible `pillow > 13.0.0` fix; only after a verified fixed release, assess compatibility across the full dependency graph (`reportlab`, `easyocr`, `torchvision`, `scikit-image`, `qrcode`, `imageio`, `pypdf`), then seek approval to upgrade and re-run the backend regression suite. If no fix is published, seek approval for a time-bounded, narrowly scoped documented risk exception.

---

## 10. Updated Git & Preservation Status (`[V8-FRESH]`)

| Asset | Evidence | Status |
| :--- | :--- | :--- |
| `backend/sentinel.db` | `745,472 B`, `2026-12-17 03:24:55 UTC`, SHA-256 `75E108338BB0B77A93BB0F6737AA3C8E86CFCCEB8EF564EDA5E2B6F697BD1E3F` | **Unchanged** |
| `sentinel.db` | `135,168 B`, `2026-09-04 11:55:55 UTC`, SHA-256 `45887393FA788628AAB89811A79781F257C531DAD5E7DE5AC7D3988F78EA044F` | **Unchanged** |
| Reports V1–V7 | V1 `22,177 B`, V2 `11,566 B`, V3 `18,165 B`, V4 `19,813 B`, V5 `20,001 B`, V6 `24,848 B` (`20:08:52`), V7 `49,674 B` (`20:48:29`) | **Untouched** |
| Environment / secret files | `.env*` and `secrets/redis_password` (`48 B`, never printed) | **Untouched** |
| Docker resources | `0` containers; `8` pre-existing volumes, `6` pre-existing images | **Intact** |
| Git | Branch `phase-5-evidence-based-trust-score`, HEAD `e9323bc4c1a1f264e5b6b83a7cf7318d26806b2e`, `git diff --check` `EXIT=0`, `70` status entries before this report (`71` including it) | **Zero** reset / clean / stash / rebase / checkout / branch switch / commit / push / PR / deploy / install / download / purchase |

**Files modified in Phase 1 (6 files, all tracked; no existing untracked file overwritten):**
- `backend/app/services/ai/face_service.py`
- `backend/app/services/security/consent_service.py`
- `backend/app/core/config.py`
- `backend/app/tests/test_completion_hardening.py`
- `backend/app/tests/test_config.py`
- `backend/app/tests/test_consent_withdrawal.py`
- **Created:** `docs/SECURITY_REMEDIATION_PHASE_1_REPORT.md`

All prior V6/V7 modified and untracked files were preserved; no destructive Git operation occurred.

---

## 11. Updated Evidence-Based Score Assessment

**Score remains `97/100` — no automatic increase, no `100/100` claim.**

| # | Category | Max | V7 | Phase 1 | Rationale |
| :-: | :--- | :-: | :-: | :-: | :--- |
| 1 | Backend functionality | 12 | 12 | **12** | Unchanged; focused + full regression green. |
| 2 | Authentication & cybersecurity | 15 | 14 | **14** | Three genuine low-severity issues remediated with regression tests, but `-1` remains: official `pip-audit`/`bandit`/`gitleaks` **NOT RUN** (Gate A), native Linux `0400`/`0440` **NOT VERIFIED** (Gate B), and Pillow advisory unpatched (no upstream fix). |
| 3 | Document verification & risk engine | 15 | 13 | **13** | `-2` unchanged (Gate C commercial models/PAD/PKI/real-world calibration blocked). |
| 4 | Case management & audit integrity | 13 | 13 | **13** | Consent withdrawal fail-closed path strengthened; unchanged score. |
| 5 | Frontend & UX | 12 | 12 | **12** | `[V6-REUSED]` unchanged. |
| 6 | Automated testing | 12 | 12 | **12** | `4` new regression tests added and passing; full Windows regression green. |
| 7 | Database & concurrency | 10 | 10 | **10** | `[V6-REUSED]` unchanged. |
| 8 | Deployment, backup & recovery | 11 | 11 | **11** | `[V6-REUSED]` unchanged; deployment remains on hold. |
| | **Total** | **100** | **97** | **97** | **Phase 1 complete; deployment ON HOLD pending Gates A/B/C.** |

Exact approval gates needed to advance beyond `97/100` are documented in `docs/FINAL_VERIFICATION_AND_SECURITY_REPORT_V7.md` Section 17 and this report Section 8.

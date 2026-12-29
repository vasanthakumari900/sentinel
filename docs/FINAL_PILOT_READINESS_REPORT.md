# SENTINEL ID — Final Pilot Readiness Report (Area 6)

**Date:** `2026-12-29`  
**Pilot Classification:** **`READY AFTER APPROVAL`** *(no real participant pilot started)*

---

## 1. End-to-End Pilot Workflow (12 Steps)
1. Customer registration (`/register`, password policy `12–72` bytes, direct redirect to `/login?registered=1`, zero OTP on signup).
2. Email OTP login (`/login` inline 6-digit challenge; attempt limits, expiry, resend cooldown, single-use).
3. Secure document upload (`/screening/new`, magic-byte/size/extension validation, SHA-256 original hash).
4. Non-destructive preprocessing (boundary detection, perspective warp, deskew, quality assessment).
5. OCR extraction (EasyOCR / PyPDF / PyMuPDF; 6 document categories + 14-field marksheet extractor).
6. Conservative classification (`SUPPORTED` / `NON_ID_UNSUPPORTED` / `AMBIGUOUS` / `UNKNOWN`).
7. AI forensic analysis (`ELA`, `Copy-Move Geometry`, `Noise Floor`, `Resampling FFT`, `EXIF Metadata`, provenance hashes).
8. Evidence correlation (grouped non-double-counting `independent_signal_group` summaries).
9. Evidence-based trust scoring (Legacy V9 + Phase C non-probabilistic technical scores, missing = `NOT_AVAILABLE`).
10. Investigator review (`/screening/[caseId]` dossier, forensic overlays, missing-evidence list, rationale).
11. Verification officer decision (`PASS` / `REVIEW` / `FAIL` human adjudication; dual-control for high-impact `FAIL` overrides).
12. HMAC-SHA256 audit logging & report generation.

## 2. Companion Operational Package
See [PHASE_9_PILOT_READINESS_PACKAGE.md](./PHASE_9_PILOT_READINESS_PACKAGE.md) for the pilot deployment checklist, participant consent procedure, data-handling policy, 15 test scenarios, evaluation methodology, reviewer operating instructions, incident-response procedure, and blank evaluation report template.

## 3. Participant Onboarding & Rollback Procedure
- **Onboarding:** Written informed consent → invite-only account provisioning (`ALLOW_PUBLIC_REGISTRATION=false`) → MFA/OTP verification → orientation covering advisory-only nature of automated scores → redacted document upload guidance (mask middle 8 Aadhaar digits).
- **Rollback Procedure:**
  1. Freeze new uploads (`maintenance mode` / reverse-proxy `503` on `POST /api/v1/screening/*`).
  2. Preserve logs, audit records, and evidence untouched for incident analysis.
  3. Roll back container image tag / Git commit to prior verified baseline (`c024cea`).
  4. Verify `/health/ready`, DB schema version (`alembic_version`), and read-only access before reopening.
  5. Notify Pilot Owner and affected participants if any outage or privacy issue occurred.

## 4. Approval Gates Required Before Starting Real Pilot
1. Institutional sponsor approval & named pilot owner.
2. Owner-consented participant pool (`10–25` volunteers) with logged consent.
3. Isolated Linux staging host (`PostgreSQL 16` + `Redis 7` + `HTTPS`).
4. External security scanners (`pip-audit`, `bandit`, `gitleaks`, `trivy`) & remote CI pass.
5. Legal counsel review (DPDP Act 2023, Aadhaar Act, CERT-In).

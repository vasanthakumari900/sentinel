# SENTINEL ID — Phase 9 Controlled Pilot Readiness Package

**Status:** **`READY AFTER APPROVAL`** *(pilot NOT initiated; requires institutional approval, owner-consented samples, Linux/PG16/Redis staging host, and legal review)*

---

## 1. Pilot Deployment Checklist
- [ ] Dedicated isolated staging environment (`PostgreSQL 16`, `Redis 7`, HTTPS reverse proxy, `COOKIE_SECURE=true`, `ENVIRONMENT=production`, `ALLOW_PUBLIC_REGISTRATION=false`).
- [ ] Fresh secret generation (`SECRET_KEY`, `DATA_ENCRYPTION_KEY`, `AUDIT_HMAC_KEY`, `POSTGRES_PASSWORD`, `redis_password` file with POSIX `0400`).
- [ ] External security scanners executed (`pip-audit`, `bandit`, `gitleaks`, `trivy`) and GitHub Actions `security-ci.yml` passing on remote branch.
- [ ] Qualified Indian legal counsel sign-off on DPDP Act 2023 notice, Aadhaar masking/storage restrictions, and CERT-In 6-hour incident reporting.
- [ ] Named pilot owner, incident-response contact, and scheduled backup/purge verification completed.

## 2. Participant Consent Procedure
1. Present plain-language informed consent notice covering purpose, document types, local-only processing (zero external AI/OCR APIs), retention window, and withdrawal rights.
2. Require explicit logged consent (`consent_confirmed=true`) **before** any upload.
3. Keep selfie/biometric capture strictly **opt-in and disabled by default** during document-only pilot runs.
4. Provide redacted copies where possible (mask middle 8 digits of Aadhaar).
5. Honor withdrawal requests by revoking consent, purging derived files, and logging the withdrawal event in the HMAC-chained audit log.

## 3. Data-Handling & Minimization Policy
- Collect only the minimum documents required (`MARKSHEET` primary; redacted `PAN`/`DL`/`PASSPORT`/`EPIC`/`AADHAAR` only if legally approved).
- Store all files encrypted at rest (`AES-256-GCM`) with SHA-256 provenance digests.
- Prohibit raw PII in logs, screenshots, evaluation reports, and chat transcripts (use `backend/evaluation/genuine_evaluation.py` zero-PII outputs).
- Retention target: `14–30 days` post-pilot with verified deletion across primary DB, evidence storage, derived previews, and rotating backups.

## 4. Pilot Test Scenarios (`15` Core Scenarios)
1. Valid supported identity document (clear image).
2. Unsupported academic marksheet (`NON_ID_UNSUPPORTED`, 14-field extraction & arithmetic check).
3. Blurred scan (`POOR_BLURRY` detection).
4. Cropped / low-resolution capture (`LOW_RESOLUTION` detection).
5. Rotated `5°` scan (`deskew_applied=true`).
6. Glare / overexposed capture (`OVEREXPOSED_GLARE`).
7. Multipage PDF (`2+` pages, bounded extraction).
8. Invalid document-number format (syntactic penalty, not fake authenticity).
9. Ambiguous mixed-keyword text (`classification_state=AMBIGUOUS`, `requires_review=true`).
10. Missing/blank OCR output (`0.0` score, no fabricated data).
11. Duplicate evidence upload (anti-inflation check).
12. Spoofed executable / invalid format (`HTTP 400`).
13. Unauthorized access without valid token / wrong role (`HTTP 401`/`403`).
14. Empty upload (`HTTP 400`).
15. Repeat determinism (identical scores on repeated identical input).

## 5. Evaluation Methodology
- Evaluate **genuine consented samples separately** from synthetic benchmarks via `backend/evaluation/genuine_evaluation.py`.
- Track separate metrics for: classification accuracy/precision/recall, per-field OCR accuracy, quality detection (FPR/FNR), duplicate detection, manual-review rate, p50/p95 processing latency, error rate, and security/privacy incident count (`target = 0`).
- **Never** treat format validity, clean ELA, unsigned QR payloads, or MRZ mod-10 checksums as cryptographic issuer verification.

## 6. Reviewer Instructions (Human-in-the-Loop)
1. Open the case dossier (`/screening/[caseId]`) and review:
   - Evidence summary & SHA-256 original file integrity.
   - Classification state (`SUPPORTED` / `NON_ID_UNSUPPORTED` / `AMBIGUOUS` / `UNKNOWN`).
   - Extracted OCR fields & arithmetic verification (`MATCH` / `MISMATCH` / `NOT_AVAILABLE`).
   - Forensic diagnostic indicators (`ELA`, `Copy-Move Geometry`, `Noise Floor`, `Metadata`) — note which are `INFORMATIONAL`, `INCONCLUSIVE`, or `SUSPICIOUS`.
   - Evidence-based trust score, coverage %, and missing evidence items.
2. Treat all automated scores as **advisory technical signals** — never as sole legal determinations.
3. Record explicit rationale and evidence references for any `PASS`, `REVIEW`, or `FAIL` human adjudication; dual-control review applies to high-impact `FAIL` overrides.

## 7. Incident-Response Procedure
- **Severity 1 (Suspected PII exposure / unauthorized access / audit-chain break):**
  1. Immediately disable affected accounts/sessions and revoke tokens.
  2. Preserve forensic evidence and audit records untouched (do **not** rewrite history).
  3. Escalate to Pilot Owner + Security Lead; evaluate CERT-In 6-hour and DPB breach notification duties.
  4. Root-cause fix, verify in staging, and log closure report.
- **Severity 2 (Service outage / Redis or DB failure):**
  1. Confirm readiness endpoint (`/health/ready`), preserve fail-closed behavior (`RATE_LIMIT_FAIL_CLOSED=true`), investigate logs (redacted), restart service, and verify backup/recovery status.

## 8. Pilot Evaluation Report Template *(Blank — Zero Fabricated Data)*
```text
Pilot Window: [START] to [END]
Host Environment: [Linux / PG16 / Redis / HTTPS]
Participants (consented): [COUNT]
Samples Evaluated (genuine): [COUNT] (synthetic reported separately)
Classification Accuracy: [N/A until measured]
Per-Field OCR Accuracy: [N/A until measured]
Quality Detection FPR / FNR: [N/A until measured]
Manual Review Rate: [N/A until measured]
Processing Latency (p50 / p95): [N/A until measured]
Security / Privacy Incidents: [COUNT]
Post-Pilot Purge Verified (DB + Storage + Backups): [YES/NO + DATE]
Recommendation: [GO / NO-GO / ITERATE]
```

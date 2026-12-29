# SENTINEL ID — Staff Demonstration Guide

## 1. Local Application URLs
- **Login:** `http://localhost:3000/login`
- **Registration:** `http://localhost:3000/register`
- **Dashboard (after login):** `http://localhost:3000/dashboard`
- **Backend Health:** `http://127.0.0.1:8000/health/ready`

## 2. Startup Commands *(only if servers are stopped)*
- **Frontend (`:3000`):** `npm run build` then `npm start` inside `frontend/` (with `BACKEND_INTERNAL_URL=http://127.0.0.1:8000`).
- **Backend (`:8000`):** `uvicorn app.main:app --host 127.0.0.1 --port 8000` inside `backend/` (pointing `DATABASE_URL` to the isolated `demo_sentinel.db` and configuring Gmail SMTP env vars for live OTP delivery).

## 3. Recommended 8-Minute Staff Demonstration Sequence
1. **Landing & Auth (`/` → `/register` → `/login`):** Show AURELION Midnight Security UI, zero role selection on public login, password strength policy (`12–72` bytes), direct redirect to `/login?registered=1`, and inline 6-digit **email OTP** verification.
2. **Dashboard (`/dashboard`):** Highlight real database-backed KPIs (total cases, review queue, risk/trust summaries — zero fabricated statistics).
3. **New Screening (`/screening/new`):** Upload one of the watermarked **`DEMONSTRATION DATA — TEST / NOT VALID`** samples (`01_educational_marksheet_DEMO.pdf`, `02_pan_style_DEMO.png`, or `05_altered_region_DEMO.jpg`) and watch live backend stage polling (`STAGE` + `ELAPSED`).
4. **Screening Dossier (`/screening/[caseId]`):**
   - Point out the **`FINAL ASSESSMENT SUMMARY`** card (`DOCUMENT TYPE`, `COMPLETED`, `CHECKS PASSED`, `FAILED`, `UNAVAILABLE`, `OFFICIAL ISSUER: UNVERIFIED`, recommended next action).
   - Expand **`Document Integrity`** → explain `CHECKS PASSED` means local SHA-256 preservation & executed local checks (6 checks listed), **never** official authenticity.
   - Expand **`Identity Consistency`** → show `Educational Marksheet Internal Consistency: MATCH` (`6/6` core fields, `Arithmetic: MATCH`, `Trusted ref check: NOT_APPLICABLE`, `0.0/15` points earned honestly without a trusted external record).
   - Expand **`Image Forensics`** → explain `ELA`, `METADATA` (missing EXIF ≠ fraud), `RESAMPLING_FFT`, and `COPY_MOVE_ORB` (uncalibrated diagnostic weight `0.0`).
   - Show **`External Authoritative Verification: UNVERIFIED (0.0/20)`** explaining zero simulated government APIs.
5. **Supporting Modules:** Visit `/verify` (integrity hash check), `/forensics` (ELA heatmaps), `/analytics`, `/ledger` (HMAC chain status), and `/settings`.
6. **Sign Out:** Confirm protected routes redirect cleanly back to `/login`.

## 4. Known Limitations to Disclose Honestly
- No live government/education-board API verification or ICAO CSCA Master Lists/CRLs active.
- No certified ISO/IEC 30107-3 biometric PAD/liveness SDK integrated.
- Digital white-background scans trigger `OVEREXPOSED_GLARE` pending real-photo calibration.
- Tesseract binary is not installed on Windows host (EasyOCR handles raster images; PyPDF/PyMuPDF handle PDFs).

## 5. Troubleshooting
- **OTP email not received:** Verify Gmail SMTP env vars in backend terminal (`GET /api/v1/settings/smtp-readiness?probe=true` as admin) and check spam folder.
- **CPU OCR takes 30–60s on raster images:** Normal on CPU-only laptops; wait for the live stage indicator to advance.
- **HTTP 401 after idle period:** Session expired; sign in again with email OTP.

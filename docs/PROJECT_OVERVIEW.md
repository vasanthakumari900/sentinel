# SENTINEL ID — Project Overview

**Problem Statement:** Ministry of Home Affairs — `SIH26188` (*AI-Based Fake Identity & Document Screening System*)  
**Visual Theme:** AURELION — Midnight Security  
**Classification:** **`STAFF DEMONSTRATION READY`** *(academic demonstration; not certified for live government identity verification)*

## 1. Problem & Objectives
Manual identity and academic document screening is slow, error-prone, and difficult to audit. SENTINEL ID provides an **evidence-based, explainable, fail-closed screening platform** that assists human reviewers by combining preprocessing, OCR, conservative classification, heuristic image forensics, internal integrity/consistency checks, and immutable audit trails — without fabricating government API verification or declaring authenticity from heuristics alone.

## 2. Architecture & Technology Stack
- **Frontend:** Next.js `16.5.1` (App Router, Turbopack), React `19`, TypeScript, Tailwind CSS (AURELION theme), inline SVG asset library.
- **Backend:** FastAPI (Python), SQLAlchemy (async), Alembic (`0001`–`0007`), SQLite (local demo) / PostgreSQL 16 (production target), Redis 7 (distributed rate-limiting target).
- **AI & Forensic Pipeline:** OpenCV (boundary detection, perspective transform, Hough deskew, quality, ELA, ORB copy-move clustering, noise variance, high-pass FFT resampling), PyPDF / PyMuPDF / EasyOCR, QR/barcode & MRZ mod-10 syntax validation, Pillow EXIF metadata analysis.
- **Security & Compliance Controls:** JWT + refresh-token rotation, email 6-digit OTP login, optional TOTP MFA, 4-role RBAC (`ADMINISTRATOR`, `INVESTIGATOR`, `VERIFICATION_OFFICER`, `CUSTOMER`), AES-256-GCM field/file encryption with key rotation, CSRF protection, rate limiting, PII redaction, HMAC-SHA256 hash-chained audit logs, biometric consent withdrawal, retention & legal holds.

## 3. Major Features
1. Public customer registration (`/register`) + inline 6-digit email OTP verification (`/login`).
2. Multi-step document upload & live-polled screening pipeline (`/screening/new`).
3. Interactive Screening Dossier (`/screening/[caseId]`) with `FINAL ASSESSMENT SUMMARY`, separated 6-check `Document Integrity` (`CHECKS PASSED`), `Identity Consistency` (incl. educational marksheet internal consistency), `Image Forensics` diagnostics & limitations, fail-closed `External Authoritative Verification` (`UNVERIFIED`), and human adjudication (`DecisionPanel`).
4. Case history, integrity hash verifier (`/verify`), AI forensics hub (`/forensics`), analytics (`/analytics`), HMAC integrity ledger (`/ledger`), audit logs (`/audit`), and settings (`/settings`).

## 4. Honest Limitations
- Official issuer APIs (UIDAI, NSDL/PAN, Passport CSCA/CRLs, Parivahan, ECI, DigiLocker/Universities) are **adapter-ready only** (fail-closed `UNVERIFIED`).
- Biometric PAD/liveness is **integration-ready only** (no certified ISO/IEC 30107-3 SDK).
- Genuine owner-consented real-world accuracy benchmarking remains **`BLOCKED_NO_CONSENTED_SAMPLES`**.

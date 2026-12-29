# SENTINEL ID — System Architecture

## 1. End-to-End Screening Pipeline
```text
Document Upload (/screening/new)
  → File Validation (size, extension, magic bytes, SHA-256)
  → Encrypted Evidence Storage (AES-256-GCM; original bytes never mutated)
  → Non-Destructive Preprocessing (boundary detection, perspective warp, deskew, quality)
  → OCR Extraction (PyPDF / PyMuPDF for native PDFs; EasyOCR for raster images)
  → Conservative Classification (6 categories + EDUCATIONAL_MARKSHEET + AMBIGUOUS/UNKNOWN)
  → Field Normalization & Confidence (non-destructive; OCR_FAILED vs MISSING_NOT_FOUND)
  → Document Integrity (original SHA-256 + 6-check breakdown)
  → Identity Consistency (MRZ/cross-doc + educational marksheet internal consistency)
  → Image Forensics (ELA, noise, ORB geometric clustering, FFT resampling, EXIF metadata)
  → External Authoritative Verification (fail-closed UNVERIFIED when unconfigured)
  → Evidence-Based Trust Assessment (Phase C, provisional weights = 1.00) & Phase B DecisionEngine
  → Immutable Screening Dossier + HMAC-SHA256 Audit Chain
```

## 2. Frontend Routes (`frontend/src/app/`)
- Public / Auth: `/`, `/login`, `/login/verify`, `/register`, `/forgot-password`, `/reset-password`.
- Authenticated: `/dashboard`, `/screening/new`, `/screening/[caseId]`, `/history`, `/verify`, `/forensics`, `/analytics`, `/ledger`, `/audit`, `/settings`.
- Next.js middleware emits nonce-based `Content-Security-Policy`, `HSTS`, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy`, and `Permissions-Policy`, and proxies `/api/v1/*` to FastAPI.

## 3. Backend API Routers (`backend/app/api/v1/`)
`auth`, `users`, `cases`, `documents`, `screening`, `decisions`, `trust_assessments`, `consent`, `risk_overrides`, `reports`, `audit`, `blockchain`, `analytics`, `retention`, `security`, `settings`.

## 4. AI & Security Services
- `backend/app/services/ai/`: `document_preprocessor`, `document_classifier`, `ocr_service`, `image_forensics`, `qr_service`, `mrz_service`, `cross_document_service`, `face_service`, `synthetic_media_service`, `risk_engine`, `decision_engine`, `evidence_trust_engine`, `integration_interfaces`, `official_provider_adapters`, `pad_interface`.
- `backend/app/services/security/`: `audit_service`, `consent_service`, `customer_account_service`, `decision_service`, `email_otp_service`, `email_service`, `file_validator`, `icao_passive_auth`, `icao_trust_loader`, `key_rotation_service`, `password_reset_service`, `path_safety`, `pii_redactor`, `retention_service`, `risk_override_service`, `trust_assessment_service`.

## 5. Authentication & Data Protection
- Registration (`/register`): bcrypt password hash (`12–72` bytes), redirects directly to `/login?registered=1`, zero OTP on signup.
- Login (`/login`): password verification → inline 6-digit email OTP challenge (expiry, attempt limits, single-use, resend cooldown) → JWT HttpOnly cookies + optional TOTP MFA for privileged roles.
- Data at rest: AES-256-GCM encryption with versioned key rotation; HMAC-SHA256 chained audit logs; PII redaction preserving prose (`Identity Consistency`).

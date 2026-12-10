# SENTINEL ID

> **Intelligence for a Safer Tomorrow**  
> **Problem Statement:** SIH26188 | **Organization:** Ministry of Home Affairs | **Domain:** Blockchain & Cybersecurity | **Event:** Smart India Hackathon 2026

---

## 1. Project Overview

**SENTINEL ID** is a production-grade, AI-powered fake identity and document screening web platform built for high-assurance border control, law enforcement investigations, and official document verification. The platform performs multi-layered forensic inspection on uploaded identity documents (Aadhaar, PAN, Passport, Driving Licence, National IDs, and live biometric captures) and aggregates deterministic evidence into an explainable **Identity Trust Score (0 to 100)** and categorical **Risk Level**.

### Critical Non-Negotiable Rule: Zero Mock Data
Every score, extracted text snippet, and forensic highlight displayed by SENTINEL ID originates from actual mathematical and algorithmic execution on the uploaded files. If a specialized external neural weight or government database integration is unconfigured, the system explicitly reports `FEATURE NOT CONFIGURED` or `INCONCLUSIVE` with configuration instructions instead of fabricating results.

---

## 2. Core Forensic & AI Capabilities

1. **Document Preprocessing & Boundary Detection:**
   - Binary magic-byte header validation (JPEG, PNG, WEBP, PDF).
   - High-resolution rendering and embedded image extraction from PDF streams.
   - Laplacian blur variance detection, contrast analysis, and noise floor estimation.
2. **Deep Neural OCR & Structured Field Extraction:**
   - Deep OCR engine powered by EasyOCR and PyMuPDF text stream extraction.
   - Document-aware pattern tokenizers extracting: Name, DOB, Document Number (PAN, Aadhaar, Passport, DL), Gender, Dates.
3. **Multi-Layer Image Forensics:**
   - **Error Level Analysis (ELA):** Recompression at 90% JPEG quality to highlight digital splicing, altered text regions, and photo tampering.
   - **Noise Inconsistency Analysis:** 32×32 grid variance evaluation revealing disparate background camera noise floors.
   - **Copy-Move Forgery Detection:** ORB feature keypoint matching detecting cloned signatures, duplicated stamps, or replicated digits.
   - **Suspicious Region Visualization:** Interactive zoom/pan image viewer with ELA heatmap opacity overlays.
4. **Biometric Facial Consistency:**
   - Face detection and normalization via OpenCV cascades.
   - Structural HOG and luminance gradient face embedding generation.
   - Cosine similarity comparison between document photograph and live selfie capture.
5. **Synthetic Media & Deepfake Analysis:**
   - 2D Fast Fourier Transform (FFT) azimuthal power spectrum analysis detecting periodic high-frequency GAN / diffusion checkerboard artifacts.
6. **QR Code & Barcode Cross-Validation:**
   - Real-time decoding of QR codes and 2D barcodes.
   - Cross-consistency checks against extracted OCR text fields.
7. **ICAO Doc 9303 MRZ Validation:**
   - Parses Machine Readable Zones (TD1, TD2, TD3 format).
   - Modulus-10 checksum validation with ICAO weights `[7, 3, 1]`.
8. **Cross-Document Intelligence:**
   - Multi-document comparison (e.g. Passport + PAN) with Indian naming convention token normalization (handling initials e.g. "THARUN B S" vs "Tharun B.S.").
9. **Cryptographic Blockchain Integrity Ledger:**
   - Generates SHA-256 fingerprint for every uploaded evidence file.
   - Immutably records document hashes into a blockchain-backed ledger with block numbers and transaction hashes.
   - Dedicated **Verify Previously Screened Document** tool for instant tamper detection.
10. **Official PDF Screening Dossier:**
    - ReportLab PDF generator exporting official dossiers with SIH26188 branding, timeline, forensic breakdown, and statutory disclaimers.

---

## 3. Technology Stack

- **Frontend:** Next.js 14, React 18, TypeScript, Tailwind CSS, Lucide Icons.
- **Backend:** Python 3.11+, FastAPI, Pydantic v2, SQLAlchemy 2.0 (asyncio).
- **Database:** PostgreSQL (with automatic asynchronous SQLite fallback for zero-config local runs).
- **Computer Vision & AI:** OpenCV, EasyOCR, PyTorch, PyMuPDF, PyPDF, ReportLab.
- **Security:** Bcrypt password hashing, PyJWT, RBAC authorization, SHA-256 hashing.
- **DevOps:** Docker, Docker Compose.

---

## 4. System Architecture

```
                                 ┌───────────────────────────────────────────────┐
                                 │       SENTINEL ID Next.js 14 Frontend         │
                                 │     (Tailwind CSS, Lucide, Cyber Theme)       │
                                 └───────────────────────┬───────────────────────┘
                                                         │ REST API / SSE
                                                         ▼
                                 ┌───────────────────────────────────────────────┐
                                 │           FastAPI Modular Backend             │
                                 │     (Python 3.14, Pydantic v2, SQLAlchemy)    │
                                 └───────┬───────────────────────────────┬───────┘
                                         │                               │
                 ┌───────────────────────┴─────────┐         ┌───────────┴───────────────────────┐
                 ▼                                 ▼         ▼                                   ▼
┌─────────────────────────────────┐   ┌──────────────────────────────┐   ┌───────────────────────────────┐
│     Relational Database         │   │   Secure Storage Engine      │   │   Blockchain Integrity        │
│ PostgreSQL / SQLite (asyncpg)   │   │ Original Evidence Retention  │   │ SHA-256 Ledger & EVM Adapter  │
│ Users, Cases, Documents, Audits │   │ Isolated Derived Forensics   │   │ Tamper-Evident Verification   │
└─────────────────────────────────┘   └──────────────────────────────┘   └───────────────────────────────┘
                                                   │
                                                   ▼
                                 ┌───────────────────────────────────────────────┐
                                 │         AI & Forensic Engine Pipeline         │
                                 ├───────────────────────────────────────────────┤
                                 │ 1. Document Preprocessing (EXIF, Blur, Noise) │
                                 │ 2. OCR & Field Extractor (EasyOCR/PyMuPDF)    │
                                 │ 3. Document Classifier (Heuristic/Structure)  │
                                 │ 4. Tampering Forensics (ELA, Noise, Copy-Move)│
                                 │ 5. Face Detection & Similarity (CV2/DNN/HOG)  │
                                 │ 6. Synthetic Face Analysis (FFT Spectrum)     │
                                 │ 7. QR / Barcode Decoding & Cross-Validation   │
                                 │ 8. MRZ Checksum Parser (ICAO Doc 9303 TD1-3)  │
                                 │ 9. Cross-Document Identity Reconciler         │
                                 │ 10. Transparent Risk Aggregation (0-100 Score)│
                                 └───────────────────────────────────────────────┘
```

---

## 5. Quick Start Installation

### Prerequisites
- Python 3.10+
- Node.js 18+ and npm
- (Optional) Docker and Docker Compose

### 1. Backend Setup
```bash
# Clone repository
cd sentinel

# Install backend dependencies
pip install -r backend/requirements.txt

# Seed default demo roles (Admin, Investigator, Verifier)
python backend/seed.py

# Launch FastAPI backend
uvicorn backend.app.main:app --host 0.0.0.0 --port 8000 --reload
```
The backend API and Swagger UI will be live at `http://localhost:8000/docs`.

### 2. Frontend Setup
```bash
# In a new terminal:
cd sentinel/frontend

# Install dependencies
npm install

# Start Next.js development server
npm run dev
```
The application will be accessible at `http://localhost:3000`.

---

## 6. Bootstrapping Accounts & Role Security

For local evaluation, run `python backend/seed.py` (optionally setting `SEED_ADMIN_EMAIL` / `SEED_ADMIN_PASSWORD` in your environment). If passwords are not provided via environment variables, `seed.py` generates strong one-time credentials at initialization and flags them for rotation (`must_change_password=True`).

| Role | Default Email | Permissions |
|---|---|---|
| **Administrator** | `admin@sentinel.gov.in` | Full Access, Audit Logs & HMAC Verification, Settings, User Management |
| **Investigator** | `investigator@sentinel.gov.in` | Create Owned Cases, Upload Encrypted Evidence, Run Forensics, Export Dossiers |
| **Verification Officer** | `officer@sentinel.gov.in` | View Assigned Screenings (Read-Only), Verify Hashes, Inspect Reports |

*All operators can enroll RFC 6238 TOTP Multi-Factor Authentication (AAL2) and rotate passwords from `/settings`.*

---

## 7. Running Backend Unit Tests

A comprehensive test suite validates authentication, ELA execution, noise variance, ICAO MRZ checksums, and risk aggregation bounds:
```bash
python -m pytest backend/app/tests -v
```

---

## 8. Docker Deployment & Security Operations

To launch the full stack (PostgreSQL + FastAPI + Next.js) in containerized mode (ensure `.env` defines independent `SECRET_KEY`, `DATA_ENCRYPTION_KEY`, and `AUDIT_HMAC_KEY`):
```bash
docker compose up --build
```

For production key separation, backup/recovery procedures, retention scheduler coordination, and cryptographic-erasure guidance, see [SECURITY_ARCHITECTURE_OPERATIONS.md](docs/SECURITY_ARCHITECTURE_OPERATIONS.md).

---

## 9. Statutory Disclaimer

SENTINEL ID provides algorithmic risk intelligence designed to support human investigators and officers. All scores, classifications, and ELA heatmaps are automated assessments. This system does not constitute an official government certification or legal determination of authenticity.

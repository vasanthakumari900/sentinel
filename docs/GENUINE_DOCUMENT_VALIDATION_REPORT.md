# SENTINEL ID — Genuine Document Validation Report (Area 1)

**Date:** `2026-12-29`  
**Branch:** `phase-5-evidence-based-trust-score`  
**Baseline HEAD:** `c024cea48ea6a037847b0d20c87a19fd75c70066`  
**Genuine Validation Status:** **`BLOCKED_NO_CONSENTED_SAMPLES`**

---

## 1. Strict Separation: Synthetic vs Genuine Performance
- **Genuine owner-consented samples evaluated:** **`0`** *(no personal folders searched; zero real-world accuracy claimed or fabricated)*
- **Blocked categories (`6`):** `MARKSHEET`, `AADHAAR` (masked preferred), `PAN`, `PASSPORT`, `DRIVING_LICENCE`, `EPIC` (Voter ID).

| Metric | Synthetic Benchmark *(Executed)* | Genuine Documents |
| :--- | :--- | :---: |
| **Document classification accuracy** | `100.0%` (`14/14` deterministic text benchmark) | *Not measured (`BLOCKED_NO_CONSENTED_SAMPLES`)* |
| **Document number accuracy** | `100.0%` (`14/14` synthetic texts) | *Not measured* |
| **DOB accuracy** | `100.0%` (`14/14` synthetic texts) | *Not measured* |
| **Name accuracy** | `92.9%` (`13/14` synthetic texts; miss = generic invoice text) | *Not measured* |
| **Marksheet academic metadata precision** | `100.0%` (`2/2` marksheets, `0/12` non-marksheets) | *Not measured* |
| **MRZ detection (TD1/TD2/TD3 syntax)** | `100.0%` (`1/1` passport+MRZ, `0/13` others) | *Not measured* |
| **Field CER / precision / recall** | Unit-verified in `test_area1_to_7_completion.py` | *Not measured* |
| **Real-world photographed/scanned OCR** | *Not applicable* | *Not measured* |

## 2. Six-Category Pipeline Capabilities (Verified in Code)
1. **Academic Marksheets (`NON_ID_UNSUPPORTED`):** Isolated from ID categories; 14-field extractor (`name`, `register_number`, `university_name`, `college_name`, `degree_course`, `semester`, `exam_month_year`, subject codes/names/marks/max marks, total marks, result, grade/CGPA/SGPA), `total_arithmetic_check` (`MATCH`/`MISMATCH`/`NOT_AVAILABLE`), `duplicate_subject_codes` detection, `authenticity_verified: false`.
2. **Aadhaar (`NATIONAL_ID_AADHAAR`):** Pattern extraction, masking/redaction regex, unsigned QR XML consistency check. *(No UIDAI API / Secure QR public-key verification.)*
3. **PAN (`TAX_IDENTITY_PAN`):** `[A-Z]{5}[0-9]{4}[A-Z]` structure & syntax validation. *(No NSDL/Income Tax API.)*
4. **Passport (`PASSPORT`):** Context-guarded passport number, TD1/TD2/TD3 MRZ parsing & mod-10 syntax check, ICAO PA interface ready. *(No bundled CSCA Master Lists/CRLs.)*
5. **Driving Licence (`DRIVING_LICENCE`):** `[A-Z]{2}\d{2}(19|20)\d{2}\d{7}` + labeled fallback extraction & syntax check. *(No Parivahan API.)*
6. **Voter ID / EPIC (`OTHER_SUPPORTED_ID`):** `[A-Z]{3}[0-9]{7}` & legacy format extraction & syntax check. *(No ECI API.)*

## 3. Preprocessing & Quality Controls (`document_preprocessor.py`)
- Multi-pass quadrilateral boundary detection, 4-point perspective warp (bounded resolution), Hough-line + `minAreaRect` deskew (`±35°`), blur (`Laplacian < 100`), glare (`gray >= 245` ratio `> 0.15`), underexposure (`brightness < 45`), contrast/blank detection, low-resolution (`< 400px` short edge), bounded multipage PDF loading.
- **Confirmed calibration finding:** Digital white-background synthetic cards exceed `overexposed_ratio > 0.15` (`OVEREXPOSED_GLARE`). Calibrating bright-paper vs specular-glare hotspots requires genuine photographed samples.
- **Host note:** Tesseract binary is absent on Windows host; raster OCR uses EasyOCR and native PDFs use PyPDF/PyMuPDF.

## 4. Privacy-Preserving Evaluation Framework (`backend/evaluation/genuine_evaluation.py`)
- Enforces `consent_confirmed=True` **and** non-identifying `consent_ref` for genuine samples (`PermissionError`/`ValueError` otherwise).
- Computes `purge_due_at()` from `retention_days` (`1–365`).
- Emits zero raw PII: field presence booleans, exact-match flags, local `compute_cer()` float, field-presence precision/recall, per-category metrics, binary classification confusion matrix/FPR/FNR, SHA-256 12-char prefix, and latency stats.
- Strictly separates `synthetic` and `genuine` reports (`BLOCKED_NO_CONSENTED_SAMPLES` when genuine count is `0`).

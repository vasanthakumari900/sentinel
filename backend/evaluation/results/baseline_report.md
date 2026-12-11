# SENTINEL ID — Phase 3 Controlled Baseline Evaluation Report

- **Generated (UTC):** `2026-12-11T15:21:57.892719+00:00`
- **Generator Seed:** `42`
- **Manifest Path:** `backend/evaluation/datasets/manifest.json`
- **Generated Binary Files Committed:** `False`

## 1. Classification & Detection Summary

| Module / Metric Target | Samples (+ / -) | TP | TN | FP | FN | Accuracy | Precision | Recall | F1 | FPR | FNR | Mean Time |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| OCR Valid ID Pattern (Text PDFs) | 36 (24+ / 12-) | 24 | 12 | 0 | 0 | 100.0% | 100.0% | 100.0% | 100.0% | 0.0% | 0.0% | 6.324 ms |
| QR Presence Detection | 40 (30+ / 10-) | 25 | 10 | 0 | 5 | 87.5% | 100.0% | 83.33% | 90.91% | 0.0% | 16.67% | 47.402 ms |
| QR Tamper / Mismatch Detection | 40 (15+ / 25-) | 10 | 25 | 0 | 5 | 87.5% | 100.0% | 66.67% | 80.0% | 0.0% | 33.33% | 47.402 ms |
| MRZ Checksum Tamper (TD1+TD2+TD3) | 60 (30+ / 30-) | 30 | 30 | 0 | 0 | 100.0% | 100.0% | 100.0% | 100.0% | 0.0% | 0.0% | 0.015 ms |
| ELA Tampering (Any Anomaly) | 50 (25+ / 25-) | 25 | 25 | 0 | 0 | 100.0% | 100.0% | 100.0% | 100.0% | 0.0% | 0.0% | 28.611 ms |
| ELA Tampering (Strict Indicator) | 50 (25+ / 25-) | 25 | 25 | 0 | 0 | 100.0% | 100.0% | 100.0% | 100.0% | 0.0% | 0.0% | 28.611 ms |
| Noise Inconsistency (Mod/High) | 40 (20+ / 20-) | 0 | 20 | 0 | 20 | 50.0% | None% | 0.0% | None% | 0.0% | 100.0% | 6.501 ms |
| Noise Inconsistency (High Only) | 40 (20+ / 20-) | 0 | 20 | 0 | 20 | 50.0% | None% | 0.0% | None% | 0.0% | 100.0% | 6.501 ms |
| ORB Copy-Move Forgery | 40 (20+ / 20-) | 20 | 0 | 20 | 0 | 50.0% | 50.0% | 100.0% | 66.67% | 100.0% | 0.0% | 14.766 ms |
| Cross-Document Contradiction | 40 (20+ / 20-) | 20 | 16 | 4 | 0 | 90.0% | 83.33% | 100.0% | 90.91% | 20.0% | 0.0% | 0.082 ms |
| Risk Engine (Suspicious < 60) | 40 (20+ / 20-) | 10 | 20 | 0 | 10 | 75.0% | 100.0% | 50.0% | 66.67% | 0.0% | 50.0% | 0.028 ms |
| Risk Engine (Any Non-Clean < 80) | 40 (20+ / 20-) | 14 | 20 | 0 | 6 | 85.0% | 100.0% | 70.0% | 82.35% | 0.0% | 30.0% | 0.028 ms |

## 2. OCR Native PDF Metrics
- **Mean CER:** `0.0` (max `0.0`)
- **Mean WER:** `0.0` (max `0.0`)
- **Valid Doc Field Exact Accuracy (%):** `{"document_number": 100.0, "document_type_hint": 100.0, "name": 100.0, "dob": 100.0, "gender": 100.0}`
- **Raster-Only PDF Failure Rate (%):** `100.0%` (`['Tesseract: TesseractNotFoundError']`)

## 3. Blocked Modules
- **Face Detection & Comparison:** `BLOCKED` — No properly licensed synthetic or open-benchmark paired portrait dataset (genuine same-identity document+selfie pairs vs impostor pairs) is present in the repository. Per Phase 3 rules, synthetic geometric shapes cannot substitute for biometric face evaluation.
- **Synthetic Media / Deepfake Analysis:** `BLOCKED` — No properly licensed dataset of real camera/document faces vs GAN/diffusion-generated synthetic faces is present in the repository, and optional ONNX weights (deepfake_detector.onnx) are absent and not wired into inference.

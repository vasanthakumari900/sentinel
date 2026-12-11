# SENTINEL ID — Phase 3 Controlled Baseline Evaluation

This isolated evaluation harness measures baseline module performance using strictly synthetic datasets (`generator_seed = 42`) without modifying any AI algorithms, thresholds, security controls, database schemas, or installed dependencies.

## Directory Layout
- `dataset_generator.py`: Generates deterministic synthetic PDFs, QR card images, ICAO MRZ strings (using ICAO test issuer code `UTO`), ELA/Noise/Copy-Move images, cross-document comparison pairs, and Risk Engine scenarios into `datasets/` with `manifest.json`.
- `metrics.py`: Computes Levenshtein-based Character Error Rate (CER), Word Error Rate (WER), confusion matrix counts (`TP/TN/FP/FN`), Accuracy, Precision, Recall, F1-score, FPR, FNR, and execution latency statistics.
- `evaluators.py`: Runs module-level evaluations against the unmodified `app.services.ai.*` components and marks Face Comparison and Synthetic Media explicitly as `BLOCKED` due to missing licensed biometric/deepfake datasets.
- `run_baseline_evaluation.py`: Entry point generating `results/baseline_results.json` and `results/baseline_report.md`.

## Reproducibility Instructions

From the repository root (`sentinel/`):

```powershell
python backend/evaluation/run_baseline_evaluation.py
```

Outputs written inside `backend/evaluation/`:
- `backend/evaluation/datasets/manifest.json` (tracked metadata using portable repo-relative POSIX paths)
- `backend/evaluation/results/baseline_results.json`
- `backend/evaluation/results/baseline_report.md`

Generated binary datasets (`210` files under `datasets/ocr_pdfs/`, `datasets/qr_cards/`, `datasets/ela_images/`, `datasets/noise_images/`, and `datasets/copymove_images/`) are **excluded from Git version control** and are deterministically regenerated locally using `generator_seed = 42` whenever `run_baseline_evaluation.py` is executed.

ELA temporary heatmap files created during evaluation are stored in a Python `TemporaryDirectory` and deleted immediately after each sample measurement so production `backend/storage/` directories are untouched.

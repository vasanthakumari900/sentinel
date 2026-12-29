# SENTINEL ID — Advanced AI Forensics Validation Report (Area 2)

**Date:** `2026-12-29`  
**Algorithm Version:** `2.2.0-heuristic-diagnostic` (`backend/app/services/ai/image_forensics.py`)  
**Status:** **`EXTERNAL VALIDATION PENDING`** *(all uncalibrated signals strictly held at weight `0.0`)*

---

## 1. Live 7-Condition Synthetic Forensics Benchmark (Executed)
Executed via `scratch/run_completion_probes.py` against a clean synthetic `560×360` ID-style card under 7 controlled conditions:

| Condition | ELA Score | ELA Status | Raw ORB | Clusters | FP Reduction % | FFT Peak/Median | Metadata Status | Suspicious Independent Groups |
| :--- | :---: | :--- | :---: | :---: | :---: | :---: | :--- | :--- |
| `clean` | `0.41` | `NO_ELA_ANOMALY_DETECTED` | `381` | `25` | **`61.15%`** | `48.07` | `METADATA_ABSENT_NOT_FRAUD` | `["spatial_keypoint_duplication"]` |
| `recompressed_q70` | `0.17` | `NO_ELA_ANOMALY_DETECTED` | `325` | `20` | **`62.77%`** | `47.47` | `METADATA_ABSENT_NOT_FRAUD` | `["spatial_keypoint_duplication"]` |
| `rotated_5deg` | `0.46` | `NO_ELA_ANOMALY_DETECTED` | `346` | `24` | **`54.62%`** | `65.82` | `METADATA_ABSENT_NOT_FRAUD` | `["spatial_keypoint_duplication"]` |
| `cropped` | `0.49` | `NO_ELA_ANOMALY_DETECTED` | `303` | `19` | **`49.50%`** | `33.67` | `METADATA_ABSENT_NOT_FRAUD` | `["spatial_keypoint_duplication"]` |
| `blurred` | `0.16` | `NO_ELA_ANOMALY_DETECTED` | `380` | `29` | **`49.74%`** | `284.66` | `METADATA_ABSENT_NOT_FRAUD` | `["spatial_keypoint_duplication"]` |
| **`altered_region`** | **`2.34`** | **`ANOMALOUS_TAMPERING_INDICATOR`** | `263` | `15` | **`60.46%`** | `16.09` | `METADATA_ABSENT_NOT_FRAUD` | `["pixel_recompression_statistics", "spatial_keypoint_duplication"]` |
| `missing_exif` | `0.41` | `NO_ELA_ANOMALY_DETECTED` | `381` | `25` | **`61.15%`** | `48.07` | `METADATA_ABSENT_NOT_FRAUD` | `["spatial_keypoint_duplication"]` |

## 2. Key Empirical Findings & Safeguards
1. **ELA separation on synthetic tampering:** `altered_region` (`2.34`, `ANOMALOUS_TAMPERING_INDICATOR`) scored **5.7× higher** than `clean` (`0.41`) while `recompressed_q70` (`0.17`), `rotated_5deg` (`0.46`), `cropped` (`0.49`), and `blurred` (`0.16`) stayed `NO_ELA_ANOMALY_DETECTED`. Still, ELA anomalies are **never** standalone proof of forgery, and clean ELA **never** proves authenticity.
2. **Copy-move geometric clustering false-positive finding:** Displacement-vector clustering (`bin_size_px=16`, `min_cluster_size=4`) eliminated **`49.50%–62.77%`** of raw ORB matches — yet evenly spaced parallel text lines (`55px` line spacing) still formed `15–29` coherent clusters, triggering `spatial_keypoint_duplication` even on `clean`! **Recommendation for next calibration cycle:** downgrade uncalibrated `COHERENT_COPY_MOVE_CLUSTER_DETECTED` to `INCONCLUSIVE` in `correlate_evidence()` until calibrated on real authentic/tampered pairs (already safely held at trust-score **weight `0.0`**).
3. **Resampling FFT finding:** Crisp digital fonts and Gaussian blur naturally create strong frequency peaks (`33.67x–284.66x`), proving why `RESAMPLING_FFT` **must remain `INCONCLUSIVE` / `weight = 0.0` diagnostic only**.
4. **Metadata safety:** Absent EXIF always returns `METADATA_ABSENT_NOT_FRAUD` (`INFORMATIONAL`, `absence_is_fraud: False`). Editing-software tags (`Photoshop`, `GIMP`, `Canva`, etc.) and timestamp mismatches conservatively trigger manual review.
5. **Non-double-counting correlation:** `correlate_evidence()` groups `ELA`, `NOISE_FLOOR`, and `RESAMPLING_FFT` under shared `independent_signal_group = "pixel_recompression_statistics"` (`double_counting_prevented: True`, `proves_authenticity: False`, `proves_forgery: False`).
6. **Provenance preserved:** Records `algorithm_version`, `source_sha256`, and `derived_heatmap_sha256`; original evidence bytes are never overwritten.

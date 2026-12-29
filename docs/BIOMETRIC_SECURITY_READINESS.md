# SENTINEL ID — Biometric Security & PAD Readiness (Area 5)

**Date:** `2026-12-29`  
**Status:** **`INTEGRATION READY`** *(no certified ISO/IEC 30107-3 PAD SDK integrated)*

---

## 1. Current Capability vs Certified Biometrics
| Component | Current Implementation | Limitation / Compliance Posture |
| :--- | :--- | :--- |
| Face detection & alignment | OpenCV Haar Cascades (`face_service.py`) | Basic frontal heuristic; multiple-face warning active |
| Face crop quality | Laplacian blur, brightness, min-size (`48px`) | Deterministic optical gate (`assess_face_crop_quality`) |
| 1:1 Face similarity | L2-normalized HOG + grayscale cosine (`face_service.py`) | **Uncalibrated heuristic only** (`biometric_identity_verified: False`) |
| Presentation Attack Detection (PAD) | `DisabledUnconfiguredPADAdapter` (`pad_interface.py`) | **Fail-closed `NOT_IMPLEMENTED`** (`liveness_verified: False`, `iso_30107_3_certified: False`) |
| Consent & privacy | Explicit case biometric consent gate (`screening.py`) | Blocks decoding/analysis without consent; `build_biometric_audit_metadata()` logs zero raw images/embeddings |

## 2. PAD Integration Contract & 8-Scenario Matrix (`pad_interface.py`)
- Protocol: `PresentationAttackDetectionProvider` (`assess_liveness(capture_bytes, consent_confirmed=..., quality_meta=...) -> PADAssessmentResult`).
- Always rejects missing consent (`MANUAL_REVIEW_REQUIRED`) and invalid/truncated buffers (`INVALID_INPUT`).
- Defined 8-scenario evaluation taxonomy (`PAD_TEST_SCENARIO_MATRIX`): `PRINTED_PHOTO`, `SCREEN_REPLAY`, `VIDEO_REPLAY`, `LOW_QUALITY_CAMERA`, `MULTIPLE_FACES`, `FACE_OCCLUSION`, `POOR_LIGHTING`, `GENUINE_LIVE_CAPTURE`.
- Empirical metrics helper (`evaluate_biometric_and_pad_rates`): computes `FTE`, `FTA`, and (via `FaceService.evaluate_threshold_metrics`) `FAR`, `FRR`, `TAR`, and approximate `EER` strictly from caller-supplied labeled data (never fabricated).

## 3. Prerequisites Before Enabling Biometric Decisions
1. License a third-party **ISO/IEC 30107-3** certified PAD/liveness SDK and calibrated face-embedding model.
2. Evaluate FAR, FRR, FTE, FTA, and demographic fairness on an authorized consented benchmark.
3. Obtain explicit DPDP Act 2023 biometric consent & legal review (including retention/erasure SLA).

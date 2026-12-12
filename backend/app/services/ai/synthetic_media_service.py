import os
from typing import Any, Dict, Optional
import cv2
import numpy as np
from app.core.config import settings


class SyntheticMediaService:
    def __init__(self):
        self.model_path = os.path.join(settings.MODELS_DIR, "deepfake_detector.onnx")
        self.has_onnx_model = os.path.exists(self.model_path)

    def build_status_result(
        self,
        analysis_state: str = "NOT_CONFIGURED",
        reason: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Returns explicit NON_EXECUTED result separating NOT_APPLICABLE from NOT_CONFIGURED."""
        state = str(analysis_state or "NOT_CONFIGURED").upper()
        if state not in ("NOT_APPLICABLE", "NOT_CONFIGURED"):
            state = "NOT_CONFIGURED"
        onnx_state = "NOT_EXECUTED_MODEL_NOT_WIRED" if self.has_onnx_model else "NOT_CONFIGURED"
        return {
            "synthetic_risk": "UNCONFIGURED",
            "analysis_state": state,
            "confidence": None,
            "calibrated": False,
            "calibrated_probability": False,
            "method": "NONE",
            "onnx_inference_executed": False,
            "onnx_model_status": onnx_state,
            "high_freq_ratio": None,
            "azimuthal_variance": None,
            "explanation": reason
            or (
                "Synthetic portrait analysis is not applicable for this input."
                if state == "NOT_APPLICABLE"
                else "Synthetic deepfake classifier is not configured."
            ),
            "status_text": f"Spectral Analysis {state}",
            "model_info": "No calibrated synthetic media classifier executed.",
        }

    def analyze_synthetic_artifacts(self, face_or_doc_bgr: Optional[np.ndarray]) -> Dict[str, Any]:
        """
        Runs uncalibrated 2D Fast Fourier Transform (FFT) spectral heuristic analysis to flag
        periodic high-frequency grid anomalies. Never executes or claims ONNX inference.
        """
        if (
            face_or_doc_bgr is None
            or not isinstance(face_or_doc_bgr, np.ndarray)
            or face_or_doc_bgr.size == 0
            or face_or_doc_bgr.ndim not in (2, 3)
            or min(face_or_doc_bgr.shape[:2]) < 16
        ):
            return self.build_status_result(
                analysis_state="NOT_APPLICABLE",
                reason="Missing or invalid target portrait image; FFT heuristic not applicable.",
            )

        gray = cv2.cvtColor(face_or_doc_bgr, cv2.COLOR_BGR2GRAY) if len(face_or_doc_bgr.shape) == 3 else face_or_doc_bgr
        resized = cv2.resize(gray, (256, 256))

        f = np.fft.fft2(resized)
        fshift = np.fft.fftshift(f)
        magnitude_spectrum = 20 * np.log(np.abs(fshift) + 1e-9)

        h, w = magnitude_spectrum.shape
        cy, cx = h // 2, w // 2
        y, x = np.ogrid[:h, :w]
        r = np.sqrt((x - cx) ** 2 + (y - cy) ** 2)

        high_freq_mask = (r >= 80) & (r <= 120)
        low_freq_mask = r < 40

        high_freq_mean = float(np.mean(magnitude_spectrum[high_freq_mask]))
        low_freq_mean = float(np.mean(magnitude_spectrum[low_freq_mask]))
        ratio = float(high_freq_mean / (low_freq_mean + 1e-5))

        angles = np.arctan2(y - cy, x - cx)
        sector_energies = []
        for i in range(8):
            angle_mask = (angles >= -np.pi + i * (np.pi / 4)) & (angles < -np.pi + (i + 1) * (np.pi / 4))
            sector_mask = high_freq_mask & angle_mask
            if np.any(sector_mask):
                sector_energies.append(np.mean(magnitude_spectrum[sector_mask]))

        azimuthal_variance = float(np.var(sector_energies)) if sector_energies else 0.0

        if azimuthal_variance > 18.0 and ratio > 0.45:
            risk = "HIGH_SYNTHETIC_RISK"
            explanation = (
                "Uncalibrated 2D FFT spectral heuristic observed high-frequency azimuthal spikes "
                "(heuristic indicator only; requires manual review and does not prove deepfake synthesis)."
            )
        elif azimuthal_variance > 10.0 or ratio > 0.38:
            risk = "MODERATE_SYNTHETIC_RISK"
            explanation = (
                "Uncalibrated 2D FFT heuristic observed moderate high-frequency irregularities."
            )
        else:
            risk = "LOW_SYNTHETIC_RISK"
            explanation = (
                "No periodic high-frequency grid spikes flagged by uncalibrated 2D FFT heuristic "
                "(does NOT prove media authenticity or calibrate generative probability)."
            )

        status_text = "Uncalibrated 2D FFT Spectral Heuristic Executed"
        if self.has_onnx_model:
            onnx_state = "NOT_EXECUTED_INFERENCE_UNIMPLEMENTED"
            model_info = (
                "ONNX file detected on disk, but ONNX neural inference is NOT executed; "
                "using uncalibrated 2D FFT heuristic only."
            )
        else:
            onnx_state = "NOT_CONFIGURED"
            model_info = "ONNX deepfake classifier NOT_CONFIGURED; uncalibrated 2D FFT heuristic active."

        return {
            "synthetic_risk": risk,
            "analysis_state": "EXECUTED",
            "confidence": None,
            "calibrated": False,
            "calibrated_probability": False,
            "method": "2D_FFT_SPECTRAL_HEURISTIC_UNCALIBRATED",
            "onnx_inference_executed": False,
            "onnx_model_status": onnx_state,
            "high_freq_ratio": round(ratio, 4),
            "azimuthal_variance": round(azimuthal_variance, 3),
            "explanation": explanation,
            "status_text": status_text,
            "model_info": model_info,
        }


synthetic_service = SyntheticMediaService()

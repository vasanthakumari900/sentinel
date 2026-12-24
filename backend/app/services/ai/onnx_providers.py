"""Fail-closed ONNX Runtime provider foundations for synthetic media and biometrics.

Design guarantees:
- Requires explicit model paths AND pinned 64-char SHA-256 digests before session creation.
- Rejects missing files, symlinks, oversized model artifacts, invalid hash pins,
  mismatched digests, invalid I/O tensor contracts, corrupt models, and non-finite outputs.
- Bounds inference thread count and forces CPUExecutionProvider by default.
- Never reports `onnx_inference_executed=True` unless real inference completed cleanly.
- Never reports `calibrated=True` or `calibrated_probability=True` without a valid,
  non-synthetic, legally cleared calibration manifest pinned to `model_sha256`.
- Biometric comparison zeroes temporary embedding buffers in memory, never persists raw
  embeddings, and explicitly keeps liveness / PAD as `NOT_IMPLEMENTED`.
"""
import hashlib
import hmac
import importlib.util
import io
import json
import math
import os
import re
from typing import Any, Callable, Dict, List, Optional, Tuple

import cv2
import numpy as np
from PIL import Image

from app.core.config import settings
from app.services.security.path_safety import (
    UnsafePathError,
    open_regular_file_no_follow,
    validate_no_symlink_path,
)
from evaluation.risk_calibration import (
    CALIBRATION_STATUS_NOT_CONFIGURED,
    load_and_validate_calibration_manifest,
)

MAX_MODEL_FILE_BYTES = 600 * 1024 * 1024  # 600 MiB upper bound on local ONNX artifacts
MAX_IMAGE_INPUT_BYTES = 15 * 1024 * 1024  # Matches platform upload limit
MAX_ALLOWED_THREADS = 4
_HEX_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")

SessionFactory = Callable[[str, int], Any]


def _clamp_threads(max_threads: int) -> int:
    if isinstance(max_threads, bool) or not isinstance(max_threads, int) or max_threads < 1:
        raise ValueError("max_threads must be a positive integer.")
    return min(max_threads, MAX_ALLOWED_THREADS)


def _stream_sha256(filepath: str) -> str:
    digest = hashlib.sha256()
    fh, _ = open_regular_file_no_follow(filepath, mode="rb")
    with fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _verify_pinned_model(
    model_path: Optional[str],
    expected_sha256: Optional[str],
    max_model_bytes: int = MAX_MODEL_FILE_BYTES,
) -> Dict[str, Any]:
    """Verifies model existence, symlink-free path components, regular file type, size cap, and SHA-256 pin."""
    if not model_path or not str(model_path).strip():
        return {
            "ok": False,
            "status": "NOT_CONFIGURED",
            "model_hash_verified": False,
            "actual_sha256": None,
            "reason": "ONNX model path is not configured.",
        }
    try:
        clean_path = validate_no_symlink_path(str(model_path), expect_dir=False)
    except UnsafePathError as exc:
        return {
            "ok": False,
            "status": "MODEL_MISSING",
            "model_hash_verified": False,
            "actual_sha256": None,
            "reason": f"Configured ONNX model path rejected: {exc}",
        }
    try:
        file_size = os.path.getsize(clean_path)
    except OSError as exc:
        return {
            "ok": False,
            "status": "MODEL_MISSING",
            "model_hash_verified": False,
            "actual_sha256": None,
            "reason": f"Unable to inspect ONNX model file: {type(exc).__name__}.",
        }
    if file_size <= 0:
        return {
            "ok": False,
            "status": "MODEL_CORRUPT",
            "model_hash_verified": False,
            "actual_sha256": None,
            "reason": "ONNX model file is empty (0 bytes).",
        }
    if file_size > max_model_bytes:
        return {
            "ok": False,
            "status": "MODEL_SIZE_LIMIT_EXCEEDED",
            "model_hash_verified": False,
            "actual_sha256": None,
            "reason": f"ONNX model exceeds maximum permitted size ({max_model_bytes} bytes).",
        }

    if not expected_sha256 or not str(expected_sha256).strip():
        return {
            "ok": False,
            "status": "HASH_PIN_REQUIRED",
            "model_hash_verified": False,
            "actual_sha256": None,
            "reason": "Refusing to load unpinned ONNX weights; expected SHA-256 digest is required.",
        }
    pin = str(expected_sha256).strip().lower()
    if not _HEX_SHA256_RE.fullmatch(pin):
        return {
            "ok": False,
            "status": "INVALID_HASH_PIN",
            "model_hash_verified": False,
            "actual_sha256": None,
            "reason": "Expected SHA-256 pin must be a valid 64-character hex string.",
        }

    try:
        actual = _stream_sha256(clean_path)
    except OSError as exc:
        return {
            "ok": False,
            "status": "MODEL_LOAD_ERROR",
            "model_hash_verified": False,
            "actual_sha256": None,
            "reason": f"Failed to hash ONNX model file: {type(exc).__name__}.",
        }

    if not hmac.compare_digest(actual, pin):
        return {
            "ok": False,
            "status": "HASH_MISMATCH",
            "model_hash_verified": False,
            "actual_sha256": None,
            "reason": "ONNX model SHA-256 digest does not match pinned value; refusing execution.",
        }

    return {
        "ok": True,
        "status": "VERIFIED",
        "model_hash_verified": True,
        "actual_sha256": actual,
        "model_path": clean_path,
        "reason": "Pinned ONNX artifact SHA-256 verified.",
    }


def _default_ort_session_factory(model_path: str, max_threads: int) -> Any:
    import onnxruntime as ort  # Dynamic import so absence degrades cleanly

    opts = ort.SessionOptions()
    opts.intra_op_num_threads = _clamp_threads(max_threads)
    opts.inter_op_num_threads = 1
    opts.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
    opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
    return ort.InferenceSession(model_path, sess_options=opts, providers=["CPUExecutionProvider"])


def _dim_matches(actual: Any, expected: int, *, allow_dynamic_batch: bool = False) -> bool:
    if isinstance(actual, bool):
        return False
    if allow_dynamic_batch:
        return actual is None or isinstance(actual, str) or (isinstance(actual, int) and actual in (1, expected))
    return isinstance(actual, int) and actual == expected


def _safe_decode_image_rgb(image_bytes: bytes) -> np.ndarray:
    """Safely decodes bounded image bytes into RGB uint8 ndarray."""
    if not image_bytes or not isinstance(image_bytes, (bytes, bytearray)):
        raise ValueError("Image bytes are empty or invalid.")
    if len(image_bytes) > MAX_IMAGE_INPUT_BYTES:
        raise ValueError(f"Image payload exceeds maximum input size ({MAX_IMAGE_INPUT_BYTES} bytes).")
    with Image.open(io.BytesIO(image_bytes)) as img:
        w, h = img.size
        if w <= 0 or h <= 0:
            raise ValueError("Decoded image has invalid dimensions.")
        if max(w, h) > settings.MAX_IMAGE_DIMENSION:
            raise ValueError(f"Image dimension exceeds limit ({settings.MAX_IMAGE_DIMENSION}px).")
        if w * h > settings.MAX_IMAGE_PIXELS:
            raise ValueError(f"Image pixel count exceeds limit ({settings.MAX_IMAGE_PIXELS}).")
        rgb = img.convert("RGB")
        return np.asarray(rgb, dtype=np.uint8)


def _stable_softmax_1d(logits: np.ndarray) -> np.ndarray:
    shifted = logits.astype(np.float64) - np.max(logits.astype(np.float64))
    exp_vals = np.exp(shifted)
    denom = np.sum(exp_vals)
    if not math.isfinite(float(denom)) or float(denom) <= 0.0:
        raise ValueError("Softmax normalization produced non-finite output.")
    return exp_vals / denom


def _resolve_vit_label_indices(
    config_path: Optional[str],
    fake_label_index: Optional[int],
    real_label_index: Optional[int],
) -> Tuple[Optional[int], Optional[int], Optional[str]]:
    if fake_label_index is not None and real_label_index is not None:
        if (
            isinstance(fake_label_index, bool)
            or isinstance(real_label_index, bool)
            or fake_label_index not in (0, 1)
            or real_label_index not in (0, 1)
            or fake_label_index == real_label_index
        ):
            return None, None, "Explicit fake/real label indices must be distinct integers in {0, 1}."
        return int(fake_label_index), int(real_label_index), None

    if not config_path or not str(config_path).strip():
        return None, None, "Model config.json (id2label) or explicit fake/real label indices are required."
    try:
        fh, _ = open_regular_file_no_follow(str(config_path), mode="r", encoding="utf-8")
        with fh:
            cfg = json.load(fh)
    except UnsafePathError as exc:
        return None, None, f"Configured model config.json rejected: {exc}"
    except Exception as exc:
        return None, None, f"Failed to parse model config.json: {type(exc).__name__}."

    id2label = cfg.get("id2label")
    if not isinstance(id2label, dict) or len(id2label) != 2:
        return None, None, "Model config.json must define binary 'id2label' mapping with exactly 2 classes."

    fake_idx: Optional[int] = None
    real_idx: Optional[int] = None
    for k, v in id2label.items():
        try:
            idx = int(k)
        except (TypeError, ValueError):
            return None, None, "Model id2label keys must be integer class indices."
        lbl = str(v).strip().lower()
        if any(tok in lbl for tok in ("deepfake", "fake", "synthetic", "ai")):
            fake_idx = idx
        elif any(tok in lbl for tok in ("realism", "real", "authentic", "human")):
            real_idx = idx
    if fake_idx not in (0, 1) or real_idx not in (0, 1) or fake_idx == real_idx:
        return None, None, "Unable to unambiguously map id2label classes to real vs. deepfake indices."
    return fake_idx, real_idx, None


class PinnedViTSyntheticMediaProvider:
    """
    Fail-closed ONNX Runtime provider foundation for binary ViT synthetic-media classifiers
    (e.g., 224x224 RGB NCHW -> 2-class logits).

    Does NOT download model weights and does NOT claim calibrated probabilities without
    a validated, real-world calibration manifest pinned to `model_sha256`.
    """

    def __init__(
        self,
        model_path: Optional[str] = None,
        expected_sha256: Optional[str] = None,
        config_path: Optional[str] = None,
        calibration_manifest_path: Optional[str] = None,
        *,
        fake_label_index: Optional[int] = None,
        real_label_index: Optional[int] = None,
        input_size: int = 224,
        uncertainty_margin: float = 0.15,
        max_threads: int = 2,
        max_model_bytes: int = MAX_MODEL_FILE_BYTES,
        session_factory: Optional[SessionFactory] = None,
    ) -> None:
        self.model_path = model_path
        self.expected_sha256 = expected_sha256
        self.config_path = config_path
        self.calibration_manifest_path = calibration_manifest_path
        self.fake_label_index = fake_label_index
        self.real_label_index = real_label_index
        self.input_size = int(input_size)
        self.uncertainty_margin = float(uncertainty_margin)
        self.max_threads = _clamp_threads(max_threads)
        self.max_model_bytes = int(max_model_bytes)
        self._session_factory = session_factory
        self._session: Any = None
        self._verified_sha256: Optional[str] = None
        self._input_name: Optional[str] = None
        self._label_indices: Optional[Tuple[int, int]] = None

    def _base_failure(self, status: str, reason: str, *, model_sha256: Optional[str] = None) -> Dict[str, Any]:
        return {
            "status": status,
            "onnx_inference_executed": False,
            "calibrated": False,
            "calibrated_probability": False,
            "calibration_status": CALIBRATION_STATUS_NOT_CONFIGURED,
            "score_type": "NONE",
            "fake_score": None,
            "real_score": None,
            "prediction": "INCONCLUSIVE",
            "uncertain": True,
            "model_sha256": model_sha256,
            "provider": None,
            "reason": reason,
        }

    def get_readiness(self) -> Dict[str, Any]:
        ort_installed = self._session_factory is not None or importlib.util.find_spec("onnxruntime") is not None
        pin_check = _verify_pinned_model(self.model_path, self.expected_sha256, self.max_model_bytes)
        if not pin_check["ok"]:
            return {
                "ready": False,
                "status": pin_check["status"],
                "onnxruntime_installed": ort_installed,
                "model_hash_verified": False,
                "calibration_status": CALIBRATION_STATUS_NOT_CONFIGURED,
                "reason": pin_check["reason"],
            }
        fake_idx, real_idx, cfg_err = _resolve_vit_label_indices(
            self.config_path, self.fake_label_index, self.real_label_index
        )
        if cfg_err is not None or fake_idx is None or real_idx is None:
            return {
                "ready": False,
                "status": "CONFIG_INVALID",
                "onnxruntime_installed": ort_installed,
                "model_hash_verified": True,
                "calibration_status": CALIBRATION_STATUS_NOT_CONFIGURED,
                "reason": cfg_err or "Invalid model label configuration.",
            }
        if not ort_installed:
            return {
                "ready": False,
                "status": "RUNTIME_UNAVAILABLE",
                "onnxruntime_installed": False,
                "model_hash_verified": True,
                "calibration_status": CALIBRATION_STATUS_NOT_CONFIGURED,
                "reason": "onnxruntime package is not installed in this environment.",
            }
        cal = load_and_validate_calibration_manifest(
            self.calibration_manifest_path,
            expected_model_sha256=pin_check["actual_sha256"],
            require_real_world=True,
        )
        return {
            "ready": True,
            "status": "READY",
            "onnxruntime_installed": True,
            "model_hash_verified": True,
            "model_sha256": pin_check["actual_sha256"],
            "calibration_status": cal["status"],
            "calibrated_for_production": cal["calibrated_for_production"],
            "reason": "Pinned ONNX synthetic-media model verified and ready.",
        }

    def _validate_io_contract(self, session: Any) -> Tuple[bool, Optional[str], Optional[str]]:
        try:
            inputs = list(session.get_inputs())
            outputs = list(session.get_outputs())
        except Exception as exc:
            return False, None, f"Failed to inspect ONNX I/O metadata: {type(exc).__name__}."
        if len(inputs) != 1 or len(outputs) != 1:
            return False, None, f"Expected exactly 1 input and 1 output tensor (got {len(inputs)}, {len(outputs)})."
        in_shape = list(getattr(inputs[0], "shape", []) or [])
        out_shape = list(getattr(outputs[0], "shape", []) or [])
        if (
            len(in_shape) != 4
            or not _dim_matches(in_shape[0], 1, allow_dynamic_batch=True)
            or not _dim_matches(in_shape[1], 3)
            or not _dim_matches(in_shape[2], self.input_size)
            or not _dim_matches(in_shape[3], self.input_size)
        ):
            return False, None, f"Invalid input tensor shape {in_shape}; expected (batch, 3, {self.input_size}, {self.input_size})."
        if (
            len(out_shape) != 2
            or not _dim_matches(out_shape[0], 1, allow_dynamic_batch=True)
            or not _dim_matches(out_shape[1], 2)
        ):
            return False, None, f"Invalid output tensor shape {out_shape}; expected (batch, 2)."
        return True, str(inputs[0].name), None

    def _ensure_session(self) -> Tuple[Optional[Any], Optional[Dict[str, Any]]]:
        if self._session is not None:
            return self._session, None
        pin_check = _verify_pinned_model(self.model_path, self.expected_sha256, self.max_model_bytes)
        if not pin_check["ok"]:
            return None, self._base_failure(pin_check["status"], pin_check["reason"])
        fake_idx, real_idx, cfg_err = _resolve_vit_label_indices(
            self.config_path, self.fake_label_index, self.real_label_index
        )
        if cfg_err is not None or fake_idx is None or real_idx is None:
            return None, self._base_failure(
                "CONFIG_INVALID", cfg_err or "Invalid model config.", model_sha256=pin_check["actual_sha256"]
            )
        if self._session_factory is None and importlib.util.find_spec("onnxruntime") is None:
            return None, self._base_failure(
                "RUNTIME_UNAVAILABLE",
                "onnxruntime package is not installed in this environment.",
                model_sha256=pin_check["actual_sha256"],
            )
        factory = self._session_factory or _default_ort_session_factory
        try:
            session = factory(pin_check["model_path"], self.max_threads)
        except Exception as exc:
            return None, self._base_failure(
                "MODEL_LOAD_ERROR",
                f"Failed to load ONNX model session: {type(exc).__name__}.",
                model_sha256=pin_check["actual_sha256"],
            )
        ok_io, input_name, io_err = self._validate_io_contract(session)
        if not ok_io or not input_name:
            return None, self._base_failure(
                "INVALID_IO_CONTRACT",
                io_err or "ONNX model I/O contract rejected.",
                model_sha256=pin_check["actual_sha256"],
            )
        self._session = session
        self._input_name = input_name
        self._verified_sha256 = pin_check["actual_sha256"]
        self._label_indices = (fake_idx, real_idx)
        return session, None

    def preprocess(self, image_bytes: bytes) -> np.ndarray:
        """Center-crops, resizes to input_size x input_size, and normalizes RGB image to NCHW float32."""
        rgb = _safe_decode_image_rgb(image_bytes)
        h, w = rgb.shape[:2]
        side = min(h, w)
        y0 = (h - side) // 2
        x0 = (w - side) // 2
        cropped = rgb[y0:y0 + side, x0:x0 + side]
        resized = cv2.resize(cropped, (self.input_size, self.input_size), interpolation=cv2.INTER_LINEAR)
        arr = resized.astype(np.float32) / 255.0
        arr = (arr - 0.5) / 0.5
        nchw = np.transpose(arr, (2, 0, 1))[np.newaxis, :, :, :]
        return np.ascontiguousarray(nchw, dtype=np.float32)

    def infer(self, image_bytes: bytes) -> Dict[str, Any]:
        session, err = self._ensure_session()
        if err is not None or session is None or self._input_name is None or self._label_indices is None:
            return err or self._base_failure("NOT_CONFIGURED", "ONNX session unavailable.")

        try:
            tensor = self.preprocess(image_bytes)
        except Exception as exc:
            return self._base_failure(
                "INVALID_INPUT_IMAGE",
                f"Input image preprocessing failed: {type(exc).__name__}.",
                model_sha256=self._verified_sha256,
            )

        try:
            raw_outputs = session.run(None, {self._input_name: tensor})
            if not raw_outputs:
                return self._base_failure(
                    "INVALID_IO_CONTRACT",
                    "ONNX session returned empty outputs.",
                    model_sha256=self._verified_sha256,
                )
            logits = np.asarray(raw_outputs[0], dtype=np.float64)
            if logits.shape != (1, 2) or not bool(np.all(np.isfinite(logits))):
                return self._base_failure(
                    "NON_FINITE_OUTPUT",
                    "ONNX logits output must be finite with shape (1, 2).",
                    model_sha256=self._verified_sha256,
                )
            probs = _stable_softmax_1d(logits[0])
        except Exception as exc:
            return self._base_failure(
                "INFERENCE_ERROR",
                f"ONNX inference failed: {type(exc).__name__}.",
                model_sha256=self._verified_sha256,
            )

        fake_idx, real_idx = self._label_indices
        fake_score = float(probs[fake_idx])
        real_score = float(probs[real_idx])
        margin = abs(fake_score - real_score)
        uncertain = margin < self.uncertainty_margin

        cal = load_and_validate_calibration_manifest(
            self.calibration_manifest_path,
            expected_model_sha256=self._verified_sha256,
            require_real_world=True,
        )
        is_calibrated = bool(cal["calibrated_for_production"])
        if uncertain:
            prediction = "INCONCLUSIVE"
        else:
            prediction = "DEEPFAKE_INDICATOR" if fake_score > real_score else "NO_DEEPFAKE_INDICATOR"

        return {
            "status": "EXECUTED",
            "onnx_inference_executed": True,
            "calibrated": is_calibrated,
            "calibrated_probability": bool(cal["calibrated_probability"]),
            "calibration_status": cal["status"] if is_calibrated else (
                CALIBRATION_STATUS_NOT_CONFIGURED if not self.calibration_manifest_path else cal["status"]
            ),
            "score_type": "CALIBRATED_SCORE" if is_calibrated else "UNSCALED_SOFTMAX_SCORE",
            "fake_score": round(fake_score, 6),
            "real_score": round(real_score, 6),
            "decision_margin": round(margin, 6),
            "uncertain": uncertain,
            "prediction": prediction,
            "model_sha256": self._verified_sha256,
            "provider": "CPUExecutionProvider",
            "reason": (
                "Pinned ONNX inference executed (advisory signal only; not proof of authenticity)."
                if is_calibrated
                else "Pinned ONNX inference executed WITHOUT validated real-world calibration manifest (uncalibrated advisory score only)."
            ),
        }


class ONNXBiometricProvider:
    """
    Fail-closed ONNX Runtime provider foundation for face embedding comparison
    (e.g., 112x112 NCHW face crop -> L2-normalized 128-D embedding).

    Zeroes temporary embedding buffers immediately after comparison, never persists
    biometric vectors, never implies liveness/PAD detection, and never reports
    `calibrated=True` without a valid real-world calibration manifest pinned to `model_sha256`.
    """

    def __init__(
        self,
        model_path: Optional[str] = None,
        expected_sha256: Optional[str] = None,
        calibration_manifest_path: Optional[str] = None,
        *,
        embedding_dim: int = 128,
        input_size: Tuple[int, int] = (112, 112),
        similarity_threshold: Optional[float] = None,
        max_threads: int = 2,
        max_model_bytes: int = MAX_MODEL_FILE_BYTES,
        session_factory: Optional[SessionFactory] = None,
    ) -> None:
        self.model_path = model_path
        self.expected_sha256 = expected_sha256
        self.calibration_manifest_path = calibration_manifest_path
        self.embedding_dim = int(embedding_dim)
        self.input_size = (int(input_size[0]), int(input_size[1]))
        self.similarity_threshold = float(similarity_threshold) if similarity_threshold is not None else None
        self.max_threads = _clamp_threads(max_threads)
        self.max_model_bytes = int(max_model_bytes)
        self._session_factory = session_factory
        self._session: Any = None
        self._verified_sha256: Optional[str] = None
        self._input_name: Optional[str] = None

    def _base_failure(self, status: str, reason: str, *, model_sha256: Optional[str] = None) -> Dict[str, Any]:
        return {
            "status": status,
            "match_status": "INCONCLUSIVE",
            "onnx_inference_executed": False,
            "calibrated": False,
            "calibrated_probability": False,
            "calibration_status": CALIBRATION_STATUS_NOT_CONFIGURED,
            "biometric_identity_verified": False,
            "liveness_checked": False,
            "pad_status": "NOT_IMPLEMENTED",
            "similarity_score": None,
            "alignment_mode": "NOT_EXECUTED",
            "model_sha256": model_sha256,
            "provider": None,
            "reason": reason,
        }

    def get_readiness(self) -> Dict[str, Any]:
        ort_installed = self._session_factory is not None or importlib.util.find_spec("onnxruntime") is not None
        pin_check = _verify_pinned_model(self.model_path, self.expected_sha256, self.max_model_bytes)
        if not pin_check["ok"]:
            return {
                "ready": False,
                "status": pin_check["status"],
                "onnxruntime_installed": ort_installed,
                "model_hash_verified": False,
                "liveness_checked": False,
                "pad_status": "NOT_IMPLEMENTED",
                "calibration_status": CALIBRATION_STATUS_NOT_CONFIGURED,
                "reason": pin_check["reason"],
            }
        if not ort_installed:
            return {
                "ready": False,
                "status": "RUNTIME_UNAVAILABLE",
                "onnxruntime_installed": False,
                "model_hash_verified": True,
                "liveness_checked": False,
                "pad_status": "NOT_IMPLEMENTED",
                "calibration_status": CALIBRATION_STATUS_NOT_CONFIGURED,
                "reason": "onnxruntime package is not installed in this environment.",
            }
        cal = load_and_validate_calibration_manifest(
            self.calibration_manifest_path,
            expected_model_sha256=pin_check["actual_sha256"],
            require_real_world=True,
        )
        return {
            "ready": True,
            "status": "READY",
            "onnxruntime_installed": True,
            "model_hash_verified": True,
            "model_sha256": pin_check["actual_sha256"],
            "liveness_checked": False,
            "pad_status": "NOT_IMPLEMENTED",
            "calibration_status": cal["status"],
            "calibrated_for_production": cal["calibrated_for_production"],
            "reason": "Pinned ONNX biometric model verified (liveness/PAD remains NOT_IMPLEMENTED).",
        }

    def _validate_io_contract(self, session: Any) -> Tuple[bool, Optional[str], Optional[str]]:
        try:
            inputs = list(session.get_inputs())
            outputs = list(session.get_outputs())
        except Exception as exc:
            return False, None, f"Failed to inspect ONNX I/O metadata: {type(exc).__name__}."
        if len(inputs) != 1 or len(outputs) != 1:
            return False, None, f"Expected exactly 1 input and 1 output tensor (got {len(inputs)}, {len(outputs)})."
        h, w = self.input_size
        in_shape = list(getattr(inputs[0], "shape", []) or [])
        out_shape = list(getattr(outputs[0], "shape", []) or [])
        if (
            len(in_shape) != 4
            or not _dim_matches(in_shape[0], 1, allow_dynamic_batch=True)
            or not _dim_matches(in_shape[1], 3)
            or not _dim_matches(in_shape[2], h)
            or not _dim_matches(in_shape[3], w)
        ):
            return False, None, f"Invalid input tensor shape {in_shape}; expected (batch, 3, {h}, {w})."
        if (
            len(out_shape) != 2
            or not _dim_matches(out_shape[0], 1, allow_dynamic_batch=True)
            or not _dim_matches(out_shape[1], self.embedding_dim)
        ):
            return False, None, f"Invalid output tensor shape {out_shape}; expected (batch, {self.embedding_dim})."
        return True, str(inputs[0].name), None

    def _ensure_session(self) -> Tuple[Optional[Any], Optional[Dict[str, Any]]]:
        if self._session is not None:
            return self._session, None
        pin_check = _verify_pinned_model(self.model_path, self.expected_sha256, self.max_model_bytes)
        if not pin_check["ok"]:
            return None, self._base_failure(pin_check["status"], pin_check["reason"])
        if self._session_factory is None and importlib.util.find_spec("onnxruntime") is None:
            return None, self._base_failure(
                "RUNTIME_UNAVAILABLE",
                "onnxruntime package is not installed in this environment.",
                model_sha256=pin_check["actual_sha256"],
            )
        factory = self._session_factory or _default_ort_session_factory
        try:
            session = factory(pin_check["model_path"], self.max_threads)
        except Exception as exc:
            return None, self._base_failure(
                "MODEL_LOAD_ERROR",
                f"Failed to load ONNX biometric session: {type(exc).__name__}.",
                model_sha256=pin_check["actual_sha256"],
            )
        ok_io, input_name, io_err = self._validate_io_contract(session)
        if not ok_io or not input_name:
            return None, self._base_failure(
                "INVALID_IO_CONTRACT",
                io_err or "ONNX biometric I/O contract rejected.",
                model_sha256=pin_check["actual_sha256"],
            )
        self._session = session
        self._input_name = input_name
        self._verified_sha256 = pin_check["actual_sha256"]
        return session, None

    def preprocess(self, image_bytes: bytes) -> np.ndarray:
        """Converts bounded image bytes to BGR float32 NCHW face tensor (unaligned resize only)."""
        rgb = _safe_decode_image_rgb(image_bytes)
        bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
        h, w = self.input_size
        resized = cv2.resize(bgr, (w, h), interpolation=cv2.INTER_LINEAR)
        nchw = np.transpose(resized.astype(np.float32), (2, 0, 1))[np.newaxis, :, :, :]
        return np.ascontiguousarray(nchw, dtype=np.float32)

    def _extract_embedding(self, session: Any, input_name: str, image_bytes: bytes) -> np.ndarray:
        tensor = self.preprocess(image_bytes)
        outputs = session.run(None, {input_name: tensor})
        if not outputs:
            raise ValueError("ONNX session returned empty outputs.")
        vec = np.asarray(outputs[0], dtype=np.float32)
        if vec.shape != (1, self.embedding_dim) or not bool(np.all(np.isfinite(vec))):
            raise ValueError("ONNX embedding output must be finite with expected dimension.")
        norm = float(np.linalg.norm(vec[0]))
        if not math.isfinite(norm) or norm <= 0.0:
            raise ValueError("ONNX embedding has zero or non-finite norm.")
        return vec[0] / norm

    def compare(self, doc_face_bytes: bytes, selfie_bytes: bytes) -> Dict[str, Any]:
        session, err = self._ensure_session()
        if err is not None or session is None or self._input_name is None:
            return err or self._base_failure("NOT_CONFIGURED", "ONNX biometric session unavailable.")

        emb1: Optional[np.ndarray] = None
        emb2: Optional[np.ndarray] = None
        try:
            emb1 = self._extract_embedding(session, self._input_name, doc_face_bytes)
            emb2 = self._extract_embedding(session, self._input_name, selfie_bytes)
            cosine_sim = float(np.dot(emb1, emb2))
            if not math.isfinite(cosine_sim):
                return self._base_failure(
                    "NON_FINITE_OUTPUT",
                    "Computed cosine similarity is non-finite.",
                    model_sha256=self._verified_sha256,
                )
            cosine_sim = max(-1.0, min(1.0, cosine_sim))
        except ValueError as exc:
            return self._base_failure(
                "INVALID_INPUT_OR_OUTPUT",
                str(exc),
                model_sha256=self._verified_sha256,
            )
        except Exception as exc:
            return self._base_failure(
                "INFERENCE_ERROR",
                f"ONNX biometric inference failed: {type(exc).__name__}.",
                model_sha256=self._verified_sha256,
            )
        finally:
            # Zero ephemeral embedding vectors in memory immediately after comparison.
            if emb1 is not None:
                emb1.fill(0.0)
            if emb2 is not None:
                emb2.fill(0.0)

        cal = load_and_validate_calibration_manifest(
            self.calibration_manifest_path,
            expected_model_sha256=self._verified_sha256,
            require_real_world=True,
        )
        raw_cal_thr = (cal.get("selected_thresholds") or {}).get("biometric_cosine_threshold")
        has_cal_thr = isinstance(raw_cal_thr, (int, float)) and not isinstance(raw_cal_thr, bool) and math.isfinite(float(raw_cal_thr))
        is_calibrated = bool(cal["calibrated_for_production"] and has_cal_thr)

        if is_calibrated:
            threshold = float(raw_cal_thr)
            match_status = "MATCH" if cosine_sim >= threshold else "NO_MATCH"
        else:
            threshold = self.similarity_threshold
            match_status = "INCONCLUSIVE" if threshold is None else ("MATCH" if cosine_sim >= threshold else "NO_MATCH")

        return {
            "status": "EXECUTED",
            "match_status": match_status,
            "onnx_inference_executed": True,
            "calibrated": is_calibrated,
            "calibrated_probability": False,
            "calibration_status": cal["status"] if is_calibrated else (
                CALIBRATION_STATUS_NOT_CONFIGURED if not self.calibration_manifest_path else cal["status"]
            ),
            "biometric_identity_verified": False,  # Liveness/PAD is NOT_IMPLEMENTED
            "liveness_checked": False,
            "pad_status": "NOT_IMPLEMENTED",
            "similarity_score": round(cosine_sim, 6),
            "threshold_used": round(threshold, 6) if threshold is not None else None,
            "alignment_mode": "DIRECT_RESIZE_UNALIGNED",
            "embeddings_persisted": False,
            "model_sha256": self._verified_sha256,
            "provider": "CPUExecutionProvider",
            "reason": (
                "Pinned ONNX face comparison executed with validated calibration manifest "
                "(liveness/PAD detection remains NOT_IMPLEMENTED)."
                if is_calibrated
                else "Pinned ONNX face comparison executed WITHOUT validated real-world calibration manifest; "
                     "raw cosine similarity only (liveness/PAD remains NOT_IMPLEMENTED)."
            ),
        }

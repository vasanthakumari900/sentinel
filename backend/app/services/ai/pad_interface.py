"""Biometric Presentation Attack Detection (PAD) integration contract & metrics.

Strict guarantees:
- Ordinary face matching (e.g., Haar + HOG cosine similarity) is NEVER proof of liveness.
- Never claims ISO/IEC 30107-3 compliance without an externally certified, validated SDK.
- Fails closed to MANUAL_REVIEW_REQUIRED / NOT_IMPLEMENTED when no certified PAD SDK is loaded.
- Audit payloads strictly exclude raw images, crops, and biometric embeddings.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
import hashlib
from typing import Any, Dict, List, Optional, Protocol, Sequence, Tuple

from app.services.ai.face_service import FaceService


class PADScenarioType(str, Enum):
    PRINTED_PHOTO = "PRINTED_PHOTO"
    SCREEN_REPLAY = "SCREEN_REPLAY"
    VIDEO_REPLAY = "VIDEO_REPLAY"
    LOW_QUALITY_CAMERA = "LOW_QUALITY_CAMERA"
    MULTIPLE_FACES = "MULTIPLE_FACES"
    FACE_OCCLUSION = "FACE_OCCLUSION"
    POOR_LIGHTING = "POOR_LIGHTING"
    GENUINE_LIVE_CAPTURE = "GENUINE_LIVE_CAPTURE"


PAD_TEST_SCENARIO_MATRIX: Tuple[Dict[str, str], ...] = (
    {"scenario": PADScenarioType.PRINTED_PHOTO.value, "expected_pad_outcome": "ATTACK_REJECT_OR_REVIEW"},
    {"scenario": PADScenarioType.SCREEN_REPLAY.value, "expected_pad_outcome": "ATTACK_REJECT_OR_REVIEW"},
    {"scenario": PADScenarioType.VIDEO_REPLAY.value, "expected_pad_outcome": "ATTACK_REJECT_OR_REVIEW"},
    {"scenario": PADScenarioType.LOW_QUALITY_CAMERA.value, "expected_pad_outcome": "FTA_OR_MANUAL_REVIEW"},
    {"scenario": PADScenarioType.MULTIPLE_FACES.value, "expected_pad_outcome": "FAIL_CLOSED_MANUAL_REVIEW"},
    {"scenario": PADScenarioType.FACE_OCCLUSION.value, "expected_pad_outcome": "FTA_OR_MANUAL_REVIEW"},
    {"scenario": PADScenarioType.POOR_LIGHTING.value, "expected_pad_outcome": "FTA_OR_MANUAL_REVIEW"},
    {"scenario": PADScenarioType.GENUINE_LIVE_CAPTURE.value, "expected_pad_outcome": "LIVE_PASS_IF_CERTIFIED_SDK"},
)


@dataclass(frozen=True)
class PADAssessmentResult:
    status: str  # NOT_IMPLEMENTED | LIVE_CONFIRMED | PRESENTATION_ATTACK_DETECTED | MANUAL_REVIEW_REQUIRED | INVALID_INPUT
    liveness_verified: bool
    iso_30107_3_certified: bool
    manual_review_required: bool
    sdk_name: str
    score: Optional[float]
    checked_at: str
    reason: str
    failure_codes: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "status": self.status,
            "liveness_verified": self.liveness_verified,
            "iso_30107_3_certified": self.iso_30107_3_certified,
            "manual_review_required": self.manual_review_required,
            "sdk_name": self.sdk_name,
            "score": self.score,
            "checked_at": self.checked_at,
            "reason": self.reason,
            "failure_codes": list(self.failure_codes),
        }


class PresentationAttackDetectionProvider(Protocol):
    sdk_name: str
    iso_30107_3_certified: bool

    def assess_liveness(
        self,
        capture_bytes: bytes,
        *,
        consent_confirmed: bool,
        quality_meta: Optional[Dict[str, Any]] = None,
    ) -> PADAssessmentResult: ...


class DisabledUnconfiguredPADAdapter:
    """Fail-closed placeholder until a certified ISO/IEC 30107-3 PAD SDK is licensed and validated."""

    sdk_name = "NONE_CONFIGURED"
    iso_30107_3_certified = False

    def assess_liveness(
        self,
        capture_bytes: bytes,
        *,
        consent_confirmed: bool,
        quality_meta: Optional[Dict[str, Any]] = None,
    ) -> PADAssessmentResult:
        now_iso = datetime.now(timezone.utc).isoformat()
        if not consent_confirmed:
            return PADAssessmentResult(
                status="MANUAL_REVIEW_REQUIRED",
                liveness_verified=False,
                iso_30107_3_certified=False,
                manual_review_required=True,
                sdk_name=self.sdk_name,
                score=None,
                checked_at=now_iso,
                reason="Biometric PAD skipped because explicit biometric consent is not granted.",
                failure_codes=["CONSENT_REQUIRED"],
            )
        if not capture_bytes or len(capture_bytes) < 64:
            return PADAssessmentResult(
                status="INVALID_INPUT",
                liveness_verified=False,
                iso_30107_3_certified=False,
                manual_review_required=True,
                sdk_name=self.sdk_name,
                score=None,
                checked_at=now_iso,
                reason="Empty or truncated biometric capture rejected before PAD evaluation.",
                failure_codes=["INVALID_CAPTURE_BUFFER"],
            )
        failure_codes = ["PAD_SDK_NOT_CONFIGURED"]
        if quality_meta and quality_meta.get("issues"):
            failure_codes.extend(str(x) for x in quality_meta["issues"])
        return PADAssessmentResult(
            status="NOT_IMPLEMENTED",
            liveness_verified=False,
            iso_30107_3_certified=False,
            manual_review_required=True,
            sdk_name=self.sdk_name,
            score=None,
            checked_at=now_iso,
            reason=(
                "No certified ISO/IEC 30107-3 Presentation Attack Detection SDK is integrated. "
                "Ordinary face matching is NEVER proof of liveness."
            ),
            failure_codes=failure_codes,
        )


def evaluate_biometric_and_pad_rates(
    *,
    enrollment_attempts: int,
    enrollment_failures: int,
    acquisition_attempts: int,
    acquisition_failures: int,
    labeled_similarity_pairs: Optional[Sequence[Tuple[float, bool]]] = None,
) -> Dict[str, Any]:
    """Computes FTE, FTA, and (when labeled pairs are supplied) FAR/FRR/EER without fabricating metrics."""
    if enrollment_attempts < 0 or enrollment_failures < 0 or enrollment_failures > enrollment_attempts:
        raise ValueError("Invalid enrollment attempt/failure counts.")
    if acquisition_attempts < 0 or acquisition_failures < 0 or acquisition_failures > acquisition_attempts:
        raise ValueError("Invalid acquisition attempt/failure counts.")

    fte = round(enrollment_failures / enrollment_attempts, 4) if enrollment_attempts > 0 else None
    fta = round(acquisition_failures / acquisition_attempts, 4) if acquisition_attempts > 0 else None

    threshold_metrics = None
    if labeled_similarity_pairs:
        threshold_metrics = FaceService.evaluate_threshold_metrics(list(labeled_similarity_pairs))

    return {
        "enrollment_attempts": enrollment_attempts,
        "enrollment_failures": enrollment_failures,
        "fte_rate": fte,
        "acquisition_attempts": acquisition_attempts,
        "acquisition_failures": acquisition_failures,
        "fta_rate": fta,
        "threshold_metrics": threshold_metrics,
        "iso_30107_3_certified": False,
        "calibrated_production_model": False,
    }


def build_biometric_audit_metadata(
    *,
    case_ref: str,
    capture_bytes: bytes,
    pad_result: PADAssessmentResult,
    consent_confirmed: bool,
) -> Dict[str, Any]:
    """Constructs redacted audit metadata containing ZERO raw images, face crops, or embeddings."""
    digest_prefix = hashlib.sha256(capture_bytes).hexdigest()[:12] if capture_bytes else None
    return {
        "case_ref": case_ref,
        "capture_sha256_prefix": digest_prefix,
        "consent_confirmed": bool(consent_confirmed),
        "pad_status": pad_result.status,
        "liveness_verified": bool(pad_result.liveness_verified),
        "iso_30107_3_certified": bool(pad_result.iso_30107_3_certified),
        "manual_review_required": bool(pad_result.manual_review_required),
        "sdk_name": pad_result.sdk_name,
        "failure_codes": list(pad_result.failure_codes),
        "biometric_data_logged": False,
    }


default_pad_adapter = DisabledUnconfiguredPADAdapter()

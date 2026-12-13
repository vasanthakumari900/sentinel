"""
Pydantic Consent Lifecycle Schemas & Validation Helpers (Stage 2A).

Authorization Contract for future Stage 2B withdrawal endpoints:
- Allowed to withdraw consent: ADMINISTRATOR, or assigned/creator INVESTIGATOR
  verified via `verify_case_access(..., require_write=True)`.
- Forbidden: VERIFICATION_OFFICER and unassigned INVESTIGATOR (HTTP 403).
"""

import math
from datetime import datetime
from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from app.models.consent import (
    BiometricConsentAction,
    BiometricConsentRetentionAction,
    BiometricConsentStatus,
    BiometricErasureStatus,
)
from app.services.security.pii_redactor import sanitize_audit_text

# Server-controlled consent metadata MUST NOT be supplied through CaseCreate / CaseUpdate payloads.
SERVER_CONTROLLED_CONSENT_FIELDS = frozenset(
    {
        "biometric_consent_status",
        "biometric_consent_version",
        "biometric_consent_granted_by",
        "biometric_consent_at",
        "biometric_consent_withdrawn_at",
        "biometric_consent_withdrawn_by",
        "biometric_consent_withdrawal_reason",
        "biometric_erasure_status",
    }
)

CONSENT_WITHDRAWAL_ALLOWED_ROLES = frozenset({"ADMINISTRATOR", "INVESTIGATOR"})
CONSENT_WITHDRAWAL_DENIED_ROLES = frozenset({"VERIFICATION_OFFICER"})


def parse_safe_non_negative_float(value: Any) -> float:
    """Parse a scoring value without trusting its type.

    Accepts finite non-negative numbers (including numeric strings). Treats
    ``None``, empty strings, booleans, NaN, infinity, negative numbers and
    invalid strings as ``0.0``. Invalid input never adds trust points.
    """
    if value is None or isinstance(value, bool):
        return 0.0
    if isinstance(value, str) and not value.strip():
        return 0.0
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return 0.0
    if not math.isfinite(parsed) or parsed < 0.0:
        return 0.0
    return parsed


def parse_safe_points_earned(value: Any) -> float:
    """Safe `points_earned` parser. Invalid input is 0.0, never positive."""
    return parse_safe_non_negative_float(value)


def validate_and_sanitize_consent_reason(value: Any) -> Optional[str]:
    """Enforce max 255 chars before PII/control-character sanitization."""
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("Withdrawal reason must be a string.")
    stripped = value.strip()
    if not stripped:
        return None
    if len(stripped) > 255:
        raise ValueError("Withdrawal reason must not exceed 255 characters.")
    cleaned = sanitize_audit_text(stripped, max_len=255)
    return cleaned if cleaned else None


def validate_non_negative_consent_version(value: Any) -> int:
    """Strictly parse a non-negative integer consent version."""
    if value is None or isinstance(value, bool):
        raise ValueError("Consent version must be a non-negative integer.")
    if isinstance(value, float):
        raise ValueError("Consent version must be an integer, not float.")
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped or not stripped.lstrip("+-").isdigit():
            raise ValueError("Consent version must be a valid non-negative integer.")
        parsed = int(stripped)
    elif isinstance(value, int):
        parsed = value
    else:
        raise ValueError("Consent version must be a non-negative integer.")
    if parsed < 0:
        raise ValueError("Consent version cannot be negative.")
    return parsed


class BiometricConsentLifecycleState(BaseModel):
    """Canonical server-managed representation of case biometric consent lifecycle."""

    biometric_consent_granted: bool = False
    biometric_consent_at: Optional[datetime] = None
    biometric_consent_status: BiometricConsentStatus = BiometricConsentStatus.NOT_REQUESTED
    biometric_consent_version: int = Field(default=0, ge=0)
    biometric_consent_granted_by: Optional[str] = None
    biometric_consent_withdrawn_at: Optional[datetime] = None
    biometric_consent_withdrawn_by: Optional[str] = None
    biometric_consent_withdrawal_reason: Optional[str] = Field(default=None, max_length=255)
    biometric_erasure_status: BiometricErasureStatus = BiometricErasureStatus.NONE

    @field_validator("biometric_consent_version", mode="before")
    @classmethod
    def _validate_version(cls, value: Any) -> int:
        return validate_non_negative_consent_version(value)

    @field_validator("biometric_consent_withdrawal_reason", mode="before")
    @classmethod
    def _validate_reason(cls, value: Any) -> Optional[str]:
        return validate_and_sanitize_consent_reason(value)

    @model_validator(mode="after")
    def _validate_state_coherence(self) -> "BiometricConsentLifecycleState":
        if self.biometric_consent_granted and self.biometric_consent_status != BiometricConsentStatus.GRANTED:
            raise ValueError("biometric_consent_granted=True requires biometric_consent_status='GRANTED'.")
        if self.biometric_consent_status == BiometricConsentStatus.GRANTED and not self.biometric_consent_granted:
            raise ValueError("biometric_consent_status='GRANTED' requires biometric_consent_granted=True.")
        if (
            self.biometric_consent_status in (BiometricConsentStatus.GRANTED, BiometricConsentStatus.WITHDRAWN)
            and self.biometric_consent_version < 1
        ):
            raise ValueError(
                f"biometric_consent_status='{self.biometric_consent_status.value}' requires biometric_consent_version >= 1."
            )
        return self

    model_config = ConfigDict(from_attributes=True)


class BiometricConsentEventCreate(BaseModel):
    """Validated payload schema for creating an append-only BiometricConsentEvent record."""

    case_id: str = Field(..., min_length=1, max_length=50)
    action: BiometricConsentAction
    status_before: BiometricConsentStatus
    status_after: BiometricConsentStatus
    consent_version: int = Field(..., ge=0)
    actor_user_id: Optional[str] = Field(default=None, max_length=36)
    reason: Optional[str] = Field(default=None, max_length=255)
    retention_action: BiometricConsentRetentionAction = BiometricConsentRetentionAction.NONE
    legal_hold_active: bool = False

    @field_validator("consent_version", mode="before")
    @classmethod
    def _validate_version(cls, value: Any) -> int:
        return validate_non_negative_consent_version(value)

    @field_validator("reason", mode="before")
    @classmethod
    def _validate_reason(cls, value: Any) -> Optional[str]:
        return validate_and_sanitize_consent_reason(value)

    @model_validator(mode="after")
    def _validate_action_matches_status_after(self) -> "BiometricConsentEventCreate":
        if self.action == BiometricConsentAction.GRANTED and self.status_after != BiometricConsentStatus.GRANTED:
            raise ValueError("GRANTED action requires status_after='GRANTED'.")
        if self.action == BiometricConsentAction.WITHDRAWN and self.status_after != BiometricConsentStatus.WITHDRAWN:
            raise ValueError("WITHDRAWN action requires status_after='WITHDRAWN'.")
        return self


class BiometricConsentEventResponse(BaseModel):
    """Read-only API response representation of a persisted BiometricConsentEvent."""

    id: str
    case_id: str
    action: BiometricConsentAction
    status_before: BiometricConsentStatus
    status_after: BiometricConsentStatus
    consent_version: int = Field(..., ge=0)
    actor_user_id: Optional[str] = None
    reason: Optional[str] = Field(default=None, max_length=255)
    created_at: datetime
    retention_action: BiometricConsentRetentionAction = BiometricConsentRetentionAction.NONE
    legal_hold_active: bool = False

    @field_validator("consent_version", mode="before")
    @classmethod
    def _validate_version(cls, value: Any) -> int:
        return validate_non_negative_consent_version(value)

    @field_validator("reason", mode="before")
    @classmethod
    def _validate_reason(cls, value: Any) -> Optional[str]:
        return validate_and_sanitize_consent_reason(value)

    model_config = ConfigDict(from_attributes=True)


def validate_and_sanitize_justification(value: Any) -> str:
    """Validate mandatory administrative justification for legal-hold biometric access."""
    if not isinstance(value, str):
        raise ValueError("Justification must be a string.")
    stripped = value.strip()
    if len(stripped) < 10:
        raise ValueError("Justification must be at least 10 non-whitespace characters.")
    if len(stripped) > 500:
        raise ValueError("Justification must not exceed 500 characters.")
    cleaned = sanitize_audit_text(stripped, max_len=500)
    if not cleaned or len(cleaned.strip()) < 10:
        raise ValueError("Justification must contain valid descriptive text.")
    return cleaned


class BiometricConsentWithdrawRequest(BaseModel):
    """Client payload to withdraw biometric consent on a screening case."""

    reason: Optional[str] = Field(default=None, max_length=255)

    @field_validator("reason", mode="before")
    @classmethod
    def _validate_reason(cls, value: Any) -> Optional[str]:
        return validate_and_sanitize_consent_reason(value)

    model_config = ConfigDict(extra="forbid")


class BiometricDisposalSummary(BaseModel):
    """Verified accounting of biometric artifact disposal during consent withdrawal."""

    selfie_documents_erased: int = 0
    selfie_documents_held: int = 0
    selfie_documents_failed: int = 0
    derived_files_erased: int = 0
    derived_files_held: int = 0
    derived_files_failed: int = 0
    ocr_records_deleted: int = 0
    forensic_records_deleted: int = 0
    reports_invalidated: int = 0
    reports_held: int = 0
    reports_failed: int = 0
    case_analysis_scrubbed: bool = False
    case_analysis_recalculated: bool = False
    non_biometric_documents_preserved: int = 0
    ledger_records_preserved: int = 0
    failed_artifacts: List[Dict[str, str]] = Field(default_factory=list)


class UpdatedCaseRiskSummary(BaseModel):
    """Post-withdrawal non-biometric case assessment state."""

    status: str
    final_risk_level: str
    trust_score: Optional[float] = None
    authenticity_assurance_level: Optional[str] = None


class BiometricConsentWithdrawResponse(BaseModel):
    """Structured API response for POST /cases/{case_id}/biometric-consent/withdraw."""

    case_id: str
    biometric_consent_granted: bool
    biometric_consent_status: BiometricConsentStatus
    biometric_consent_version: int = Field(..., ge=1)
    biometric_consent_withdrawn_at: datetime
    biometric_consent_withdrawn_by: Optional[str] = None
    biometric_consent_withdrawal_reason: Optional[str] = None
    biometric_erasure_status: BiometricErasureStatus
    idempotent_replay: bool = False
    legal_hold_active: bool = False
    legal_hold_scope: Literal["NONE", "CASE", "DOCUMENT", "MIXED"] = "NONE"
    erasure_note: str
    disposal_summary: BiometricDisposalSummary
    updated_case_risk: UpdatedCaseRiskSummary
    latest_consent_event: Optional[BiometricConsentEventResponse] = None


class BiometricConsentStatusResponse(BaseModel):
    """Read-only status view of case biometric consent & legal-hold restrictions."""

    case_id: str
    consent_state: BiometricConsentLifecycleState
    legal_hold_active: bool = False
    legal_hold_scope: Literal["NONE", "CASE", "DOCUMENT", "MIXED"] = "NONE"
    active_selfie_count: int = 0
    deleted_selfie_count: int = 0
    biometric_processing_allowed: bool = False


class LegalHoldBiometricAccessRequest(BaseModel):
    """Explicit administrator authorization payload for accessing legally-held withdrawn biometrics."""

    justification: str = Field(..., min_length=10, max_length=500)
    confirm_legal_hold_access: Literal[True]
    derived: bool = False

    @field_validator("justification", mode="before")
    @classmethod
    def _validate_justification(cls, value: Any) -> str:
        return validate_and_sanitize_justification(value)

    model_config = ConfigDict(extra="forbid")


def _analysis_has_biometric_residuals(
    face_dict: Dict[str, Any],
    synth_dict: Dict[str, Any],
    risk_dict: Dict[str, Any],
) -> bool:
    """Return True if CaseAnalysis dicts still retain non-scrubbed biometric signals."""
    face_state = str(face_dict.get("analysis_state") or "").upper()
    face_status = str(face_dict.get("match_status") or "").upper()
    if face_state not in ("", "CONSENT_WITHDRAWN", "CONSENT_REQUIRED", "NOT_APPLICABLE") or (
        face_status not in ("", "CONSENT_WITHDRAWN", "CONSENT_REQUIRED", "INCONCLUSIVE")
    ):
        return True
    if (
        face_dict.get("similarity_score") is not None
        or face_dict.get("confidence") is not None
        or bool(face_dict.get("document_face_boxes"))
        or bool(face_dict.get("face_detected_secondary"))
        or bool(face_dict.get("selfie_uploaded"))
    ):
        return True

    synth_state = str(synth_dict.get("analysis_state") or "").upper()
    if synth_state not in (
        "",
        "CONSENT_WITHDRAWN",
        "CONSENT_REQUIRED",
        "NOT_APPLICABLE",
        "NOT_PRESENT",
        "NOT_CONFIGURED",
    ):
        return True
    if (
        synth_dict.get("azimuthal_variance") is not None
        or synth_dict.get("high_freq_ratio") is not None
        or synth_dict.get("confidence") is not None
        or synth_dict.get("applicable") is True
    ):
        return True

    for chk in risk_dict.get("evidence_checks") or []:
        if isinstance(chk, dict) and chk.get("check_id") in ("face_comparison", "synthetic_media_fft"):
            if (
                chk.get("availability") == "EXECUTED"
                or chk.get("normalized_score") is not None
                or parse_safe_points_earned(chk.get("points_earned")) > 0.0
            ):
                return True
    return False


def sanitize_risk_breakdown_for_withdrawn_read(
    risk_breakdown: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    """Strip stale biometric scoring entries from risk_breakdown when consent is withdrawn/inconsistent."""
    if not isinstance(risk_breakdown, dict) or not risk_breakdown:
        return {}
    out = dict(risk_breakdown)
    raw_checks = out.get("evidence_checks")
    stripped_biometric = False
    if isinstance(raw_checks, list):
        clean_checks: List[Dict[str, Any]] = []
        for chk in raw_checks:
            if not isinstance(chk, dict):
                continue
            if chk.get("check_id") in ("face_comparison", "synthetic_media_fft"):
                if (
                    chk.get("availability") == "EXECUTED"
                    or chk.get("normalized_score") is not None
                    or parse_safe_points_earned(chk.get("points_earned")) > 0.0
                ):
                    stripped_biometric = True
                clean_checks.append(
                    {
                        **chk,
                        "availability": "NOT_APPLICABLE",
                        "outcome": "MISSING",
                        "normalized_score": None,
                        "scoring_eligible": False,
                        "weight": 0.0,
                        "points_earned": 0.0,
                        "explanation": "Biometric consent withdrawn or unestablished; telemetry excluded (0.0 points).",
                    }
                )
            else:
                clean_checks.append(dict(chk))
        out["evidence_checks"] = clean_checks

    raw_pillars = out.get("pillars")
    if isinstance(raw_pillars, list):
        clean_pillars: List[Dict[str, Any]] = []
        for pillar in raw_pillars:
            if not isinstance(pillar, dict):
                continue
            if pillar.get("name") in ("FACE_CONSISTENCY", "SYNTHETIC_MEDIA_INDICATORS"):
                if (
                    parse_safe_non_negative_float(pillar.get("score")) > 0.0
                    or pillar.get("status") not in ("NOT_APPLICABLE", "NOT_PRESENT")
                ):
                    stripped_biometric = True
                clean_pillars.append(
                    {
                        **pillar,
                        "score": 0.0,
                        "status": "NOT_APPLICABLE",
                        "confidence": None,
                        "evidence": "Biometric telemetry excluded due to withdrawn or unestablished consent.",
                    }
                )
            else:
                clean_pillars.append(dict(pillar))
        out["pillars"] = clean_pillars

    if stripped_biometric:
        if str(out.get("risk_level") or "").upper() == "LOW_RISK":
            out["risk_level"] = "REQUIRES_REVIEW"
        if str(out.get("authenticity_assurance_level") or "").upper() == "CRYPTOGRAPHICALLY_VERIFIED":
            out["authenticity_assurance_level"] = "UNVERIFIED_INSUFFICIENT"
        out["final_trust_score"] = None
        out["identity_trust_score"] = None
        if isinstance(out.get("score_dimensions"), dict):
            dims = dict(out["score_dimensions"])
            dims["identity_trust_score"] = None
            out["score_dimensions"] = dims
        factors = [
            f
            for f in (out.get("contributing_factors") or [])
            if isinstance(f, str) and "similarity" not in f.lower() and "facial" not in f.lower() and "fft" not in f.lower()
        ]
        factors.append("Biometric findings excluded due to withdrawn or inconsistent consent state.")
        out["contributing_factors"] = factors
    return out


def build_withdrawn_face_tombstone(
    *,
    selfie_required: bool = False,
    withdrawn_at_iso: Optional[str] = None,
    biometric_data_erased: bool = False,
) -> Dict[str, Any]:
    return {
        "face_detected_document": False,
        "document_face_count": 0,
        "document_face_boxes": [],
        "face_detected_secondary": False,
        "similarity_score": None,
        "match_status": "CONSENT_WITHDRAWN",
        "analysis_state": "CONSENT_WITHDRAWN",
        "confidence": None,
        "calibrated": False,
        "calibrated_probability": False,
        "biometric_identity_verified": False,
        "biometric_consent_granted": False,
        "biometric_processing_blocked": True,
        "biometric_data_erased": biometric_data_erased,
        "method": "CONSENT_WITHDRAWN_SCRUBBED",
        "verification_scope": "BIOMETRIC_DATA_WITHDRAWN_AND_SCRUBBED",
        "selfie_uploaded": False,
        "selfie_required": selfie_required,
        "screening_mode": "CONSENT_WITHDRAWN",
        "withdrawn_at": withdrawn_at_iso,
        "details": "Biometric consent withdrawn or unestablished; facial telemetry excluded.",
    }


def build_withdrawn_synth_tombstone(
    *,
    selfie_required: bool = False,
    withdrawn_at_iso: Optional[str] = None,
) -> Dict[str, Any]:
    return {
        "synthetic_risk": "UNCONFIGURED",
        "analysis_state": "CONSENT_WITHDRAWN",
        "status": "CONSENT_WITHDRAWN",
        "applicable": False,
        "selfie_uploaded": False,
        "selfie_required": selfie_required,
        "biometric_consent_granted": False,
        "biometric_processing_blocked": True,
        "confidence": None,
        "calibrated": False,
        "calibrated_probability": False,
        "method": "NONE",
        "onnx_inference_executed": False,
        "onnx_model_status": "NOT_EXECUTED_CONSENT_WITHDRAWN",
        "high_freq_ratio": None,
        "azimuthal_variance": None,
        "withdrawn_at": withdrawn_at_iso,
        "explanation": "Biometric consent withdrawn or unestablished; synthetic portrait telemetry excluded.",
        "status_text": "Spectral Analysis CONSENT_WITHDRAWN",
        "model_info": "Portrait synthetic telemetry excluded.",
    }


def sanitize_analysis_for_withdrawn_read(analysis_val: Any) -> Any:
    """Redact stale biometric fields on CaseResponse reads if CaseAnalysis was not yet scrubbed."""
    if analysis_val is None:
        return None
    if isinstance(analysis_val, dict):
        face_d = analysis_val.get("face_analysis") or {}
        synth_d = analysis_val.get("synthetic_media_analysis") or {}
        risk_d = analysis_val.get("risk_breakdown") or {}
        if not _analysis_has_biometric_residuals(face_d, synth_d, risk_d):
            return analysis_val
        clean_risk = sanitize_risk_breakdown_for_withdrawn_read(risk_d)
        selfie_req = bool(face_d.get("selfie_required") or synth_d.get("selfie_required"))
        out = dict(analysis_val)
        out["face_analysis"] = build_withdrawn_face_tombstone(selfie_required=selfie_req)
        out["synthetic_media_analysis"] = build_withdrawn_synth_tombstone(selfie_required=selfie_req)
        out["risk_breakdown"] = clean_risk
        if "final_trust_score" in clean_risk and clean_risk.get("final_trust_score") is None:
            out["trust_score"] = None
        if clean_risk.get("risk_level"):
            out["final_risk_level"] = clean_risk["risk_level"]
        return out

    face_d = getattr(analysis_val, "face_analysis", None) or {}
    synth_d = getattr(analysis_val, "synthetic_media_analysis", None) or {}
    risk_d = getattr(analysis_val, "risk_breakdown", None) or {}
    if not _analysis_has_biometric_residuals(face_d, synth_d, risk_d):
        return analysis_val
    clean_risk = sanitize_risk_breakdown_for_withdrawn_read(risk_d)
    selfie_req = bool(face_d.get("selfie_required") or synth_d.get("selfie_required"))
    trust_val = getattr(analysis_val, "trust_score", None)
    if "final_trust_score" in clean_risk and clean_risk.get("final_trust_score") is None:
        trust_val = None
    return {
        "id": analysis_val.id,
        "case_id": analysis_val.case_id,
        "face_analysis": build_withdrawn_face_tombstone(selfie_required=selfie_req),
        "qr_mrz_analysis": getattr(analysis_val, "qr_mrz_analysis", None) or {},
        "cross_document_analysis": getattr(analysis_val, "cross_document_analysis", None) or {},
        "synthetic_media_analysis": build_withdrawn_synth_tombstone(selfie_required=selfie_req),
        "risk_breakdown": clean_risk,
        "trust_score": trust_val,
        "final_risk_level": clean_risk.get("risk_level") or getattr(analysis_val, "final_risk_level", "INCONCLUSIVE"),
        "created_at": analysis_val.created_at,
        "updated_at": analysis_val.updated_at,
    }

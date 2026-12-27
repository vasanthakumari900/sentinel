from datetime import datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from app.models.consent import BiometricConsentStatus, BiometricErasureStatus
from app.schemas.consent import (
    SERVER_CONTROLLED_CONSENT_FIELDS,
    sanitize_analysis_for_withdrawn_read,
    validate_and_sanitize_consent_reason,
    validate_non_negative_consent_version,
)

_MISSING = object()
_TRUE_STRINGS = frozenset({"true", "1"})
_FALSE_STRINGS = frozenset({"false", "0"})


def _parse_strict_is_deleted(value: Any) -> bool:
    """Strictly parse `is_deleted` without treating null or arbitrary strings as active/deleted."""
    if value is None:
        raise ValueError("Document 'is_deleted' status cannot be null; deletion state is unknown.")
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        if value in (0, 1):
            return bool(value)
        raise ValueError("Invalid integer for 'is_deleted'; expected 0 or 1.")
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in _TRUE_STRINGS:
            return True
        if normalized in _FALSE_STRINGS:
            return False
        raise ValueError("Invalid boolean string for 'is_deleted'; expected 'true', 'false', '1', or '0'.")
    raise ValueError(f"Unsupported type '{type(value).__name__}' for 'is_deleted'.")


def _is_document_deleted(doc: Any) -> bool:
    """Resolve whether a document dict or ORM object is soft-deleted, defaulting missing attributes to False."""
    raw = doc.get("is_deleted", _MISSING) if isinstance(doc, dict) else getattr(doc, "is_deleted", _MISSING)
    if raw is _MISSING:
        return False
    return _parse_strict_is_deleted(raw)


def _redact_withdrawn_selfie_doc(doc: Any) -> Any:
    """Redact retained LIVE_SELFIE telemetry on normal CaseResponse reads when consent is WITHDRAWN."""
    raw_type = doc.get("doc_type") if isinstance(doc, dict) else getattr(doc, "doc_type", None)
    if str(raw_type or "").strip().upper() != "LIVE_SELFIE":
        return doc

    if isinstance(doc, dict):
        f_res = doc.get("forensic_result")
        keep_consent_stub = (
            isinstance(f_res, dict)
            and str(f_res.get("ela_anomaly_detected") or "").upper() == "CONSENT_REQUIRED"
            and f_res.get("ela_heatmap_path") is None
        )
        redacted = dict(doc)
        redacted["original_filename"] = "[WITHDRAWN_LEGAL_HOLD_RESTRICTED]"
        redacted["derived_path"] = None
        redacted["ocr_result"] = None
        if not keep_consent_stub:
            redacted["forensic_result"] = None
        return redacted

    f_obj = getattr(doc, "forensic_result", None)
    keep_consent_stub = (
        f_obj is not None
        and str(getattr(f_obj, "ela_anomaly_detected", "") or "").upper() == "CONSENT_REQUIRED"
        and getattr(f_obj, "ela_heatmap_path", None) is None
    )
    return {
        "document_id": doc.document_id,
        "case_id": doc.case_id,
        "original_filename": "[WITHDRAWN_LEGAL_HOLD_RESTRICTED]",
        "mime_type": doc.mime_type,
        "file_size": doc.file_size,
        "sha256_hash": doc.sha256_hash,
        "encryption_key_id": doc.encryption_key_id,
        "doc_type": doc.doc_type,
        "processing_status": doc.processing_status,
        "upload_timestamp": doc.upload_timestamp,
        "expires_at": doc.expires_at,
        "legal_hold": doc.legal_hold,
        "legal_hold_reason": doc.legal_hold_reason,
        "legal_hold_at": doc.legal_hold_at,
        "is_deleted": False,
        "deleted_at": None,
        "derived_path": None,
        "ocr_result": None,
        "forensic_result": f_obj if keep_consent_stub else None,
    }


class OCRResultResponse(BaseModel):
    id: str
    document_id: str
    extracted_text: Optional[str] = None
    structured_fields: Dict[str, Any] = Field(default_factory=dict)
    ocr_confidence: Optional[float] = None
    processing_metadata: Dict[str, Any] = Field(default_factory=dict)
    created_at: datetime

    @field_validator("structured_fields", "processing_metadata", mode="before")
    @classmethod
    def _coerce_none_dict(cls, value: Any) -> Dict[str, Any]:
        return value if isinstance(value, dict) else {}

    @model_validator(mode="after")
    def _sync_unexecuted_confidence(self) -> "OCRResultResponse":
        meta = self.processing_metadata or {}
        state = str(meta.get("analysis_state") or "").upper()
        engine = str(meta.get("engine") or "").upper()
        if (
            engine == "SKIPPED_SELFIE"
            or state in ("NOT_APPLICABLE", "NOT_CONFIGURED", "EXECUTION_ERROR", "NOT_PRESENT")
            or ("extraction_confidence" in meta and meta.get("extraction_confidence") is None)
        ):
            self.ocr_confidence = None
        return self

    model_config = ConfigDict(from_attributes=True)


class DocumentForensicResponse(BaseModel):
    id: str
    document_id: str
    ela_score: Optional[float] = 0.0
    ela_anomaly_detected: str = "NO_ELA_ANOMALY_DETECTED"
    ela_heatmap_path: Optional[str] = None
    noise_variance: Optional[float] = 0.0
    noise_status: str = "UNIFORM"
    copy_move_clones_found: Optional[float] = 0.0
    compression_artifacts: Dict[str, Any] = Field(default_factory=dict)
    suspicious_regions: List[Dict[str, Any]] = Field(default_factory=list)
    blur_score: Optional[float] = 0.0
    image_quality: str = "GOOD"
    created_at: datetime

    @field_validator("ela_anomaly_detected", mode="before")
    @classmethod
    def _coerce_ela_status(cls, value: Any) -> str:
        return str(value) if value is not None else "NO_ELA_ANOMALY_DETECTED"

    @field_validator("noise_status", mode="before")
    @classmethod
    def _coerce_noise_status(cls, value: Any) -> str:
        return str(value) if value is not None else "UNIFORM"

    @field_validator("image_quality", mode="before")
    @classmethod
    def _coerce_image_quality(cls, value: Any) -> str:
        return str(value) if value is not None else "GOOD"

    @field_validator("compression_artifacts", mode="before")
    @classmethod
    def _coerce_none_dict(cls, value: Any) -> Dict[str, Any]:
        if not isinstance(value, dict):
            return {}
        # Strip server-side filesystem paths before serializing preprocessing metadata.
        sanitized = dict(value)
        preproc = sanitized.get("preprocessing")
        if isinstance(preproc, dict) and "preprocessed_image_path" in preproc:
            preproc_clean = dict(preproc)
            raw_path = preproc_clean.pop("preprocessed_image_path", None)
            preproc_clean.setdefault("preprocessed_preview_available", bool(raw_path))
            sanitized["preprocessing"] = preproc_clean
        return sanitized

    @field_validator("suspicious_regions", mode="before")
    @classmethod
    def _coerce_none_list(cls, value: Any) -> List[Dict[str, Any]]:
        return value if isinstance(value, list) else []

    model_config = ConfigDict(from_attributes=True)


class CaseAnalysisResponse(BaseModel):
    id: str
    case_id: str
    face_analysis: Dict[str, Any] = Field(default_factory=dict)
    qr_mrz_analysis: Dict[str, Any] = Field(default_factory=dict)
    cross_document_analysis: Dict[str, Any] = Field(default_factory=dict)
    synthetic_media_analysis: Dict[str, Any] = Field(default_factory=dict)
    risk_breakdown: Dict[str, Any] = Field(default_factory=dict)
    trust_score: Optional[float] = None
    final_risk_level: str = "INCONCLUSIVE"
    created_at: datetime
    updated_at: datetime

    @field_validator(
        "face_analysis",
        "qr_mrz_analysis",
        "cross_document_analysis",
        "synthetic_media_analysis",
        "risk_breakdown",
        mode="before",
    )
    @classmethod
    def _coerce_none_dict(cls, value: Any) -> Dict[str, Any]:
        return value if isinstance(value, dict) else {}

    @field_validator("final_risk_level", mode="before")
    @classmethod
    def _coerce_risk_level(cls, value: Any) -> str:
        return str(value) if value is not None else "INCONCLUSIVE"

    model_config = ConfigDict(from_attributes=True)


class DocumentResponse(BaseModel):
    document_id: str
    case_id: str
    original_filename: str
    mime_type: str
    file_size: int
    sha256_hash: str
    encryption_key_id: Optional[str] = "k1"
    doc_type: str
    processing_status: str
    upload_timestamp: datetime
    expires_at: Optional[datetime] = None
    legal_hold: bool = False
    legal_hold_reason: Optional[str] = None
    legal_hold_at: Optional[datetime] = None
    is_deleted: bool = False
    deleted_at: Optional[datetime] = None
    derived_path: Optional[str] = None
    ocr_result: Optional[OCRResultResponse] = None
    forensic_result: Optional[DocumentForensicResponse] = None

    @field_validator("is_deleted", mode="before")
    @classmethod
    def _validate_is_deleted(cls, value: Any) -> bool:
        return _parse_strict_is_deleted(value)

    model_config = ConfigDict(from_attributes=True)


class CaseCreate(BaseModel):
    title: Optional[str] = Field(default=None, max_length=200)
    notes: Optional[str] = None
    assigned_to: Optional[str] = None
    biometric_consent_granted: bool = False

    @model_validator(mode="before")
    @classmethod
    def _reject_server_controlled_consent_fields(cls, value: Any) -> Any:
        if isinstance(value, dict):
            forbidden = sorted(SERVER_CONTROLLED_CONSENT_FIELDS.intersection(value.keys()))
            if forbidden:
                raise ValueError(
                    f"Server-controlled consent lifecycle fields cannot be supplied by client input: {', '.join(forbidden)}"
                )
        return value


class CaseResponse(BaseModel):
    case_id: str
    title: Optional[str] = None
    created_by: str
    assigned_to: Optional[str] = None
    status: str
    final_risk_level: str
    trust_score: Optional[float] = None
    summary_notes: Optional[str] = None
    biometric_consent_granted: bool = False
    biometric_consent_at: Optional[datetime] = None
    biometric_consent_status: BiometricConsentStatus = BiometricConsentStatus.NOT_REQUESTED
    biometric_consent_version: int = Field(default=0, ge=0)
    biometric_consent_granted_by: Optional[str] = None
    biometric_consent_withdrawn_at: Optional[datetime] = None
    biometric_consent_withdrawn_by: Optional[str] = None
    biometric_consent_withdrawal_reason: Optional[str] = Field(default=None, max_length=255)
    biometric_erasure_status: BiometricErasureStatus = BiometricErasureStatus.NONE
    legal_hold: bool = False
    legal_hold_reason: Optional[str] = None
    legal_hold_at: Optional[datetime] = None
    retention_expires_at: Optional[datetime] = None
    analysis_run_count: int = Field(default=0, ge=0)
    risk_downgrade_blocked: bool = False
    screening_stage: Optional[str] = None
    screening_stage_detail: Optional[str] = None
    screening_stage_updated_at: Optional[datetime] = None
    latest_decision: Optional[Dict[str, Any]] = None
    latest_trust_assessment: Optional[Dict[str, Any]] = None
    created_at: datetime
    updated_at: datetime
    documents: List[DocumentResponse] = Field(default_factory=list)
    active_document_count: int = Field(default=0, ge=0)
    deleted_document_count: int = Field(default=0, ge=0)
    analysis: Optional[CaseAnalysisResponse] = None

    @field_validator("active_document_count", "deleted_document_count", mode="before")
    @classmethod
    def _reject_invalid_count_types(cls, value: Any) -> Any:
        if value is None or isinstance(value, bool):
            raise ValueError("Document counts must be non-negative integers.")
        return value

    @field_validator("biometric_consent_version", mode="before")
    @classmethod
    def _validate_consent_version(cls, value: Any) -> int:
        return validate_non_negative_consent_version(value)

    @field_validator("biometric_consent_withdrawal_reason", mode="before")
    @classmethod
    def _validate_withdrawal_reason(cls, value: Any) -> Optional[str]:
        return validate_and_sanitize_consent_reason(value)

    @model_validator(mode="before")
    @classmethod
    def _filter_active_documents(cls, value: Any) -> Any:
        if value is None:
            return value
        if isinstance(value, dict):
            raw_field = value.get("documents")
            if raw_field is None:
                raw_docs: List[Any] = []
            elif isinstance(raw_field, (list, tuple)):
                raw_docs = list(raw_field)
            else:
                # Preserve non-sequence input so Pydantic emits a standard list validation error.
                return value

            active_docs = [d for d in raw_docs if not _is_document_deleted(d)]
            deleted_in_payload = len(raw_docs) - len(active_docs)
            out = dict(value)
            out["documents"] = active_docs
            out["active_document_count"] = len(active_docs)
            if deleted_in_payload > 0:
                # Never trust stale or client-supplied deleted counts when deleted docs exist in payload.
                out["deleted_document_count"] = deleted_in_payload
            elif "deleted_document_count" not in out:
                out["deleted_document_count"] = 0

            # Legacy dict compatibility: granted=True without lifecycle status maps to GRANTED.
            granted_flag = bool(out.get("biometric_consent_granted", False))
            if "biometric_consent_status" not in out:
                out["biometric_consent_status"] = (
                    BiometricConsentStatus.GRANTED.value
                    if granted_flag
                    else BiometricConsentStatus.NOT_REQUESTED.value
                )
            if "biometric_consent_version" not in out:
                out["biometric_consent_version"] = 1 if granted_flag else 0
            raw_status_str = str(getattr(out.get("biometric_consent_status"), "value", out.get("biometric_consent_status")) or "")
            inconsistent_read = (
                raw_status_str not in (
                    BiometricConsentStatus.NOT_REQUESTED.value,
                    BiometricConsentStatus.GRANTED.value,
                    BiometricConsentStatus.WITHDRAWN.value,
                )
                or (granted_flag != (raw_status_str == BiometricConsentStatus.GRANTED.value))
            )
            if raw_status_str == BiometricConsentStatus.WITHDRAWN.value or inconsistent_read:
                out["documents"] = [_redact_withdrawn_selfie_doc(d) for d in active_docs]
                out["analysis"] = sanitize_analysis_for_withdrawn_read(out.get("analysis"))
            return out

        if hasattr(value, "documents"):
            raw_docs = list(getattr(value, "documents") or [])
            active_docs = [d for d in raw_docs if not _is_document_deleted(d)]
            deleted_count = len(raw_docs) - len(active_docs)
            granted_flag = bool(getattr(value, "biometric_consent_granted", False))
            raw_status = getattr(value, "biometric_consent_status", None)
            resolved_status = (
                raw_status
                if raw_status is not None
                else (
                    BiometricConsentStatus.GRANTED.value
                    if granted_flag
                    else BiometricConsentStatus.NOT_REQUESTED.value
                )
            )
            raw_version = getattr(value, "biometric_consent_version", None)
            resolved_version = raw_version if raw_version is not None else (1 if granted_flag else 0)
            # Fail closed if a direct SQL update modified biometric_consent_granted without updating status.
            if not granted_flag and resolved_status == BiometricConsentStatus.GRANTED.value:
                resolved_status = BiometricConsentStatus.WITHDRAWN.value
                if isinstance(resolved_version, int) and not isinstance(resolved_version, bool):
                    resolved_version = max(1, resolved_version)
            raw_erasure = getattr(value, "biometric_erasure_status", None)
            resolved_erasure = raw_erasure if raw_erasure is not None else BiometricErasureStatus.NONE.value
            status_key = str(getattr(resolved_status, "value", resolved_status))
            serialized_active_docs = (
                [_redact_withdrawn_selfie_doc(d) for d in active_docs]
                if status_key == BiometricConsentStatus.WITHDRAWN.value
                else active_docs
            )
            serialized_analysis = (
                sanitize_analysis_for_withdrawn_read(value.analysis)
                if status_key == BiometricConsentStatus.WITHDRAWN.value
                else value.analysis
            )

            # Materialize a snapshot dict so SQLAlchemy ORM relationships are never mutated in-session.
            return {
                "case_id": value.case_id,
                "title": value.title,
                "created_by": value.created_by,
                "assigned_to": value.assigned_to,
                "status": value.status,
                "final_risk_level": value.final_risk_level,
                "trust_score": value.trust_score,
                "summary_notes": value.summary_notes,
                "biometric_consent_granted": value.biometric_consent_granted,
                "biometric_consent_at": value.biometric_consent_at,
                "biometric_consent_status": resolved_status,
                "biometric_consent_version": resolved_version,
                "biometric_consent_granted_by": getattr(value, "biometric_consent_granted_by", None),
                "biometric_consent_withdrawn_at": getattr(value, "biometric_consent_withdrawn_at", None),
                "biometric_consent_withdrawn_by": getattr(value, "biometric_consent_withdrawn_by", None),
                "biometric_consent_withdrawal_reason": getattr(value, "biometric_consent_withdrawal_reason", None),
                "biometric_erasure_status": resolved_erasure,
                "legal_hold": value.legal_hold,
                "legal_hold_reason": value.legal_hold_reason,
                "legal_hold_at": value.legal_hold_at,
                "retention_expires_at": value.retention_expires_at,
                "analysis_run_count": int(getattr(value, "analysis_run_count", 0) or 0),
                "risk_downgrade_blocked": bool(getattr(value, "risk_downgrade_blocked", False)),
                "screening_stage": getattr(value, "screening_stage", None),
                "screening_stage_detail": getattr(value, "screening_stage_detail", None),
                "screening_stage_updated_at": getattr(value, "screening_stage_updated_at", None),
                "latest_decision": getattr(value, "_latest_decision_summary", None),
                "latest_trust_assessment": getattr(value, "_latest_trust_assessment_summary", None),
                "created_at": value.created_at,
                "updated_at": value.updated_at,
                "documents": serialized_active_docs,
                "active_document_count": len(active_docs),
                "deleted_document_count": deleted_count,
                "analysis": serialized_analysis,
            }
        return value

    @model_validator(mode="after")
    def _validate_consent_lifecycle_coherence(self) -> "CaseResponse":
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


class CaseUpdate(BaseModel):
    title: Optional[str] = Field(default=None, max_length=200)
    summary_notes: Optional[str] = None

    @model_validator(mode="before")
    @classmethod
    def _reject_server_controlled_consent_fields(cls, value: Any) -> Any:
        if isinstance(value, dict):
            forbidden = sorted(SERVER_CONTROLLED_CONSENT_FIELDS.intersection(value.keys()))
            if forbidden:
                raise ValueError(
                    f"Server-controlled consent lifecycle fields cannot be supplied by client input: {', '.join(forbidden)}"
                )
        return value


class CaseAssign(BaseModel):
    assigned_to: Optional[str] = Field(default=None, max_length=128)

    model_config = ConfigDict(extra="forbid")

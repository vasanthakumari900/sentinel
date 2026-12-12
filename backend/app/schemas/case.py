from datetime import datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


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
        return value if isinstance(value, dict) else {}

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

    model_config = ConfigDict(from_attributes=True)


class CaseCreate(BaseModel):
    title: Optional[str] = Field(default=None, max_length=200)
    notes: Optional[str] = None
    assigned_to: Optional[str] = None
    biometric_consent_granted: bool = False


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
    legal_hold: bool = False
    legal_hold_reason: Optional[str] = None
    legal_hold_at: Optional[datetime] = None
    retention_expires_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime
    documents: List[DocumentResponse] = []
    analysis: Optional[CaseAnalysisResponse] = None

    model_config = ConfigDict(from_attributes=True)


class CaseUpdate(BaseModel):
    title: Optional[str] = Field(default=None, max_length=200)
    summary_notes: Optional[str] = None

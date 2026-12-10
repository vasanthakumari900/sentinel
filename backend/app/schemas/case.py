from datetime import datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, ConfigDict, Field


class OCRResultResponse(BaseModel):
    id: str
    document_id: str
    extracted_text: Optional[str] = None
    structured_fields: Dict[str, Any] = {}
    ocr_confidence: float = 0.0
    processing_metadata: Dict[str, Any] = {}
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class DocumentForensicResponse(BaseModel):
    id: str
    document_id: str
    ela_score: float = 0.0
    ela_anomaly_detected: str = "NORMAL"
    ela_heatmap_path: Optional[str] = None
    noise_variance: float = 0.0
    noise_status: str = "UNIFORM"
    copy_move_clones_found: float = 0.0
    compression_artifacts: Dict[str, Any] = {}
    suspicious_regions: List[Dict[str, Any]] = []
    blur_score: float = 0.0
    image_quality: str = "GOOD"
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class CaseAnalysisResponse(BaseModel):
    id: str
    case_id: str
    face_analysis: Dict[str, Any] = {}
    qr_mrz_analysis: Dict[str, Any] = {}
    cross_document_analysis: Dict[str, Any] = {}
    synthetic_media_analysis: Dict[str, Any] = {}
    risk_breakdown: Dict[str, Any] = {}
    trust_score: float = 0.0
    final_risk_level: str = "INCONCLUSIVE"
    created_at: datetime
    updated_at: datetime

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

from datetime import datetime
from typing import Optional, Dict, Any, List
from pydantic import BaseModel, ConfigDict, Field


class OCRData(BaseModel):
    extracted_text: str
    structured_fields: Dict[str, Any] = Field(default_factory=dict)
    ocr_confidence: Optional[float] = None
    processing_metadata: Dict[str, Any] = Field(default_factory=dict)


class ForensicData(BaseModel):
    ela_score: float = 0.0
    ela_anomaly_detected: str = "NORMAL"
    noise_variance: float = 0.0
    noise_status: str = "UNIFORM"
    copy_move_clones_found: float = 0.0
    compression_artifacts: Dict[str, Any] = {}
    suspicious_regions: List[Dict[str, Any]] = []
    blur_score: float = 0.0
    image_quality: str = "GOOD"


class FaceData(BaseModel):
    face_detected_document: bool = False
    face_detected_secondary: bool = False
    similarity_score: Optional[float] = None
    match_status: str = "INCONCLUSIVE"
    confidence: Optional[float] = None
    bounding_boxes: List[Dict[str, int]] = Field(default_factory=list)
    notes: Optional[str] = None


class SyntheticMediaData(BaseModel):
    fft_power_anomaly: float = 0.0
    synthetic_risk: str = "UNCONFIGURED"
    confidence: Optional[float] = None
    spectral_features: Dict[str, Any] = Field(default_factory=dict)
    status_explanation: str = ""


class QRMRZData(BaseModel):
    qr_detected: bool = False
    qr_decoded_text: Optional[str] = None
    qr_consistent_with_ocr: Optional[bool] = None
    mrz_detected: bool = False
    mrz_raw: Optional[str] = None
    mrz_valid_checksum: Optional[bool] = None
    mrz_fields: Dict[str, Any] = {}
    notes: str = ""


class RiskPillar(BaseModel):
    name: str
    weight: float
    score: float
    status: str
    evidence: str
    confidence: Optional[float] = None

    model_config = ConfigDict(extra="allow")


class RiskBreakdown(BaseModel):
    pillars: List[RiskPillar] = Field(default_factory=list)
    final_trust_score: Optional[float] = None
    identity_trust_score: Optional[float] = None
    calibrated_probability: Optional[bool] = None
    authenticity_assurance_level: Optional[str] = None
    insufficient_evidence: Optional[bool] = None
    insufficient_usable_evidence: Optional[bool] = None
    insufficient_for_assurance: Optional[bool] = None
    evidence_sufficiency_state: Optional[str] = None
    evidence_state_reason: Optional[str] = None
    score_dimensions: Optional[Dict[str, Any]] = None
    evidence_checks: List[Dict[str, Any]] = Field(default_factory=list)
    risk_level: str
    summary: str
    contributing_factors: List[str] = Field(default_factory=list)

    model_config = ConfigDict(extra="allow")


class AnalysisResponse(BaseModel):
    case_id: str
    trust_score: Optional[float] = None
    final_risk_level: str
    face_analysis: Dict[str, Any] = Field(default_factory=dict)
    qr_mrz_analysis: Dict[str, Any] = Field(default_factory=dict)
    cross_document_analysis: Dict[str, Any] = Field(default_factory=dict)
    synthetic_media_analysis: Dict[str, Any] = Field(default_factory=dict)
    risk_breakdown: Dict[str, Any] = Field(default_factory=dict)
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)

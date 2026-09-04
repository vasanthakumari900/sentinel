from datetime import datetime
from typing import Optional, Dict, Any, List
from pydantic import BaseModel, ConfigDict


class OCRData(BaseModel):
    extracted_text: str
    structured_fields: Dict[str, Any] = {}
    ocr_confidence: float = 0.0
    processing_metadata: Dict[str, Any] = {}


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
    confidence: float = 0.0
    bounding_boxes: List[Dict[str, int]] = []
    notes: Optional[str] = None


class SyntheticMediaData(BaseModel):
    fft_power_anomaly: float = 0.0
    synthetic_risk: str = "LOW"
    confidence: float = 0.0
    spectral_features: Dict[str, Any] = {}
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
    confidence: float


class RiskBreakdown(BaseModel):
    pillars: List[RiskPillar]
    final_trust_score: float
    risk_level: str
    summary: str
    contributing_factors: List[str]


class AnalysisResponse(BaseModel):
    case_id: str
    trust_score: float
    final_risk_level: str
    face_analysis: Dict[str, Any] = {}
    qr_mrz_analysis: Dict[str, Any] = {}
    cross_document_analysis: Dict[str, Any] = {}
    synthetic_media_analysis: Dict[str, Any] = {}
    risk_breakdown: Dict[str, Any] = {}
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)

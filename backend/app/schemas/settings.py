from datetime import datetime
from typing import Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator


class SystemSettingsResponse(BaseModel):
    face_similarity_threshold: float
    ela_anomaly_threshold: float
    noise_anomaly_threshold: float
    preferred_ocr_engine: str
    blockchain_rpc_url: Optional[str] = ""
    evidence_retention_days: int = 90
    report_retention_days: int = 30
    auto_purge_enabled: bool = True
    updated_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


class SystemSettingsUpdate(BaseModel):
    face_similarity_threshold: float = Field(ge=0.30, le=0.95)
    ela_anomaly_threshold: float = Field(ge=5.0, le=60.0)
    noise_anomaly_threshold: float = Field(ge=2.0, le=60.0)
    preferred_ocr_engine: str
    blockchain_rpc_url: Optional[str] = ""
    evidence_retention_days: Optional[int] = Field(default=None, ge=1, le=3650)
    report_retention_days: Optional[int] = Field(default=None, ge=1, le=3650)
    auto_purge_enabled: Optional[bool] = None

    @field_validator("preferred_ocr_engine")
    @classmethod
    def validate_ocr_engine(cls, v: str) -> str:
        allowed = {"AUTO_SELECT", "EASYOCR_DEEP_NEURAL", "TESSERACT_OCR"}
        if v not in allowed:
            raise ValueError(f"preferred_ocr_engine must be one of {sorted(allowed)}")
        return v

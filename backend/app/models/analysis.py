import uuid
from datetime import datetime, timezone
from sqlalchemy import Column, DateTime, Float, ForeignKey, JSON, String
from sqlalchemy.orm import relationship
from app.database.base import Base
from app.core.crypto import EncryptedJSON, EncryptedText


class OCRResult(Base):
    __tablename__ = "ocr_results"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    document_id = Column(String(36), ForeignKey("documents.document_id", ondelete="CASCADE"), nullable=False, unique=True)
    extracted_text = Column(EncryptedText, nullable=True)
    structured_fields = Column(EncryptedJSON, default=dict)
    ocr_confidence = Column(Float, default=0.0)
    processing_metadata = Column(JSON, default=dict)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    document = relationship("Document", back_populates="ocr_result")


class DocumentForensic(Base):
    __tablename__ = "document_forensics"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    document_id = Column(String(36), ForeignKey("documents.document_id", ondelete="CASCADE"), nullable=False, unique=True)
    ela_score = Column(Float, default=0.0)
    ela_anomaly_detected = Column(String(64), default="NORMAL")
    ela_heatmap_path = Column(String(500), nullable=True)
    noise_variance = Column(Float, default=0.0)
    noise_status = Column(String(64), default="UNIFORM")
    copy_move_clones_found = Column(Float, default=0.0)
    compression_artifacts = Column(JSON, default=dict)
    suspicious_regions = Column(JSON, default=list)
    blur_score = Column(Float, default=0.0)
    image_quality = Column(String(30), default="GOOD")
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    document = relationship("Document", back_populates="forensic_result")


class CaseAnalysis(Base):
    __tablename__ = "case_analyses"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    case_id = Column(String(50), ForeignKey("cases.case_id", ondelete="CASCADE"), nullable=False, unique=True)

    face_analysis = Column(EncryptedJSON, default=dict)
    qr_mrz_analysis = Column(EncryptedJSON, default=dict)
    cross_document_analysis = Column(EncryptedJSON, default=dict)
    synthetic_media_analysis = Column(JSON, default=dict)

    risk_breakdown = Column(JSON, default=dict)
    trust_score = Column(Float, default=0.0)
    final_risk_level = Column(String(40), default="INCONCLUSIVE")

    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    case = relationship("ScreeningCase", back_populates="analysis")

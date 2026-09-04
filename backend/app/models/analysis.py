import uuid
from datetime import datetime, timezone
from sqlalchemy import Column, String, DateTime, Float, ForeignKey, Text, JSON
from sqlalchemy.orm import relationship
from app.database.base import Base


class OCRResult(Base):
    __tablename__ = "ocr_results"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    document_id = Column(String(36), ForeignKey("documents.document_id", ondelete="CASCADE"), nullable=False, unique=True)
    extracted_text = Column(Text, nullable=True)
    structured_fields = Column(JSON, default=dict)  # name, dob, doc_number, gender, address, etc.
    ocr_confidence = Column(Float, default=0.0)
    processing_metadata = Column(JSON, default=dict)  # engine used, char count, bounding_boxes
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))

    document = relationship("Document", back_populates="ocr_result")


class DocumentForensic(Base):
    __tablename__ = "document_forensics"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    document_id = Column(String(36), ForeignKey("documents.document_id", ondelete="CASCADE"), nullable=False, unique=True)
    ela_score = Column(Float, default=0.0)
    ela_anomaly_detected = Column(String(20), default="NORMAL")  # NORMAL, SUSPICIOUS, ANOMALOUS
    ela_heatmap_path = Column(String(500), nullable=True)
    noise_variance = Column(Float, default=0.0)
    noise_status = Column(String(30), default="UNIFORM")
    copy_move_clones_found = Column(Float, default=0.0)
    compression_artifacts = Column(JSON, default=dict)
    suspicious_regions = Column(JSON, default=list)  # [{'x': 10, 'y': 20, 'w': 100, 'h': 50, 'reason': '...'}]
    blur_score = Column(Float, default=0.0)
    image_quality = Column(String(30), default="GOOD")
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))

    document = relationship("Document", back_populates="forensic_result")


class CaseAnalysis(Base):
    __tablename__ = "case_analyses"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    case_id = Column(String(50), ForeignKey("cases.case_id", ondelete="CASCADE"), nullable=False, unique=True)
    
    # Pillar outputs
    face_analysis = Column(JSON, default=dict)  # similarity, face_detected, liveness_status, details
    qr_mrz_analysis = Column(JSON, default=dict)  # qr_data, qr_consistent, mrz_valid, mrz_fields
    cross_document_analysis = Column(JSON, default=dict)  # name_match, dob_match, number_match, discrepancies
    synthetic_media_analysis = Column(JSON, default=dict)  # fft_power, synthetic_risk, status
    
    # Aggregated explainable risk breakdown
    risk_breakdown = Column(JSON, default=dict)  # pillar scores, weights, penalties, explanations
    trust_score = Column(Float, default=0.0)
    final_risk_level = Column(String(40), default="INCONCLUSIVE")
    
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    case = relationship("ScreeningCase", back_populates="analysis")

import uuid
from datetime import datetime, timezone
from sqlalchemy import Column, String, DateTime, Integer, ForeignKey
from sqlalchemy.orm import relationship
from app.database.base import Base


class Document(Base):
    __tablename__ = "documents"

    document_id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    case_id = Column(String(50), ForeignKey("cases.case_id", ondelete="CASCADE"), nullable=False, index=True)
    original_filename = Column(String(255), nullable=False)
    storage_path = Column(String(500), nullable=False)
    derived_path = Column(String(500), nullable=True)  # Normalized/converted image path
    mime_type = Column(String(100), nullable=False)
    file_size = Column(Integer, nullable=False)
    sha256_hash = Column(String(64), nullable=False, index=True)
    doc_type = Column(String(50), default="UNKNOWN")  # AADHAAR, PAN, PASSPORT, DRIVING_LICENCE, LIVE_SELFIE, OTHER
    processing_status = Column(String(30), default="UPLOADED")  # UPLOADED, PROCESSED, FAILED
    upload_timestamp = Column(DateTime, default=lambda: datetime.now(timezone.utc))

    # Relationships
    case = relationship("ScreeningCase", back_populates="documents")
    ocr_result = relationship("OCRResult", back_populates="document", uselist=False, cascade="all, delete-orphan", lazy="selectin")
    forensic_result = relationship("DocumentForensic", back_populates="document", uselist=False, cascade="all, delete-orphan", lazy="selectin")

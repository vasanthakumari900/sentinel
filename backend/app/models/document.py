import uuid
from datetime import datetime, timezone
from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import relationship
from app.database.base import Base


class Document(Base):
    __tablename__ = "documents"

    document_id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    case_id = Column(String(50), ForeignKey("cases.case_id", ondelete="CASCADE"), nullable=False, index=True)
    original_filename = Column(String(255), nullable=False)
    storage_path = Column(String(500), nullable=False)
    derived_path = Column(String(500), nullable=True)
    mime_type = Column(String(100), nullable=False)
    file_size = Column(Integer, nullable=False)
    sha256_hash = Column(String(64), nullable=False, index=True)
    encryption_key_id = Column(String(32), default="k1", nullable=True, index=True)
    doc_type = Column(String(50), default="UNKNOWN")
    processing_status = Column(String(30), default="UPLOADED")
    upload_timestamp = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    expires_at = Column(DateTime(timezone=True), nullable=True, index=True)
    legal_hold = Column(Boolean, default=False, nullable=False)
    legal_hold_reason = Column(String(255), nullable=True)
    legal_hold_by = Column(String(36), nullable=True)
    legal_hold_at = Column(DateTime(timezone=True), nullable=True)
    is_deleted = Column(Boolean, default=False, nullable=False, index=True)
    deleted_at = Column(DateTime(timezone=True), nullable=True)
    deleted_by = Column(String(36), nullable=True)
    deletion_reason = Column(String(255), nullable=True)

    case = relationship("ScreeningCase", back_populates="documents")
    ocr_result = relationship("OCRResult", back_populates="document", uselist=False, cascade="all, delete-orphan", lazy="selectin")
    forensic_result = relationship("DocumentForensic", back_populates="document", uselist=False, cascade="all, delete-orphan", lazy="selectin")

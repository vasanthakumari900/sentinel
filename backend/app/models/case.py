import uuid
from datetime import datetime, timezone
from sqlalchemy import Boolean, Column, DateTime, Float, ForeignKey, String
from sqlalchemy.orm import relationship
from app.core.crypto import EncryptedText
from app.database.base import Base


class ScreeningCase(Base):
    __tablename__ = "cases"

    case_id = Column(String(50), primary_key=True, default=lambda: f"CAS-{uuid.uuid4().hex[:8].upper()}")
    title = Column(EncryptedText, nullable=True)
    created_by = Column(String(36), ForeignKey("users.id"), nullable=False, index=True)
    assigned_to = Column(String(36), ForeignKey("users.id"), nullable=True, index=True)
    status = Column(String(30), default="PENDING", index=True)  # PENDING, PROCESSING, COMPLETED, FAILED
    final_risk_level = Column(String(40), default="INCONCLUSIVE")
    trust_score = Column(Float, nullable=True)
    summary_notes = Column(EncryptedText, nullable=True)
    biometric_consent_granted = Column(Boolean, default=False, nullable=False)
    biometric_consent_at = Column(DateTime(timezone=True), nullable=True)
    legal_hold = Column(Boolean, default=False, nullable=False)
    legal_hold_reason = Column(String(255), nullable=True)
    legal_hold_by = Column(String(36), nullable=True)
    legal_hold_at = Column(DateTime(timezone=True), nullable=True)
    retention_expires_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    documents = relationship("Document", back_populates="case", cascade="all, delete-orphan", lazy="selectin")
    analysis = relationship("CaseAnalysis", back_populates="case", uselist=False, cascade="all, delete-orphan", lazy="selectin")
    reports = relationship("ReportArtifact", back_populates="case", cascade="all, delete-orphan", lazy="selectin")

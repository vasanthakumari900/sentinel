import uuid
from datetime import datetime, timezone
from sqlalchemy import Column, String, DateTime, Float, ForeignKey, Text
from sqlalchemy.orm import relationship
from app.database.base import Base


class ScreeningCase(Base):
    __tablename__ = "cases"

    case_id = Column(String(50), primary_key=True, default=lambda: f"CAS-{uuid.uuid4().hex[:8].upper()}")
    title = Column(String(200), nullable=True)
    created_by = Column(String(36), ForeignKey("users.id"), nullable=False)
    status = Column(String(30), default="PENDING", index=True)  # PENDING, PROCESSING, COMPLETED, FAILED
    final_risk_level = Column(String(40), default="INCONCLUSIVE")  # LOW_RISK, REQUIRES_REVIEW, SUSPICIOUS, HIGH_FRAUD_RISK, INCONCLUSIVE
    trust_score = Column(Float, nullable=True)  # 0.0 to 100.0
    summary_notes = Column(Text, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    # Relationships
    documents = relationship("Document", back_populates="case", cascade="all, delete-orphan", lazy="selectin")
    analysis = relationship("CaseAnalysis", back_populates="case", uselist=False, cascade="all, delete-orphan", lazy="selectin")

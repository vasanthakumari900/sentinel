import uuid
from datetime import datetime, timezone
from sqlalchemy import CheckConstraint, Column, DateTime, ForeignKey, Index, String, Text, text
from app.database.base import Base


class ManualRiskOverride(Base):
    __tablename__ = "manual_risk_overrides"
    __table_args__ = (
        CheckConstraint(
            "status IN ('PENDING', 'APPROVED', 'REJECTED')",
            name="ck_manual_risk_overrides_status",
        ),
        Index(
            "uq_manual_risk_override_pending_case",
            "case_id",
            unique=True,
            sqlite_where=text("status = 'PENDING'"),
            postgresql_where=text("status = 'PENDING'"),
        ),
    )

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    case_id = Column(
        String(50),
        ForeignKey("cases.case_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    original_risk_level = Column(String(40), nullable=False)
    requested_risk_level = Column(String(40), nullable=False)
    reason = Column(Text, nullable=False)
    requested_by = Column(String(36), ForeignKey("users.id"), nullable=False)
    requested_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    status = Column(String(20), default="PENDING", nullable=False, index=True)
    approved_by = Column(String(36), ForeignKey("users.id"), nullable=True)
    rejected_by = Column(String(36), ForeignKey("users.id"), nullable=True)
    decided_at = Column(DateTime(timezone=True), nullable=True)
    decision_reason = Column(Text, nullable=True)

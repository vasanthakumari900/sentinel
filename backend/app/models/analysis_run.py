import uuid
from datetime import datetime, timezone
from sqlalchemy import Boolean, Column, DateTime, Float, ForeignKey, Integer, JSON, String, UniqueConstraint, text
from sqlalchemy.orm import relationship
from app.database.base import Base


class CaseAnalysisRun(Base):
    """Append-only history of every case analysis run.

    Each row keeps the risk summary of one run. Rows are never updated to a
    lower risk and are never deleted by reprocessing. Biometric values are not
    stored here; only a reference flag is kept, and it is cleared when consent
    is withdrawn.
    """

    __tablename__ = "case_analysis_runs"
    __table_args__ = (
        UniqueConstraint("case_id", "run_number", name="uq_case_analysis_runs_case_run"),
    )

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    case_id = Column(
        String(50),
        ForeignKey("cases.case_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    run_number = Column(Integer, nullable=False, index=True)
    trigger = Column(String(40), default="MANUAL", nullable=False)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), index=True)
    created_by = Column(String(36), nullable=True)

    evidence_fingerprint = Column(String(64), nullable=True)
    evidence_fingerprint_version = Column(Integer, default=1, nullable=False)
    evidence_manifest_json = Column(JSON, nullable=True)
    biometric_manifest_minimized = Column(Boolean, default=False, server_default=text("FALSE"), nullable=False)
    evidence_count = Column(Integer, default=0, nullable=False)
    document_ids_json = Column(JSON, default=list)
    consent_version = Column(Integer, default=0, nullable=False)

    # risk_level/trust_score preserve their original meaning as the candidate
    # assessment; effective values are what the case projection retains.
    risk_level = Column(String(40), nullable=False)
    trust_score = Column(Float, nullable=True)
    effective_risk_level = Column(String(40), nullable=True)
    effective_trust_score = Column(Float, nullable=True)
    assurance_level = Column(String(60), nullable=True)
    sufficiency_state = Column(String(60), nullable=True)
    summary = Column(String(500), nullable=True)

    supersedes_run_id = Column(String(36), nullable=True)
    downgrade_blocked = Column(Boolean, default=False, nullable=False)
    blocked_reason = Column(String(500), nullable=True)

    contains_biometric_reference = Column(Boolean, default=False, nullable=False)
    biometric_scrub_state = Column(String(30), default="NONE", nullable=False)

    case = relationship("ScreeningCase", back_populates="analysis_runs")

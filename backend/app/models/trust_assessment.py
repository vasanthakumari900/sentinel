"""Immutable, append-only Evidence-Based Trust Assessment model (Phase C)."""
import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    JSON,
    String,
    UniqueConstraint,
    event,
    false,
)
from sqlalchemy.orm import relationship

from app.database.base import Base
from app.database.immutability import register_append_only_listeners


class ImmutableTrustAssessmentError(RuntimeError):
    """Raised if code attempts to mutate or delete a historical TrustAssessment row."""


class TrustAssessment(Base):
    """Immutable, append-only record of an evidence-based trust assessment.

    Strictly separate from `CaseDecision` (Phase B PASS/REVIEW/FAIL) and
    `CaseAnalysis` (V9 non-probabilistic risk index). Every screening run
    appends a new `version_number` row; historical assessments are never
    overwritten.
    """

    __tablename__ = "trust_assessments"
    __table_args__ = (
        CheckConstraint("version_number >= 1", name="ck_trust_assessments_version_pos"),
        CheckConstraint(
            "trust_score IS NULL OR (trust_score >= 0.0 AND trust_score <= 100.0)",
            name="ck_trust_assessments_score_range",
        ),
        CheckConstraint(
            "evidence_completeness >= 0.0 AND evidence_completeness <= 100.0",
            name="ck_trust_assessments_completeness_range",
        ),
        CheckConstraint(
            "verification_coverage >= 0.0 AND verification_coverage <= 100.0",
            name="ck_trust_assessments_coverage_range",
        ),
        UniqueConstraint("case_id", "version_number", name="uq_trust_assessments_case_version"),
    )

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    case_id = Column(
        String(50),
        ForeignKey("cases.case_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    document_id = Column(String(36), nullable=True, index=True)
    version_number = Column(Integer, nullable=False, index=True)

    trust_score = Column(Float, nullable=True)
    score_interpretation = Column(String(50), nullable=False)
    evidence_completeness = Column(Float, nullable=False, default=0.0)
    verification_coverage = Column(Float, nullable=False, default=0.0)
    confidence_indicator = Column(String(30), nullable=False, default="INSUFFICIENT")
    authenticity_verified = Column(Boolean, default=False, server_default=false(), nullable=False)

    category_scores = Column(JSON, default=dict)
    evidence_items = Column(JSON, default=list)
    coverage_summary = Column(JSON, default=dict)
    limitations = Column(JSON, default=list)

    policy_version = Column(String(40), nullable=False, index=True)
    engine_version = Column(String(40), nullable=False)
    source_screening_run_id = Column(String(36), nullable=True)
    source_decision_id = Column(String(36), nullable=True)
    previous_assessment_id = Column(String(36), nullable=True)

    created_by = Column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
        index=True,
    )

    case = relationship("ScreeningCase", back_populates="trust_assessments")


@event.listens_for(TrustAssessment, "before_update")
def _prevent_assessment_update(mapper, connection, target) -> None:
    raise ImmutableTrustAssessmentError("TrustAssessment records are append-only and cannot be modified.")


@event.listens_for(TrustAssessment, "before_delete")
def _prevent_assessment_delete(mapper, connection, target) -> None:
    raise ImmutableTrustAssessmentError("TrustAssessment records are append-only and cannot be deleted via ORM.")


register_append_only_listeners()

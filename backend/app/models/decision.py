"""Append-only explainable screening decision model (Phase B + Phase B.1 hardening)."""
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
    Text,
    UniqueConstraint,
    event,
    false,
)
from sqlalchemy.orm import relationship

from app.database.base import Base
from app.database.immutability import register_append_only_listeners


class ImmutableDecisionError(RuntimeError):
    """Raised if code attempts to mutate or delete a historical CaseDecision row."""


class CaseDecision(Base):
    """Immutable, append-only record of an automated decision, review, adjudication, or override.

    Every automated screening run, human review comment, human adjudication
    (including two-person FAIL confirmation), and administrative override appends
    a new row with an incremented `version_number`. Historical decisions are never
    overwritten in place.
    """

    __tablename__ = "case_decisions"
    __table_args__ = (
        CheckConstraint("decision IN ('PASS', 'REVIEW', 'FAIL')", name="ck_case_decisions_outcome"),
        CheckConstraint(
            "decision_type IN ('AUTOMATED', 'HUMAN_REVIEW', 'HUMAN_ADJUDICATION', 'HUMAN_OVERRIDE')",
            name="ck_case_decisions_type",
        ),
        CheckConstraint("version_number >= 1", name="ck_case_decisions_version_pos"),
        UniqueConstraint("case_id", "version_number", name="uq_case_decisions_case_version"),
    )

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    case_id = Column(
        String(50),
        ForeignKey("cases.case_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    version_number = Column(Integer, nullable=False, index=True)
    decision_type = Column(String(30), nullable=False, default="AUTOMATED")
    decision = Column(String(10), nullable=False, index=True)
    previous_decision = Column(String(10), nullable=True)

    decision_code = Column(String(80), nullable=False)
    decision_reason = Column(Text, nullable=False)
    confidence_level = Column(String(30), nullable=False, default="INSUFFICIENT")
    policy_version = Column(String(40), nullable=False, index=True)

    evidence_summary = Column(JSON, default=dict)
    positive_evidence = Column(JSON, default=list)
    negative_evidence = Column(JSON, default=list)
    missing_evidence = Column(JSON, default=list)
    conflicting_evidence = Column(JSON, default=list)
    mandatory_review_reasons = Column(JSON, default=list)
    rule_results = Column(JSON, default=list)
    evidence_items = Column(JSON, default=list)
    evidence_refs = Column(JSON, default=list)

    analysis_run_id = Column(String(36), nullable=True)
    trust_score_snapshot = Column(Float, nullable=True)
    risk_level_snapshot = Column(String(40), nullable=True)

    human_generated = Column(Boolean, default=False, server_default=false(), nullable=False)
    is_cryptographic_verification = Column(Boolean, default=False, server_default=false(), nullable=False)
    requires_second_review = Column(Boolean, default=False, server_default=false(), nullable=False)
    approval_status = Column(String(30), nullable=False, default="NOT_REQUIRED")

    decided_by = Column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    decided_by_name = Column(String(120), nullable=True)
    decided_by_role = Column(String(40), nullable=True)
    second_reviewer_id = Column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    second_reviewer_name = Column(String(120), nullable=True)
    second_reviewer_role = Column(String(40), nullable=True)
    review_comment = Column(Text, nullable=True)
    override_reason = Column(Text, nullable=True)
    supersedes_decision_id = Column(String(36), nullable=True)
    created_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
        index=True,
    )

    case = relationship("ScreeningCase", back_populates="decisions")


@event.listens_for(CaseDecision, "before_update")
def _prevent_decision_update(mapper, connection, target) -> None:
    raise ImmutableDecisionError("CaseDecision records are append-only and cannot be modified.")


@event.listens_for(CaseDecision, "before_delete")
def _prevent_decision_delete(mapper, connection, target) -> None:
    raise ImmutableDecisionError("CaseDecision records are append-only and cannot be deleted via ORM.")


register_append_only_listeners()

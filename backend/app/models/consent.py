"""
Biometric Consent Lifecycle Models & Authorization Contract (Stage 2A).

Future Stage 2B API Authorization Contract (not wired as endpoints in Stage 2A):
- ADMINISTRATOR: authorized to withdraw (and manage) biometric consent on any case.
- Assigned / Owner INVESTIGATOR (`created_by` or `assigned_to`): authorized to withdraw
  biometric consent on their case via `verify_case_access(..., require_write=True)`.
- VERIFICATION_OFFICER: strictly read/verify only; CANNOT withdraw biometric consent.
- Unassigned INVESTIGATOR: strictly blocked (`403`) from modifying or withdrawing consent
  on another investigator's case.

NOTE: Database columns and immutable consent event rows alone do NOT enforce
withdrawal behavior at runtime; pipeline blocking and artifact erasure belong to
subsequent Consent Service / Screening stages.
"""

import enum
import uuid
from datetime import datetime, timezone
from sqlalchemy import Boolean, CheckConstraint, Column, DateTime, ForeignKey, Integer, String, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, relationship, validates
from sqlalchemy.sql.dml import Delete, Update
from app.database.base import Base
from app.services.security.pii_redactor import sanitize_audit_text


class BiometricConsentStatus(str, enum.Enum):
    NOT_REQUESTED = "NOT_REQUESTED"
    GRANTED = "GRANTED"
    WITHDRAWN = "WITHDRAWN"


class BiometricErasureStatus(str, enum.Enum):
    NONE = "NONE"
    # Erasure is queued but not attempted or verified yet (for example after a startup repair).
    PENDING = "PENDING"
    ERASED = "ERASED"
    SUSPENDED_LEGAL_HOLD = "SUSPENDED_LEGAL_HOLD"
    PARTIAL_FAILURE = "PARTIAL_FAILURE"


class BiometricConsentAction(str, enum.Enum):
    GRANTED = "GRANTED"
    WITHDRAWN = "WITHDRAWN"


class BiometricConsentRetentionAction(str, enum.Enum):
    NONE = "NONE"
    IMMEDIATE_BIOMETRIC_PURGE = "IMMEDIATE_BIOMETRIC_PURGE"
    DEFERRED_LEGAL_HOLD = "DEFERRED_LEGAL_HOLD"


class ImmutableConsentEventError(ValueError):
    """Raised when application code attempts to mutate or delete a BiometricConsentEvent."""


class BiometricConsentEvent(Base):
    """Append-only historical record of explicit biometric consent lifecycle transitions."""

    __tablename__ = "biometric_consent_events"
    __table_args__ = (
        CheckConstraint("consent_version >= 0", name="ck_consent_events_version_nonneg"),
    )

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    case_id = Column(
        String(50),
        ForeignKey("cases.case_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    action = Column(String(30), nullable=False, index=True)
    status_before = Column(String(30), nullable=False)
    status_after = Column(String(30), nullable=False)
    consent_version = Column(Integer, nullable=False)
    actor_user_id = Column(
        String(36),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    reason = Column(String(255), nullable=True)
    created_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
        index=True,
    )
    retention_action = Column(
        String(50),
        default=BiometricConsentRetentionAction.NONE.value,
        nullable=False,
    )
    legal_hold_active = Column(Boolean, default=False, nullable=False)

    case = relationship("ScreeningCase", back_populates="consent_events")

    @validates("reason")
    def _sanitize_reason(self, key: str, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = sanitize_audit_text(str(value), max_len=255)
        return cleaned if cleaned else None


@event.listens_for(BiometricConsentEvent, "before_update")
def _block_consent_event_update(mapper, connection, target) -> None:
    raise ImmutableConsentEventError("BiometricConsentEvent records are append-only and cannot be modified.")


@event.listens_for(BiometricConsentEvent, "before_delete")
def _block_consent_event_delete(mapper, connection, target) -> None:
    raise ImmutableConsentEventError("BiometricConsentEvent records are append-only and cannot be deleted.")


@event.listens_for(Session, "do_orm_execute")
def _block_bulk_consent_event_mutation(execute_state) -> None:
    if not (execute_state.is_update or execute_state.is_delete):
        return
    statement = execute_state.statement
    table = getattr(statement, "table", None)
    if table is not None and table.name == BiometricConsentEvent.__tablename__:
        raise ImmutableConsentEventError(
            "BiometricConsentEvent table is append-only; bulk ORM update/delete is forbidden."
        )


@event.listens_for(Engine, "before_execute")
def _block_engine_consent_event_dml(conn, clauseelement, multiparams, params, execution_options) -> None:
    if isinstance(clauseelement, (Update, Delete)):
        target_table = getattr(clauseelement, "table", None)
        if target_table is not None and target_table.name == BiometricConsentEvent.__tablename__:
            raise ImmutableConsentEventError(
                "BiometricConsentEvent table is append-only; bulk/table UPDATE or DELETE is forbidden."
            )

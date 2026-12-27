import uuid
from datetime import datetime, timezone
from typing import Any, Optional
from sqlalchemy import Boolean, CheckConstraint, Column, DateTime, Float, ForeignKey, Integer, String, false, text
from sqlalchemy.orm import relationship, validates
from app.core.crypto import EncryptedText
from app.database.base import Base
from app.models.consent import BiometricConsentStatus, BiometricErasureStatus
from app.services.security.pii_redactor import sanitize_audit_text


class ScreeningCase(Base):
    __tablename__ = "cases"
    __table_args__ = (
        CheckConstraint("biometric_consent_version >= 0", name="ck_cases_biometric_consent_version_nonneg"),
    )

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
    biometric_consent_status = Column(
        String(30),
        default=BiometricConsentStatus.NOT_REQUESTED.value,
        nullable=False,
        index=True,
    )
    biometric_consent_version = Column(Integer, default=0, nullable=False)
    biometric_consent_granted_by = Column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    biometric_consent_withdrawn_at = Column(DateTime(timezone=True), nullable=True)
    biometric_consent_withdrawn_by = Column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    biometric_consent_withdrawal_reason = Column(String(255), nullable=True)
    biometric_erasure_status = Column(
        String(30),
        default=BiometricErasureStatus.NONE.value,
        nullable=False,
    )
    legal_hold = Column(Boolean, default=False, nullable=False)
    legal_hold_reason = Column(String(255), nullable=True)
    legal_hold_by = Column(String(36), nullable=True)
    legal_hold_at = Column(DateTime(timezone=True), nullable=True)
    retention_expires_at = Column(DateTime(timezone=True), nullable=True)
    is_deleted = Column(Boolean, default=False, nullable=False, index=True)
    deleted_at = Column(DateTime(timezone=True), nullable=True)
    deleted_by = Column(String(36), nullable=True)
    deletion_status = Column(String(30), nullable=True)
    analysis_run_count = Column(Integer, default=0, nullable=False, server_default=text("0"))
    risk_downgrade_blocked = Column(Boolean, default=False, nullable=False, server_default=false())
    screening_stage = Column(String(60), nullable=True)
    screening_stage_detail = Column(String(255), nullable=True)
    screening_stage_updated_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    documents = relationship("Document", back_populates="case", cascade="all, delete-orphan", lazy="selectin")
    analysis = relationship("CaseAnalysis", back_populates="case", uselist=False, cascade="all, delete-orphan", lazy="selectin")
    analysis_runs = relationship(
        "CaseAnalysisRun",
        back_populates="case",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="CaseAnalysisRun.run_number",
    )
    reports = relationship("ReportArtifact", back_populates="case", cascade="all, delete-orphan", lazy="selectin")
    consent_events = relationship(
        "BiometricConsentEvent",
        back_populates="case",
        cascade="save-update, merge",
        passive_deletes=True,
        order_by="BiometricConsentEvent.created_at",
    )
    decisions = relationship(
        "CaseDecision",
        back_populates="case",
        cascade="save-update, merge",
        passive_deletes=True,
        order_by="CaseDecision.version_number",
    )
    trust_assessments = relationship(
        "TrustAssessment",
        back_populates="case",
        cascade="save-update, merge",
        passive_deletes=True,
        order_by="TrustAssessment.version_number",
    )

    def __init__(self, **kwargs: Any):
        granted = bool(kwargs.get("biometric_consent_granted", False))
        kwargs.setdefault("biometric_consent_granted", granted)
        status_arg = kwargs.get("biometric_consent_status")
        if hasattr(status_arg, "value"):
            status_arg = status_arg.value
            kwargs["biometric_consent_status"] = status_arg

        if status_arg is None:
            if granted:
                kwargs["biometric_consent_status"] = BiometricConsentStatus.GRANTED.value
                kwargs.setdefault("biometric_consent_version", 1)
                if kwargs.get("biometric_consent_at") is None:
                    kwargs["biometric_consent_at"] = datetime.now(timezone.utc)
            else:
                kwargs["biometric_consent_status"] = BiometricConsentStatus.NOT_REQUESTED.value
                kwargs.setdefault("biometric_consent_version", 0)
        elif status_arg == BiometricConsentStatus.GRANTED.value:
            kwargs.setdefault("biometric_consent_version", 1)

        erasure_arg = kwargs.get("biometric_erasure_status")
        if erasure_arg is None:
            kwargs["biometric_erasure_status"] = BiometricErasureStatus.NONE.value
        elif hasattr(erasure_arg, "value"):
            kwargs["biometric_erasure_status"] = erasure_arg.value

        super().__init__(**kwargs)

    @validates("biometric_consent_withdrawal_reason")
    def _sanitize_withdrawal_reason(self, key: str, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = sanitize_audit_text(str(value), max_len=255)
        return cleaned if cleaned else None

import logging
import os
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Set, Tuple
from fastapi import HTTPException, Request, status
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from app.api.deps import get_client_ip, verify_case_access
from app.core.config import settings
from app.core.logging_utils import PIIRedactionFilter
from app.models.analysis import CaseAnalysis, DocumentForensic, OCRResult
from app.models.analysis_run import CaseAnalysisRun
from app.models.blockchain import BlockchainRecord
from app.models.case import ScreeningCase
from app.models.consent import (
    BiometricConsentAction,
    BiometricConsentEvent,
    BiometricConsentRetentionAction,
    BiometricConsentStatus,
    BiometricErasureStatus,
)
from app.models.document import Document
from app.models.report import ReportArtifact
from app.models.user import User, UserRole
from app.schemas.consent import (
    BiometricConsentEventResponse,
    BiometricConsentLifecycleState,
    BiometricConsentStatusResponse,
    BiometricConsentWithdrawResponse,
    BiometricDisposalSummary,
    CONSENT_WITHDRAWAL_ALLOWED_ROLES,
    UpdatedCaseRiskSummary,
    validate_and_sanitize_consent_reason,
)
from app.services.ai.risk_engine import risk_engine
from app.services.security.analysis_history_service import (
    apply_effective_risk,
    build_evidence_fingerprint,
    case_has_prior_assessment,
    evaluate_downgrade_block,
    latest_approved_manual_override,
    latest_run,
    next_run_number,
    scrub_case_analysis_runs,
    strongest_assessment,
    strongest_prior_assessment,
)
from app.services.security.audit_service import audit_service
from app.services.security.pii_redactor import sanitize_audit_text
from app.services.storage.storage_service import storage_service

logger = logging.getLogger("sentinel.consent")
if not any(isinstance(f, PIIRedactionFilter) for f in logger.filters):
    logger.addFilter(PIIRedactionFilter())


# Dialects with reviewed consent-withdrawal locking semantics:
# PostgreSQL uses SELECT ... FOR UPDATE, SQLite uses a conditional CAS UPDATE.
_SUPPORTED_WITHDRAWAL_DIALECTS = frozenset({"sqlite", "postgresql"})


def resolve_session_dialect_name(db: AsyncSession) -> Optional[str]:
    """Resolve the session's dialect name without guessing.

    Checks `db.bind` first, then `db.get_bind()`. Returns `None` when no bind or
    dialect name can be inspected, so callers can fail closed instead of
    assuming SQLite semantics on an unknown database.
    """
    bind = getattr(db, "bind", None)
    if bind is None:
        get_bind = getattr(db, "get_bind", None)
        if callable(get_bind):
            try:
                bind = get_bind()
            except Exception:  # noqa: BLE001 - fail closed, never guess
                bind = None
    dialect = getattr(bind, "dialect", None) if bind is not None else None
    name = getattr(dialect, "name", None)
    if not isinstance(name, str):
        return None
    normalized = name.strip().lower()
    return normalized or None


def _to_utc(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _is_selfie_doc(doc: Document) -> bool:
    return str(getattr(doc, "doc_type", "") or "").strip().upper() == "LIVE_SELFIE"


def _has_meaningful_biometric_metrics(analysis: Optional[CaseAnalysis]) -> bool:
    """Return True if CaseAnalysis still holds non-scrubbed biometric face or synthetic metrics."""
    if analysis is None:
        return False
    face = analysis.face_analysis if isinstance(analysis.face_analysis, dict) else {}
    synth = analysis.synthetic_media_analysis if isinstance(analysis.synthetic_media_analysis, dict) else {}
    risk_bd = analysis.risk_breakdown if isinstance(analysis.risk_breakdown, dict) else {}

    face_state = str(face.get("analysis_state") or "").upper()
    face_status = str(face.get("match_status") or "").upper()
    if face_state not in ("", "CONSENT_WITHDRAWN", "CONSENT_REQUIRED", "NOT_APPLICABLE") or (
        face_status not in ("", "CONSENT_WITHDRAWN", "CONSENT_REQUIRED", "INCONCLUSIVE")
    ):
        return True
    if (
        face.get("similarity_score") is not None
        or face.get("confidence") is not None
        or bool(face.get("document_face_boxes"))
        or bool(face.get("face_detected_secondary"))
        or bool(face.get("selfie_uploaded"))
    ):
        return True

    synth_state = str(synth.get("analysis_state") or "").upper()
    if synth_state not in ("", "CONSENT_WITHDRAWN", "CONSENT_REQUIRED", "NOT_APPLICABLE", "NOT_PRESENT", "NOT_CONFIGURED"):
        return True
    if (
        synth.get("azimuthal_variance") is not None
        or synth.get("high_freq_ratio") is not None
        or synth.get("confidence") is not None
        or synth.get("applicable") is True
    ):
        return True

    for chk in risk_bd.get("evidence_checks") or []:
        if not isinstance(chk, dict):
            continue
        if chk.get("check_id") in ("face_comparison", "synthetic_media_fft"):
            if chk.get("availability") == "EXECUTED" or chk.get("normalized_score") is not None:
                return True
    return False


def _select_worst_case_qr_local(per_doc_qr: List[Dict[str, Any]]) -> Dict[str, Any]:
    priority = {
        "INCONSISTENT": 5,
        "CODE_UNREADABLE": 4,
        "INCONCLUSIVE": 3,
        "INCONCLUSIVE_FORMAT": 3,
        "CONSISTENT": 2,
        "NOT_PRESENT": 1,
    }
    if not per_doc_qr:
        return {"detected": False, "consistency_status": "NOT_PRESENT"}
    return max(
        per_doc_qr,
        key=lambda q: (
            priority.get(str(q.get("consistency_status") or "NOT_PRESENT").upper(), 3),
            1 if q.get("applicable_for_doc_type") else 0,
            1 if q.get("detected") else 0,
        ),
    )


def _select_worst_case_mrz_local(per_doc_mrz: List[Dict[str, Any]]) -> Dict[str, Any]:
    if not per_doc_mrz:
        return {
            "mrz_detected": False,
            "checksum_valid": None,
            "ocr_consistency_status": "NOT_PRESENT",
            "document_authenticity_verified": False,
        }

    def _rank(m: Dict[str, Any]) -> Tuple[int, int, int]:
        detected = bool(m.get("mrz_detected"))
        chk = m.get("checksum_valid")
        struct_ok = bool(m.get("structure_valid", False))
        ocr_st = str(m.get("ocr_consistency_status") or "NOT_PRESENT").upper()
        if detected and (chk is False or not struct_ok):
            tier = 5
        elif detected and (ocr_st == "MISMATCH" or bool(m.get("discrepancies_with_ocr"))):
            tier = 4
        elif detected and (ocr_st == "INCONCLUSIVE" or chk is None):
            tier = 3
        elif detected and chk is True and ocr_st == "CONSISTENT":
            tier = 2
        else:
            tier = 1
        return (tier, 1 if m.get("applicable_for_doc_type") else 0, 1 if detected else 0)

    return max(per_doc_mrz, key=_rank)


class ImmutableSnapshotError(AttributeError):
    """Frozen dataclasses already reject attribute mutation cleanly."""


@dataclass(frozen=True)
class BiometricConsentSnapshot:
    """Immutable case biometric consent snapshot captured before screening worker execution."""

    case_id: str
    biometric_consent_status: str
    biometric_consent_version: int
    biometric_consent_granted: bool
    raw_consent_status: str
    raw_consent_granted: bool
    has_inconsistent_state: bool
    biometric_processing_allowed: bool
    captured_at: datetime


@dataclass
class PostPipelineConsentCheckResult:
    """Result of locked / atomic post-pipeline consent verification."""

    valid: bool
    reason_code: str
    current_status: Optional[str]
    current_version: Optional[int]
    protected_persisted_paths: Set[str] = field(default_factory=set)
    held_selfie_doc_ids: Set[str] = field(default_factory=set)
    locked_case: Optional[ScreeningCase] = None
    locked_docs: List[Document] = field(default_factory=list)
    locked_analysis: Optional[CaseAnalysis] = None


def _collect_protected_persisted_paths(docs: List[Document]) -> Set[str]:
    """Collect absolute and raw paths for all active/held persisted documents & forensic artifacts."""
    protected: Set[str] = set()
    for doc in docs:
        if bool(getattr(doc, "is_deleted", False)):
            continue
        forensic_row = getattr(doc, "forensic_result", None)
        candidates = (
            getattr(doc, "storage_path", None),
            getattr(doc, "derived_path", None),
            getattr(forensic_row, "ela_heatmap_path", None) if forensic_row is not None else None,
        )
        for cand in candidates:
            if cand and str(cand).strip():
                raw = str(cand)
                protected.add(raw)
                protected.add(os.path.abspath(raw))
    return protected


class ConsentService:
    """Centralized biometric consent lifecycle enforcement, withdrawal, disposal, and access control."""

    @staticmethod
    def get_consent_state(case: ScreeningCase) -> BiometricConsentLifecycleState:
        """Normalize case consent state fail-closed when legacy/direct-SQL fields diverge."""
        granted_flag = bool(getattr(case, "biometric_consent_granted", False))
        raw_status = getattr(case, "biometric_consent_status", None)
        status_str = (
            raw_status.value
            if hasattr(raw_status, "value")
            else str(raw_status or BiometricConsentStatus.NOT_REQUESTED.value)
        )
        raw_version = getattr(case, "biometric_consent_version", 0)
        version = raw_version if isinstance(raw_version, int) and not isinstance(raw_version, bool) else 0

        if not granted_flag and status_str == BiometricConsentStatus.GRANTED.value:
            status_str = BiometricConsentStatus.WITHDRAWN.value
            version = max(1, version)
        elif granted_flag and status_str != BiometricConsentStatus.GRANTED.value:
            # Fail closed if DB contains status=WITHDRAWN paired with stale granted=True
            granted_flag = False
            if status_str == BiometricConsentStatus.NOT_REQUESTED.value:
                status_str = BiometricConsentStatus.WITHDRAWN.value
            version = max(1, version)

        if status_str in (BiometricConsentStatus.GRANTED.value, BiometricConsentStatus.WITHDRAWN.value):
            version = max(1, version)

        raw_erasure = getattr(case, "biometric_erasure_status", BiometricErasureStatus.NONE.value)
        erasure_str = raw_erasure.value if hasattr(raw_erasure, "value") else str(raw_erasure or "NONE")

        return BiometricConsentLifecycleState(
            biometric_consent_granted=granted_flag,
            biometric_consent_at=getattr(case, "biometric_consent_at", None),
            biometric_consent_status=BiometricConsentStatus(status_str),
            biometric_consent_version=version,
            biometric_consent_granted_by=getattr(case, "biometric_consent_granted_by", None),
            biometric_consent_withdrawn_at=getattr(case, "biometric_consent_withdrawn_at", None),
            biometric_consent_withdrawn_by=getattr(case, "biometric_consent_withdrawn_by", None),
            biometric_consent_withdrawal_reason=getattr(case, "biometric_consent_withdrawal_reason", None),
            biometric_erasure_status=BiometricErasureStatus(erasure_str),
        )

    @classmethod
    def is_biometric_processing_allowed(cls, case: ScreeningCase) -> bool:
        """Allow biometric upload or processing ONLY when consent is explicitly GRANTED."""
        state = cls.get_consent_state(case)
        return (
            bool(state.biometric_consent_granted)
            and state.biometric_consent_status == BiometricConsentStatus.GRANTED
        )

    @staticmethod
    def has_inconsistent_consent_state(case: ScreeningCase) -> bool:
        """Return True if persisted consent status, boolean flag, or version contradict one another."""
        granted_flag = bool(getattr(case, "biometric_consent_granted", False))
        raw_status = getattr(case, "biometric_consent_status", None)
        status_str = (
            raw_status.value
            if hasattr(raw_status, "value")
            else str(raw_status or "")
        )
        raw_version = getattr(case, "biometric_consent_version", None)
        valid_int_version = isinstance(raw_version, int) and not isinstance(raw_version, bool)
        version = raw_version if valid_int_version else -1

        if status_str not in (
            BiometricConsentStatus.NOT_REQUESTED.value,
            BiometricConsentStatus.GRANTED.value,
            BiometricConsentStatus.WITHDRAWN.value,
        ):
            return True
        if not valid_int_version or version < 0:
            return True
        if granted_flag != (status_str == BiometricConsentStatus.GRANTED.value):
            return True
        if status_str in (BiometricConsentStatus.GRANTED.value, BiometricConsentStatus.WITHDRAWN.value) and version < 1:
            return True
        if status_str == BiometricConsentStatus.NOT_REQUESTED.value and version > 0:
            return True
        return False

    @classmethod
    def is_consent_withdrawn(cls, case: ScreeningCase) -> bool:
        """Return True when consent is explicitly WITHDRAWN or failed closed from contradictory DB flags."""
        state = cls.get_consent_state(case)
        return state.biometric_consent_status == BiometricConsentStatus.WITHDRAWN

    @classmethod
    def capture_consent_snapshot(cls, case: ScreeningCase) -> BiometricConsentSnapshot:
        """Capture an immutable point-in-time snapshot of case consent status and version."""
        raw_status_val = getattr(case, "biometric_consent_status", None)
        raw_status = (
            raw_status_val.value
            if hasattr(raw_status_val, "value")
            else str(raw_status_val or BiometricConsentStatus.NOT_REQUESTED.value)
        )
        raw_granted = bool(getattr(case, "biometric_consent_granted", False))
        raw_ver = getattr(case, "biometric_consent_version", 0)
        version = raw_ver if isinstance(raw_ver, int) and not isinstance(raw_ver, bool) else 0
        norm_state = cls.get_consent_state(case)
        inconsistent = cls.has_inconsistent_consent_state(case)
        allowed = (not inconsistent) and cls.is_biometric_processing_allowed(case)

        return BiometricConsentSnapshot(
            case_id=str(case.case_id),
            biometric_consent_status=norm_state.biometric_consent_status.value,
            biometric_consent_version=version,
            biometric_consent_granted=bool(norm_state.biometric_consent_granted),
            raw_consent_status=raw_status,
            raw_consent_granted=raw_granted,
            has_inconsistent_state=inconsistent,
            biometric_processing_allowed=allowed,
            captured_at=datetime.now(timezone.utc),
        )

    @staticmethod
    def build_case_lock_query(case_id: str, dialect_name: str):
        """Construct the case lock query, applying FOR UPDATE row locking on PostgreSQL."""
        stmt = select(ScreeningCase).where(ScreeningCase.case_id == case_id)
        if dialect_name != "sqlite":
            stmt = stmt.with_for_update()
        return stmt

    @classmethod
    def validate_snapshot_against_case(
        cls,
        snapshot: BiometricConsentSnapshot,
        current_case: Optional[ScreeningCase],
    ) -> Tuple[bool, str]:
        """Validate current persisted consent state & version against the screening-start snapshot."""
        if current_case is None:
            return False, "CASE_MISSING"

        raw_status_val = getattr(current_case, "biometric_consent_status", None)
        raw_status = (
            raw_status_val.value
            if hasattr(raw_status_val, "value")
            else str(raw_status_val or "")
        )
        raw_granted = bool(getattr(current_case, "biometric_consent_granted", False))
        raw_ver = getattr(current_case, "biometric_consent_version", 0)
        current_ver = raw_ver if isinstance(raw_ver, int) and not isinstance(raw_ver, bool) else -1
        inconsistent = cls.has_inconsistent_consent_state(current_case)
        norm_state = cls.get_consent_state(current_case)

        if snapshot.biometric_processing_allowed:
            if (
                norm_state.biometric_consent_status == BiometricConsentStatus.WITHDRAWN
                or raw_status == BiometricConsentStatus.WITHDRAWN.value
            ):
                return False, "CONSENT_WITHDRAWN"
            if current_ver != snapshot.biometric_consent_version:
                return False, "CONSENT_VERSION_CHANGED"
            if inconsistent:
                return False, "CONSENT_INCONSISTENT"
            if raw_status != BiometricConsentStatus.GRANTED.value or not raw_granted:
                return False, "CONSENT_NO_LONGER_GRANTED"
            return True, "OK"

        # Non-biometric run: ensure consent status/flag/version did not mutate mid-flight.
        if (
            raw_status != snapshot.raw_consent_status
            or raw_granted != snapshot.raw_consent_granted
            or current_ver != snapshot.biometric_consent_version
        ):
            return False, "CONSENT_STATE_CHANGED"
        return True, "OK_NON_BIOMETRIC"

    @classmethod
    async def lock_and_validate_screening_consent(
        cls,
        db: AsyncSession,
        *,
        case_id: str,
        snapshot: BiometricConsentSnapshot,
        expected_analysis_run_count: Optional[int] = None,
        rollback_before_lock: bool = True,
        sqlite_writer_lock_acquired: bool = False,
    ) -> PostPipelineConsentCheckResult:
        """
        Re-read and lock case consent state after worker-thread processing completes.

        - On PostgreSQL: acquires `SELECT ... FOR UPDATE` row lock before validating & persisting.
        - On SQLite: releases any prior read snapshot and acquires a write lock via atomic
          conditional `UPDATE` matching expected consent status, flag, and version.

        Fails closed with HTTP 503 when the dialect is unreadable or unsupported, before
        any consent validation or biometric persistence.
        """
        dialect_name = resolve_session_dialect_name(db)
        if dialect_name not in _SUPPORTED_WITHDRAWAL_DIALECTS:
            # Never guess SQLite locking semantics on an unknown or unsupported backend.
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Database dialect could not be established safely; consent validation refused.",
            )

        # Always start a clean post-pipeline transaction unless the caller acquired
        # the SQLite audit-head writer reservation first.
        if rollback_before_lock:
            await db.rollback()

        if dialect_name == "sqlite":
            expected_status = (
                BiometricConsentStatus.GRANTED.value
                if snapshot.biometric_processing_allowed
                else snapshot.raw_consent_status
            )
            expected_granted = True if snapshot.biometric_processing_allowed else snapshot.raw_consent_granted
            if sqlite_writer_lock_acquired and expected_analysis_run_count is None:
                raise ValueError("SQLite screening finalization requires an expected analysis run count.")
            cas_stmt = update(ScreeningCase).where(
                ScreeningCase.case_id == case_id,
                ScreeningCase.biometric_consent_status == expected_status,
                ScreeningCase.biometric_consent_granted.is_(expected_granted),
                ScreeningCase.biometric_consent_version == snapshot.biometric_consent_version,
            )
            if expected_analysis_run_count is not None:
                cas_stmt = cas_stmt.where(
                    ScreeningCase.analysis_run_count == expected_analysis_run_count
                )
            cas_res = await db.execute(cas_stmt.values(updated_at=datetime.now(timezone.utc)))
            cas_matched = (cas_res.rowcount or 0) == 1
            locked_case = (
                await db.execute(
                    select(ScreeningCase)
                    .where(ScreeningCase.case_id == case_id)
                    .execution_options(populate_existing=True)
                )
            ).scalars().first()
        else:
            cas_matched = True
            locked_case = (
                await db.execute(
                    cls.build_case_lock_query(case_id, dialect_name).execution_options(populate_existing=True)
                )
            ).scalars().first()

        if locked_case is None:
            await db.rollback()
            return PostPipelineConsentCheckResult(
                valid=False,
                reason_code="CASE_MISSING",
                current_status=None,
                current_version=None,
            )

        locked_docs = list(
            (
                await db.execute(
                    (select(Document).with_for_update() if dialect_name == "postgresql" else select(Document))
                    .options(selectinload(Document.ocr_result), selectinload(Document.forensic_result))
                    .where(Document.case_id == case_id)
                    .execution_options(populate_existing=True)
                )
            )
            .scalars()
            .all()
        )
        locked_analysis = (
            await db.execute(
                select(CaseAnalysis)
                .where(CaseAnalysis.case_id == case_id)
                .execution_options(populate_existing=True)
            )
        ).scalars().first()

        holds = cls.evaluate_legal_holds(locked_case, locked_docs)
        protected_paths = _collect_protected_persisted_paths(locked_docs)
        held_selfie_ids = set(holds["held_selfie_ids"])
        if holds["case_hold"]:
            held_selfie_ids.update(
                d.document_id for d in locked_docs if (not d.is_deleted) and _is_selfie_doc(d)
            )

        raw_curr_status = str(
            getattr(locked_case.biometric_consent_status, "value", locked_case.biometric_consent_status) or ""
        )
        curr_ver = int(getattr(locked_case, "biometric_consent_version", 0) or 0)

        is_valid, reason_code = cls.validate_snapshot_against_case(snapshot, locked_case)
        run_count_matches = (
            expected_analysis_run_count is None
            or int(locked_case.analysis_run_count or 0) == expected_analysis_run_count
        )
        if not run_count_matches and reason_code in ("OK", "OK_NON_BIOMETRIC"):
            is_valid = False
            reason_code = "SCREENING_STALE"
        if not cas_matched:
            is_valid = False
            if not run_count_matches and reason_code in ("OK", "OK_NON_BIOMETRIC"):
                reason_code = "SCREENING_STALE"
            elif reason_code in ("OK", "OK_NON_BIOMETRIC"):
                reason_code = "CONSENT_CONCURRENCY_CONFLICT"

        if not is_valid:
            await db.rollback()
            return PostPipelineConsentCheckResult(
                valid=False,
                reason_code=reason_code,
                current_status=raw_curr_status,
                current_version=curr_ver,
                protected_persisted_paths=protected_paths,
                held_selfie_doc_ids=held_selfie_ids,
            )

        return PostPipelineConsentCheckResult(
            valid=True,
            reason_code=reason_code,
            current_status=raw_curr_status,
            current_version=curr_ver,
            protected_persisted_paths=protected_paths,
            held_selfie_doc_ids=held_selfie_ids,
            locked_case=locked_case,
            locked_docs=locked_docs,
            locked_analysis=locked_analysis,
        )

    @staticmethod
    def evaluate_legal_holds(
        case: ScreeningCase,
        docs: List[Document],
    ) -> Dict[str, Any]:
        """Distinguish case-level holds, selfie document holds, and non-selfie document holds."""
        case_hold = bool(getattr(case, "legal_hold", False))
        active_docs = [d for d in docs if not d.is_deleted]
        held_selfie_ids = {d.document_id for d in active_docs if _is_selfie_doc(d) and bool(d.legal_hold)}
        held_non_selfie_ids = {d.document_id for d in active_docs if not _is_selfie_doc(d) and bool(d.legal_hold)}
        has_any_doc_hold = bool(held_selfie_ids or held_non_selfie_ids)

        if case_hold and has_any_doc_hold:
            scope = "MIXED"
        elif case_hold:
            scope = "CASE"
        elif has_any_doc_hold:
            scope = "DOCUMENT"
        else:
            scope = "NONE"

        return {
            "case_hold": case_hold,
            "held_selfie_ids": held_selfie_ids,
            "held_non_selfie_ids": held_non_selfie_ids,
            "any_hold_for_biometrics_or_reports": bool(case_hold or held_selfie_ids or held_non_selfie_ids),
            "any_biometric_doc_hold": bool(case_hold or held_selfie_ids),
            "scope": scope,
        }

    @staticmethod
    async def authorize_withdrawal(
        db: AsyncSession,
        case: ScreeningCase,
        current_user: User,
        request: Optional[Request] = None,
    ) -> None:
        """Enforce ADMINISTRATOR or assigned/owner INVESTIGATOR authorization (forbid VERIFICATION_OFFICER)."""
        if current_user.role not in CONSENT_WITHDRAWAL_ALLOWED_ROLES:
            await audit_service.log_event(
                db,
                action="ACCESS_DENIED",
                user_id=current_user.id,
                user_name=current_user.name,
                user_role=current_user.role,
                resource=case.case_id,
                status="DENIED",
                ip_address=get_client_ip(request) if request else None,
                details=f"Role {current_user.role} is forbidden from withdrawing biometric consent on case {case.case_id}.",
                commit=True,
            )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Operation not permitted. Only administrators or assigned investigators can withdraw biometric consent.",
            )
        await verify_case_access(case, current_user, db, request=request, require_write=True)

    @classmethod
    async def record_initial_grant_if_applicable(
        cls,
        db: AsyncSession,
        case: ScreeningCase,
        actor_user: User,
        ip_address: Optional[str] = None,
    ) -> None:
        """Record initial GRANTED attribution and immutable event when a case is created with consent=True."""
        if not bool(case.biometric_consent_granted):
            return
        if not case.biometric_consent_granted_by:
            case.biometric_consent_granted_by = actor_user.id
        case.biometric_consent_status = BiometricConsentStatus.GRANTED.value
        case.biometric_consent_version = max(1, int(case.biometric_consent_version or 1))
        if case.biometric_consent_at is None:
            case.biometric_consent_at = datetime.now(timezone.utc)

        existing_evt = (
            await db.execute(
                select(BiometricConsentEvent).where(
                    BiometricConsentEvent.case_id == case.case_id,
                    BiometricConsentEvent.action == BiometricConsentAction.GRANTED.value,
                    BiometricConsentEvent.consent_version == case.biometric_consent_version,
                )
            )
        ).scalars().first()
        if existing_evt is None:
            db.add(
                BiometricConsentEvent(
                    case_id=case.case_id,
                    action=BiometricConsentAction.GRANTED.value,
                    status_before=BiometricConsentStatus.NOT_REQUESTED.value,
                    status_after=BiometricConsentStatus.GRANTED.value,
                    consent_version=case.biometric_consent_version,
                    actor_user_id=actor_user.id,
                    reason=None,
                    retention_action=BiometricConsentRetentionAction.NONE.value,
                    legal_hold_active=bool(case.legal_hold),
                )
            )

    @classmethod
    async def assert_biometric_upload_allowed(
        cls,
        db: AsyncSession,
        case: ScreeningCase,
        actor_user: User,
        ip_address: Optional[str] = None,
    ) -> None:
        """Reject LIVE_SELFIE uploads unless explicit biometric consent is currently GRANTED."""
        if cls.is_biometric_processing_allowed(case):
            return

        withdrawn = cls.is_consent_withdrawn(case)
        await audit_service.log_event(
            db,
            action="BIOMETRIC_UPLOAD_DENIED",
            user_id=actor_user.id,
            user_name=actor_user.name,
            user_role=actor_user.role,
            resource=case.case_id,
            status="DENIED",
            ip_address=ip_address,
            details=(
                f"Rejected LIVE_SELFIE upload for case {case.case_id}: "
                f"{'biometric consent withdrawn' if withdrawn else 'explicit biometric consent not granted'}."
            ),
            commit=True,
        )
        detail = (
            "Biometric consent has been withdrawn for this screening case. Live selfie uploads are prohibited."
            if withdrawn
            else "Biometric consent has not been granted for this screening case. Grant biometric consent before uploading a live selfie."
        )
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=detail)

    @classmethod
    def _case_had_biometric_exposure(
        cls,
        case: ScreeningCase,
        docs: List[Document],
        consent_events: List[BiometricConsentEvent],
    ) -> bool:
        if any(_is_selfie_doc(d) for d in docs):
            return True
        if case.biometric_consent_at is not None or case.biometric_consent_granted_by is not None:
            return True
        if any(e.action == BiometricConsentAction.GRANTED.value for e in consent_events):
            return True
        if int(getattr(case, "biometric_consent_version", 0) or 0) > 1:
            return True
        if _has_meaningful_biometric_metrics(case.analysis):
            return True
        return False

    @classmethod
    def is_report_biometric_restricted(
        cls,
        case: ScreeningCase,
        report: ReportArtifact,
        docs: List[Document],
        consent_events: List[BiometricConsentEvent],
    ) -> bool:
        """Determine whether a ReportArtifact must be blocked from normal download fail-closed."""
        if report.is_deleted or report.deletion_reason == "BIOMETRIC_CONSENT_WITHDRAWN":
            return True
        if cls.has_inconsistent_consent_state(case):
            return True
        if not cls.is_consent_withdrawn(case):
            return False

        withdrawn_at = _to_utc(case.biometric_consent_withdrawn_at)
        rep_created = _to_utc(report.created_at)
        if withdrawn_at is None or rep_created is None:
            return True
        if not cls._case_had_biometric_exposure(case, docs, consent_events):
            return False
        return rep_created <= withdrawn_at

    @classmethod
    async def assert_document_download_allowed(
        cls,
        db: AsyncSession,
        case: ScreeningCase,
        doc: Document,
        actor_user: User,
        ip_address: Optional[str] = None,
    ) -> None:
        """Block deleted documents (410) and retained withdrawn LIVE_SELFIE files on normal routes (403)."""
        if doc.is_deleted:
            await audit_service.log_event(
                db,
                action="ACCESS_DELETED_EVIDENCE_BLOCKED",
                user_id=actor_user.id,
                user_name=actor_user.name,
                user_role=actor_user.role,
                resource=doc.document_id,
                status="DENIED",
                ip_address=ip_address,
                details=f"Blocked download attempt on securely deleted document {doc.document_id}",
                commit=True,
            )
            detail = (
                "Document biometric evidence has been deleted due to consent withdrawal."
                if doc.deletion_reason == "BIOMETRIC_CONSENT_WITHDRAWN"
                else "Document evidence has been permanently deleted per retention policy."
            )
            raise HTTPException(status_code=status.HTTP_410_GONE, detail=detail)

        if cls.is_consent_withdrawn(case) and _is_selfie_doc(doc):
            held = bool(case.legal_hold or doc.legal_hold)
            await audit_service.log_event(
                db,
                action="BIOMETRIC_LEGAL_HOLD_ACCESS_BLOCKED" if held else "ACCESS_WITHDRAWN_BIOMETRIC_BLOCKED",
                user_id=actor_user.id,
                user_name=actor_user.name,
                user_role=actor_user.role,
                resource=doc.document_id,
                status="DENIED",
                ip_address=ip_address,
                details=(
                    f"Blocked normal download of withdrawn LIVE_SELFIE document {doc.document_id} "
                    f"on case {case.case_id} (legal_hold={held})."
                ),
                commit=True,
            )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=(
                    "Access restricted: biometric consent has been withdrawn and this artifact is preserved solely under legal hold."
                    if held
                    else "Access denied: biometric consent has been withdrawn for this document."
                ),
            )

    @classmethod
    async def assert_report_download_allowed(
        cls,
        db: AsyncSession,
        case: ScreeningCase,
        report: ReportArtifact,
        docs: List[Document],
        consent_events: List[BiometricConsentEvent],
        actor_user: User,
        ip_address: Optional[str] = None,
    ) -> None:
        """Block deleted reports (410) and held pre-withdrawal biometric reports on normal routes (403)."""
        if report.is_deleted:
            await audit_service.log_event(
                db,
                action="ACCESS_DELETED_REPORT_BLOCKED",
                user_id=actor_user.id,
                user_name=actor_user.name,
                user_role=actor_user.role,
                resource=report.id,
                status="DENIED",
                ip_address=ip_address,
                details=f"Blocked download attempt on deleted report artifact {report.id}",
                commit=True,
            )
            detail = (
                "Report artifact was invalidated and deleted due to biometric consent withdrawal."
                if report.deletion_reason == "BIOMETRIC_CONSENT_WITHDRAWN"
                else "Report artifact has expired and been permanently deleted."
            )
            raise HTTPException(status_code=status.HTTP_410_GONE, detail=detail)

        if cls.is_report_biometric_restricted(case, report, docs, consent_events):
            holds = cls.evaluate_legal_holds(case, docs)
            held = holds["any_hold_for_biometrics_or_reports"]
            await audit_service.log_event(
                db,
                action="BIOMETRIC_LEGAL_HOLD_REPORT_BLOCKED" if held else "ACCESS_WITHDRAWN_REPORT_BLOCKED",
                user_id=actor_user.id,
                user_name=actor_user.name,
                user_role=actor_user.role,
                resource=report.id,
                status="DENIED",
                ip_address=ip_address,
                details=(
                    f"Blocked normal download of pre-withdrawal report {report.id} on case {case.case_id} "
                    f"(legal_hold={held})."
                ),
                commit=True,
            )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=(
                    "Access restricted: historical report contains withdrawn biometric findings and is preserved solely under legal hold."
                    if held
                    else "Access denied: historical report invalidated by biometric consent withdrawal."
                ),
            )

    @classmethod
    async def authorize_legal_hold_document_access(
        cls,
        db: AsyncSession,
        case_id: str,
        document_id: str,
        justification: str,
        current_user: User,
        request: Optional[Request] = None,
    ) -> Tuple[ScreeningCase, Document, Optional[str]]:
        """Dedicated administrator-only, justified, audited access to legally held withdrawn selfie artifacts."""
        ip_addr = get_client_ip(request) if request else None
        if current_user.role != UserRole.ADMINISTRATOR.value:
            await audit_service.log_event(
                db,
                action="ACCESS_DENIED",
                user_id=current_user.id,
                user_name=current_user.name,
                user_role=current_user.role,
                resource=document_id,
                status="DENIED",
                ip_address=ip_addr,
                details=f"Non-administrator {current_user.role} attempted legal-hold biometric document access.",
                commit=True,
            )
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Administrator role required for legal-hold biometric access.")

        case = (await db.execute(select(ScreeningCase).where(ScreeningCase.case_id == case_id))).scalars().first()
        if not case:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Screening case not found.")
        doc = (
            await db.execute(
                select(Document).where(Document.document_id == document_id, Document.case_id == case_id)
            )
        ).scalars().first()
        if not doc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found for case.")
        if not _is_selfie_doc(doc):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Legal-hold biometric disclosure endpoint applies only to LIVE_SELFIE documents.",
            )
        if doc.is_deleted:
            raise HTTPException(status_code=status.HTTP_410_GONE, detail="Biometric document has already been deleted.")
        if not cls.is_consent_withdrawn(case):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Legal-hold biometric disclosure endpoint applies only after biometric consent withdrawal.",
            )
        if not (bool(case.legal_hold) or bool(doc.legal_hold)):
            await audit_service.log_event(
                db,
                action="LEGAL_HOLD_DISCLOSURE_DENIED_NO_HOLD",
                user_id=current_user.id,
                user_name=current_user.name,
                user_role=current_user.role,
                resource=doc.document_id,
                status="DENIED",
                ip_address=ip_addr,
                details=f"Denied legal-hold biometric disclosure on {doc.document_id}: no active legal hold.",
                commit=True,
            )
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Legal-hold disclosure endpoint is permitted only when an active legal hold protects this document or case.",
            )

        return case, doc, ip_addr

    @classmethod
    async def fetch_legal_hold_document_bytes(
        cls,
        db: AsyncSession,
        case_id: str,
        document_id: str,
        justification: str,
        derived: bool,
        current_user: User,
        request: Optional[Request] = None,
    ) -> Tuple[Document, bytes]:
        case, doc, ip_addr = await cls.authorize_legal_hold_document_access(
            db, case_id, document_id, justification, current_user, request=request
        )
        target_path = doc.derived_path if (derived and doc.derived_path) else doc.storage_path
        if not target_path or not os.path.exists(target_path):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Legally held artifact file missing from disk.")
        content = storage_service.read_decrypted_bytes(target_path)

        clean_reason = sanitize_audit_text(justification, max_len=300) or "Authorized legal hold review"
        await audit_service.log_event(
            db,
            action="LEGAL_HOLD_BIOMETRIC_DOCUMENT_ACCESSED",
            user_id=current_user.id,
            user_name=current_user.name,
            user_role=current_user.role,
            resource=doc.document_id,
            status="SUCCESS",
            ip_address=ip_addr,
            details=(
                f"Administrator accessed legally-held {'derived' if derived else 'original'} biometric document "
                f"{doc.document_id} on case {case.case_id}. Justification: {clean_reason}"
            ),
            commit=True,
        )
        return doc, content

    @classmethod
    async def fetch_legal_hold_report_bytes(
        cls,
        db: AsyncSession,
        case_id: str,
        report_id: str,
        justification: str,
        current_user: User,
        request: Optional[Request] = None,
    ) -> Tuple[ReportArtifact, bytes]:
        ip_addr = get_client_ip(request) if request else None
        if current_user.role != UserRole.ADMINISTRATOR.value:
            await audit_service.log_event(
                db,
                action="ACCESS_DENIED",
                user_id=current_user.id,
                user_name=current_user.name,
                user_role=current_user.role,
                resource=report_id,
                status="DENIED",
                ip_address=ip_addr,
                details=f"Non-administrator {current_user.role} attempted legal-hold report access.",
                commit=True,
            )
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Administrator role required for legal-hold report access.")

        case = (
            await db.execute(
                select(ScreeningCase)
                .options(selectinload(ScreeningCase.documents))
                .where(ScreeningCase.case_id == case_id)
            )
        ).scalars().first()
        if not case:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Screening case not found.")

        report = (
            await db.execute(
                select(ReportArtifact).where(ReportArtifact.id == report_id, ReportArtifact.case_id == case_id)
            )
        ).scalars().first()
        if not report:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Report artifact not found for case.")
        if report.is_deleted:
            raise HTTPException(status_code=status.HTTP_410_GONE, detail="Report artifact has already been deleted.")

        holds = cls.evaluate_legal_holds(case, list(case.documents or []))
        if not cls.is_consent_withdrawn(case):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Legal-hold biometric report disclosure endpoint applies only after biometric consent withdrawal.",
            )
        if not holds["any_hold_for_biometrics_or_reports"]:
            await audit_service.log_event(
                db,
                action="LEGAL_HOLD_DISCLOSURE_DENIED_NO_HOLD",
                user_id=current_user.id,
                user_name=current_user.name,
                user_role=current_user.role,
                resource=report.id,
                status="DENIED",
                ip_address=ip_addr,
                details=f"Denied legal-hold report disclosure on {report.id}: no active legal hold.",
                commit=True,
            )
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Legal-hold disclosure endpoint is permitted only when an active legal hold applies.",
            )

        if not report.file_path or not os.path.exists(report.file_path):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Legally held report PDF missing from disk.")
        content = storage_service.read_decrypted_bytes(report.file_path)

        clean_reason = sanitize_audit_text(justification, max_len=300) or "Authorized legal hold review"
        await audit_service.log_event(
            db,
            action="LEGAL_HOLD_BIOMETRIC_REPORT_ACCESSED",
            user_id=current_user.id,
            user_name=current_user.name,
            user_role=current_user.role,
            resource=report.id,
            status="SUCCESS",
            ip_address=ip_addr,
            details=(
                f"Administrator accessed legally-held historical report {report.id} on case {case.case_id}. "
                f"Justification: {clean_reason}"
            ),
            commit=True,
        )
        return report, content

    @classmethod
    async def get_status_overview(
        cls,
        db: AsyncSession,
        case: ScreeningCase,
    ) -> BiometricConsentStatusResponse:
        state = cls.get_consent_state(case)
        docs = (
            await db.execute(
                select(Document).where(Document.case_id == case.case_id).execution_options(populate_existing=True)
            )
        ).scalars().all()
        holds = cls.evaluate_legal_holds(case, list(docs))
        active_selfies = sum(1 for d in docs if not d.is_deleted and _is_selfie_doc(d))
        deleted_selfies = sum(1 for d in docs if d.is_deleted and _is_selfie_doc(d))
        return BiometricConsentStatusResponse(
            case_id=case.case_id,
            consent_state=state,
            legal_hold_active=holds["any_hold_for_biometrics_or_reports"],
            legal_hold_scope=holds["scope"],
            active_selfie_count=active_selfies,
            deleted_selfie_count=deleted_selfies,
            biometric_processing_allowed=cls.is_biometric_processing_allowed(case),
        )

    @classmethod
    async def _scrub_and_recalculate_analysis(
        cls,
        db: AsyncSession,
        case: ScreeningCase,
        withdrawn_at: datetime,
        *,
        any_biometric_hold: bool = False,
        actor_id: Optional[str] = None,
        actor_name: Optional[str] = None,
        actor_role: Optional[str] = None,
        ip_address: Optional[str] = None,
    ) -> Tuple[bool, bool, bool]:
        """
        Immediately scrub active CaseAnalysis biometric fields and recompute trust score
        strictly from surviving active non-selfie evidence.

        Returns (had_scrubbed_metrics, analysis_scrubbed, analysis_recalculated).
        """
        analysis = (
            await db.execute(
                select(CaseAnalysis)
                .where(CaseAnalysis.case_id == case.case_id)
                .execution_options(populate_existing=True)
            )
        ).scalars().first()
        if analysis is None:
            return False, False, False

        had_metrics = _has_meaningful_biometric_metrics(analysis)
        old_face = analysis.face_analysis if isinstance(analysis.face_analysis, dict) else {}
        old_synth = analysis.synthetic_media_analysis if isinstance(analysis.synthetic_media_analysis, dict) else {}
        was_selfie_required = bool(old_face.get("selfie_required") or old_synth.get("selfie_required"))

        face_tombstone: Dict[str, Any] = {
            "face_detected_document": False,
            "document_face_count": 0,
            "document_face_boxes": [],
            "face_detected_secondary": False,
            "similarity_score": None,
            "match_status": "CONSENT_WITHDRAWN",
            "analysis_state": "CONSENT_WITHDRAWN",
            "confidence": None,
            "calibrated": False,
            "calibrated_probability": False,
            "biometric_identity_verified": False,
            "biometric_consent_granted": False,
            "biometric_processing_blocked": True,
            "biometric_data_erased": not any_biometric_hold,
            "method": "CONSENT_WITHDRAWN_SCRUBBED",
            "verification_scope": "BIOMETRIC_DATA_WITHDRAWN_AND_SCRUBBED",
            "selfie_uploaded": False,
            "selfie_required": was_selfie_required,
            "screening_mode": "CONSENT_WITHDRAWN",
            "withdrawn_at": withdrawn_at.isoformat(),
            "details": "Biometric consent withdrawn; facial telemetry scrubbed and excluded from risk assessment.",
        }
        synth_tombstone: Dict[str, Any] = {
            "synthetic_risk": "UNCONFIGURED",
            "analysis_state": "CONSENT_WITHDRAWN",
            "status": "CONSENT_WITHDRAWN",
            "applicable": False,
            "selfie_uploaded": False,
            "selfie_required": was_selfie_required,
            "biometric_consent_granted": False,
            "biometric_processing_blocked": True,
            "confidence": None,
            "calibrated": False,
            "calibrated_probability": False,
            "method": "NONE",
            "onnx_inference_executed": False,
            "onnx_model_status": "NOT_EXECUTED_CONSENT_WITHDRAWN",
            "high_freq_ratio": None,
            "azimuthal_variance": None,
            "withdrawn_at": withdrawn_at.isoformat(),
            "explanation": "Biometric consent withdrawn; synthetic portrait telemetry scrubbed and excluded.",
            "status_text": "Spectral Analysis CONSENT_WITHDRAWN",
            "model_info": "Portrait synthetic telemetry scrubbed due to biometric consent withdrawal.",
        }

        non_selfie_docs = (
            await db.execute(
                select(Document)
                .options(selectinload(Document.ocr_result), selectinload(Document.forensic_result))
                .where(Document.case_id == case.case_id, Document.is_deleted.is_(False))
                .execution_options(populate_existing=True)
            )
        ).scalars().all()
        surviving_docs = [d for d in non_selfie_docs if not _is_selfie_doc(d)]
        surviving_doc_ids = {d.document_id for d in surviving_docs}

        forensics_inputs: List[Dict[str, Any]] = []
        ocr_inputs: List[Dict[str, Any]] = []
        for doc in surviving_docs:
            f_row = doc.forensic_result
            o_row = doc.ocr_result
            q_meta = (
                {"laplacian_blur_score": f_row.blur_score, "quality_status": f_row.image_quality}
                if f_row is not None
                else {}
            )
            if f_row is not None:
                comp = dict(f_row.compression_artifacts or {})
                forensics_inputs.append(
                    {
                        "document_id": doc.document_id,
                        "doc_type": doc.doc_type,
                        "ela_score": f_row.ela_score,
                        "ela_anomaly_detected": f_row.ela_anomaly_detected,
                        "ela_heatmap_path": f_row.ela_heatmap_path,
                        "noise_variance": f_row.noise_variance,
                        "noise_status": f_row.noise_status,
                        "copy_move_clones_found": f_row.copy_move_clones_found,
                        "suspicious_regions": f_row.suspicious_regions or [],
                        **comp,
                        "quality_meta": q_meta,
                    }
                )
            if o_row is not None:
                meta = dict(o_row.processing_metadata or {})
                state_str = str(meta.get("analysis_state") or "")
                ocr_inputs.append(
                    {
                        "document_id": doc.document_id,
                        "doc_type": doc.doc_type,
                        "extracted_text": o_row.extracted_text or "",
                        "structured_fields": o_row.structured_fields or {},
                        "ocr_confidence": o_row.ocr_confidence,
                        "available": state_str not in ("NOT_CONFIGURED", "EXECUTION_ERROR"),
                        **meta,
                        "quality_meta": q_meta,
                    }
                )

        old_qr_mrz = analysis.qr_mrz_analysis if isinstance(analysis.qr_mrz_analysis, dict) else {}
        filtered_qr = [
            q
            for q in (old_qr_mrz.get("per_document_qr") or [])
            if isinstance(q, dict) and (not q.get("document_id") or str(q.get("document_id")) in surviving_doc_ids)
        ]
        filtered_mrz = [
            m
            for m in (old_qr_mrz.get("per_document_mrz") or [])
            if isinstance(m, dict) and (not m.get("document_id") or str(m.get("document_id")) in surviving_doc_ids)
        ]
        if filtered_qr or filtered_mrz:
            qr_mrz_clean: Dict[str, Any] = {
                "qr_analysis": _select_worst_case_qr_local(filtered_qr),
                "mrz_analysis": _select_worst_case_mrz_local(filtered_mrz),
                "per_document_qr": filtered_qr,
                "per_document_mrz": filtered_mrz,
            }
        elif surviving_docs:
            qr_mrz_clean = dict(old_qr_mrz)
        else:
            qr_mrz_clean = {
                "qr_analysis": {"detected": False, "consistency_status": "NOT_PRESENT"},
                "mrz_analysis": {"mrz_detected": False, "checksum_valid": None, "ocr_consistency_status": "NOT_PRESENT"},
                "per_document_qr": [],
                "per_document_mrz": [],
            }

        cross_clean = (
            dict(analysis.cross_document_analysis or {})
            if surviving_docs
            else {"cross_check_status": "SINGLE_DOCUMENT_ONLY", "discrepancies": [], "documents_evaluated_count": 0}
        )

        risk_out = risk_engine.calculate_trust_score(
            forensics_results=forensics_inputs,
            ocr_results=ocr_inputs,
            face_analysis=face_tombstone,
            qr_mrz_analysis=qr_mrz_clean,
            cross_doc_analysis=cross_clean,
            synthetic_analysis=synth_tombstone,
            workflow_config={"require_selfie": was_selfie_required},
        )

        # When zero surviving non-biometric documents remain, clear trust_score to None cleanly.
        if not surviving_docs and not forensics_inputs and not ocr_inputs:
            risk_out["final_trust_score"] = None
            risk_out["identity_trust_score"] = None
            risk_out["risk_level"] = "INCONCLUSIVE"
            if isinstance(risk_out.get("score_dimensions"), dict):
                risk_out["score_dimensions"]["identity_trust_score"] = None
            persisted_score: Optional[float] = None
            persisted_risk = "INCONCLUSIVE"
        else:
            persisted_score = risk_out["final_trust_score"]
            persisted_risk = risk_out["risk_level"]

        previous_run = await latest_run(db, case.case_id)
        approved_override = await latest_approved_manual_override(db, case.case_id)
        previous_risk_level, previous_score = await strongest_prior_assessment(
            db,
            case.case_id,
            after=approved_override.decided_at if approved_override else None,
        )
        has_prior_assessment = case_has_prior_assessment(
            risk_level=case.final_risk_level,
            trust_score=case.trust_score,
            case_status=case.status,
            has_analysis_history=True,
        )
        if has_prior_assessment:
            previous_risk_level, previous_score = strongest_assessment(
                [
                    (previous_risk_level, previous_score),
                    (case.final_risk_level, case.trust_score),
                ]
            )
        evidence_fingerprint, evidence_manifest, run_doc_ids, evidence_count = build_evidence_fingerprint(
            surviving_docs,
            # Legacy face-comparison inputs were not recorded separately, so do not
            # make any surviving document identity linkable from this withdrawal run.
            biometric_document_ids=[doc.document_id for doc in surviving_docs],
        )
        downgrade_blocked, blocked_reason, _ = evaluate_downgrade_block(
            previous_risk_level=previous_risk_level,
            previous_evidence_manifest=previous_run.evidence_manifest_json if previous_run else None,
            new_risk_level=persisted_risk,
            new_evidence_manifest=evidence_manifest,
        )
        effective_risk_level = previous_risk_level if downgrade_blocked else persisted_risk
        effective_trust_score = previous_score if downgrade_blocked else persisted_score
        effective_breakdown = apply_effective_risk(
            risk_out,
            candidate_risk_level=persisted_risk,
            candidate_trust_score=persisted_score,
            effective_risk_level=effective_risk_level,
            effective_trust_score=effective_trust_score,
        )

        analysis.face_analysis = face_tombstone
        analysis.synthetic_media_analysis = synth_tombstone
        analysis.qr_mrz_analysis = qr_mrz_clean
        analysis.cross_document_analysis = cross_clean
        analysis.risk_breakdown = effective_breakdown
        analysis.trust_score = effective_trust_score
        analysis.final_risk_level = effective_risk_level

        case.trust_score = effective_trust_score
        case.final_risk_level = effective_risk_level
        case.analysis_run_count = await next_run_number(db, case.case_id)
        case.risk_downgrade_blocked = downgrade_blocked

        db.add(
            CaseAnalysisRun(
                case_id=case.case_id,
                run_number=case.analysis_run_count,
                trigger="CONSENT_WITHDRAWAL",
                created_by=case.biometric_consent_withdrawn_by,
                evidence_fingerprint=evidence_fingerprint,
                evidence_fingerprint_version=1,
                evidence_manifest_json=evidence_manifest,
                biometric_manifest_minimized=True,
                evidence_count=evidence_count,
                document_ids_json=run_doc_ids,
                consent_version=int(case.biometric_consent_version or 0),
                risk_level=persisted_risk,
                trust_score=persisted_score,
                effective_risk_level=effective_risk_level,
                effective_trust_score=effective_trust_score,
                assurance_level=risk_out.get("authenticity_assurance_level"),
                sufficiency_state=risk_out.get("evidence_sufficiency_state"),
                summary=str(risk_out.get("summary") or "")[:500] or None,
                supersedes_run_id=previous_run.id if previous_run else None,
                downgrade_blocked=downgrade_blocked,
                blocked_reason=blocked_reason,
                contains_biometric_reference=False,
                biometric_scrub_state="BIOMETRIC_SCRUBBED",
            )
        )
        if downgrade_blocked:
            await audit_service.log_event(
                db,
                action="RISK_DOWNGRADE_BLOCKED",
                user_id=actor_id,
                user_name=actor_name,
                user_role=actor_role,
                resource=case.case_id,
                status="BLOCKED",
                ip_address=ip_address,
                details=(
                    f"Consent-withdrawal recalculation run {case.analysis_run_count} did not lower case risk. "
                    f"{blocked_reason} Retained level: {effective_risk_level}, "
                    f"retained score: {effective_trust_score}."
                ),
                commit=False,
            )
        return had_metrics, True, True

    @classmethod
    async def _dispose_withdrawn_biometrics(
        cls,
        db: AsyncSession,
        case: ScreeningCase,
        *,
        had_exposure: bool,
        withdrawn_at: datetime,
        actor_id: str,
        actor_name: str,
        actor_role: str,
        ip_address: Optional[str],
    ) -> Dict[str, Any]:
        """Dispose unheld LIVE_SELFIE artifacts/reports, preserve held items, and recalculate risk."""
        docs = (
            await db.execute(
                select(Document)
                .options(selectinload(Document.ocr_result), selectinload(Document.forensic_result))
                .where(Document.case_id == case.case_id)
                .execution_options(populate_existing=True)
            )
        ).scalars().all()
        holds = cls.evaluate_legal_holds(case, list(docs))

        selfie_erased = 0
        selfie_held = 0
        selfie_failed = 0
        derived_erased = 0
        derived_held = 0
        derived_failed = 0
        ocr_deleted = 0
        forensic_deleted = 0
        reports_invalidated = 0
        reports_held = 0
        reports_failed = 0
        failed_artifacts: List[Dict[str, str]] = []

        # 1. Dispose unheld active LIVE_SELFIE documents and derived heatmaps
        for doc in docs:
            if doc.is_deleted or not _is_selfie_doc(doc):
                continue

            is_doc_held = holds["case_hold"] or (doc.document_id in holds["held_selfie_ids"])
            forensic_row = doc.forensic_result
            ocr_row = doc.ocr_result
            heatmap_path = forensic_row.ela_heatmap_path if forensic_row else None
            distinct_derived: List[str] = []
            for cand in (doc.derived_path, heatmap_path):
                if cand and str(cand).strip() and cand not in distinct_derived:
                    distinct_derived.append(cand)

            if is_doc_held:
                selfie_held += 1
                derived_held += len(distinct_derived)
                continue

            primary_res = storage_service.verify_and_secure_delete(doc.storage_path)
            derived_results = [(p, storage_service.verify_and_secure_delete(p)) for p in distinct_derived]

            doc_paths_ok = primary_res["verified_absent"] and all(r["verified_absent"] for _, r in derived_results)
            for _, dr in derived_results:
                if dr["deleted"]:
                    derived_erased += 1
                elif not dr["verified_absent"]:
                    derived_failed += 1

            if not doc_paths_ok:
                selfie_failed += 1
                err_msg = primary_res.get("error") or next(
                    (r.get("error") for _, r in derived_results if r.get("error")),
                    "Physical file removal could not be verified.",
                )
                failed_artifacts.append(
                    {
                        "artifact_type": "LIVE_SELFIE_DOCUMENT",
                        "artifact_id": doc.document_id,
                        "error": str(err_msg),
                    }
                )
                await audit_service.log_event(
                    db,
                    action="BIOMETRIC_ERASURE_PARTIAL_FAILURE",
                    user_id=actor_id,
                    user_name=actor_name,
                    user_role=actor_role,
                    resource=doc.document_id,
                    status="FAILURE",
                    ip_address=ip_address,
                    details=f"Failed verified disposal of biometric document {doc.document_id} on case {case.case_id}: {err_msg}",
                    commit=True,
                )
                continue

            ocr_del_res = await db.execute(delete(OCRResult).where(OCRResult.document_id == doc.document_id))
            ocr_deleted += int(ocr_del_res.rowcount or 0)
            for_del_res = await db.execute(delete(DocumentForensic).where(DocumentForensic.document_id == doc.document_id))
            forensic_deleted += int(for_del_res.rowcount or 0)

            doc_upd = await db.execute(
                update(Document)
                .where(Document.document_id == doc.document_id, Document.is_deleted.is_(False))
                .values(
                    is_deleted=True,
                    deleted_at=withdrawn_at,
                    deleted_by=actor_id,
                    deletion_reason="BIOMETRIC_CONSENT_WITHDRAWN",
                    processing_status="DELETED",
                    original_filename="[DELETED]",
                    storage_path="",
                    derived_path=None,
                )
            )
            await db.commit()
            if (doc_upd.rowcount or 0) == 1:
                selfie_erased += 1
                await audit_service.log_event(
                    db,
                    action="SECURE_DELETE_BIOMETRIC_DOCUMENT",
                    user_id=actor_id,
                    user_name=actor_name,
                    user_role=actor_role,
                    resource=doc.document_id,
                    status="SUCCESS",
                    ip_address=ip_address,
                    details=f"Disposed withdrawn LIVE_SELFIE {doc.document_id} on case {case.case_id} (disk_deleted={primary_res['deleted']}).",
                    commit=True,
                )

        # 2. Invalidate / dispose pre-withdrawal ReportArtifact PDFs when case had biometric exposure
        reports = (
            await db.execute(
                select(ReportArtifact)
                .where(ReportArtifact.case_id == case.case_id, ReportArtifact.is_deleted.is_(False))
                .execution_options(populate_existing=True)
            )
        ).scalars().all()

        reports_held_flag = holds["any_hold_for_biometrics_or_reports"]
        for rep in reports:
            rep_created = _to_utc(rep.created_at)
            if not had_exposure:
                continue
            if rep_created is not None and rep_created > withdrawn_at:
                continue

            if reports_held_flag:
                reports_held += 1
                continue

            rep_res = storage_service.verify_and_secure_delete(rep.file_path)
            if not rep_res["verified_absent"]:
                reports_failed += 1
                err_msg = rep_res.get("error") or "Report PDF removal could not be verified."
                failed_artifacts.append(
                    {
                        "artifact_type": "REPORT_ARTIFACT",
                        "artifact_id": rep.id,
                        "error": str(err_msg),
                    }
                )
                await audit_service.log_event(
                    db,
                    action="BIOMETRIC_REPORT_INVALIDATION_FAILED",
                    user_id=actor_id,
                    user_name=actor_name,
                    user_role=actor_role,
                    resource=rep.id,
                    status="FAILURE",
                    ip_address=ip_address,
                    details=f"Failed verified deletion of pre-withdrawal report {rep.id} on case {case.case_id}: {err_msg}",
                    commit=True,
                )
                continue

            rep_upd = await db.execute(
                update(ReportArtifact)
                .where(ReportArtifact.id == rep.id, ReportArtifact.is_deleted.is_(False))
                .values(
                    is_deleted=True,
                    deleted_at=withdrawn_at,
                    deleted_by=actor_id,
                    deletion_reason="BIOMETRIC_CONSENT_WITHDRAWN",
                    file_path="",
                )
            )
            await db.commit()
            if (rep_upd.rowcount or 0) == 1:
                reports_invalidated += 1
                await audit_service.log_event(
                    db,
                    action="INVALIDATE_BIOMETRIC_REPORT",
                    user_id=actor_id,
                    user_name=actor_name,
                    user_role=actor_role,
                    resource=rep.id,
                    status="SUCCESS",
                    ip_address=ip_address,
                    details=f"Invalidated and deleted pre-withdrawal report {rep.id} on case {case.case_id}.",
                    commit=True,
                )

        # Clean legacy un-tracked dossier fallback file if unheld and exposure existed
        legacy_dossier = os.path.join(settings.REPORTS_DIR, f"SENTINEL_DOSSIER_{case.case_id}.pdf")
        if had_exposure and not reports_held_flag and os.path.exists(legacy_dossier):
            leg_res = storage_service.verify_and_secure_delete(legacy_dossier)
            if leg_res["deleted"]:
                reports_invalidated += 1
            elif not leg_res["verified_absent"]:
                reports_failed += 1
                failed_artifacts.append(
                    {
                        "artifact_type": "LEGACY_REPORT_FILE",
                        "artifact_id": f"SENTINEL_DOSSIER_{case.case_id}.pdf",
                        "error": str(leg_res.get("error") or "Legacy report deletion failed."),
                    }
                )

        # 3. Scrub CaseAnalysis biometrics & recalculate score from surviving non-biometric evidence
        had_scrubbed_metrics, analysis_scrubbed, analysis_recalc = await cls._scrub_and_recalculate_analysis(
            db,
            case,
            withdrawn_at,
            any_biometric_hold=holds["any_biometric_doc_hold"],
            actor_id=actor_id,
            actor_name=actor_name,
            actor_role=actor_role,
            ip_address=ip_address,
        )
        # D2: keep every analysis run, but remove biometric references and mark them scrubbed.
        await scrub_case_analysis_runs(db, case.case_id)

        non_bio_preserved = sum(1 for d in docs if not d.is_deleted and not _is_selfie_doc(d))
        ledger_preserved = (
            await db.execute(
                select(func.count(BlockchainRecord.id)).where(BlockchainRecord.case_reference == case.case_id)
            )
        ).scalar() or 0

        # 4. Determine truthful erasure status (NEVER report ERASED on unverified/partial failures!)
        if failed_artifacts:
            erasure_status = BiometricErasureStatus.PARTIAL_FAILURE
            erasure_note = (
                "Biometric consent is durably WITHDRAWN, but one or more artifacts failed deletion verification. "
                "Retry withdrawal disposal after resolving storage errors; held/failed paths remain flagged."
            )
        elif selfie_held > 0 or derived_held > 0 or reports_held > 0:
            erasure_status = BiometricErasureStatus.SUSPENDED_LEGAL_HOLD
            erasure_note = (
                "Biometric consent is WITHDRAWN and active biometric analysis has been scrubbed. "
                "Legally held original selfie files and/or historical reports remain preserved with restricted normal access "
                "under SUSPENDED_LEGAL_HOLD until the hold is released."
            )
        elif (
            selfie_erased > 0
            or derived_erased > 0
            or ocr_deleted > 0
            or forensic_deleted > 0
            or reports_invalidated > 0
            or had_scrubbed_metrics
        ):
            erasure_status = BiometricErasureStatus.ERASED
            erasure_note = (
                "Biometric consent is WITHDRAWN. Application-level biometric database records and managed artifact files "
                "were verified unlinked/scrubbed (note: filesystem unlink does not guarantee physical sector erasure on SSD/COW storage)."
            )
        else:
            erasure_status = BiometricErasureStatus.NONE
            erasure_note = (
                "Biometric consent is WITHDRAWN. No biometric documents, derived captures, or biometric reports were present to erase."
            )

        case.biometric_erasure_status = erasure_status.value
        await db.commit()

        await audit_service.log_event(
            db,
            action=(
                "BIOMETRIC_DISPOSAL_PARTIAL_FAILURE"
                if erasure_status == BiometricErasureStatus.PARTIAL_FAILURE
                else (
                    "BIOMETRIC_DISPOSAL_SUSPENDED_LEGAL_HOLD"
                    if erasure_status == BiometricErasureStatus.SUSPENDED_LEGAL_HOLD
                    else "BIOMETRIC_DISPOSAL_COMPLETED"
                )
            ),
            user_id=actor_id,
            user_name=actor_name,
            user_role=actor_role,
            resource=case.case_id,
            status="FAILURE" if erasure_status == BiometricErasureStatus.PARTIAL_FAILURE else "SUCCESS",
            ip_address=ip_address,
            details=(
                f"Erasure={erasure_status.value}; selfies_erased={selfie_erased}, selfies_held={selfie_held}, "
                f"selfies_failed={selfie_failed}, reports_invalidated={reports_invalidated}, reports_held={reports_held}, "
                f"non_biometric_preserved={non_bio_preserved}, ledger_preserved={ledger_preserved}"
            ),
            commit=True,
        )

        return {
            "erasure_status": erasure_status,
            "erasure_note": erasure_note,
            "holds": holds,
            "summary": BiometricDisposalSummary(
                selfie_documents_erased=selfie_erased,
                selfie_documents_held=selfie_held,
                selfie_documents_failed=selfie_failed,
                derived_files_erased=derived_erased,
                derived_files_held=derived_held,
                derived_files_failed=derived_failed,
                ocr_records_deleted=ocr_deleted,
                forensic_records_deleted=forensic_deleted,
                reports_invalidated=reports_invalidated,
                reports_held=reports_held,
                reports_failed=reports_failed,
                case_analysis_scrubbed=analysis_scrubbed,
                case_analysis_recalculated=analysis_recalc,
                non_biometric_documents_preserved=non_bio_preserved,
                ledger_records_preserved=int(ledger_preserved),
                failed_artifacts=failed_artifacts,
            ),
        }

    @classmethod
    async def withdraw_biometric_consent(
        cls,
        db: AsyncSession,
        *,
        case_id: str,
        actor_user: User,
        reason: Optional[str] = None,
        request: Optional[Request] = None,
    ) -> Tuple[BiometricConsentWithdrawResponse, int]:
        """
        Execute authorized consent withdrawal with immediate durable revocation, immutable event
        logging, legal-hold-aware biometric disposal, and non-biometric risk recalculation.
        """
        ip_address = get_client_ip(request) if request else None
        stmt = (
            select(ScreeningCase)
            .options(
                selectinload(ScreeningCase.documents),
                selectinload(ScreeningCase.analysis),
                selectinload(ScreeningCase.reports),
                selectinload(ScreeningCase.consent_events),
            )
            .where(ScreeningCase.case_id == case_id)
        )
        dialect_name = resolve_session_dialect_name(db)
        if dialect_name not in _SUPPORTED_WITHDRAWAL_DIALECTS:
            # Fail closed: never guess row-locking or CAS semantics for an unknown backend.
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Database dialect could not be established safely; consent withdrawal refused.",
            )
        if dialect_name != "sqlite":
            stmt = stmt.with_for_update()

        case = (await db.execute(stmt)).scalars().first()
        if not case:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Screening case not found.")

        await cls.authorize_withdrawal(db, case, actor_user, request=request)
        actor_id = str(actor_user.id)
        actor_name = str(actor_user.name or "")
        actor_role = str(actor_user.role)

        sanitized_reason = validate_and_sanitize_consent_reason(reason)
        docs = list(case.documents or [])
        consent_events = list(case.consent_events or [])
        reports = list(case.reports or [])
        had_exposure = cls._case_had_biometric_exposure(case, docs, consent_events)
        holds = cls.evaluate_legal_holds(case, docs)

        raw_status_before = str(
            getattr(case.biometric_consent_status, "value", case.biometric_consent_status)
            or BiometricConsentStatus.NOT_REQUESTED.value
        )
        already_withdrawn = raw_status_before == BiometricConsentStatus.WITHDRAWN.value
        was_drifted_sql = (not bool(case.biometric_consent_granted)) and raw_status_before == BiometricConsentStatus.GRANTED.value

        now_utc = datetime.now(timezone.utc)
        rep_times = [t for t in (_to_utc(r.created_at) for r in reports) if t is not None]
        if rep_times:
            now_utc = max(now_utc, max(rep_times) + timedelta(microseconds=1))

        # Transaction 1: Atomic CAS withdrawal transition BEFORE any file disposal
        latest_event: Optional[BiometricConsentEvent] = None
        if not already_withdrawn:
            expected_status = raw_status_before
            expected_version = int(case.biometric_consent_version or 0)
            expected_granted = bool(case.biometric_consent_granted)
            status_before = raw_status_before if not was_drifted_sql else BiometricConsentStatus.GRANTED.value
            new_ver = max(1, expected_version + 1)
            any_hold_active = bool(holds["any_hold_for_biometrics_or_reports"])
            retention_action = (
                BiometricConsentRetentionAction.DEFERRED_LEGAL_HOLD.value
                if any_hold_active
                else BiometricConsentRetentionAction.IMMEDIATE_BIOMETRIC_PURGE.value
            )

            if dialect_name == "sqlite":
                # Release SQLite SHARED read snapshot before acquiring write lock for atomic CAS UPDATE
                await db.rollback()

            cas_res = await db.execute(
                update(ScreeningCase)
                .where(
                    ScreeningCase.case_id == case_id,
                    ScreeningCase.biometric_consent_status == expected_status,
                    ScreeningCase.biometric_consent_version == expected_version,
                    ScreeningCase.biometric_consent_granted.is_(expected_granted),
                )
                .values(
                    biometric_consent_granted=False,
                    biometric_consent_status=BiometricConsentStatus.WITHDRAWN.value,
                    biometric_consent_version=new_ver,
                    biometric_consent_withdrawn_at=now_utc,
                    biometric_consent_withdrawn_by=actor_id,
                    biometric_consent_withdrawal_reason=sanitized_reason,
                )
            )
            if (cas_res.rowcount or 0) == 1:
                latest_event = BiometricConsentEvent(
                    case_id=case_id,
                    action=BiometricConsentAction.WITHDRAWN.value,
                    status_before=status_before,
                    status_after=BiometricConsentStatus.WITHDRAWN.value,
                    consent_version=new_ver,
                    actor_user_id=actor_id,
                    reason=sanitized_reason,
                    retention_action=retention_action,
                    legal_hold_active=any_hold_active,
                )
                db.add(latest_event)
                await audit_service.log_event(
                    db,
                    action="BIOMETRIC_CONSENT_WITHDRAWN",
                    user_id=actor_id,
                    user_name=actor_name,
                    user_role=actor_role,
                    resource=case_id,
                    status="SUCCESS",
                    ip_address=ip_address,
                    details=(
                        f"Biometric consent transitioned {status_before} -> WITHDRAWN (v{new_ver}) on case {case_id}; "
                        f"legal_hold={any_hold_active}, reason={sanitized_reason or 'none'}"
                    ),
                    commit=False,
                )
                await db.commit()
                case = (await db.execute(stmt.execution_options(populate_existing=True))).scalars().first()
                if case is None:
                    raise HTTPException(
                        status_code=status.HTTP_404_NOT_FOUND,
                        detail="Screening case not found after consent withdrawal commit.",
                    )
                await db.refresh(latest_event)
                docs = list(case.documents or [])
                consent_events = list(case.consent_events or [])
                reports = list(case.reports or [])
                holds = cls.evaluate_legal_holds(case, docs)
                had_exposure = cls._case_had_biometric_exposure(case, docs, consent_events)
                withdrawn_at_effective = _to_utc(case.biometric_consent_withdrawn_at) or now_utc
                idempotent_replay = False
            else:
                # Lost concurrent CAS race: reload peer's committed WITHDRAWN state and treat idempotently
                await db.rollback()
                case = (
                    await db.execute(
                        select(ScreeningCase)
                        .options(
                            selectinload(ScreeningCase.documents),
                            selectinload(ScreeningCase.analysis),
                            selectinload(ScreeningCase.reports),
                            selectinload(ScreeningCase.consent_events),
                        )
                        .where(ScreeningCase.case_id == case_id)
                        .execution_options(populate_existing=True)
                    )
                ).scalars().first()
                if not case:
                    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Screening case not found.")
                docs = list(case.documents or [])
                consent_events = list(case.consent_events or [])
                reports = list(case.reports or [])
                holds = cls.evaluate_legal_holds(case, docs)
                had_exposure = cls._case_had_biometric_exposure(case, docs, consent_events)
                already_withdrawn = True
                idempotent_replay = True
                withdrawn_at_effective = _to_utc(case.biometric_consent_withdrawn_at) or now_utc
                latest_event = (
                    await db.execute(
                        select(BiometricConsentEvent)
                        .where(BiometricConsentEvent.case_id == case.case_id)
                        .order_by(BiometricConsentEvent.consent_version.desc(), BiometricConsentEvent.created_at.desc())
                        .limit(1)
                    )
                ).scalars().first()
        else:
            idempotent_replay = True
            withdrawn_at_effective = _to_utc(case.biometric_consent_withdrawn_at) or now_utc
            if case.biometric_consent_withdrawn_at is None or case.biometric_consent_granted or int(case.biometric_consent_version or 0) < 1:
                case.biometric_consent_withdrawn_at = withdrawn_at_effective
                case.biometric_consent_granted = False
                case.biometric_consent_version = max(1, int(case.biometric_consent_version or 0))
                await db.commit()

            latest_event = (
                await db.execute(
                    select(BiometricConsentEvent)
                    .where(BiometricConsentEvent.case_id == case.case_id)
                    .order_by(BiometricConsentEvent.consent_version.desc(), BiometricConsentEvent.created_at.desc())
                    .limit(1)
                )
            ).scalars().first()

        # Check if an already-withdrawn case is already cleanly settled with zero pending work
        has_unheld_active_selfies = any(
            (not d.is_deleted) and _is_selfie_doc(d) and (not holds["case_hold"]) and (d.document_id not in holds["held_selfie_ids"])
            for d in docs
        )
        has_unheld_prewithdrawal_reports = (
            had_exposure
            and (not holds["any_hold_for_biometrics_or_reports"])
            and any((not r.is_deleted) and (_to_utc(r.created_at) or withdrawn_at_effective) <= withdrawn_at_effective for r in reports)
        )
        needs_disposal_work = (
            (not already_withdrawn)
            or has_unheld_active_selfies
            or has_unheld_prewithdrawal_reports
            or _has_meaningful_biometric_metrics(case.analysis)
            or str(case.biometric_erasure_status) == BiometricErasureStatus.PARTIAL_FAILURE.value
        )

        if idempotent_replay and not needs_disposal_work:
            non_bio_preserved = sum(1 for d in docs if not d.is_deleted and not _is_selfie_doc(d))
            ledger_preserved = (
                await db.execute(
                    select(func.count(BlockchainRecord.id)).where(BlockchainRecord.case_reference == case.case_id)
                )
            ).scalar() or 0
            held_selfie_cnt = sum(1 for d in docs if not d.is_deleted and _is_selfie_doc(d))
            held_rep_cnt = sum(
                1
                for r in reports
                if not r.is_deleted and cls.is_report_biometric_restricted(case, r, docs, consent_events)
            )
            await audit_service.log_event(
                db,
                action="BIOMETRIC_CONSENT_WITHDRAW_IDEMPOTENT",
                user_id=actor_id,
                user_name=actor_name,
                user_role=actor_role,
                resource=case.case_id,
                status="SUCCESS",
                ip_address=ip_address,
                details=f"Idempotent withdrawal replay on case {case.case_id} (erasure={case.biometric_erasure_status}).",
                commit=True,
            )
            refreshed_analysis = (
                await db.execute(select(CaseAnalysis).where(CaseAnalysis.case_id == case.case_id))
            ).scalars().first()
            assurance_lvl = (
                (refreshed_analysis.risk_breakdown or {}).get("authenticity_assurance_level")
                if refreshed_analysis and isinstance(refreshed_analysis.risk_breakdown, dict)
                else None
            )
            resp = BiometricConsentWithdrawResponse(
                case_id=case.case_id,
                biometric_consent_granted=False,
                biometric_consent_status=BiometricConsentStatus.WITHDRAWN,
                biometric_consent_version=int(case.biometric_consent_version),
                biometric_consent_withdrawn_at=withdrawn_at_effective,
                biometric_consent_withdrawn_by=case.biometric_consent_withdrawn_by,
                biometric_consent_withdrawal_reason=case.biometric_consent_withdrawal_reason,
                biometric_erasure_status=BiometricErasureStatus(str(case.biometric_erasure_status)),
                idempotent_replay=True,
                legal_hold_active=holds["any_hold_for_biometrics_or_reports"],
                legal_hold_scope=holds["scope"],
                erasure_note=(
                    "Biometric consent was already WITHDRAWN; no additional state transition occurred."
                ),
                disposal_summary=BiometricDisposalSummary(
                    selfie_documents_held=held_selfie_cnt,
                    reports_held=held_rep_cnt,
                    non_biometric_documents_preserved=non_bio_preserved,
                    ledger_records_preserved=int(ledger_preserved),
                ),
                updated_case_risk=UpdatedCaseRiskSummary(
                    status=case.status,
                    final_risk_level=case.final_risk_level,
                    trust_score=case.trust_score,
                    authenticity_assurance_level=assurance_lvl,
                ),
                latest_consent_event=(
                    BiometricConsentEventResponse.model_validate(latest_event) if latest_event is not None else None
                ),
            )
            return resp, status.HTTP_200_OK

        if idempotent_replay and needs_disposal_work:
            await audit_service.log_event(
                db,
                action="BIOMETRIC_CONSENT_WITHDRAWAL_RETRY",
                user_id=actor_id,
                user_name=actor_name,
                user_role=actor_role,
                resource=case.case_id,
                status="SUCCESS",
                ip_address=ip_address,
                details=f"Retrying pending biometric disposal on already-withdrawn case {case.case_id}.",
                commit=True,
            )

        disposal = await cls._dispose_withdrawn_biometrics(
            db,
            case,
            had_exposure=had_exposure,
            withdrawn_at=withdrawn_at_effective,
            actor_id=actor_id,
            actor_name=actor_name,
            actor_role=actor_role,
            ip_address=ip_address,
        )

        refreshed_analysis = (
            await db.execute(
                select(CaseAnalysis).where(CaseAnalysis.case_id == case.case_id).execution_options(populate_existing=True)
            )
        ).scalars().first()
        assurance_lvl = (
            (refreshed_analysis.risk_breakdown or {}).get("authenticity_assurance_level")
            if refreshed_analysis and isinstance(refreshed_analysis.risk_breakdown, dict)
            else None
        )

        http_status = (
            status.HTTP_207_MULTI_STATUS
            if disposal["erasure_status"] == BiometricErasureStatus.PARTIAL_FAILURE
            else status.HTTP_200_OK
        )
        resp = BiometricConsentWithdrawResponse(
            case_id=case.case_id,
            biometric_consent_granted=False,
            biometric_consent_status=BiometricConsentStatus.WITHDRAWN,
            biometric_consent_version=int(case.biometric_consent_version),
            biometric_consent_withdrawn_at=withdrawn_at_effective,
            biometric_consent_withdrawn_by=case.biometric_consent_withdrawn_by,
            biometric_consent_withdrawal_reason=case.biometric_consent_withdrawal_reason,
            biometric_erasure_status=disposal["erasure_status"],
            idempotent_replay=idempotent_replay,
            legal_hold_active=disposal["holds"]["any_hold_for_biometrics_or_reports"],
            legal_hold_scope=disposal["holds"]["scope"],
            erasure_note=disposal["erasure_note"],
            disposal_summary=disposal["summary"],
            updated_case_risk=UpdatedCaseRiskSummary(
                status=case.status,
                final_risk_level=case.final_risk_level,
                trust_score=case.trust_score,
                authenticity_assurance_level=assurance_lvl,
            ),
            latest_consent_event=(
                BiometricConsentEventResponse.model_validate(latest_event) if latest_event is not None else None
            ),
        )
        return resp, http_status

    @classmethod
    async def dispose_withdrawn_case_if_unheld(
        cls,
        db: AsyncSession,
        *,
        case_id: str,
        actor_user: Optional[User] = None,
        ip_address: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        """Complete deferred disposal for a WITHDRAWN case once holds clear or partial failures retry."""
        case = (
            await db.execute(
                select(ScreeningCase)
                .options(
                    selectinload(ScreeningCase.documents),
                    selectinload(ScreeningCase.analysis),
                    selectinload(ScreeningCase.reports),
                    selectinload(ScreeningCase.consent_events),
                )
                .where(ScreeningCase.case_id == case_id)
                .execution_options(populate_existing=True)
            )
        ).scalars().first()
        if not case or not cls.is_consent_withdrawn(case):
            return None

        docs = list(case.documents or [])
        events = list(case.consent_events or [])
        had_exposure = cls._case_had_biometric_exposure(case, docs, events)
        withdrawn_at = _to_utc(case.biometric_consent_withdrawn_at) or datetime.now(timezone.utc)
        actor_id = actor_user.id if actor_user else "RETENTION_SCHEDULER"
        actor_name = actor_user.name if actor_user else "Retention Scheduler"
        actor_role = actor_user.role if actor_user else "SYSTEM"

        return await cls._dispose_withdrawn_biometrics(
            db,
            case,
            had_exposure=had_exposure,
            withdrawn_at=withdrawn_at,
            actor_id=actor_id,
            actor_name=actor_name,
            actor_role=actor_role,
            ip_address=ip_address,
        )


consent_service = ConsentService()

import logging
import os
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Set
from sqlalchemy import and_, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.config import settings
from app.core.logging_utils import PIIRedactionFilter
from app.models.analysis import CaseAnalysis, DocumentForensic, OCRResult
from app.models.case import ScreeningCase
from app.models.consent import BiometricConsentStatus, BiometricErasureStatus
from app.models.document import Document
from app.models.report import ReportArtifact
from app.models.retention_job import SchedulerLock
from app.models.system_setting import SystemSetting
from app.models.user import User
from app.services.security.audit_service import audit_service
from app.services.security.consent_service import _is_selfie_doc, consent_service
from app.services.security.pii_redactor import sanitize_exception_message, sanitize_log_value
from app.services.storage.storage_service import storage_service

logger = logging.getLogger("sentinel.retention")
if not any(isinstance(f, PIIRedactionFilter) for f in logger.filters):
    logger.addFilter(PIIRedactionFilter())

_DEFAULT_JOB_NAME = "retention_purge"


def _to_utc(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


class RetentionService:
    """Manages evidence/report expiration, legal holds, coordinated scheduler locks, and deletion."""

    @staticmethod
    async def get_retention_policy(db: AsyncSession) -> Dict[str, Any]:
        res = await db.execute(select(SystemSetting).where(SystemSetting.key == "default"))
        cfg = res.scalars().first()
        if cfg:
            return {
                "evidence_retention_days": cfg.evidence_retention_days,
                "report_retention_days": cfg.report_retention_days,
                "auto_purge_enabled": cfg.auto_purge_enabled,
            }
        return {
            "evidence_retention_days": settings.EVIDENCE_RETENTION_DAYS,
            "report_retention_days": settings.REPORT_RETENTION_DAYS,
            "auto_purge_enabled": settings.RETENTION_JOB_ENABLED,
        }

    @classmethod
    async def compute_document_expiry(
        cls,
        db: AsyncSession,
        retention_days: Optional[int] = None,
        now: Optional[datetime] = None,
    ) -> datetime:
        base = _to_utc(now) or datetime.now(timezone.utc)
        days = retention_days if retention_days is not None else (await cls.get_retention_policy(db))["evidence_retention_days"]
        return base + timedelta(days=int(days))

    @classmethod
    async def compute_report_expiry(
        cls,
        db: AsyncSession,
        retention_days: Optional[int] = None,
        now: Optional[datetime] = None,
    ) -> datetime:
        base = _to_utc(now) or datetime.now(timezone.utc)
        days = retention_days if retention_days is not None else (await cls.get_retention_policy(db))["report_retention_days"]
        return base + timedelta(days=int(days))

    @staticmethod
    async def _ensure_lock_row(db: AsyncSession, job_name: str = _DEFAULT_JOB_NAME) -> None:
        existing = (
            await db.execute(select(SchedulerLock).where(SchedulerLock.job_name == job_name))
        ).scalars().first()
        if existing:
            return
        try:
            async with db.begin_nested():
                db.add(SchedulerLock(job_name=job_name, last_run_status="IDLE", consecutive_failures=0, attempt_count=0))
                await db.flush()
        except IntegrityError:
            pass

    @classmethod
    async def acquire_scheduler_lock(
        cls,
        db: AsyncSession,
        owner_id: str,
        job_name: str = _DEFAULT_JOB_NAME,
        lease_seconds: Optional[int] = None,
        force: bool = False,
        now: Optional[datetime] = None,
    ) -> bool:
        current_time = _to_utc(now) or datetime.now(timezone.utc)
        lease_sec = max(10, int(lease_seconds if lease_seconds is not None else settings.RETENTION_LOCK_LEASE_SECONDS))
        lease_exp = current_time + timedelta(seconds=lease_sec)

        await cls._ensure_lock_row(db, job_name=job_name)

        conditions = [
            SchedulerLock.job_name == job_name,
            or_(SchedulerLock.locked_until.is_(None), SchedulerLock.locked_until <= current_time),
        ]
        if not force:
            conditions.append(
                or_(SchedulerLock.next_eligible_at.is_(None), SchedulerLock.next_eligible_at <= current_time)
            )

        stmt = (
            update(SchedulerLock)
            .where(and_(*conditions))
            .values(
                owner_id=owner_id[:64],
                locked_until=lease_exp,
                last_started_at=current_time,
                last_run_status="RUNNING",
                attempt_count=SchedulerLock.attempt_count + 1,
            )
        )
        res = await db.execute(stmt)
        await db.commit()
        return (res.rowcount or 0) == 1

    @staticmethod
    async def release_scheduler_lock(
        db: AsyncSession,
        owner_id: str,
        succeeded: bool,
        job_name: str = _DEFAULT_JOB_NAME,
        error_message: Optional[str] = None,
        min_interval_seconds: Optional[int] = None,
        retry_delay_seconds: Optional[int] = None,
        now: Optional[datetime] = None,
    ) -> None:
        current_time = _to_utc(now) or datetime.now(timezone.utc)
        interval_sec = max(
            1, int(min_interval_seconds if min_interval_seconds is not None else settings.RETENTION_JOB_INTERVAL_SECONDS)
        )
        base_retry = max(
            1, int(retry_delay_seconds if retry_delay_seconds is not None else settings.RETENTION_RETRY_DELAY_SECONDS)
        )

        row = (
            await db.execute(
                select(SchedulerLock)
                .where(SchedulerLock.job_name == job_name)
                .execution_options(populate_existing=True)
            )
        ).scalars().first()
        if not row or row.owner_id != owner_id[:64]:
            return

        if succeeded:
            values = {
                "owner_id": None,
                "locked_until": None,
                "last_completed_at": current_time,
                "last_run_status": "SUCCEEDED",
                "last_error": None,
                "consecutive_failures": 0,
                "next_eligible_at": current_time + timedelta(seconds=interval_sec),
            }
        else:
            failures = (row.consecutive_failures or 0) + 1
            backoff = min(interval_sec, base_retry * (2 ** min(failures - 1, 5)))
            values = {
                "owner_id": None,
                "locked_until": None,
                "last_completed_at": current_time,
                "last_run_status": "FAILED",
                "last_error": sanitize_log_value(error_message or "Job failed", 400),
                "consecutive_failures": failures,
                "next_eligible_at": current_time + timedelta(seconds=backoff),
            }

        await db.execute(
            update(SchedulerLock)
            .where(SchedulerLock.job_name == job_name, SchedulerLock.owner_id == owner_id[:64])
            .values(**values)
        )
        await db.commit()

    @classmethod
    async def get_scheduler_lock_status(cls, db: AsyncSession, job_name: str = _DEFAULT_JOB_NAME) -> Dict[str, Any]:
        now = datetime.now(timezone.utc)
        row = (
            await db.execute(
                select(SchedulerLock)
                .where(SchedulerLock.job_name == job_name)
                .execution_options(populate_existing=True)
            )
        ).scalars().first()
        if not row:
            return {
                "job_name": job_name,
                "last_run_status": "IDLE",
                "currently_locked": False,
                "consecutive_failures": 0,
                "attempt_count": 0,
            }
        locked_until = _to_utc(row.locked_until)
        return {
            "job_name": row.job_name,
            "owner_id": row.owner_id,
            "currently_locked": bool(locked_until and locked_until > now),
            "locked_until": row.locked_until,
            "next_eligible_at": row.next_eligible_at,
            "last_started_at": row.last_started_at,
            "last_completed_at": row.last_completed_at,
            "last_run_status": row.last_run_status,
            "last_error": row.last_error,
            "consecutive_failures": row.consecutive_failures,
            "attempt_count": row.attempt_count,
        }

    @staticmethod
    async def set_case_legal_hold(
        db: AsyncSession,
        case: ScreeningCase,
        hold: bool,
        reason: Optional[str],
        actor_user: User,
        ip_address: Optional[str] = None,
    ) -> ScreeningCase:
        now = datetime.now(timezone.utc)
        case.legal_hold = bool(hold)
        case.legal_hold_reason = (reason or "").strip()[:255] if hold else None
        case.legal_hold_by = actor_user.id if hold else None
        case.legal_hold_at = now if hold else None
        await db.commit()
        await db.refresh(case)

        await audit_service.log_event(
            db,
            action="LEGAL_HOLD_ENABLED" if hold else "LEGAL_HOLD_RELEASED",
            user_id=actor_user.id,
            user_name=actor_user.name,
            user_role=actor_user.role,
            resource=case.case_id,
            status="SUCCESS",
            ip_address=ip_address,
            details=f"Case legal hold {'enabled' if hold else 'released'}. Reason: {reason or 'unspecified'}",
            commit=True,
        )
        return case

    @staticmethod
    async def set_document_legal_hold(
        db: AsyncSession,
        doc: Document,
        hold: bool,
        reason: Optional[str],
        actor_user: User,
        ip_address: Optional[str] = None,
    ) -> Document:
        now = datetime.now(timezone.utc)
        doc.legal_hold = bool(hold)
        doc.legal_hold_reason = (reason or "").strip()[:255] if hold else None
        doc.legal_hold_by = actor_user.id if hold else None
        doc.legal_hold_at = now if hold else None
        await db.commit()
        await db.refresh(doc)

        await audit_service.log_event(
            db,
            action="LEGAL_HOLD_ENABLED" if hold else "LEGAL_HOLD_RELEASED",
            user_id=actor_user.id,
            user_name=actor_user.name,
            user_role=actor_user.role,
            resource=doc.document_id,
            status="SUCCESS",
            ip_address=ip_address,
            details=f"Document legal hold {'enabled' if hold else 'released'} on case {doc.case_id}. Reason: {reason or 'unspecified'}",
            commit=True,
        )
        return doc

    @staticmethod
    def _secure_delete_document_files(doc: Document, forensic_row: Optional[DocumentForensic] = None) -> Dict[str, bool]:
        primary_wiped = storage_service.delete_managed_file(doc.storage_path)
        derived_target = doc.derived_path or (forensic_row.ela_heatmap_path if forensic_row else None)
        derived_wiped = storage_service.delete_managed_file(derived_target)
        if forensic_row and isinstance(forensic_row.compression_artifacts, dict):
            preproc = forensic_row.compression_artifacts.get("preprocessing")
            if isinstance(preproc, dict) and preproc.get("preprocessed_image_path"):
                storage_service.delete_managed_file(str(preproc["preprocessed_image_path"]))
        return {"primary_wiped": primary_wiped, "derived_wiped": derived_wiped}

    @classmethod
    async def secure_delete_document(
        cls,
        db: AsyncSession,
        doc: Document,
        reason: str,
        deleted_by: Optional[str] = None,
        now: Optional[datetime] = None,
        ocr_row: Optional[OCRResult] = None,
        forensic_row: Optional[DocumentForensic] = None,
        case_obj: Optional[ScreeningCase] = None,
        analysis_obj: Optional[CaseAnalysis] = None,
        remaining_active_doc_ids: Optional[Set[str]] = None,
    ) -> Dict[str, Any]:
        ts = _to_utc(now) or datetime.now(timezone.utc)
        wipe_info = cls._secure_delete_document_files(doc, forensic_row=forensic_row)

        if ocr_row is not None:
            await db.delete(ocr_row)
        if forensic_row is not None:
            forensic_row.ela_heatmap_path = None
            forensic_row.suspicious_regions = []
            if isinstance(forensic_row.compression_artifacts, dict) and "preprocessing" in forensic_row.compression_artifacts:
                cleaned_artifacts = dict(forensic_row.compression_artifacts)
                cleaned_artifacts.pop("preprocessing", None)
                forensic_row.compression_artifacts = cleaned_artifacts

        doc.is_deleted = True
        doc.deleted_at = ts
        doc.deleted_by = deleted_by or "RETENTION_SCHEDULER"
        doc.deletion_reason = reason[:255]
        doc.processing_status = "DELETED"
        doc.original_filename = "[DELETED]"
        doc.storage_path = ""
        doc.derived_path = None

        if remaining_active_doc_ids is not None:
            remaining_active_doc_ids.discard(doc.document_id)
            if case_obj is not None and len(remaining_active_doc_ids) == 0:
                case_obj.title = f"[PURGED:{case_obj.case_id}]"
                case_obj.summary_notes = None
                if analysis_obj is not None:
                    analysis_obj.face_analysis = {}
                    analysis_obj.qr_mrz_analysis = {}
                    analysis_obj.cross_document_analysis = {}
                    analysis_obj.synthetic_media_analysis = {}
                    analysis_obj.risk_breakdown = {}

        return {
            "document_id": doc.document_id,
            "case_id": doc.case_id,
            **wipe_info,
        }

    @staticmethod
    def secure_delete_report(
        report: ReportArtifact,
        reason: str,
        deleted_by: Optional[str] = None,
        now: Optional[datetime] = None,
    ) -> Dict[str, Any]:
        ts = _to_utc(now) or datetime.now(timezone.utc)
        wiped = storage_service.delete_managed_file(report.file_path)
        report.is_deleted = True
        report.deleted_at = ts
        report.deleted_by = deleted_by or "RETENTION_SCHEDULER"
        report.deletion_reason = reason[:255]
        report.file_path = ""
        return {"report_id": report.id, "case_id": report.case_id, "wiped": wiped}

    @classmethod
    async def run_purge_cycle(
        cls,
        db: AsyncSession,
        dry_run: bool = False,
        actor_user: Optional[User] = None,
        ip_address: Optional[str] = None,
        now: Optional[datetime] = None,
        force: bool = False,
    ) -> Dict[str, Any]:
        current_time = _to_utc(now) or datetime.now(timezone.utc)
        policy = await cls.get_retention_policy(db)

        if not policy["auto_purge_enabled"] and not dry_run and not force:
            return {
                "executed": False,
                "dry_run": False,
                "skipped_policy_disabled": True,
                "evaluated_at": current_time.isoformat(),
                "deleted_documents": [],
                "deleted_reports": [],
                "skipped_legal_hold_documents": [],
                "skipped_legal_hold_reports": [],
            }

        docs = (
            await db.execute(
                select(Document)
                .where(Document.is_deleted.is_(False), Document.expires_at.isnot(None))
                .execution_options(populate_existing=True)
            )
        ).scalars().all()

        cases_by_id: Dict[str, ScreeningCase] = {}
        analyses_by_case_id: Dict[str, CaseAnalysis] = {}
        ocr_by_doc_id: Dict[str, OCRResult] = {}
        forensic_by_doc_id: Dict[str, DocumentForensic] = {}
        active_docs_by_case: Dict[str, Set[str]] = {}

        if docs:
            doc_ids = [d.document_id for d in docs]
            case_ids = list({d.case_id for d in docs})

            cases_by_id = {
                c.case_id: c
                for c in (
                    await db.execute(
                        select(ScreeningCase)
                        .where(ScreeningCase.case_id.in_(case_ids))
                        .execution_options(populate_existing=True)
                    )
                ).scalars().all()
            }
            analyses_by_case_id = {
                a.case_id: a
                for a in (
                    await db.execute(
                        select(CaseAnalysis)
                        .where(CaseAnalysis.case_id.in_(case_ids))
                        .execution_options(populate_existing=True)
                    )
                ).scalars().all()
            }
            ocr_by_doc_id = {
                o.document_id: o
                for o in (
                    await db.execute(
                        select(OCRResult)
                        .where(OCRResult.document_id.in_(doc_ids))
                        .execution_options(populate_existing=True)
                    )
                ).scalars().all()
            }
            forensic_by_doc_id = {
                f.document_id: f
                for f in (
                    await db.execute(
                        select(DocumentForensic)
                        .where(DocumentForensic.document_id.in_(doc_ids))
                        .execution_options(populate_existing=True)
                    )
                ).scalars().all()
            }
            active_rows = (
                await db.execute(
                    select(Document.document_id, Document.case_id)
                    .where(Document.case_id.in_(case_ids), Document.is_deleted.is_(False))
                )
            ).all()
            for did, cid in active_rows:
                active_docs_by_case.setdefault(cid, set()).add(did)

        expired_doc_results: List[Dict[str, Any]] = []
        held_docs: List[Dict[str, Any]] = []
        actor_id = actor_user.id if actor_user else "RETENTION_SCHEDULER"
        actor_name = actor_user.name if actor_user else "Retention Scheduler"
        actor_role = actor_user.role if actor_user else "SYSTEM"

        for doc in docs:
            exp = _to_utc(doc.expires_at)
            if exp is None or exp > current_time:
                continue
            parent_case = cases_by_id.get(doc.case_id)
            case_held = bool(parent_case and parent_case.legal_hold)
            if doc.legal_hold or case_held:
                held_docs.append(
                    {
                        "document_id": doc.document_id,
                        "case_id": doc.case_id,
                        "expires_at": exp.isoformat(),
                        "hold_scope": "CASE" if case_held else "DOCUMENT",
                        "reason": (parent_case.legal_hold_reason if case_held else doc.legal_hold_reason)
                        or "Authorized legal hold",
                    }
                )
                continue

            if dry_run:
                expired_doc_results.append(
                    {
                        "document_id": doc.document_id,
                        "case_id": doc.case_id,
                        "expires_at": exp.isoformat(),
                        "action": "WOULD_DELETE",
                    }
                )
            else:
                res = await cls.secure_delete_document(
                    db,
                    doc,
                    reason="Automated retention policy expiration",
                    deleted_by=actor_id,
                    now=current_time,
                    ocr_row=ocr_by_doc_id.get(doc.document_id),
                    forensic_row=forensic_by_doc_id.get(doc.document_id),
                    case_obj=parent_case,
                    analysis_obj=analyses_by_case_id.get(doc.case_id),
                    remaining_active_doc_ids=active_docs_by_case.get(doc.case_id),
                )
                res["expires_at"] = exp.isoformat()
                expired_doc_results.append(res)
                await audit_service.log_event(
                    db,
                    action="SECURE_DELETE_DOCUMENT",
                    user_id=actor_id,
                    user_name=actor_name,
                    user_role=actor_role,
                    resource=doc.document_id,
                    status="SUCCESS",
                    ip_address=ip_address,
                    details=f"Securely purged expired document {doc.document_id} from case {doc.case_id}",
                    commit=True,
                )

        reports = (
            await db.execute(
                select(ReportArtifact)
                .where(ReportArtifact.is_deleted.is_(False), ReportArtifact.expires_at.isnot(None))
                .execution_options(populate_existing=True)
            )
        ).scalars().all()

        rep_cases_by_id: Dict[str, ScreeningCase] = {}
        held_cases_via_docs: Set[str] = set()
        if reports:
            rep_case_ids = list({r.case_id for r in reports})
            rep_cases_by_id = {
                c.case_id: c
                for c in (
                    await db.execute(
                        select(ScreeningCase)
                        .where(ScreeningCase.case_id.in_(rep_case_ids))
                        .execution_options(populate_existing=True)
                    )
                ).scalars().all()
            }
            held_cases_via_docs = set(
                (
                    await db.execute(
                        select(Document.case_id).where(
                            Document.case_id.in_(rep_case_ids), Document.legal_hold.is_(True)
                        )
                    )
                ).scalars().all()
            )

        expired_report_results: List[Dict[str, Any]] = []
        held_reports: List[Dict[str, Any]] = []
        for report in reports:
            exp = _to_utc(report.expires_at)
            if exp is None or exp > current_time:
                continue
            rep_case = rep_cases_by_id.get(report.case_id)
            case_held = bool((rep_case and rep_case.legal_hold) or (report.case_id in held_cases_via_docs))
            if case_held:
                held_reports.append(
                    {
                        "report_id": report.id,
                        "case_id": report.case_id,
                        "expires_at": exp.isoformat(),
                        "reason": (rep_case.legal_hold_reason if rep_case else None) or "Authorized legal hold",
                    }
                )
                continue

            if dry_run:
                expired_report_results.append(
                    {
                        "report_id": report.id,
                        "case_id": report.case_id,
                        "expires_at": exp.isoformat(),
                        "action": "WOULD_DELETE",
                    }
                )
            else:
                res = cls.secure_delete_report(
                    report,
                    reason="Automated report retention expiration",
                    deleted_by=actor_id,
                    now=current_time,
                )
                res["expires_at"] = exp.isoformat()
                expired_report_results.append(res)
                await audit_service.log_event(
                    db,
                    action="SECURE_DELETE_REPORT",
                    user_id=actor_id,
                    user_name=actor_name,
                    user_role=actor_role,
                    resource=report.id,
                    status="SUCCESS",
                    ip_address=ip_address,
                    details=f"Securely purged expired report {report.id} from case {report.case_id}",
                    commit=True,
                )

        # Dispose deferred biometric artifacts for WITHDRAWN cases once legal holds release or retries are needed.
        # PENDING covers cases repaired at startup; PARTIAL_FAILURE keeps the retry path; SUSPENDED_LEGAL_HOLD
        # covers cases whose hold may have been released. Legal holds are re-evaluated before any deletion.
        withdrawn_disposal_results: List[Dict[str, Any]] = []
        if not dry_run:
            withdrawn_cases = (
                await db.execute(
                    select(ScreeningCase)
                    .where(
                        ScreeningCase.biometric_consent_status == BiometricConsentStatus.WITHDRAWN.value,
                        ScreeningCase.biometric_erasure_status.in_(
                            [
                                BiometricErasureStatus.PENDING.value,
                                BiometricErasureStatus.SUSPENDED_LEGAL_HOLD.value,
                                BiometricErasureStatus.PARTIAL_FAILURE.value,
                            ]
                        ),
                    )
                    .execution_options(populate_existing=True)
                )
            ).scalars().all()
            for w_case in withdrawn_cases:
                w_docs = (
                    await db.execute(select(Document).where(Document.case_id == w_case.case_id))
                ).scalars().all()
                w_holds = consent_service.evaluate_legal_holds(w_case, list(w_docs))
                has_released_selfie = any(
                    (not d.is_deleted) and _is_selfie_doc(d) and (not w_holds["case_hold"]) and (not d.legal_hold)
                    for d in w_docs
                )
                has_released_reports = not w_holds["any_hold_for_biometrics_or_reports"]
                needs_sweep = (
                    w_case.biometric_erasure_status
                    in (
                        BiometricErasureStatus.PENDING.value,
                        BiometricErasureStatus.PARTIAL_FAILURE.value,
                    )
                    or has_released_selfie
                    or has_released_reports
                )
                if needs_sweep:
                    disp_res = await consent_service.dispose_withdrawn_case_if_unheld(
                        db,
                        case_id=w_case.case_id,
                        actor_user=actor_user,
                        ip_address=ip_address,
                    )
                    if disp_res is not None:
                        withdrawn_disposal_results.append(
                            {
                                "case_id": w_case.case_id,
                                "erasure_status": disp_res["erasure_status"].value,
                                "summary": disp_res["summary"].model_dump(),
                            }
                        )

        await audit_service.log_event(
            db,
            action="RETENTION_PURGE_DRY_RUN" if dry_run else "RETENTION_PURGE_EXECUTED",
            user_id=actor_id,
            user_name=actor_name,
            user_role=actor_role,
            resource="retention_policy",
            status="SUCCESS",
            ip_address=ip_address,
            details=(
                f"dry_run={dry_run}: docs={len(expired_doc_results)}, reports={len(expired_report_results)}, "
                f"held_docs={len(held_docs)}, held_reports={len(held_reports)}, "
                f"withdrawn_disposals={len(withdrawn_disposal_results)}"
            ),
            commit=True,
        )

        return {
            "executed": not dry_run,
            "dry_run": dry_run,
            "evaluated_at": current_time.isoformat(),
            "policy": policy,
            "deleted_documents": expired_doc_results,
            "deleted_reports": expired_report_results,
            "skipped_legal_hold_documents": held_docs,
            "skipped_legal_hold_reports": held_reports,
            "withdrawn_biometrics_disposed": withdrawn_disposal_results,
        }

    @classmethod
    async def run_coordinated_purge(
        cls,
        db: AsyncSession,
        dry_run: bool = False,
        actor_user: Optional[User] = None,
        ip_address: Optional[str] = None,
        now: Optional[datetime] = None,
        force: bool = False,
        owner_id: Optional[str] = None,
        lease_seconds: Optional[int] = None,
    ) -> Dict[str, Any]:
        current_time = _to_utc(now) or datetime.now(timezone.utc)
        if dry_run:
            return await cls.run_purge_cycle(
                db,
                dry_run=True,
                actor_user=actor_user,
                ip_address=ip_address,
                now=current_time,
                force=force,
            )

        worker_owner = owner_id or f"worker-{os.getpid()}-{uuid.uuid4().hex[:8]}"
        acquired = await cls.acquire_scheduler_lock(
            db,
            owner_id=worker_owner,
            lease_seconds=lease_seconds,
            force=force,
            now=current_time,
        )
        if not acquired:
            return {
                "executed": False,
                "dry_run": False,
                "lock_acquired": False,
                "skipped_reason": "LOCKED_OR_COOLDOWN",
                "evaluated_at": current_time.isoformat(),
                "deleted_documents": [],
                "deleted_reports": [],
                "skipped_legal_hold_documents": [],
                "skipped_legal_hold_reports": [],
            }

        try:
            result = await cls.run_purge_cycle(
                db,
                dry_run=False,
                actor_user=actor_user,
                ip_address=ip_address,
                now=current_time,
                force=force,
            )
            await cls.release_scheduler_lock(db, owner_id=worker_owner, succeeded=True, now=current_time)
            return {**result, "lock_acquired": True, "owner_id": worker_owner}
        except Exception as exc:
            await db.rollback()
            await cls.release_scheduler_lock(
                db,
                owner_id=worker_owner,
                succeeded=False,
                error_message=sanitize_exception_message(exc),
                now=current_time,
            )
            raise


retention_service = RetentionService()

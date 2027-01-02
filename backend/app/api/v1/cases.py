import os
from datetime import datetime, timezone
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import asc, desc, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from app.api.deps import get_client_ip, get_current_user, require_role, verify_case_access
from app.core.config import settings
from app.database.session import get_db
from app.models.analysis_run import CaseAnalysisRun
from app.models.case import ScreeningCase
from app.models.document import Document
from app.models.report import ReportArtifact
from app.models.user import User, UserRole
from app.schemas.analysis_run import AnalysisRunResponse
from app.schemas.case import CaseAssign, CaseCreate, CaseResponse, CaseUpdate
from app.services.security.audit_service import audit_service
from app.services.security.consent_service import consent_service
from app.services.security.retention_service import retention_service
from app.services.storage.storage_service import storage_service

router = APIRouter(prefix="/cases", tags=["Screening Cases"])


def _escape_like(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


async def _finish_case_erasure(
    db: AsyncSession,
    case: ScreeningCase,
    case_id: str,
    current_user: User,
    request: Request,
    paths_to_erase: List[str],
) -> dict:
    erasure_results = [
        storage_service.verify_and_secure_delete(path) for path in dict.fromkeys(paths_to_erase)
    ]
    failed_erasure = [result for result in erasure_results if not result["verified_absent"]]
    if failed_erasure:
        await audit_service.log_event(
            db,
            action="CASE_EVIDENCE_ERASURE_FAILED",
            user_id=current_user.id,
            user_name=current_user.name,
            user_role=current_user.role,
            resource=case_id,
            status="FAILURE",
            ip_address=get_client_ip(request),
            details=f"Physical erasure failed for {len(failed_erasure)} managed evidence artifact(s).",
            commit=True,
        )
        raise HTTPException(
            status_code=500,
            detail="Case was tombstoned, but physical evidence erasure is incomplete.",
        )

    case.deletion_status = "COMPLETE"
    case.biometric_erasure_status = "ERASED"
    for doc in case.documents:
        doc.storage_path = ""
        doc.derived_path = None
        if doc.forensic_result is not None:
            doc.forensic_result.ela_heatmap_path = None
    for report in case.reports:
        report.file_path = ""
    try:
        await audit_service.log_event(
            db,
            action="CASE_DELETION_COMPLETED",
            user_id=current_user.id,
            user_name=current_user.name,
            user_role=current_user.role,
            resource=case_id,
            status="SUCCESS",
            ip_address=get_client_ip(request),
            details=f"Case {case_id} evidence erasure verified.",
            commit=False,
        )
        await db.commit()
    except Exception:
        await db.rollback()
        raise
    return {"message": f"Case {case_id} deleted successfully."}


@router.post("", response_model=CaseResponse)
async def create_case(
    case_in: CaseCreate,
    request: Request,
    current_user: User = Depends(
        require_role([UserRole.ADMINISTRATOR.value, UserRole.INVESTIGATOR.value, UserRole.CUSTOMER.value])
    ),
    db: AsyncSession = Depends(get_db),
):
    assigned_to: Optional[str] = None
    if current_user.role != UserRole.CUSTOMER.value and case_in.assigned_to:
        assignee = (
            await db.execute(select(User).where(User.id == case_in.assigned_to, User.is_active.is_(True)))
        ).scalars().first()
        if not assignee:
            raise HTTPException(status_code=404, detail="Assigned user not found or inactive.")
        assigned_to = assignee.id
    case = ScreeningCase(
        title=case_in.title or "Screening Investigation",
        created_by=current_user.id,
        assigned_to=assigned_to,
        status="PENDING",
        summary_notes=case_in.notes,
        biometric_consent_granted=bool(case_in.biometric_consent_granted),
        biometric_consent_at=datetime.now(timezone.utc) if case_in.biometric_consent_granted else None,
    )
    db.add(case)
    await db.flush()
    await consent_service.record_initial_grant_if_applicable(
        db,
        case=case,
        actor_user=current_user,
        ip_address=get_client_ip(request),
    )
    await db.commit()
    await db.refresh(case)

    await audit_service.log_event(
        db,
        action="CREATE_CASE",
        user_id=current_user.id,
        user_name=current_user.name,
        user_role=current_user.role,
        resource=case.case_id,
        status="SUCCESS",
        ip_address=get_client_ip(request),
        details=f"Created screening case {case.case_id} (consent={case.biometric_consent_granted})",
        commit=True,
    )
    return case


@router.get("", response_model=List[CaseResponse])
async def list_cases(
    status: Optional[str] = None,
    risk_level: Optional[str] = None,
    decision: Optional[str] = None,
    search: Optional[str] = None,
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    from app.models.decision import CaseDecision
    from app.models.trust_assessment import TrustAssessment
    from sqlalchemy import func as sa_func

    stmt = (
        select(ScreeningCase)
        .options(
            selectinload(ScreeningCase.documents),
            selectinload(ScreeningCase.analysis),
        )
        .where(ScreeningCase.is_deleted.is_(False))
        .order_by(desc(ScreeningCase.created_at))
    )

    if status:
        stmt = stmt.where(ScreeningCase.status == status)
    if risk_level:
        stmt = stmt.where(ScreeningCase.final_risk_level == risk_level)

    if current_user.role == UserRole.CUSTOMER.value:
        stmt = stmt.where(ScreeningCase.created_by == current_user.id)
    elif current_user.role != UserRole.ADMINISTRATOR.value:
        stmt = stmt.where(
            or_(
                ScreeningCase.created_by == current_user.id,
                ScreeningCase.assigned_to == current_user.id,
            )
        )

    need_python_filter = bool((search and search.strip()) or (decision and decision.strip()))
    if not need_python_filter:
        stmt = stmt.offset(offset).limit(limit)
    result = await db.execute(stmt)
    cases_list = list(result.scalars().all())

    if search and search.strip():
        needle = search.strip().lower()
        cases_list = [
            c
            for c in cases_list
            if needle in c.case_id.lower()
            or needle in (c.title or "").lower()
            or any(
                not getattr(d, "is_deleted", False)
                and needle in (d.original_filename or "").lower()
                for d in (c.documents or [])
            )
        ]

    # Batch-load latest effective CaseDecision and latest TrustAssessment in 2 grouped queries (no N+1).
    case_ids = [c.case_id for c in cases_list]
    decision_map: dict = {}
    trust_map: dict = {}
    if case_ids:
        dec_sub = (
            select(
                CaseDecision.case_id,
                sa_func.max(CaseDecision.version_number).label("max_ver"),
            )
            .where(
                CaseDecision.case_id.in_(case_ids),
                CaseDecision.approval_status.notin_(("PENDING_SECOND_REVIEW", "REJECTED")),
            )
            .group_by(CaseDecision.case_id)
            .subquery()
        )
        dec_rows = (
            await db.execute(
                select(CaseDecision).join(
                    dec_sub,
                    (CaseDecision.case_id == dec_sub.c.case_id)
                    & (CaseDecision.version_number == dec_sub.c.max_ver),
                )
            )
        ).scalars().all()
        for row in dec_rows:
            decision_map[row.case_id] = {
                "id": row.id,
                "version_number": row.version_number,
                "decision": row.decision,
                "decision_type": row.decision_type,
                "decision_code": row.decision_code,
                "policy_version": row.policy_version,
                "human_generated": bool(row.human_generated),
                "is_cryptographic_verification": False if row.human_generated else bool(row.is_cryptographic_verification),
                "approval_status": row.approval_status or "NOT_REQUIRED",
                "decision_timestamp": row.created_at.isoformat() if row.created_at else None,
            }

        ta_sub = (
            select(
                TrustAssessment.case_id,
                sa_func.max(TrustAssessment.version_number).label("max_ver"),
            )
            .where(TrustAssessment.case_id.in_(case_ids))
            .group_by(TrustAssessment.case_id)
            .subquery()
        )
        ta_rows = (
            await db.execute(
                select(TrustAssessment).join(
                    ta_sub,
                    (TrustAssessment.case_id == ta_sub.c.case_id)
                    & (TrustAssessment.version_number == ta_sub.c.max_ver),
                )
            )
        ).scalars().all()
        for row in ta_rows:
            cov_sum = row.coverage_summary if isinstance(row.coverage_summary, dict) else {}
            trust_map[row.case_id] = {
                "id": row.id,
                "version_number": row.version_number,
                "trust_score": row.trust_score,
                "score_interpretation": row.score_interpretation,
                "evidence_completeness": float(row.evidence_completeness or 0.0),
                "verification_coverage": float(row.verification_coverage or 0.0),
                "confidence_indicator": row.confidence_indicator or "INSUFFICIENT",
                "authenticity_verified": bool(row.authenticity_verified),
                "authoritative_failure_detected": bool(cov_sum.get("authoritative_failure_detected", False)),
                "policy_version": row.policy_version,
                "engine_version": row.engine_version,
                "assessment_timestamp": row.created_at.isoformat() if row.created_at else None,
            }

    for c in cases_list:
        setattr(c, "_latest_decision_summary", decision_map.get(c.case_id))
        setattr(c, "_latest_trust_assessment_summary", trust_map.get(c.case_id))

    if decision and decision.strip():
        want = decision.strip().upper()
        if want == "LEGACY":
            cases_list = [c for c in cases_list if decision_map.get(c.case_id) is None]
        else:
            cases_list = [
                c
                for c in cases_list
                if (decision_map.get(c.case_id) or {}).get("decision") == want
            ]

    if need_python_filter:
        cases_list = cases_list[offset : offset + limit]
    return cases_list


@router.get("/{case_id}", response_model=CaseResponse)
async def get_case(
    case_id: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    stmt = (
        select(ScreeningCase)
        .options(
            selectinload(ScreeningCase.documents),
            selectinload(ScreeningCase.analysis),
        )
        .where(ScreeningCase.case_id == case_id, ScreeningCase.is_deleted.is_(False))
    )
    result = await db.execute(stmt)
    case = result.scalars().first()
    if not case:
        raise HTTPException(status_code=404, detail="Screening case not found.")

    await verify_case_access(case, current_user, db, request=request, require_write=False)
    return case


@router.patch("/{case_id}", response_model=CaseResponse)
async def update_case(
    case_id: str,
    case_in: CaseUpdate,
    request: Request,
    current_user: User = Depends(
        require_role([UserRole.ADMINISTRATOR.value, UserRole.INVESTIGATOR.value, UserRole.CUSTOMER.value])
    ),
    db: AsyncSession = Depends(get_db),
):
    """Update mutable case metadata (title / summary_notes) with RBAC and audit logging."""
    stmt = (
        select(ScreeningCase)
        .options(
            selectinload(ScreeningCase.documents),
            selectinload(ScreeningCase.analysis),
        )
        .where(ScreeningCase.case_id == case_id)
    )
    case = (await db.execute(stmt)).scalars().first()
    if not case:
        raise HTTPException(status_code=404, detail="Screening case not found.")

    await verify_case_access(
        case,
        current_user,
        db,
        request=request,
        require_write=True,
        allow_deleted=False,
    )
    if case.status == "CLOSED":
        raise HTTPException(
            status_code=409,
            detail="Cannot edit a closed case. An administrator must reopen the case first.",
        )

    updated_fields: List[str] = []
    if "title" in case_in.model_fields_set:
        if case_in.title is None or not case_in.title.strip():
            raise HTTPException(status_code=422, detail="Case title cannot be empty.")
        case.title = case_in.title.strip()
        updated_fields.append("title")

    if "summary_notes" in case_in.model_fields_set:
        case.summary_notes = case_in.summary_notes.strip() if case_in.summary_notes is not None else None
        updated_fields.append("summary_notes")

    if updated_fields:
        await audit_service.log_event(
            db,
            action="CASE_UPDATED",
            user_id=current_user.id,
            user_name=current_user.name,
            user_role=current_user.role,
            resource=case.case_id,
            status="SUCCESS",
            ip_address=get_client_ip(request),
            details=f"Updated case fields: {', '.join(updated_fields)}",
            commit=False,
        )
        await db.commit()
        await db.refresh(case)
        case = (await db.execute(stmt)).scalars().one()

    return case


@router.patch("/{case_id}/assign", response_model=CaseResponse)
async def assign_case(
    case_id: str,
    payload: CaseAssign,
    request: Request,
    current_user: User = Depends(require_role([UserRole.ADMINISTRATOR.value])),
    db: AsyncSession = Depends(get_db),
):
    """Assign or unassign a screening case to an active user (administrator only)."""
    stmt = (
        select(ScreeningCase)
        .options(
            selectinload(ScreeningCase.documents),
            selectinload(ScreeningCase.analysis),
        )
        .where(ScreeningCase.case_id == case_id)
    )
    case = (await db.execute(stmt)).scalars().first()
    if not case:
        raise HTTPException(status_code=404, detail="Screening case not found.")
    if case.is_deleted:
        raise HTTPException(status_code=410, detail="This screening case has been deleted.")

    target_id = payload.assigned_to.strip() if payload.assigned_to is not None else None
    if target_id == "":
        target_id = None

    if target_id is not None:
        assignee = (
            await db.execute(select(User).where(User.id == target_id))
        ).scalars().first()
        if not assignee:
            raise HTTPException(status_code=404, detail="Assignee user not found.")
        if not assignee.is_active:
            raise HTTPException(status_code=400, detail="Cannot assign a case to a deactivated user.")

    previous_assignee = case.assigned_to
    case.assigned_to = target_id
    await audit_service.log_event(
        db,
        action="CASE_ASSIGNED",
        user_id=current_user.id,
        user_name=current_user.name,
        user_role=current_user.role,
        resource=case.case_id,
        status="SUCCESS",
        ip_address=get_client_ip(request),
        details=f"Case assignment changed from {previous_assignee or 'unassigned'} to {target_id or 'unassigned'}.",
        commit=False,
    )
    await db.commit()
    return (await db.execute(stmt)).scalars().one()


@router.post("/{case_id}/close", response_model=CaseResponse)
async def close_case(
    case_id: str,
    request: Request,
    current_user: User = Depends(
        require_role([UserRole.ADMINISTRATOR.value, UserRole.INVESTIGATOR.value, UserRole.CUSTOMER.value])
    ),
    db: AsyncSession = Depends(get_db),
):
    """Close a screening case without deleting evidence, reports, or audit history."""
    stmt = (
        select(ScreeningCase)
        .options(
            selectinload(ScreeningCase.documents),
            selectinload(ScreeningCase.analysis),
        )
        .where(ScreeningCase.case_id == case_id)
    )
    case = (await db.execute(stmt)).scalars().first()
    if not case:
        raise HTTPException(status_code=404, detail="Screening case not found.")

    await verify_case_access(
        case,
        current_user,
        db,
        request=request,
        require_write=True,
        allow_deleted=False,
    )
    if case.status == "PROCESSING":
        raise HTTPException(status_code=409, detail="Cannot close a case while screening is actively processing.")
    if case.status == "CLOSED":
        raise HTTPException(status_code=409, detail="Case is already closed.")

    previous_status = case.status
    case.status = "CLOSED"
    case.updated_at = datetime.now(timezone.utc)
    await audit_service.log_event(
        db,
        action="CASE_CLOSED",
        user_id=current_user.id,
        user_name=current_user.name,
        user_role=current_user.role,
        resource=case.case_id,
        status="SUCCESS",
        ip_address=get_client_ip(request),
        details=f"Closed case {case.case_id} (previous_status={previous_status}); evidence and audit trail retained.",
        commit=False,
    )
    await db.commit()
    return (await db.execute(stmt)).scalars().one()


@router.post("/{case_id}/reopen", response_model=CaseResponse)
async def reopen_case(
    case_id: str,
    request: Request,
    current_user: User = Depends(require_role([UserRole.ADMINISTRATOR.value])),
    db: AsyncSession = Depends(get_db),
):
    """Reopen a closed case (administrator only), restoring COMPLETED if analyzed else PENDING."""
    stmt = (
        select(ScreeningCase)
        .options(
            selectinload(ScreeningCase.documents),
            selectinload(ScreeningCase.analysis),
        )
        .where(ScreeningCase.case_id == case_id)
    )
    case = (await db.execute(stmt)).scalars().first()
    if not case:
        raise HTTPException(status_code=404, detail="Screening case not found.")
    if case.is_deleted:
        raise HTTPException(status_code=410, detail="This screening case has been deleted.")
    if case.status != "CLOSED":
        raise HTTPException(status_code=409, detail="Only closed cases can be reopened.")

    restored_status = "COMPLETED" if case.analysis is not None else "PENDING"
    case.status = restored_status
    case.updated_at = datetime.now(timezone.utc)
    await audit_service.log_event(
        db,
        action="CASE_REOPENED",
        user_id=current_user.id,
        user_name=current_user.name,
        user_role=current_user.role,
        resource=case.case_id,
        status="SUCCESS",
        ip_address=get_client_ip(request),
        details=f"Reopened closed case {case.case_id} to status={restored_status}.",
        commit=False,
    )
    await db.commit()
    return (await db.execute(stmt)).scalars().one()


@router.get("/{case_id}/analysis-runs", response_model=List[AnalysisRunResponse])
async def get_case_analysis_runs(
    case_id: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Return the append-only analysis history for a case using case-read RBAC."""
    result = await db.execute(
        select(ScreeningCase).where(
            ScreeningCase.case_id == case_id,
            ScreeningCase.is_deleted.is_(False),
        )
    )
    case = result.scalars().first()
    if not case:
        raise HTTPException(status_code=404, detail="Screening case not found.")

    await verify_case_access(case, current_user, db, request=request, require_write=False)

    runs = (
        await db.execute(
            select(CaseAnalysisRun)
            .where(CaseAnalysisRun.case_id == case_id)
            .order_by(asc(CaseAnalysisRun.run_number))
        )
    ).scalars().all()
    return runs


@router.delete("/{case_id}")
async def delete_case(
    case_id: str,
    request: Request,
    current_user: User = Depends(
        require_role([UserRole.ADMINISTRATOR.value, UserRole.INVESTIGATOR.value, UserRole.CUSTOMER.value])
    ),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(ScreeningCase)
        .options(
            selectinload(ScreeningCase.documents).selectinload(Document.ocr_result),
            selectinload(ScreeningCase.documents).selectinload(Document.forensic_result),
            selectinload(ScreeningCase.analysis),
            selectinload(ScreeningCase.reports),
            selectinload(ScreeningCase.analysis_runs),
        )
        .where(ScreeningCase.case_id == case_id)
    )
    case = result.scalars().first()
    if not case:
        raise HTTPException(status_code=404, detail="Screening case not found.")

    await audit_service.log_event(
        db,
        action="CASE_DELETION_REQUESTED",
        user_id=current_user.id,
        user_name=current_user.name,
        user_role=current_user.role,
        resource=case_id,
        status="REQUESTED",
        ip_address=get_client_ip(request),
        details=f"Deletion requested for case {case_id}.",
        commit=True,
    )

    await verify_case_access(
        case,
        current_user,
        db,
        request=request,
        require_write=True,
        allow_deleted=True,
    )

    case = (
        await db.execute(
            select(ScreeningCase)
            .options(
                selectinload(ScreeningCase.documents).selectinload(Document.ocr_result),
                selectinload(ScreeningCase.documents).selectinload(Document.forensic_result),
                selectinload(ScreeningCase.analysis),
                selectinload(ScreeningCase.reports),
                selectinload(ScreeningCase.analysis_runs),
            )
            .where(ScreeningCase.case_id == case_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).scalars().one()

    if case.is_deleted:
        if case.deletion_status != "ERASURE_PENDING":
            raise HTTPException(status_code=410, detail="This screening case has already been deleted.")
        retry_paths = [
            path
            for doc in case.documents
            for path in (
                doc.storage_path,
                doc.derived_path,
                doc.forensic_result.ela_heatmap_path if doc.forensic_result else None,
            )
            if path
        ]
        retry_paths.extend(report.file_path for report in case.reports if report.file_path)
        retry_paths.append(os.path.join(settings.REPORTS_DIR, f"SENTINEL_DOSSIER_{case_id}.pdf"))
        return await _finish_case_erasure(
            db, case, case_id, current_user, request, retry_paths
        )

    if case.legal_hold or any(d.legal_hold for d in case.documents):
        await audit_service.log_event(
            db,
            action="LEGAL_HOLD_BLOCKED_DELETION",
            user_id=current_user.id,
            user_name=current_user.name,
            user_role=current_user.role,
            resource=case_id,
            status="DENIED",
            ip_address=get_client_ip(request),
            details=f"Blocked deletion of case {case_id} protected by active legal hold.",
            commit=True,
        )
        raise HTTPException(
            status_code=423,
            detail="Case or attached documents are under an authorized legal hold and cannot be deleted.",
        )

    now = datetime.now(timezone.utc)
    expiry_values = [
        expiry
        for expiry in (
            case.retention_expires_at,
            *(doc.expires_at for doc in case.documents if not doc.is_deleted),
            *(report.expires_at for report in case.reports if not report.is_deleted),
        )
        if expiry is not None
    ]
    normalized_expiries = [
        expiry.replace(tzinfo=timezone.utc) if expiry.tzinfo is None else expiry
        for expiry in expiry_values
    ]
    case_expiry = max(normalized_expiries) if normalized_expiries else None
    if case_expiry is not None and case_expiry > now:
        await audit_service.log_event(
            db,
            action="RETENTION_BLOCKED_CASE_DELETION",
            user_id=current_user.id,
            user_name=current_user.name,
            user_role=current_user.role,
            resource=case_id,
            status="DENIED",
            ip_address=get_client_ip(request),
            details=f"Blocked deletion of case {case_id} until its configured retention expiry.",
            commit=True,
        )
        raise HTTPException(
            status_code=409,
            detail=f"Case is subject to configured retention until {case_expiry.isoformat()}.",
        )

    paths_to_erase = []
    for doc in case.documents:
        paths_to_erase.extend(path for path in (doc.storage_path, doc.derived_path) if path)
        forensic = doc.forensic_result
        if forensic is not None:
            if forensic.ela_heatmap_path:
                paths_to_erase.append(forensic.ela_heatmap_path)
            if isinstance(forensic.compression_artifacts, dict):
                preproc = forensic.compression_artifacts.get("preprocessing")
                if isinstance(preproc, dict) and preproc.get("preprocessed_image_path"):
                    paths_to_erase.append(str(preproc["preprocessed_image_path"]))
            forensic.ela_score = 0
            forensic.ela_anomaly_detected = "DELETED"
            forensic.noise_variance = 0
            forensic.noise_status = "DELETED"
            forensic.copy_move_clones_found = 0
            forensic.compression_artifacts = {}
            forensic.suspicious_regions = []
            forensic.blur_score = 0
            forensic.image_quality = "DELETED"
        if doc.ocr_result is not None:
            await db.delete(doc.ocr_result)
        doc.original_filename = "[DELETED]"
        doc.mime_type = "application/octet-stream"
        doc.file_size = 0
        doc.sha256_hash = ""
        doc.encryption_key_id = None
        doc.doc_type = "DELETED"
        doc.processing_status = "DELETED"
        doc.is_deleted = True
        doc.deleted_at = now
        doc.deleted_by = current_user.id
        doc.deletion_reason = "Case deletion"

    for report in case.reports:
        if report.file_path:
            paths_to_erase.append(report.file_path)
        report.filename = "[DELETED]"
        report.sha256_hash = None
        report.file_size = 0
        report.encryption_key_id = None
        report.is_deleted = True
        report.deleted_at = now
        report.deleted_by = current_user.id
        report.deletion_reason = "Case deletion"

    paths_to_erase.append(os.path.join(settings.REPORTS_DIR, f"SENTINEL_DOSSIER_{case_id}.pdf"))
    for analysis_run in case.analysis_runs:
        analysis_run.evidence_fingerprint = None
        analysis_run.evidence_manifest_json = None
        analysis_run.document_ids_json = []
        analysis_run.evidence_count = 0
        analysis_run.contains_biometric_reference = False
        analysis_run.biometric_scrub_state = "CASE_DELETED"
        analysis_run.summary = None

    if case.analysis is not None:
        case.analysis.face_analysis = {}
        case.analysis.qr_mrz_analysis = {}
        case.analysis.cross_document_analysis = {}
        case.analysis.synthetic_media_analysis = {}
        case.analysis.risk_breakdown = {}
        case.analysis.trust_score = None
        case.analysis.final_risk_level = "INCONCLUSIVE"

    case.title = "[DELETED]"
    case.summary_notes = None
    case.assigned_to = None
    case.status = "DELETED"
    case.final_risk_level = "INCONCLUSIVE"
    case.trust_score = None
    case.biometric_consent_granted = False
    case.biometric_consent_at = None
    case.biometric_consent_status = "NOT_REQUESTED"
    case.biometric_consent_version = 0
    case.biometric_consent_granted_by = None
    case.biometric_consent_withdrawn_at = None
    case.biometric_consent_withdrawn_by = None
    case.biometric_consent_withdrawal_reason = None
    case.biometric_erasure_status = "PENDING"
    case.is_deleted = True
    case.deleted_at = now
    case.deleted_by = current_user.id
    case.deletion_status = "ERASURE_PENDING"

    try:
        await audit_service.log_event(
            db,
            action="CASE_DELETION_TOMBSTONED",
            user_id=current_user.id,
            user_name=current_user.name,
            user_role=current_user.role,
            resource=case_id,
            status="SUCCESS",
            ip_address=get_client_ip(request),
            details=f"Case {case_id} tombstoned; evidence file erasure is pending verification.",
            commit=False,
        )
        await db.commit()
    except Exception:
        await db.rollback()
        raise

    return await _finish_case_erasure(db, case, case_id, current_user, request, paths_to_erase)

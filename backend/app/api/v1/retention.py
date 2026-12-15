from datetime import datetime, timezone
from typing import Any, Dict, Optional
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.api.deps import get_client_ip, require_role
from app.database.session import get_db
from app.models.case import ScreeningCase
from app.models.document import Document
from app.models.report import ReportArtifact
from app.models.user import User, UserRole
from app.services.security.retention_service import retention_service

router = APIRouter(prefix="/retention", tags=["Document Retention & Legal Hold"])


class LegalHoldRequest(BaseModel):
    hold: bool
    reason: Optional[str] = Field(default=None, max_length=255)


class RetentionPurgeRequest(BaseModel):
    dry_run: bool = True


@router.get("/status")
async def get_retention_status(
    current_user: User = Depends(require_role([UserRole.ADMINISTRATOR.value])),
    db: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    now = datetime.now(timezone.utc)
    policy = await retention_service.get_retention_policy(db)

    active_docs = (
        await db.execute(select(func.count(Document.document_id)).where(Document.is_deleted.is_(False)))
    ).scalar() or 0
    deleted_docs = (
        await db.execute(select(func.count(Document.document_id)).where(Document.is_deleted.is_(True)))
    ).scalar() or 0
    held_docs = (
        await db.execute(
            select(func.count(Document.document_id)).where(Document.is_deleted.is_(False), Document.legal_hold.is_(True))
        )
    ).scalar() or 0
    held_cases = (
        await db.execute(select(func.count(ScreeningCase.case_id)).where(ScreeningCase.legal_hold.is_(True)))
    ).scalar() or 0
    expired_docs = (
        await db.execute(
            select(func.count(Document.document_id)).where(
                Document.is_deleted.is_(False),
                Document.expires_at.isnot(None),
                Document.expires_at <= now,
            )
        )
    ).scalar() or 0
    active_reports = (
        await db.execute(select(func.count(ReportArtifact.id)).where(ReportArtifact.is_deleted.is_(False)))
    ).scalar() or 0
    deleted_reports = (
        await db.execute(select(func.count(ReportArtifact.id)).where(ReportArtifact.is_deleted.is_(True)))
    ).scalar() or 0
    expired_reports = (
        await db.execute(
            select(func.count(ReportArtifact.id)).where(
                ReportArtifact.is_deleted.is_(False),
                ReportArtifact.expires_at.isnot(None),
                ReportArtifact.expires_at <= now,
            )
        )
    ).scalar() or 0

    scheduler_lock = await retention_service.get_scheduler_lock_status(db)

    return {
        "policy": policy,
        "scheduler_lock": scheduler_lock,
        "documents": {
            "active": active_docs,
            "expired_pending": expired_docs,
            "legal_hold": held_docs,
            "deleted": deleted_docs,
        },
        "reports": {
            "active": active_reports,
            "expired_pending": expired_reports,
            "deleted": deleted_reports,
        },
        "cases_under_legal_hold": held_cases,
    }


@router.post("/purge")
async def trigger_retention_purge(
    payload: RetentionPurgeRequest,
    request: Request,
    current_user: User = Depends(require_role([UserRole.ADMINISTRATOR.value])),
    db: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    return await retention_service.run_coordinated_purge(
        db,
        dry_run=payload.dry_run,
        actor_user=current_user,
        ip_address=get_client_ip(request),
        force=True,
    )


@router.post("/cases/{case_id}/legal-hold")
async def update_case_legal_hold(
    case_id: str,
    payload: LegalHoldRequest,
    request: Request,
    current_user: User = Depends(require_role([UserRole.ADMINISTRATOR.value])),
    db: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    case = (
        await db.execute(
            select(ScreeningCase)
            .where(ScreeningCase.case_id == case_id)
            .with_for_update()
        )
    ).scalars().first()
    if not case:
        raise HTTPException(status_code=404, detail="Screening case not found.")
    if case.is_deleted:
        raise HTTPException(status_code=410, detail="Cannot change legal hold on a deleted case.")

    updated = await retention_service.set_case_legal_hold(
        db,
        case=case,
        hold=payload.hold,
        reason=payload.reason,
        actor_user=current_user,
        ip_address=get_client_ip(request),
    )
    return {
        "case_id": updated.case_id,
        "legal_hold": updated.legal_hold,
        "legal_hold_reason": updated.legal_hold_reason,
        "legal_hold_at": updated.legal_hold_at,
    }


@router.post("/documents/{document_id}/legal-hold")
async def update_document_legal_hold(
    document_id: str,
    payload: LegalHoldRequest,
    request: Request,
    current_user: User = Depends(require_role([UserRole.ADMINISTRATOR.value])),
    db: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    doc = (await db.execute(select(Document).where(Document.document_id == document_id))).scalars().first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    if doc.is_deleted:
        raise HTTPException(status_code=410, detail="Cannot apply legal hold to an already deleted document.")
    case = (
        await db.execute(
            select(ScreeningCase)
            .where(ScreeningCase.case_id == doc.case_id)
            .with_for_update()
        )
    ).scalars().first()
    if not case:
        raise HTTPException(status_code=404, detail="Screening case not found.")
    if case.is_deleted:
        raise HTTPException(status_code=410, detail="Cannot change legal hold on a deleted case.")

    updated = await retention_service.set_document_legal_hold(
        db,
        doc=doc,
        hold=payload.hold,
        reason=payload.reason,
        actor_user=current_user,
        ip_address=get_client_ip(request),
    )
    return {
        "document_id": updated.document_id,
        "case_id": updated.case_id,
        "legal_hold": updated.legal_hold,
        "legal_hold_reason": updated.legal_hold_reason,
        "legal_hold_at": updated.legal_hold_at,
    }

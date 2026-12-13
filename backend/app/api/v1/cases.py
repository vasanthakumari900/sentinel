import os
from datetime import datetime, timezone
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import desc, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from app.api.deps import get_client_ip, get_current_user, require_role, verify_case_access
from app.core.config import settings
from app.database.session import get_db
from app.models.case import ScreeningCase
from app.models.user import User, UserRole
from app.schemas.case import CaseCreate, CaseResponse
from app.services.security.audit_service import audit_service
from app.services.security.consent_service import consent_service
from app.services.storage.storage_service import storage_service

router = APIRouter(prefix="/cases", tags=["Screening Cases"])


def _escape_like(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


@router.post("", response_model=CaseResponse)
async def create_case(
    case_in: CaseCreate,
    request: Request,
    current_user: User = Depends(require_role([UserRole.ADMINISTRATOR.value, UserRole.INVESTIGATOR.value])),
    db: AsyncSession = Depends(get_db),
):
    case = ScreeningCase(
        title=case_in.title or "Screening Investigation",
        created_by=current_user.id,
        assigned_to=case_in.assigned_to,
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
    search: Optional[str] = None,
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    stmt = (
        select(ScreeningCase)
        .options(
            selectinload(ScreeningCase.documents),
            selectinload(ScreeningCase.analysis),
        )
        .order_by(desc(ScreeningCase.created_at))
    )

    if status:
        stmt = stmt.where(ScreeningCase.status == status)
    if risk_level:
        stmt = stmt.where(ScreeningCase.final_risk_level == risk_level)

    if current_user.role != UserRole.ADMINISTRATOR.value:
        stmt = stmt.where(
            or_(
                ScreeningCase.created_by == current_user.id,
                ScreeningCase.assigned_to == current_user.id,
            )
        )

    if search and search.strip():
        needle = search.strip().lower()
        result = await db.execute(stmt)
        all_cases = result.scalars().all()
        matched = [
            c
            for c in all_cases
            if needle in c.case_id.lower() or needle in (c.title or "").lower()
        ]
        return matched[offset : offset + limit]

    stmt = stmt.offset(offset).limit(limit)
    result = await db.execute(stmt)
    return result.scalars().all()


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
        .where(ScreeningCase.case_id == case_id)
    )
    result = await db.execute(stmt)
    case = result.scalars().first()
    if not case:
        raise HTTPException(status_code=404, detail="Screening case not found.")

    await verify_case_access(case, current_user, db, request=request, require_write=False)
    return case


@router.delete("/{case_id}")
async def delete_case(
    case_id: str,
    request: Request,
    current_user: User = Depends(require_role([UserRole.ADMINISTRATOR.value, UserRole.INVESTIGATOR.value])),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(ScreeningCase).where(ScreeningCase.case_id == case_id))
    case = result.scalars().first()
    if not case:
        raise HTTPException(status_code=404, detail="Screening case not found.")

    await verify_case_access(case, current_user, db, request=request, require_write=True)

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

    for doc in case.documents:
        storage_service.delete_managed_file(doc.storage_path)
        storage_service.delete_managed_file(doc.derived_path)
    for rep in case.reports:
        storage_service.delete_managed_file(rep.file_path)
    storage_service.delete_managed_file(os.path.join(settings.REPORTS_DIR, f"SENTINEL_DOSSIER_{case_id}.pdf"))

    await db.delete(case)
    await db.commit()

    await audit_service.log_event(
        db,
        action="DELETE_CASE",
        user_id=current_user.id,
        user_name=current_user.name,
        user_role=current_user.role,
        resource=case_id,
        status="SUCCESS",
        ip_address=get_client_ip(request),
        details=f"Permanently deleted screening case {case_id} and related encrypted evidence files.",
        commit=True,
    )
    return {"message": f"Case {case_id} deleted successfully."}

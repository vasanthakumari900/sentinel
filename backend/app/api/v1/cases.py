import os
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, desc
from sqlalchemy.orm import selectinload
from app.database.session import get_db
from app.models.user import User
from app.models.case import ScreeningCase
from app.schemas.case import CaseCreate, CaseResponse, CaseUpdate
from app.api.deps import get_current_user, require_role
from app.services.security.audit_service import audit_service

router = APIRouter(prefix="/cases", tags=["Screening Cases"])


@router.post("", response_model=CaseResponse)
async def create_case(
    case_in: CaseCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    case = ScreeningCase(
        title=case_in.title or f"Screening Investigation {case_in.title or ''}",
        created_by=current_user.id,
        status="PENDING",
        summary_notes=case_in.notes
    )
    db.add(case)
    await db.commit()
    await db.refresh(case)

    await audit_service.log_event(
        db, action="CREATE_CASE", user_id=current_user.id,
        user_name=current_user.name, user_role=current_user.role,
        resource=case.case_id, status="SUCCESS",
        details=f"Created screening case: {case.title}"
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
    db: AsyncSession = Depends(get_db)
):
    stmt = (
        select(ScreeningCase)
        .options(
            selectinload(ScreeningCase.documents),
            selectinload(ScreeningCase.analysis)
        )
        .order_by(desc(ScreeningCase.created_at))
    )
    
    if status:
        stmt = stmt.where(ScreeningCase.status == status)
    if risk_level:
        stmt = stmt.where(ScreeningCase.final_risk_level == risk_level)
    if search:
        stmt = stmt.where(
            (ScreeningCase.case_id.ilike(f"%{search}%")) |
            (ScreeningCase.title.ilike(f"%{search}%"))
        )

    # Verification officers only see their cases unless admin/investigator
    if current_user.role == "VERIFICATION_OFFICER":
        stmt = stmt.where(ScreeningCase.created_by == current_user.id)

    stmt = stmt.offset(offset).limit(limit)
    result = await db.execute(stmt)
    cases = result.scalars().all()
    return cases


@router.get("/{case_id}", response_model=CaseResponse)
async def get_case(
    case_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    stmt = (
        select(ScreeningCase)
        .options(
            selectinload(ScreeningCase.documents),
            selectinload(ScreeningCase.analysis)
        )
        .where(ScreeningCase.case_id == case_id)
    )
    result = await db.execute(stmt)
    case = result.scalars().first()
    if not case:
        raise HTTPException(status_code=404, detail="Screening case not found.")

    if current_user.role == "VERIFICATION_OFFICER" and case.created_by != current_user.id:
        raise HTTPException(status_code=403, detail="Access denied to this screening case.")

    return case


@router.delete("/{case_id}")
async def delete_case(
    case_id: str,
    current_user: User = Depends(require_role(["ADMINISTRATOR", "INVESTIGATOR"])),
    db: AsyncSession = Depends(get_db)
):
    stmt = select(ScreeningCase).where(ScreeningCase.case_id == case_id)
    result = await db.execute(stmt)
    case = result.scalars().first()
    if not case:
        raise HTTPException(status_code=404, detail="Screening case not found.")

    # Remove physical files
    for doc in case.documents:
        if os.path.exists(doc.storage_path):
            try:
                os.remove(doc.storage_path)
            except Exception:
                pass
        if doc.derived_path and os.path.exists(doc.derived_path):
            try:
                os.remove(doc.derived_path)
            except Exception:
                pass

    await db.delete(case)
    await db.commit()

    await audit_service.log_event(
        db, action="DELETE_CASE", user_id=current_user.id,
        user_name=current_user.name, user_role=current_user.role,
        resource=case_id, status="SUCCESS",
        details=f"Permanently deleted screening case {case_id} and related evidence files."
    )

    return {"message": f"Case {case_id} deleted successfully."}

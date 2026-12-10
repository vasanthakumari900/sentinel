from typing import List
from fastapi import APIRouter, Depends, Query
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.api.deps import require_role
from app.database.session import get_db
from app.models.audit import AuditLog
from app.models.user import User, UserRole
from app.schemas.audit import AuditLogResponse
from app.services.security.audit_service import audit_service

router = APIRouter(prefix="/audit", tags=["Audit & Governance"])


@router.get("", response_model=List[AuditLogResponse])
async def list_audit_logs(
    limit: int = Query(100, ge=1, le=200),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(require_role([UserRole.ADMINISTRATOR.value])),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(AuditLog).order_by(desc(AuditLog.sequence_num), desc(AuditLog.timestamp)).offset(offset).limit(limit)
    result = await db.execute(stmt)
    return result.scalars().all()


@router.get("/verify-chain")
async def verify_audit_log_chain(
    current_user: User = Depends(require_role([UserRole.ADMINISTRATOR.value])),
    db: AsyncSession = Depends(get_db),
):
    return await audit_service.verify_audit_chain(db)

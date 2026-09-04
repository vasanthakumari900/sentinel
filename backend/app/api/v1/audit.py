from typing import List
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, desc
from app.database.session import get_db
from app.models.user import User
from app.models.audit import AuditLog
from app.schemas.audit import AuditLogResponse
from app.api.deps import require_role

router = APIRouter(prefix="/audit", tags=["Audit & Governance"])


@router.get("", response_model=List[AuditLogResponse])
async def list_audit_logs(
    limit: int = 100,
    offset: int = 0,
    current_user: User = Depends(require_role(["ADMINISTRATOR"])),
    db: AsyncSession = Depends(get_db)
):
    stmt = select(AuditLog).order_by(desc(AuditLog.timestamp)).offset(offset).limit(limit)
    result = await db.execute(stmt)
    return result.scalars().all()

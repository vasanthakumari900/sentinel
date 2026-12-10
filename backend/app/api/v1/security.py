from typing import Any, Dict, Optional
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from app.api.deps import get_client_ip, require_role
from app.database.session import get_db
from app.models.user import User, UserRole
from app.services.security.key_rotation_service import key_rotation_service

router = APIRouter(prefix="/security", tags=["Key Management & Encryption Controls"])


class ReencryptRequest(BaseModel):
    target_key_id: Optional[str] = Field(default=None, max_length=32)
    source_key_id: Optional[str] = Field(default=None, max_length=32)
    dry_run: bool = False
    include_reports: bool = True


@router.get("/keys/status")
async def get_encryption_key_status(
    current_user: User = Depends(require_role([UserRole.ADMINISTRATOR.value])),
    db: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    return await key_rotation_service.get_status(db)


@router.post("/keys/reencrypt")
async def reencrypt_ciphertext_store(
    payload: ReencryptRequest,
    request: Request,
    current_user: User = Depends(require_role([UserRole.ADMINISTRATOR.value])),
    db: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    try:
        return await key_rotation_service.reencrypt_all(
            db,
            target_key_id=payload.target_key_id,
            source_key_id=payload.source_key_id,
            dry_run=payload.dry_run,
            include_reports=payload.include_reports,
            actor_user=current_user,
            ip_address=get_client_ip(request),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

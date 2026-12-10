from typing import List
from fastapi import APIRouter, Body, Depends, HTTPException, Request
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.api.deps import get_client_ip, require_role
from app.database.session import get_db
from app.models.user import User, UserRole
from app.schemas.auth import UserResponse
from app.services.security.audit_service import audit_service

router = APIRouter(prefix="/users", tags=["User Management"])


@router.get("", response_model=List[UserResponse])
async def list_users(
    current_user: User = Depends(require_role([UserRole.ADMINISTRATOR.value])),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(User).order_by(User.created_at.desc())
    result = await db.execute(stmt)
    return result.scalars().all()


@router.patch("/{user_id}/role")
async def update_user_role(
    user_id: str,
    request: Request,
    role: str = Body(..., embed=True),
    current_user: User = Depends(require_role([UserRole.ADMINISTRATOR.value])),
    db: AsyncSession = Depends(get_db),
):
    valid_roles = [r.value for r in UserRole]
    if role not in valid_roles:
        raise HTTPException(status_code=400, detail=f"Invalid role. Must be one of {valid_roles}")

    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalars().first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")

    if user.role == UserRole.ADMINISTRATOR.value and role != UserRole.ADMINISTRATOR.value:
        admin_count_res = await db.execute(
            select(func.count(User.id)).where(
                User.role == UserRole.ADMINISTRATOR.value,
                User.is_active.is_(True),
            )
        )
        if (admin_count_res.scalar() or 0) <= 1:
            raise HTTPException(status_code=400, detail="Cannot demote the last active administrator.")

    old_role = user.role
    user.role = role
    user.token_version = (user.token_version or 1) + 1
    await db.commit()

    await audit_service.log_event(
        db,
        action="UPDATE_USER_ROLE",
        user_id=current_user.id,
        user_name=current_user.name,
        user_role=current_user.role,
        resource=user.id,
        status="SUCCESS",
        ip_address=get_client_ip(request),
        details=f"Changed user_id={user.id} role from {old_role} to {role}",
        commit=True,
    )
    return {"message": f"Updated {user.email} role to {role}"}


@router.patch("/{user_id}/status")
async def update_user_status(
    user_id: str,
    request: Request,
    is_active: bool = Body(..., embed=True),
    current_user: User = Depends(require_role([UserRole.ADMINISTRATOR.value])),
    db: AsyncSession = Depends(get_db),
):
    if user_id == current_user.id and not is_active:
        raise HTTPException(status_code=400, detail="Administrators cannot deactivate their own active account.")

    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalars().first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")

    user.is_active = is_active
    user.token_version = (user.token_version or 1) + 1
    await db.commit()

    await audit_service.log_event(
        db,
        action="UPDATE_USER_STATUS",
        user_id=current_user.id,
        user_name=current_user.name,
        user_role=current_user.role,
        resource=user.id,
        status="SUCCESS",
        ip_address=get_client_ip(request),
        details=f"Set account user_id={user.id} active={is_active}",
        commit=True,
    )
    return {"message": f"User {user.email} active state set to {is_active}"}


@router.post("/{user_id}/unlock")
async def unlock_user_account(
    user_id: str,
    request: Request,
    current_user: User = Depends(require_role([UserRole.ADMINISTRATOR.value])),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalars().first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")

    user.failed_login_attempts = 0
    user.locked_until = None
    await db.commit()

    await audit_service.log_event(
        db,
        action="UNLOCK_USER",
        user_id=current_user.id,
        user_name=current_user.name,
        user_role=current_user.role,
        resource=user.id,
        status="SUCCESS",
        ip_address=get_client_ip(request),
        details=f"Unlocked account user_id={user.id}",
        commit=True,
    )
    return {"message": f"Account {user.email} unlocked."}

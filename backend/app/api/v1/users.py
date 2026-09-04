from typing import List
from fastapi import APIRouter, Depends, HTTPException, Body
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.database.session import get_db
from app.models.user import User
from app.schemas.auth import UserResponse
from app.api.deps import require_role

router = APIRouter(prefix="/users", tags=["User Management"])


@router.get("", response_model=List[UserResponse])
async def list_users(
    current_user: User = Depends(require_role(["ADMINISTRATOR"])),
    db: AsyncSession = Depends(get_db)
):
    stmt = select(User).order_by(User.created_at.desc())
    result = await db.execute(stmt)
    return result.scalars().all()


@router.patch("/{user_id}/role")
async def update_user_role(
    user_id: str,
    role: str = Body(..., embed=True),
    current_user: User = Depends(require_role(["ADMINISTRATOR"])),
    db: AsyncSession = Depends(get_db)
):
    valid_roles = ["ADMINISTRATOR", "INVESTIGATOR", "VERIFICATION_OFFICER"]
    if role not in valid_roles:
        raise HTTPException(status_code=400, detail=f"Invalid role. Must be one of {valid_roles}")

    stmt = select(User).where(User.id == user_id)
    result = await db.execute(stmt)
    user = result.scalars().first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")

    user.role = role
    await db.commit()
    return {"message": f"Updated {user.email} role to {role}"}

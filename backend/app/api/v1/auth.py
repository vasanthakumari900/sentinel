from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, status, Request
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.core.security import verify_password, get_password_hash, create_access_token
from app.database.session import get_db
from app.models.user import User, UserRole
from app.schemas.auth import UserCreate, UserLogin, Token, UserResponse
from app.api.deps import get_current_user
from app.services.security.audit_service import audit_service

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post("/register", response_model=UserResponse)
async def register(user_in: UserCreate, db: AsyncSession = Depends(get_db)):
    stmt = select(User).where(User.email == user_in.email)
    res = await db.execute(stmt)
    if res.scalars().first():
        raise HTTPException(status_code=400, detail="User with this email already exists.")

    new_user = User(
        name=user_in.name,
        email=user_in.email,
        password_hash=get_password_hash(user_in.password),
        role=user_in.role
    )
    db.add(new_user)
    await db.commit()
    await db.refresh(new_user)
    return new_user


@router.post("/login", response_model=Token)
async def login(
    user_in: UserLogin,
    request: Request,
    db: AsyncSession = Depends(get_db)
):
    stmt = select(User).where(User.email == user_in.email)
    res = await db.execute(stmt)
    user = res.scalars().first()

    if not user or not verify_password(user_in.password, user.password_hash):
        await audit_service.log_event(
            db, action="LOGIN_FAILED", status="FAILURE",
            details=f"Failed login attempt for {user_in.email}",
            ip_address=request.client.host if request.client else None
        )
        raise HTTPException(status_code=401, detail="Incorrect email or password.")

    user.last_login = datetime.now(timezone.utc)
    await db.commit()

    token = create_access_token(subject=user.id, role=user.role)
    await audit_service.log_event(
        db, action="LOGIN", user_id=user.id, user_name=user.name,
        user_role=user.role, status="SUCCESS",
        details=f"Successful login as {user.role}",
        ip_address=request.client.host if request.client else None
    )

    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {
            "id": user.id,
            "name": user.name,
            "email": user.email,
            "role": user.role
        }
    }


@router.get("/me", response_model=UserResponse)
async def get_me(current_user: User = Depends(get_current_user)):
    return current_user


@router.get("/seed-demo-users")
async def seed_demo_users(db: AsyncSession = Depends(get_db)):
    """Convenience endpoint to initialize default role accounts if database is fresh."""
    demos = [
        {"name": "Chief Security Admin", "email": "admin@sentinel.gov.in", "role": UserRole.ADMINISTRATOR.value, "pass": "SentinelAdmin@2026"},
        {"name": "Inspector Vikram Rao", "email": "investigator@sentinel.gov.in", "role": UserRole.INVESTIGATOR.value, "pass": "Investigator@2026"},
        {"name": "Officer Priya Sharma", "email": "officer@sentinel.gov.in", "role": UserRole.VERIFICATION_OFFICER.value, "pass": "Officer@2026"}
    ]
    created = []
    for d in demos:
        stmt = select(User).where(User.email == d["email"])
        res = await db.execute(stmt)
        if not res.scalars().first():
            u = User(
                name=d["name"],
                email=d["email"],
                password_hash=get_password_hash(d["pass"]),
                role=d["role"]
            )
            db.add(u)
            created.append(d["email"])
    await db.commit()
    return {"message": "Demo users seeded.", "created": created}

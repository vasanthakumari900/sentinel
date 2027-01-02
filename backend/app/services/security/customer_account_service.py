"""Dedicated customer account service for public self-service registration."""
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import get_password_hash
from app.models.customer_account import CustomerAccount, CustomerAccountStatus
from app.models.user import User, UserRole
from app.services.security.audit_service import audit_service


class CustomerAccountService:
    async def get_by_user_id(self, db: AsyncSession, user_id: str) -> Optional[CustomerAccount]:
        res = await db.execute(select(CustomerAccount).where(CustomerAccount.user_id == user_id))
        return res.scalars().first()

    async def get_by_email(self, db: AsyncSession, email: str) -> Optional[CustomerAccount]:
        norm = email.strip().lower()
        res = await db.execute(select(CustomerAccount).where(func.lower(CustomerAccount.email) == norm))
        return res.scalars().first()

    async def is_suspended(self, db: AsyncSession, user: User) -> bool:
        if not user.is_active:
            return True
        acct = await self.get_by_user_id(db, user.id)
        if acct is not None and acct.account_status == CustomerAccountStatus.SUSPENDED:
            return True
        return False

    async def register_customer(
        self,
        db: AsyncSession,
        *,
        full_name: str,
        email: str,
        password: str,
        client_ip: Optional[str],
    ) -> User:
        """Creates a non-privileged CUSTOMER principal + dedicated CustomerAccount row.

        Never issues a JWT/session and never grants staff/admin privileges.
        """
        norm_email = email.strip().lower()
        clean_name = " ".join(full_name.strip().split())

        existing_user = (
            await db.execute(select(User.id).where(func.lower(User.email) == norm_email))
        ).scalars().first()
        existing_acct = (
            await db.execute(select(CustomerAccount.id).where(func.lower(CustomerAccount.email) == norm_email))
        ).scalars().first()
        if existing_user or existing_acct:
            await audit_service.log_event(
                db,
                action="CUSTOMER_SIGNUP_DUPLICATE",
                status="DENIED",
                ip_address=client_ip,
                details="Rejected public signup attempt for an already-registered email address.",
                commit=True,
            )
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="This email address is already registered. Please sign in instead.",
            )

        now = datetime.now(timezone.utc)
        pw_hash = get_password_hash(password)
        user = User(
            name=clean_name,
            email=norm_email,
            password_hash=pw_hash,
            role=UserRole.CUSTOMER.value,
            is_active=True,
            mfa_enabled=False,
            must_change_password=False,
            created_at=now,
            updated_at=now,
        )
        db.add(user)
        try:
            await db.flush()

            account = CustomerAccount(
                user_id=user.id,
                full_name=clean_name,
                email=norm_email,
                password_hash=pw_hash,
                email_verified=False,
                account_status=CustomerAccountStatus.ACTIVE,
                created_at=now,
                updated_at=now,
            )
            db.add(account)
            await db.flush()
            await audit_service.log_event(
                db,
                action="CUSTOMER_REGISTERED",
                user_id=user.id,
                user_name=clean_name,
                user_role=UserRole.CUSTOMER.value,
                resource=account.id,
                status="SUCCESS",
                ip_address=client_ip,
                details=(
                    f"Created active public customer account customer_id={account.id} "
                    "(email verification required via OTP on first login)."
                ),
                commit=False,
            )
            await db.commit()
        except IntegrityError:
            await db.rollback()
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="This email address is already registered. Please sign in instead.",
            )
        await db.refresh(user)
        return user

    async def mark_verified_and_logged_in(
        self,
        db: AsyncSession,
        *,
        user_id: str,
        now: datetime,
        commit: bool = False,
    ) -> Optional[CustomerAccount]:
        acct = await self.get_by_user_id(db, user_id)
        if acct is None:
            return None
        acct.email_verified = True
        if acct.account_status == CustomerAccountStatus.PENDING_VERIFICATION:
            acct.account_status = CustomerAccountStatus.ACTIVE
        acct.last_login_at = now
        acct.updated_at = now
        if commit:
            await db.commit()
        return acct

    async def sync_password_hash(
        self,
        db: AsyncSession,
        *,
        user_id: str,
        password_hash: str,
        now: datetime,
    ) -> None:
        acct = await self.get_by_user_id(db, user_id)
        if acct is not None:
            acct.password_hash = password_hash
            acct.updated_at = now


customer_account_service = CustomerAccountService()

"""Secure single-use password reset service (keyed HMAC verifier, zero plaintext)."""
import hashlib
import hmac
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import HTTPException, status
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.rate_limiter import distributed_rate_limiter
from app.core.security import get_password_hash
from app.models.login_challenge import LoginChallenge, LoginChallengeStatus
from app.models.password_reset_token import PasswordResetStatus, PasswordResetToken
from app.models.user import User
from app.services.security.audit_service import audit_service
from app.services.security.customer_account_service import customer_account_service
from app.services.security.email_service import EmailDeliveryError, email_service

GENERIC_RESET_REQUEST_MESSAGE = (
    "If an eligible account exists for this email address, a password reset link has been sent."
)


def _as_utc(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _derive_reset_hmac_key() -> bytes:
    return hmac.new(
        settings.resolved_secret_key.encode("utf-8"),
        b"sentinel-password-reset-token-v1",
        hashlib.sha256,
    ).digest()


def compute_reset_token_hash(raw_token: str) -> str:
    return hmac.new(
        _derive_reset_hmac_key(),
        f"reset:{raw_token}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


async def request_password_reset(
    db: AsyncSession,
    *,
    email: str,
    client_ip: Optional[str],
) -> dict:
    """Issues a single-use password reset email without revealing whether the account exists."""
    norm_email = email.strip().lower()
    user = (
        await db.execute(select(User).where(func.lower(User.email) == norm_email))
    ).scalars().first()

    if not user or await customer_account_service.is_suspended(db, user):
        await audit_service.log_event(
            db,
            action="PASSWORD_RESET_REQUESTED",
            user_id=user.id if user else None,
            status="IGNORED",
            ip_address=client_ip,
            details="Password reset request ignored (unregistered or ineligible account).",
            commit=True,
        )
        return {"message": GENERIC_RESET_REQUEST_MESSAGE}

    allowed, _rem, _reset, _backend, unavailable = await distributed_rate_limiter.check_async(
        f"pwdreset:acct:{user.id}",
        3,
        900.0,
    )
    if unavailable or not allowed:
        await audit_service.log_event(
            db,
            action="PASSWORD_RESET_RATE_LIMITED",
            user_id=user.id,
            user_name=user.name,
            user_role=user.role,
            status="DENIED",
            ip_address=client_ip,
            details="Password reset request throttled for account.",
            commit=True,
        )
        # Return identical message so rate limit cannot enumerate accounts.
        return {"message": GENERIC_RESET_REQUEST_MESSAGE}

    now = datetime.now(timezone.utc)
    expires_min = max(5, int(settings.PASSWORD_RESET_EXPIRE_MINUTES))
    expires_at = now + timedelta(minutes=expires_min)

    await db.execute(
        update(PasswordResetToken)
        .where(
            PasswordResetToken.user_id == user.id,
            PasswordResetToken.status == PasswordResetStatus.PENDING,
        )
        .values(status=PasswordResetStatus.INVALIDATED)
    )

    token_id = str(uuid.uuid4())
    raw_token = secrets.token_urlsafe(32)
    token_hash = compute_reset_token_hash(raw_token)
    db.add(
        PasswordResetToken(
            id=token_id,
            user_id=user.id,
            token_hash=token_hash,
            status=PasswordResetStatus.PENDING,
            expires_at=expires_at,
            client_ip=(client_ip or "")[:64] or None,
            created_at=now,
        )
    )
    await audit_service.log_event(
        db,
        action="PASSWORD_RESET_REQUESTED",
        user_id=user.id,
        user_name=user.name,
        user_role=user.role,
        resource=token_id,
        status="SUCCESS",
        ip_address=client_ip,
        details=f"Issued password reset token {token_id} (expires in {expires_min}m).",
        commit=False,
    )
    await db.commit()

    base_url = (settings.FRONTEND_BASE_URL or "http://localhost:3000").rstrip("/")
    reset_url = f"{base_url}/reset-password?token={raw_token}"

    try:
        await email_service.send_password_reset_email(
            to_email=user.email,
            reset_url=reset_url,
            expires_minutes=expires_min,
            recipient_name=user.name,
        )
    except EmailDeliveryError:
        await db.execute(
            update(PasswordResetToken)
            .where(PasswordResetToken.id == token_id)
            .values(
                status=PasswordResetStatus.DELIVERY_FAILED,
                token_hash=compute_reset_token_hash(f"failed:{token_id}:{secrets.token_hex(16)}"),
            )
        )
        await audit_service.log_event(
            db,
            action="PASSWORD_RESET_DELIVERY_FAILED",
            user_id=user.id,
            user_name=user.name,
            user_role=user.role,
            resource=token_id,
            status="FAILURE",
            ip_address=client_ip,
            details=f"SMTP delivery failed for password reset token {token_id}; token invalidated.",
            commit=True,
        )
    return {"message": GENERIC_RESET_REQUEST_MESSAGE}


async def confirm_password_reset(
    db: AsyncSession,
    *,
    raw_token: str,
    new_password: str,
    client_ip: Optional[str],
) -> None:
    """Atomically consumes a valid single-use reset token, updates password, and revokes all sessions."""
    now = datetime.now(timezone.utc)
    token_hash = compute_reset_token_hash(raw_token.strip())
    token_row = (
        await db.execute(
            select(PasswordResetToken)
            .where(PasswordResetToken.token_hash == token_hash)
            .execution_options(populate_existing=True)
        )
    ).scalars().first()

    if not token_row or token_row.status != PasswordResetStatus.PENDING:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired password reset link. Please request a new one.",
        )

    exp = _as_utc(token_row.expires_at)
    if exp is None or exp < now:
        await db.execute(
            update(PasswordResetToken)
            .where(
                PasswordResetToken.id == token_row.id,
                PasswordResetToken.status == PasswordResetStatus.PENDING,
            )
            .values(status=PasswordResetStatus.EXPIRED)
        )
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This password reset link has expired. Please request a new one.",
        )

    user = (
        await db.execute(select(User).where(User.id == token_row.user_id))
    ).scalars().first()
    if not user or await customer_account_service.is_suspended(db, user):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired password reset link. Please request a new one.",
        )

    pw_hash = get_password_hash(new_password)
    consume = await db.execute(
        update(PasswordResetToken)
        .where(
            PasswordResetToken.id == token_row.id,
            PasswordResetToken.status == PasswordResetStatus.PENDING,
            PasswordResetToken.expires_at >= now,
        )
        .values(status=PasswordResetStatus.USED, used_at=now)
        .execution_options(synchronize_session=False)
    )
    if (consume.rowcount or 0) != 1:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This password reset link has already been used.",
        )
    # Commit single-use token consumption immediately so concurrent callers (even on shared SQLite
    # StaticPool test connections) can never roll back consumption and reuse the reset token.
    await db.commit()

    user = (
        await db.execute(select(User).where(User.id == token_row.user_id).execution_options(populate_existing=True))
    ).scalars().first()
    if not user or await customer_account_service.is_suspended(db, user):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired password reset link. Please request a new one.",
        )

    user.password_hash = pw_hash
    user.must_change_password = False
    user.failed_login_attempts = 0
    user.locked_until = None
    # Invalidates all previously issued JWT access & refresh tokens immediately.
    user.token_version = (user.token_version or 1) + 1
    user.updated_at = now
    await customer_account_service.sync_password_hash(
        db,
        user_id=user.id,
        password_hash=pw_hash,
        now=now,
    )
    await db.execute(
        update(LoginChallenge)
        .where(
            LoginChallenge.user_id == user.id,
            LoginChallenge.status.in_((LoginChallengeStatus.PENDING, LoginChallengeStatus.MFA_PENDING)),
        )
        .values(status=LoginChallengeStatus.INVALIDATED, otp_verifier=None)
    )
    await audit_service.log_event(
        db,
        action="PASSWORD_RESET_COMPLETED",
        user_id=user.id,
        user_name=user.name,
        user_role=user.role,
        resource=token_row.id,
        status="SUCCESS",
        ip_address=client_ip,
        details=f"Password reset completed via token {token_row.id}; all prior sessions invalidated.",
        commit=False,
    )
    await db.commit()

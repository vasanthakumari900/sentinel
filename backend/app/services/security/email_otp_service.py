"""Atomic two-factor email OTP challenge service (zero plaintext OTP, race-safe)."""
import hashlib
import hmac
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional, Tuple

from fastapi import HTTPException, status
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.rate_limiter import distributed_rate_limiter
from app.core.security import verify_totp_code
from app.models.login_challenge import LoginChallenge, LoginChallengeStatus
from app.models.user import User
from app.services.security.audit_service import audit_service
from app.services.security.customer_account_service import customer_account_service
from app.services.security.email_service import EmailDeliveryError, email_service, mask_email


def _as_utc(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _derive_otp_hmac_key() -> bytes:
    return hmac.new(
        settings.resolved_secret_key.encode("utf-8"),
        b"sentinel-email-otp-verifier-v1",
        hashlib.sha256,
    ).digest()


def generate_six_digit_otp() -> str:
    """Generates a cryptographically secure, uniformly distributed 6-digit numeric OTP."""
    return f"{secrets.randbelow(1_000_000):06d}"


def hash_challenge_token(challenge_token: str) -> str:
    return hashlib.sha256(str(challenge_token or "").encode("utf-8")).hexdigest()


def compute_otp_verifier(challenge_id: str, user_id: str, otp_code: str) -> str:
    """Keyed HMAC-SHA256 verifier bound to both challenge_id and user_id."""
    msg = f"{challenge_id}:{user_id}:{otp_code}".encode("utf-8")
    return hmac.new(_derive_otp_hmac_key(), msg, hashlib.sha256).hexdigest()


async def cleanup_stale_challenges(db: AsyncSession, *, user_id: Optional[str] = None) -> int:
    """Removes terminal/expired challenge rows older than 24 hours without touching audit logs."""
    cutoff = datetime.now(timezone.utc) - timedelta(hours=24)
    stmt = delete(LoginChallenge).where(
        LoginChallenge.status.in_(
            (
                LoginChallengeStatus.COMPLETED,
                LoginChallengeStatus.EXPIRED,
                LoginChallengeStatus.LOCKED,
                LoginChallengeStatus.INVALIDATED,
                LoginChallengeStatus.DELIVERY_FAILED,
            )
        ),
        LoginChallenge.created_at < cutoff,
    )
    if user_id:
        stmt = stmt.where(LoginChallenge.user_id == user_id)
    res = await db.execute(stmt)
    return int(res.rowcount or 0)


async def _invalidate_active_challenges(
    db: AsyncSession,
    *,
    user: User,
    client_ip: Optional[str],
    reason: str,
) -> int:
    res = await db.execute(
        update(LoginChallenge)
        .where(
            LoginChallenge.user_id == user.id,
            LoginChallenge.status.in_((LoginChallengeStatus.PENDING, LoginChallengeStatus.MFA_PENDING)),
        )
        .values(status=LoginChallengeStatus.INVALIDATED, otp_verifier=None)
    )
    count = int(res.rowcount or 0)
    if count > 0:
        await audit_service.log_event(
            db,
            action="LOGIN_CHALLENGE_INVALIDATED",
            user_id=user.id,
            user_name=user.name,
            user_role=user.role,
            status="SUCCESS",
            ip_address=client_ip,
            details=f"Invalidated {count} prior pending login challenge(s) for user_id={user.id} ({reason}).",
            commit=False,
        )
    return count


async def _resolve_authoritative_recipient(
    db: AsyncSession,
    *,
    user: User,
    client_ip: Optional[str],
) -> str:
    """Resolves the registered email strictly from the database; fails closed on customer/user mismatch."""
    user_email = str(user.email or "").strip().lower()
    acct = await customer_account_service.get_by_user_id(db, user.id)
    if acct is not None:
        acct_email = str(acct.email or "").strip().lower()
        if not acct_email or acct_email != user_email:
            await audit_service.log_event(
                db,
                action="LOGIN_RECIPIENT_MISMATCH",
                user_id=user.id,
                user_name=user.name,
                user_role=user.role,
                status="DENIED",
                ip_address=client_ip,
                details=f"Blocked OTP dispatch due to email mismatch between users and customer_accounts for user_id={user.id}.",
                commit=True,
            )
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Unable to initiate verification for this account.",
            )
        return acct_email
    return user_email


def _delivery_error_response(exc: EmailDeliveryError) -> HTTPException:
    cat = getattr(exc, "failure_category", "DELIVERY_ERROR")
    detail = "We could not send your verification code. Please try again later."
    if cat == "RECIPIENT_REJECTED":
        return HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=detail)
    if cat == "TIMEOUT":
        return HTTPException(status_code=status.HTTP_504_GATEWAY_TIMEOUT, detail=detail)
    if cat == "PROVIDER_REJECTED":
        return HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=detail)
    return HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=detail)


async def create_and_send_login_challenge(
    db: AsyncSession,
    *,
    user: User,
    client_ip: Optional[str],
    message: Optional[str] = None,
) -> Dict[str, Any]:
    """Creates a fresh OTP challenge, invalidates prior challenges, and submits via SMTP."""
    recipient_email = await _resolve_authoritative_recipient(db, user=user, client_ip=client_ip)
    allowed, _rem, reset, _backend, unavailable = await distributed_rate_limiter.check_async(
        f"otp:acct:gen:{user.id}",
        settings.EMAIL_OTP_ACCOUNT_MAX_CHALLENGES,
        float(settings.EMAIL_OTP_ACCOUNT_WINDOW_SECONDS),
    )
    if unavailable:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Rate limiting service temporarily unavailable. Please retry shortly.",
        )
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many verification code requests. Please try again later.",
            headers={"Retry-After": str(int(reset) + 1)},
        )

    now = datetime.now(timezone.utc)
    expires_sec = max(60, int(settings.EMAIL_OTP_EXPIRE_SECONDS))
    cooldown_sec = max(10, int(settings.EMAIL_OTP_RESEND_COOLDOWN_SECONDS))
    expires_at = now + timedelta(seconds=expires_sec)

    await cleanup_stale_challenges(db, user_id=user.id)
    await _invalidate_active_challenges(db, user=user, client_ip=client_ip, reason="NEW_LOGIN_CHALLENGE")

    challenge_id = str(uuid.uuid4())
    challenge_token = secrets.token_urlsafe(32)
    otp_code = generate_six_digit_otp()
    verifier = compute_otp_verifier(challenge_id, user.id, otp_code)

    challenge = LoginChallenge(
        id=challenge_id,
        user_id=user.id,
        challenge_token_hash=hash_challenge_token(challenge_token),
        otp_verifier=verifier,
        status=LoginChallengeStatus.PENDING,
        attempt_count=0,
        max_attempts=max(1, int(settings.EMAIL_OTP_MAX_ATTEMPTS)),
        mfa_attempt_count=0,
        resend_count=0,
        last_sent_at=now,
        expires_at=expires_at,
        client_ip=(client_ip or "")[:64] or None,
        created_at=now,
    )
    db.add(challenge)
    await audit_service.log_event(
        db,
        action="EMAIL_OTP_GENERATED",
        user_id=user.id,
        user_name=user.name,
        user_role=user.role,
        resource=challenge_id,
        status="SUCCESS",
        ip_address=client_ip,
        details=f"Generated 6-digit email OTP login challenge {challenge_id} for user_id={user.id}.",
        commit=False,
    )
    await db.commit()

    # Deliver strictly to the authoritative database email; never accept caller-provided recipient.
    try:
        delivery = await email_service.send_login_otp_email(
            to_email=recipient_email,
            otp_code=otp_code,
            expires_minutes=max(1, round(expires_sec / 60)),
            recipient_name=user.name,
        )
    except EmailDeliveryError as exc:
        await db.execute(
            update(LoginChallenge)
            .where(LoginChallenge.id == challenge_id)
            .values(status=LoginChallengeStatus.DELIVERY_FAILED, otp_verifier=None)
        )
        await audit_service.log_event(
            db,
            action="EMAIL_OTP_DELIVERY_FAILED",
            user_id=user.id,
            user_name=user.name,
            user_role=user.role,
            resource=challenge_id,
            status="FAILURE",
            ip_address=client_ip,
            details=(
                f"SMTP submission failed for challenge {challenge_id} "
                f"({mask_email(recipient_email)}, category={exc.failure_category}, "
                f"smtp_code={exc.smtp_code}, message_id={exc.message_id}, retryable={exc.retryable})."
            ),
            commit=False,
        )
        await audit_service.log_event(
            db,
            action="LOGIN_CHALLENGE_INVALIDATED",
            user_id=user.id,
            user_name=user.name,
            user_role=user.role,
            resource=challenge_id,
            status="FAILURE",
            ip_address=client_ip,
            details=f"Invalidated challenge {challenge_id} due to email delivery failure.",
            commit=False,
        )
        await db.commit()
        raise _delivery_error_response(exc) from None

    await audit_service.log_event(
        db,
        action="EMAIL_OTP_DELIVERY_SUCCESS",
        user_id=user.id,
        user_name=user.name,
        user_role=user.role,
        resource=challenge_id,
        status="SUCCESS",
        ip_address=client_ip,
        details=(
            f"SMTP accepted verification email for challenge {challenge_id} "
            f"({delivery.masked_recipient}, smtp_code={delivery.smtp_code}, "
            f"message_id={delivery.message_id}); inbox delivery not synchronously confirmed."
        ),
        commit=True,
    )

    return {
        "status": "OTP_REQUIRED",
        "challenge_id": challenge_id,
        "challenge_token": challenge_token,
        "masked_email": delivery.masked_recipient,
        "expires_in_seconds": expires_sec,
        "resend_cooldown_seconds": cooldown_sec,
        "mfa_required": False,
        "message": message or "Verification code submitted to your registered email address. Check your inbox and spam folder.",
    }


async def _load_challenge_and_user(
    db: AsyncSession,
    *,
    challenge_id: str,
    challenge_token: str,
    for_update: bool = False,
) -> Tuple[Optional[LoginChallenge], Optional[User]]:
    token_hash = hash_challenge_token(challenge_token)
    stmt = (
        select(LoginChallenge)
        .where(
            LoginChallenge.id == challenge_id,
            LoginChallenge.challenge_token_hash == token_hash,
        )
        .execution_options(populate_existing=True)
    )
    if for_update:
        stmt = stmt.with_for_update()
    challenge = (await db.execute(stmt)).scalars().first()
    if not challenge:
        return None, None
    user = (await db.execute(select(User).where(User.id == challenge.user_id))).scalars().first()
    return challenge, user


async def _check_user_still_eligible(db: AsyncSession, user: Optional[User], now: datetime) -> bool:
    if not user or await customer_account_service.is_suspended(db, user):
        return False
    locked_until = _as_utc(user.locked_until)
    if locked_until and locked_until > now:
        return False
    return True


async def _record_otp_account_failure(db: AsyncSession, user: User, now: datetime) -> bool:
    """Tracks cross-challenge failures on the user account and returns True if rate-limited."""
    user.failed_login_attempts = (user.failed_login_attempts or 0) + 1
    if user.failed_login_attempts >= settings.LOGIN_MAX_ATTEMPTS:
        user.locked_until = now + timedelta(minutes=settings.LOGIN_LOCKOUT_MINUTES)
    allowed, _rem, _reset, _backend, unavailable = await distributed_rate_limiter.check_async(
        f"otp:acct:fail:{user.id}",
        settings.EMAIL_OTP_ACCOUNT_MAX_FAILED_VERIFIES,
        float(settings.EMAIL_OTP_ACCOUNT_VERIFY_WINDOW_SECONDS),
    )
    return bool(unavailable or not allowed)


async def verify_email_otp_challenge(
    db: AsyncSession,
    *,
    challenge_id: str,
    challenge_token: str,
    otp_code: str,
    totp_code: Optional[str],
    client_ip: Optional[str],
) -> Tuple[str, Optional[User], Optional[Dict[str, Any]]]:
    """Verifies a pending email OTP atomically.

    Returns `(outcome, user, mfa_challenge_payload_or_none)` where outcome is:
    - `"COMPLETED"` -> caller issues JWTs + cookies
    - `"MFA_REQUIRED"` -> caller returns MFA challenge (no tokens/cookies yet!)
    Raises HTTPException on every failure.
    """
    now = datetime.now(timezone.utc)
    challenge, user = await _load_challenge_and_user(
        db,
        challenge_id=challenge_id,
        challenge_token=challenge_token,
        for_update=True,
    )
    if not challenge or not await _check_user_still_eligible(db, user, now):
        await audit_service.log_event(
            db,
            action="EMAIL_OTP_VERIFICATION_FAILED",
            user_id=user.id if user else None,
            resource=challenge_id[:36] if challenge_id else None,
            status="FAILURE",
            ip_address=client_ip,
            details="OTP verification rejected: invalid challenge or ineligible account.",
            commit=True,
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired verification session. Please sign in again.",
        )

    assert user is not None
    if challenge.status != LoginChallengeStatus.PENDING:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="This verification session is no longer active. Please sign in again.",
        )

    exp = _as_utc(challenge.expires_at)
    if exp is None or exp < now:
        await db.execute(
            update(LoginChallenge)
            .where(LoginChallenge.id == challenge.id, LoginChallenge.status == LoginChallengeStatus.PENDING)
            .values(status=LoginChallengeStatus.EXPIRED, otp_verifier=None)
        )
        await audit_service.log_event(
            db,
            action="EMAIL_OTP_EXPIRED",
            user_id=user.id,
            user_name=user.name,
            user_role=user.role,
            resource=challenge.id,
            status="FAILURE",
            ip_address=client_ip,
            details=f"Email OTP expired for challenge {challenge.id}.",
            commit=False,
        )
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Your verification code has expired. Request a new code.",
        )

    if challenge.attempt_count >= challenge.max_attempts or not challenge.otp_verifier:
        await db.execute(
            update(LoginChallenge)
            .where(LoginChallenge.id == challenge.id, LoginChallenge.status == LoginChallengeStatus.PENDING)
            .values(status=LoginChallengeStatus.LOCKED, otp_verifier=None)
        )
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Too many incorrect attempts. Please restart the login process.",
        )

    expected = compute_otp_verifier(challenge.id, user.id, otp_code.strip())
    is_match = hmac.compare_digest(challenge.otp_verifier, expected)

    if not is_match:
        upd = await db.execute(
            update(LoginChallenge)
            .where(
                LoginChallenge.id == challenge.id,
                LoginChallenge.status == LoginChallengeStatus.PENDING,
                LoginChallenge.attempt_count < LoginChallenge.max_attempts,
            )
            .values(attempt_count=LoginChallenge.attempt_count + 1)
        )
        if (upd.rowcount or 0) != 1:
            await db.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Verification session changed concurrently. Please retry or sign in again.",
            )
        refreshed = (
            await db.execute(select(LoginChallenge).where(LoginChallenge.id == challenge.id).execution_options(populate_existing=True))
        ).scalars().first()
        locked_out = bool(refreshed and refreshed.attempt_count >= refreshed.max_attempts)
        if locked_out:
            await db.execute(
                update(LoginChallenge)
                .where(LoginChallenge.id == challenge.id)
                .values(status=LoginChallengeStatus.LOCKED, otp_verifier=None)
            )
        acct_rl_hit = await _record_otp_account_failure(db, user, now)
        if acct_rl_hit:
            await db.execute(
                update(LoginChallenge)
                .where(LoginChallenge.id == challenge.id)
                .values(status=LoginChallengeStatus.LOCKED, otp_verifier=None)
            )
        await audit_service.log_event(
            db,
            action="EMAIL_OTP_VERIFICATION_FAILED",
            user_id=user.id,
            user_name=user.name,
            user_role=user.role,
            resource=challenge.id,
            status="FAILURE",
            ip_address=client_ip,
            details=f"Incorrect email OTP for challenge {challenge.id} (locked={locked_out or acct_rl_hit}).",
            commit=False,
        )
        if locked_out or acct_rl_hit:
            await audit_service.log_event(
                db,
                action="LOGIN_CHALLENGE_INVALIDATED",
                user_id=user.id,
                user_name=user.name,
                user_role=user.role,
                resource=challenge.id,
                status="DENIED",
                ip_address=client_ip,
                details=f"Challenge {challenge.id} locked after repeated failed verification attempts.",
                commit=False,
            )
        await db.commit()
        if acct_rl_hit:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many incorrect attempts. Please restart the login process.",
            )
        if locked_out:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Too many incorrect attempts. Please restart the login process.",
            )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect verification code.",
        )

    # Atomic single-use transition: guarantees concurrent requests presenting the exact same OTP
    # cannot both succeed (rowcount == 1 wins exclusively on both SQLite and PostgreSQL).
    if user.mfa_enabled:
        consume = await db.execute(
            update(LoginChallenge)
            .where(
                LoginChallenge.id == challenge.id,
                LoginChallenge.challenge_token_hash == challenge.challenge_token_hash,
                LoginChallenge.status == LoginChallengeStatus.PENDING,
                LoginChallenge.otp_verifier == expected,
                LoginChallenge.attempt_count < LoginChallenge.max_attempts,
                LoginChallenge.expires_at >= now,
            )
            .values(
                status=LoginChallengeStatus.MFA_PENDING,
                otp_verifier=None,
                email_otp_verified_at=now,
            )
            .execution_options(synchronize_session=False)
        )
        if (consume.rowcount or 0) != 1:
            await db.rollback()
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="This verification code has already been used or invalidated.",
            )
        await audit_service.log_event(
            db,
            action="EMAIL_OTP_VERIFICATION_SUCCESS",
            user_id=user.id,
            user_name=user.name,
            user_role=user.role,
            resource=challenge.id,
            status="SUCCESS",
            ip_address=client_ip,
            details=f"Email OTP verified for challenge {challenge.id}; awaiting enrolled TOTP MFA factor.",
            commit=True,
        )
        if totp_code:
            verified_user = await verify_mfa_challenge(
                db,
                challenge_id=challenge_id,
                challenge_token=challenge_token,
                totp_code=totp_code,
                client_ip=client_ip,
            )
            return "COMPLETED", verified_user, None

        remaining_sec = max(1, int((exp - now).total_seconds()))
        return (
            "MFA_REQUIRED",
            user,
            {
                "status": "MFA_REQUIRED",
                "challenge_id": challenge.id,
                "challenge_token": challenge_token,
                "masked_email": mask_email(user.email),
                "expires_in_seconds": remaining_sec,
                "resend_cooldown_seconds": 0,
                "mfa_required": True,
                "message": "Email verified. Enter your 6-digit authenticator app code to complete sign-in.",
            },
        )

    consume = await db.execute(
        update(LoginChallenge)
        .where(
            LoginChallenge.id == challenge.id,
            LoginChallenge.challenge_token_hash == challenge.challenge_token_hash,
            LoginChallenge.status == LoginChallengeStatus.PENDING,
            LoginChallenge.otp_verifier == expected,
            LoginChallenge.attempt_count < LoginChallenge.max_attempts,
            LoginChallenge.expires_at >= now,
        )
        .values(
            status=LoginChallengeStatus.COMPLETED,
            otp_verifier=None,
            email_otp_verified_at=now,
            verified_at=now,
        )
        .execution_options(synchronize_session=False)
    )
    if (consume.rowcount or 0) != 1:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="This verification code has already been used or invalidated.",
        )

    user.failed_login_attempts = 0
    user.locked_until = None
    user.last_login = now
    await customer_account_service.mark_verified_and_logged_in(db, user_id=user.id, now=now, commit=False)
    await audit_service.log_event(
        db,
        action="EMAIL_OTP_VERIFICATION_SUCCESS",
        user_id=user.id,
        user_name=user.name,
        user_role=user.role,
        resource=challenge.id,
        status="SUCCESS",
        ip_address=client_ip,
        details=f"Email OTP verified for challenge {challenge.id}.",
        commit=False,
    )
    await db.commit()
    return "COMPLETED", user, None


async def verify_mfa_challenge(
    db: AsyncSession,
    *,
    challenge_id: str,
    challenge_token: str,
    totp_code: str,
    client_ip: Optional[str],
) -> User:
    """Completes enrolled RFC 6238 TOTP MFA after Email OTP has already passed."""
    now = datetime.now(timezone.utc)
    challenge, user = await _load_challenge_and_user(
        db,
        challenge_id=challenge_id,
        challenge_token=challenge_token,
        for_update=True,
    )
    if not challenge or not await _check_user_still_eligible(db, user, now):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired verification session. Please sign in again.",
        )
    assert user is not None
    if challenge.status != LoginChallengeStatus.MFA_PENDING or not user.mfa_enabled:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Email OTP verification must be completed before authenticator verification.",
        )
    exp = _as_utc(challenge.expires_at)
    if exp is None or exp < now:
        await db.execute(
            update(LoginChallenge)
            .where(LoginChallenge.id == challenge.id, LoginChallenge.status == LoginChallengeStatus.MFA_PENDING)
            .values(status=LoginChallengeStatus.EXPIRED)
        )
        await audit_service.log_event(
            db,
            action="EMAIL_OTP_EXPIRED",
            user_id=user.id,
            user_name=user.name,
            user_role=user.role,
            resource=challenge.id,
            status="FAILURE",
            ip_address=client_ip,
            details=f"Login challenge {challenge.id} expired prior to TOTP MFA verification.",
            commit=True,
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="This verification session has expired. Please sign in again.",
        )

    if not verify_totp_code(user.totp_secret or "", totp_code.strip()):
        await db.execute(
            update(LoginChallenge)
            .where(
                LoginChallenge.id == challenge.id,
                LoginChallenge.status == LoginChallengeStatus.MFA_PENDING,
                LoginChallenge.mfa_attempt_count < LoginChallenge.max_attempts,
            )
            .values(mfa_attempt_count=LoginChallenge.mfa_attempt_count + 1)
        )
        refreshed = (
            await db.execute(select(LoginChallenge).where(LoginChallenge.id == challenge.id).execution_options(populate_existing=True))
        ).scalars().first()
        locked_out = bool(refreshed and refreshed.mfa_attempt_count >= refreshed.max_attempts)
        if locked_out:
            await db.execute(
                update(LoginChallenge)
                .where(LoginChallenge.id == challenge.id)
                .values(status=LoginChallengeStatus.LOCKED)
            )
        user.failed_login_attempts = (user.failed_login_attempts or 0) + 1
        if user.failed_login_attempts >= settings.LOGIN_MAX_ATTEMPTS:
            user.locked_until = now + timedelta(minutes=settings.LOGIN_LOCKOUT_MINUTES)
        await audit_service.log_event(
            db,
            action="MFA_FAILED",
            user_id=user.id,
            user_name=user.name,
            user_role=user.role,
            resource=challenge.id,
            status="FAILURE",
            ip_address=client_ip,
            details=f"Invalid TOTP MFA code for challenge {challenge.id} (locked={locked_out}).",
            commit=True,
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=(
                "Too many incorrect attempts. Please restart the login process."
                if locked_out
                else "Invalid authenticator verification code."
            ),
        )

    consume = await db.execute(
        update(LoginChallenge)
        .where(
            LoginChallenge.id == challenge.id,
            LoginChallenge.challenge_token_hash == challenge.challenge_token_hash,
            LoginChallenge.status == LoginChallengeStatus.MFA_PENDING,
            LoginChallenge.mfa_attempt_count < LoginChallenge.max_attempts,
            LoginChallenge.expires_at >= now,
        )
        .values(status=LoginChallengeStatus.COMPLETED, verified_at=now)
        .execution_options(synchronize_session=False)
    )
    if (consume.rowcount or 0) != 1:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="This verification session has already been completed or invalidated.",
        )

    user.failed_login_attempts = 0
    user.locked_until = None
    user.last_login = now
    await customer_account_service.mark_verified_and_logged_in(db, user_id=user.id, now=now, commit=False)
    await db.commit()
    return user


async def resend_email_otp_challenge(
    db: AsyncSession,
    *,
    challenge_id: str,
    challenge_token: str,
    client_ip: Optional[str],
) -> Dict[str, Any]:
    """Issues a fresh OTP for a pending challenge, enforcing 60s cooldown and resend caps."""
    now = datetime.now(timezone.utc)
    challenge, user = await _load_challenge_and_user(
        db,
        challenge_id=challenge_id,
        challenge_token=challenge_token,
        for_update=True,
    )
    if not challenge or not await _check_user_still_eligible(db, user, now):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired verification session. Please sign in again.",
        )
    assert user is not None
    if challenge.status != LoginChallengeStatus.PENDING:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="This verification session is no longer active. Please sign in again.",
        )

    exp = _as_utc(challenge.expires_at)
    if exp is None or exp < now:
        await db.execute(
            update(LoginChallenge)
            .where(LoginChallenge.id == challenge.id, LoginChallenge.status == LoginChallengeStatus.PENDING)
            .values(status=LoginChallengeStatus.EXPIRED, otp_verifier=None)
        )
        await audit_service.log_event(
            db,
            action="EMAIL_OTP_EXPIRED",
            user_id=user.id,
            user_name=user.name,
            user_role=user.role,
            resource=challenge.id,
            status="FAILURE",
            ip_address=client_ip,
            details=f"Cannot resend: challenge {challenge.id} expired.",
            commit=True,
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="This verification code has expired. Please sign in again.",
        )

    cooldown_sec = max(10, int(settings.EMAIL_OTP_RESEND_COOLDOWN_SECONDS))
    max_resends = max(1, int(settings.EMAIL_OTP_MAX_RESENDS))
    last_sent = _as_utc(challenge.last_sent_at) or now
    elapsed = (now - last_sent).total_seconds()
    if elapsed < cooldown_sec:
        wait_s = max(1, int(cooldown_sec - elapsed) + 1)
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Please wait {wait_s} seconds before requesting another verification code.",
            headers={"Retry-After": str(wait_s)},
        )

    if challenge.resend_count >= max_resends:
        await db.execute(
            update(LoginChallenge)
            .where(LoginChallenge.id == challenge.id)
            .values(status=LoginChallengeStatus.INVALIDATED, otp_verifier=None)
        )
        await audit_service.log_event(
            db,
            action="LOGIN_CHALLENGE_INVALIDATED",
            user_id=user.id,
            user_name=user.name,
            user_role=user.role,
            resource=challenge.id,
            status="DENIED",
            ip_address=client_ip,
            details=f"Challenge {challenge.id} exceeded maximum OTP resends.",
            commit=True,
        )
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Maximum resend attempts reached. Please restart the login process.",
        )

    allowed, _rem, reset, _backend, unavailable = await distributed_rate_limiter.check_async(
        f"otp:acct:resend:{user.id}",
        max_resends * 2,
        float(settings.EMAIL_OTP_ACCOUNT_WINDOW_SECONDS),
    )
    if unavailable:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Rate limiting service temporarily unavailable. Please retry shortly.",
        )
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many resend requests. Please try again later.",
            headers={"Retry-After": str(int(reset) + 1)},
        )

    recipient_email = await _resolve_authoritative_recipient(db, user=user, client_ip=client_ip)

    expires_sec = max(60, int(settings.EMAIL_OTP_EXPIRE_SECONDS))
    new_expires_at = now + timedelta(seconds=expires_sec)
    new_otp = generate_six_digit_otp()
    new_verifier = compute_otp_verifier(challenge.id, user.id, new_otp)
    cooldown_cutoff = now - timedelta(seconds=cooldown_sec)

    upd = await db.execute(
        update(LoginChallenge)
        .where(
            LoginChallenge.id == challenge.id,
            LoginChallenge.status == LoginChallengeStatus.PENDING,
            LoginChallenge.resend_count < max_resends,
            LoginChallenge.last_sent_at <= cooldown_cutoff,
        )
        .values(
            otp_verifier=new_verifier,
            resend_count=LoginChallenge.resend_count + 1,
            attempt_count=0,
            last_sent_at=now,
            expires_at=new_expires_at,
        )
        .execution_options(synchronize_session=False)
    )
    if (upd.rowcount or 0) != 1:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Please wait before requesting another verification code.",
        )

    await audit_service.log_event(
        db,
        action="EMAIL_OTP_RESEND_REQUESTED",
        user_id=user.id,
        user_name=user.name,
        user_role=user.role,
        resource=challenge.id,
        status="SUCCESS",
        ip_address=client_ip,
        details=f"Replaced OTP verifier for challenge {challenge.id}; previous code invalidated.",
        commit=False,
    )
    await audit_service.log_event(
        db,
        action="EMAIL_OTP_GENERATED",
        user_id=user.id,
        user_name=user.name,
        user_role=user.role,
        resource=challenge.id,
        status="SUCCESS",
        ip_address=client_ip,
        details=f"Generated fresh 6-digit resend OTP for challenge {challenge.id}.",
        commit=False,
    )
    await db.commit()

    try:
        delivery = await email_service.send_login_otp_email(
            to_email=recipient_email,
            otp_code=new_otp,
            expires_minutes=max(1, round(expires_sec / 60)),
            recipient_name=user.name,
        )
    except EmailDeliveryError as exc:
        await db.execute(
            update(LoginChallenge)
            .where(LoginChallenge.id == challenge.id)
            .values(status=LoginChallengeStatus.DELIVERY_FAILED, otp_verifier=None)
        )
        await audit_service.log_event(
            db,
            action="EMAIL_OTP_DELIVERY_FAILED",
            user_id=user.id,
            user_name=user.name,
            user_role=user.role,
            resource=challenge.id,
            status="FAILURE",
            ip_address=client_ip,
            details=(
                f"SMTP submission failed on resend for challenge {challenge.id} "
                f"({mask_email(recipient_email)}, category={exc.failure_category}, "
                f"smtp_code={exc.smtp_code}, message_id={exc.message_id}, retryable={exc.retryable})."
            ),
            commit=False,
        )
        await audit_service.log_event(
            db,
            action="LOGIN_CHALLENGE_INVALIDATED",
            user_id=user.id,
            user_name=user.name,
            user_role=user.role,
            resource=challenge.id,
            status="FAILURE",
            ip_address=client_ip,
            details=f"Invalidated challenge {challenge.id} after resend delivery failure.",
            commit=False,
        )
        await db.commit()
        raise _delivery_error_response(exc) from None

    await audit_service.log_event(
        db,
        action="EMAIL_OTP_DELIVERY_SUCCESS",
        user_id=user.id,
        user_name=user.name,
        user_role=user.role,
        resource=challenge.id,
        status="SUCCESS",
        ip_address=client_ip,
        details=(
            f"SMTP accepted resent verification email for challenge {challenge.id} "
            f"({delivery.masked_recipient}, smtp_code={delivery.smtp_code}, "
            f"message_id={delivery.message_id}); inbox delivery not synchronously confirmed."
        ),
        commit=True,
    )

    return {
        "status": "OTP_REQUIRED",
        "challenge_id": challenge.id,
        "challenge_token": challenge_token,
        "masked_email": delivery.masked_recipient,
        "expires_in_seconds": expires_sec,
        "resend_cooldown_seconds": cooldown_sec,
        "mfa_required": False,
        "message": "New verification code submitted to your registered email address. Check your inbox and spam folder.",
    }


async def cancel_login_challenge(
    db: AsyncSession,
    *,
    challenge_id: str,
    challenge_token: str,
    client_ip: Optional[str],
) -> None:
    challenge, user = await _load_challenge_and_user(
        db,
        challenge_id=challenge_id,
        challenge_token=challenge_token,
        for_update=True,
    )
    if not challenge:
        return
    if challenge.status in (LoginChallengeStatus.PENDING, LoginChallengeStatus.MFA_PENDING):
        await db.execute(
            update(LoginChallenge)
            .where(LoginChallenge.id == challenge.id)
            .values(status=LoginChallengeStatus.INVALIDATED, otp_verifier=None)
        )
        await audit_service.log_event(
            db,
            action="LOGIN_CHALLENGE_INVALIDATED",
            user_id=user.id if user else None,
            user_name=user.name if user else None,
            user_role=user.role if user else None,
            resource=challenge.id,
            status="SUCCESS",
            ip_address=client_ip,
            details=f"Login challenge {challenge.id} cancelled by operator.",
            commit=True,
        )

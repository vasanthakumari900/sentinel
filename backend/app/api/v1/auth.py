import base64
import io
from datetime import datetime, timedelta, timezone
import secrets
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse
import qrcode
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from app.api.deps import _verify_cookie_csrf, get_client_ip, get_current_user, oauth2_scheme, require_role
from app.core.config import settings
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    generate_totp_secret,
    get_password_hash,
    get_totp_uri,
    verify_password,
    verify_totp_code,
)
from app.database.session import get_db
from app.models.token import RevokedToken
from app.models.user import User, UserRole
from app.schemas.auth import (
    CustomerSignupRequest,
    CustomerSignupResponse,
    ForgotPasswordRequest,
    LoginChallengeResponse,
    MFACodeVerify,
    MFADisableRequest,
    PasswordChangeRequest,
    ResendEmailOtpRequest,
    ResetPasswordRequest,
    Token,
    UserCreate,
    UserLogin,
    UserResponse,
    VerifyEmailOtpRequest,
    VerifyMfaChallengeRequest,
)
from app.services.security.audit_service import audit_service
from app.services.security.customer_account_service import customer_account_service
from app.services.security.email_otp_service import (
    cancel_login_challenge,
    create_and_send_login_challenge,
    resend_email_otp_challenge,
    verify_email_otp_challenge,
    verify_mfa_challenge,
)
from app.services.security.password_reset_service import (
    confirm_password_reset,
    request_password_reset,
)

router = APIRouter(prefix="/auth", tags=["Authentication"])


def _set_auth_cookies(response: Response, access_token: str, refresh_token: str) -> None:
    csrf_token = secrets.token_urlsafe(24)
    cookie_kwargs = {
        "httponly": True,
        "secure": bool(settings.COOKIE_SECURE),
        "samesite": "lax",
        "path": "/",
    }
    response.set_cookie(
        key="sentinel_access_token",
        value=access_token,
        max_age=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        **cookie_kwargs,
    )
    response.set_cookie(
        key="sentinel_refresh_token",
        value=refresh_token,
        max_age=settings.REFRESH_TOKEN_EXPIRE_MINUTES * 60,
        **cookie_kwargs,
    )
    response.set_cookie(
        key="sentinel_csrf",
        value=csrf_token,
        httponly=False,
        secure=bool(settings.COOKIE_SECURE),
        samesite="lax",
        max_age=settings.REFRESH_TOKEN_EXPIRE_MINUTES * 60,
        path="/",
    )


def _clear_auth_cookies(response: Response) -> None:
    for name in ("sentinel_access_token", "sentinel_refresh_token", "sentinel_csrf"):
        response.delete_cookie(key=name, path="/")


async def _register_guard(
    request: Request,
    bearer_token: Optional[str] = Depends(oauth2_scheme),
    db: AsyncSession = Depends(get_db),
) -> Optional[User]:
    """Allows registration only for ADMINISTRATORs unless explicitly enabled for test mode."""
    has_auth = bool(bearer_token or request.cookies.get("sentinel_access_token"))
    if has_auth:
        admin_checker = require_role([UserRole.ADMINISTRATOR.value])
        user = await get_current_user(request, bearer_token, db)
        return await admin_checker(request, user, db)
    if not settings.ALLOW_PUBLIC_REGISTRATION:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Public registration is disabled. Contact an administrator to provision an account.",
        )
    return None


@router.post("/signup", response_model=CustomerSignupResponse)
async def customer_signup(
    payload: CustomerSignupRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """Public self-service customer registration (non-privileged CUSTOMER role).

    Creates an ACTIVE account with email_verified=False. Never sends an OTP and
    never issues JWTs or session cookies; OTP verification occurs on /login.
    Rejects any caller-supplied role field via CustomerSignupRequest(extra='forbid').
    """
    client_ip = get_client_ip(request)
    await customer_account_service.register_customer(
        db,
        full_name=payload.full_name,
        email=payload.email,
        password=payload.password,
        client_ip=client_ip,
    )
    return CustomerSignupResponse()


@router.post("/forgot-password")
async def forgot_password(
    payload: ForgotPasswordRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """Initiates a single-use password reset link without disclosing account existence."""
    return await request_password_reset(db, email=payload.email, client_ip=get_client_ip(request))


@router.post("/reset-password")
async def reset_password(
    payload: ResetPasswordRequest,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
):
    """Completes password reset using a valid single-use token and invalidates all active sessions."""
    await confirm_password_reset(
        db,
        raw_token=payload.token,
        new_password=payload.new_password,
        client_ip=get_client_ip(request),
    )
    _clear_auth_cookies(response)
    return {"message": "Password reset successfully. Please sign in with your new password."}


@router.post("/register", response_model=UserResponse)
async def register(
    user_in: UserCreate,
    request: Request,
    current_admin: Optional[User] = Depends(_register_guard),
    db: AsyncSession = Depends(get_db),
):
    if current_admin is None and user_in.role == UserRole.ADMINISTRATOR.value:
        await audit_service.log_event(
            db,
            action="PRIVILEGE_ESCALATION_BLOCKED",
            status="DENIED",
            ip_address=get_client_ip(request),
            details="Blocked unauthenticated attempt to register ADMINISTRATOR account",
            commit=True,
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cannot self-assign ADMINISTRATOR role.",
        )

    normalized_email = user_in.email.strip().lower()
    res = await db.execute(select(User).where(func.lower(User.email) == normalized_email))
    if res.scalars().first():
        raise HTTPException(status_code=400, detail="User with this email already exists.")

    new_user = User(
        name=user_in.name,
        email=normalized_email,
        password_hash=get_password_hash(user_in.password),
        role=user_in.role,
    )
    db.add(new_user)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=400, detail="User with this email already exists.")
    await db.refresh(new_user)

    await audit_service.log_event(
        db,
        action="USER_REGISTERED",
        user_id=current_admin.id if current_admin else new_user.id,
        user_name=current_admin.name if current_admin else new_user.name,
        user_role=current_admin.role if current_admin else new_user.role,
        resource=new_user.id,
        status="SUCCESS",
        ip_address=get_client_ip(request),
        details=f"Provisioned account user_id={new_user.id} with role {new_user.role}",
        commit=True,
    )
    return new_user


async def _issue_authenticated_session(
    db: AsyncSession,
    *,
    user: User,
    response: Response,
    client_ip: Optional[str],
    details: str,
) -> dict:
    access_token = create_access_token(subject=user.id, role=user.role, token_version=user.token_version)
    refresh_token = create_refresh_token(subject=user.id, token_version=user.token_version)
    _set_auth_cookies(response, access_token, refresh_token)

    await audit_service.log_event(
        db,
        action="AUTHENTICATION_COMPLETED",
        user_id=user.id,
        user_name=user.name,
        user_role=user.role,
        status="SUCCESS",
        ip_address=client_ip,
        details=details,
        commit=True,
    )
    return {
        "access_token": access_token,
        "token_type": "bearer",
        "user": {
            "id": user.id,
            "name": user.name,
            "email": user.email,
            "role": user.role,
            "mfa_enabled": user.mfa_enabled,
            "must_change_password": user.must_change_password,
        },
    }


@router.post("/login", response_model=LoginChallengeResponse)
async def login(
    user_in: UserLogin,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """Step 1: Verify registered email + password, then dispatch a single-use 6-digit email OTP.

    Never issues an access token, refresh token, or session cookie from this endpoint.
    """
    client_ip = get_client_ip(request)
    normalized_email = user_in.email.strip().lower()
    res = await db.execute(select(User).where(func.lower(User.email) == normalized_email))
    user = res.scalars().first()
    customer_acct = await customer_account_service.get_by_email(db, normalized_email)
    if customer_acct is None and user is not None:
        customer_acct = await customer_account_service.get_by_user_id(db, user.id)
    now = datetime.now(timezone.utc)

    if user and user.locked_until:
        locked_until = user.locked_until if user.locked_until.tzinfo else user.locked_until.replace(tzinfo=timezone.utc)
        if locked_until > now:
            await audit_service.log_event(
                db,
                action="LOGIN_LOCKED",
                user_id=user.id,
                user_name=user.name,
                user_role=user.role,
                status="DENIED",
                ip_address=client_ip,
                details=f"Blocked login for locked account user_id={user.id}",
                commit=True,
            )
            raise HTTPException(
                status_code=status.HTTP_423_LOCKED,
                detail="Account temporarily locked due to repeated failed login attempts. Try again later.",
            )

    # Validate customer accounts directly against customer_accounts.password_hash;
    # fall back to users.password_hash strictly for internal staff accounts without a customer row.
    account_mismatch = bool(user is not None and customer_acct is not None and customer_acct.user_id != user.id)
    expected_password_hash = None
    if user is not None and not account_mismatch:
        expected_password_hash = customer_acct.password_hash if customer_acct is not None else user.password_hash

    if not user or account_mismatch or not expected_password_hash or not verify_password(user_in.password, expected_password_hash):
        if user:
            user.failed_login_attempts = (user.failed_login_attempts or 0) + 1
            if user.failed_login_attempts >= settings.LOGIN_MAX_ATTEMPTS:
                user.locked_until = now + timedelta(minutes=settings.LOGIN_LOCKOUT_MINUTES)
            await db.commit()

        await audit_service.log_event(
            db,
            action="LOGIN_PASSWORD_FAILED",
            user_id=user.id if user else None,
            status="FAILURE",
            ip_address=client_ip,
            details=(
                f"Failed password verification for user_id={user.id}"
                if user
                else "Failed login attempt for unregistered account"
            ),
            commit=True,
        )
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password.")

    if await customer_account_service.is_suspended(db, user):
        await audit_service.log_event(
            db,
            action="LOGIN_DISABLED_ACCOUNT",
            user_id=user.id,
            user_name=user.name,
            user_role=user.role,
            status="DENIED",
            ip_address=client_ip,
            details=f"Deactivated or suspended user attempted login: user_id={user.id}",
            commit=True,
        )
        # Returned only after bcrypt password verification passes (prevents unauthenticated enumeration).
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This account is suspended or inactive. Please contact an administrator.",
        )

    await audit_service.log_event(
        db,
        action="LOGIN_PASSWORD_SUCCESS",
        user_id=user.id,
        user_name=user.name,
        user_role=user.role,
        status="SUCCESS",
        ip_address=client_ip,
        details=f"Password verified for user_id={user.id}; initiating two-factor email OTP challenge.",
        commit=True,
    )

    challenge_message = None
    if customer_acct is not None and not customer_acct.email_verified:
        challenge_message = (
            "Please verify your email address. A 6-digit verification code has been submitted to your registered email."
        )
    return await create_and_send_login_challenge(
        db,
        user=user,
        client_ip=client_ip,
        message=challenge_message,
    )


@router.post("/verify-email-otp")
async def verify_email_otp(
    payload: VerifyEmailOtpRequest,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
):
    """Step 2: Verify single-use 6-digit email OTP; chains into TOTP MFA if enrolled."""
    client_ip = get_client_ip(request)
    outcome, user, mfa_payload = await verify_email_otp_challenge(
        db,
        challenge_id=payload.challenge_id,
        challenge_token=payload.challenge_token,
        otp_code=payload.otp_code,
        totp_code=payload.totp_code,
        client_ip=client_ip,
    )
    if outcome == "MFA_REQUIRED" and mfa_payload is not None:
        return mfa_payload
    assert user is not None
    return await _issue_authenticated_session(
        db,
        user=user,
        response=response,
        client_ip=client_ip,
        details=(
            f"Authenticated session initialized after password, email OTP"
            f"{' and TOTP MFA' if user.mfa_enabled else ''} for role {user.role}"
        ),
    )


@router.post("/resend-email-otp", response_model=LoginChallengeResponse)
async def resend_email_otp(
    payload: ResendEmailOtpRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """Generates a fresh email OTP for a pending challenge (60s cooldown, max resends enforced)."""
    return await resend_email_otp_challenge(
        db,
        challenge_id=payload.challenge_id,
        challenge_token=payload.challenge_token,
        client_ip=get_client_ip(request),
    )


@router.post("/verify-mfa", response_model=Token)
async def verify_mfa(
    payload: VerifyMfaChallengeRequest,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
):
    """Step 3 (MFA-enrolled accounts only): Verify TOTP after Email OTP passed."""
    client_ip = get_client_ip(request)
    user = await verify_mfa_challenge(
        db,
        challenge_id=payload.challenge_id,
        challenge_token=payload.challenge_token,
        totp_code=payload.totp_code,
        client_ip=client_ip,
    )
    return await _issue_authenticated_session(
        db,
        user=user,
        response=response,
        client_ip=client_ip,
        details=f"Authenticated session initialized after password, email OTP, and TOTP MFA for role {user.role}",
    )


@router.post("/cancel-login")
async def cancel_login(
    payload: ResendEmailOtpRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """Invalidates a pending pre-authentication challenge when the user cancels sign-in."""
    await cancel_login_challenge(
        db,
        challenge_id=payload.challenge_id,
        challenge_token=payload.challenge_token,
        client_ip=get_client_ip(request),
    )
    return {"message": "Verification session cancelled."}


def _unauthorized_clearing_cookies(detail: str) -> JSONResponse:
    resp = JSONResponse(
        status_code=status.HTTP_401_UNAUTHORIZED,
        content={"detail": detail},
    )
    _clear_auth_cookies(resp)
    return resp


@router.post("/refresh", response_model=Token)
async def refresh_session(
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
):
    refresh_tok = request.cookies.get("sentinel_refresh_token")
    if not refresh_tok:
        return _unauthorized_clearing_cookies("Refresh token missing.")

    # Enforce Origin/Referer allowlist and double-submit CSRF token on cookie-backed refresh.
    _verify_cookie_csrf(request)

    try:
        payload = decode_token(refresh_tok, expected_type="refresh")
    except HTTPException as exc:
        return _unauthorized_clearing_cookies(str(exc.detail))
    jti = payload.get("jti")
    user_id = payload.get("sub")
    token_ver = payload.get("ver")

    revoked = await db.execute(select(RevokedToken).where(RevokedToken.jti == jti))
    if revoked.scalars().first():
        return _unauthorized_clearing_cookies("Refresh token already revoked.")

    res = await db.execute(select(User).where(User.id == user_id))
    user = res.scalars().first()
    if (
        not user
        or not user.is_active
        or token_ver != user.token_version
        or await customer_account_service.is_suspended(db, user)
    ):
        return _unauthorized_clearing_cookies("Session invalid or expired.")

    # Rotate refresh token by revoking old jti
    db.add(
        RevokedToken(
            jti=jti,
            user_id=user.id,
            token_type="refresh",
            expires_at=datetime.fromtimestamp(payload["exp"], tz=timezone.utc),
        )
    )
    await db.commit()

    new_access = create_access_token(subject=user.id, role=user.role, token_version=user.token_version)
    new_refresh = create_refresh_token(subject=user.id, token_version=user.token_version)
    _set_auth_cookies(response, new_access, new_refresh)

    return {
        "access_token": new_access,
        "token_type": "bearer",
        "user": {
            "id": user.id,
            "name": user.name,
            "email": user.email,
            "role": user.role,
            "mfa_enabled": user.mfa_enabled,
            "must_change_password": user.must_change_password,
        },
    }


@router.post("/logout")
async def logout(
    request: Request,
    response: Response,
    bearer_token: Optional[str] = Depends(oauth2_scheme),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    for tok, expected_type in (
        (bearer_token or request.cookies.get("sentinel_access_token"), "access"),
        (request.cookies.get("sentinel_refresh_token"), "refresh"),
    ):
        if tok:
            try:
                p = decode_token(tok, expected_type=expected_type)
                exists = await db.execute(select(RevokedToken).where(RevokedToken.jti == p["jti"]))
                if not exists.scalars().first():
                    db.add(
                        RevokedToken(
                            jti=p["jti"],
                            user_id=current_user.id,
                            token_type=expected_type,
                            expires_at=datetime.fromtimestamp(p["exp"], tz=timezone.utc),
                        )
                    )
            except HTTPException:
                pass

    await db.commit()
    _clear_auth_cookies(response)
    await audit_service.log_event(
        db,
        action="LOGOUT",
        user_id=current_user.id,
        user_name=current_user.name,
        user_role=current_user.role,
        status="SUCCESS",
        ip_address=get_client_ip(request),
        details="User terminated authenticated session.",
        commit=True,
    )
    return {"message": "Signed out cleanly."}


@router.post("/logout-all")
async def logout_all_sessions(
    request: Request,
    response: Response,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    current_user.token_version = (current_user.token_version or 1) + 1
    await db.commit()
    _clear_auth_cookies(response)
    await audit_service.log_event(
        db,
        action="LOGOUT_ALL_SESSIONS",
        user_id=current_user.id,
        user_name=current_user.name,
        user_role=current_user.role,
        status="SUCCESS",
        ip_address=get_client_ip(request),
        details="Revoked all active sessions by incrementing token version.",
        commit=True,
    )
    return {"message": "All sessions invalidated."}


@router.get("/me", response_model=UserResponse)
async def get_me(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    acct = await customer_account_service.get_by_user_id(db, current_user.id)
    data = UserResponse.model_validate(current_user)
    if acct is not None:
        data.email_verified = acct.email_verified
        data.account_status = acct.account_status
    return data


@router.post("/change-password")
async def change_password(
    payload: PasswordChangeRequest,
    request: Request,
    response: Response,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if not verify_password(payload.current_password, current_user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Current password is incorrect.")

    now = datetime.now(timezone.utc)
    pw_hash = get_password_hash(payload.new_password)
    current_user.password_hash = pw_hash
    current_user.must_change_password = False
    current_user.token_version = (current_user.token_version or 1) + 1
    current_user.updated_at = now
    await customer_account_service.sync_password_hash(db, user_id=current_user.id, password_hash=pw_hash, now=now)
    await db.commit()

    new_access = create_access_token(subject=current_user.id, role=current_user.role, token_version=current_user.token_version)
    new_refresh = create_refresh_token(subject=current_user.id, token_version=current_user.token_version)
    _set_auth_cookies(response, new_access, new_refresh)

    await audit_service.log_event(
        db,
        action="PASSWORD_CHANGED",
        user_id=current_user.id,
        user_name=current_user.name,
        user_role=current_user.role,
        status="SUCCESS",
        ip_address=get_client_ip(request),
        details="Password updated and previous tokens invalidated.",
        commit=True,
    )
    return {"message": "Password updated successfully."}


@router.post("/mfa/setup")
async def setup_mfa(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if current_user.mfa_enabled:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="MFA is already enabled. Disable MFA with your password and current TOTP code before re-enrolling.",
        )
    secret = generate_totp_secret()
    current_user.totp_secret = secret
    current_user.mfa_enabled = False
    await db.commit()

    uri = get_totp_uri(secret, current_user.email)
    qr = qrcode.make(uri)
    buf = io.BytesIO()
    qr.save(buf, format="PNG")
    qr_b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return {
        "otpauth_uri": uri,
        "qr_data_url": f"data:image/png;base64,{qr_b64}",
        "manual_key": secret,
    }


@router.post("/mfa/enable")
async def enable_mfa(
    body: MFACodeVerify,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if not current_user.totp_secret:
        raise HTTPException(status_code=400, detail="Run MFA setup first.")
    if not verify_totp_code(current_user.totp_secret, body.code):
        raise HTTPException(status_code=400, detail="Invalid 6-digit verification code.")

    current_user.mfa_enabled = True
    await db.commit()
    await audit_service.log_event(
        db,
        action="MFA_ENABLED",
        user_id=current_user.id,
        user_name=current_user.name,
        user_role=current_user.role,
        status="SUCCESS",
        ip_address=get_client_ip(request),
        details="AAL2 TOTP Multi-Factor Authentication enrolled.",
        commit=True,
    )
    return {"message": "MFA enabled successfully.", "mfa_enabled": True}


@router.post("/mfa/disable")
async def disable_mfa(
    body: MFADisableRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if not verify_password(body.password, current_user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid password.")
    if not verify_totp_code(current_user.totp_secret or "", body.code):
        raise HTTPException(status_code=400, detail="Invalid TOTP code.")

    current_user.mfa_enabled = False
    current_user.totp_secret = None
    await db.commit()
    await audit_service.log_event(
        db,
        action="MFA_DISABLED",
        user_id=current_user.id,
        user_name=current_user.name,
        user_role=current_user.role,
        status="SUCCESS",
        ip_address=get_client_ip(request),
        details="MFA TOTP disabled by operator.",
        commit=True,
    )
    return {"message": "MFA disabled.", "mfa_enabled": False}

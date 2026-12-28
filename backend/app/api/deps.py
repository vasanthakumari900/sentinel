import hmac
from typing import List, Optional, Tuple
from urllib.parse import urlparse
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.config import settings
from app.core.security import decode_token
from app.database.session import get_db
from app.models.case import ScreeningCase
from app.models.token import RevokedToken
from app.models.user import User, UserRole
from app.services.security.audit_service import audit_service

oauth2_scheme = OAuth2PasswordBearer(tokenUrl=f"{settings.API_V1_STR}/auth/login", auto_error=False)

_SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def get_client_ip(request: Request) -> Optional[str]:
    client_host = request.client.host if request.client else None
    if client_host and client_host in settings.TRUSTED_PROXY_IPS:
        forwarded_for = request.headers.get("X-Forwarded-For")
        if forwarded_for:
            return forwarded_for.split(",")[0].strip()
    return client_host


def _extract_token(request: Request, bearer_token: Optional[str]) -> Tuple[Optional[str], str]:
    if bearer_token:
        return bearer_token, "bearer"
    cookie_token = request.cookies.get("sentinel_access_token")
    if cookie_token:
        return cookie_token, "cookie"
    return None, "none"


def _verify_cookie_csrf(request: Request) -> None:
    if request.method.upper() in _SAFE_METHODS:
        return

    origin = request.headers.get("Origin")
    if origin:
        if origin not in settings.BACKEND_CORS_ORIGINS:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Cross-origin request blocked by CSRF origin policy.",
            )
    else:
        referer = request.headers.get("Referer")
        if referer:
            parsed = urlparse(referer)
            referer_origin = f"{parsed.scheme}://{parsed.netloc}"
            if referer_origin not in settings.BACKEND_CORS_ORIGINS:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Cross-origin referer blocked by CSRF policy.",
                )

    csrf_cookie = request.cookies.get("sentinel_csrf")
    csrf_header = request.headers.get("X-CSRF-Token")
    if not csrf_cookie or not csrf_header or not hmac.compare_digest(csrf_cookie, csrf_header):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Missing or invalid CSRF token.",
        )


async def get_current_user(
    request: Request,
    bearer_token: Optional[str] = Depends(oauth2_scheme),
    db: AsyncSession = Depends(get_db),
) -> User:
    token, auth_source = _extract_token(request, bearer_token)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if auth_source == "cookie":
        _verify_cookie_csrf(request)

    try:
        payload = decode_token(token, expected_type="access")
    except HTTPException:
        await audit_service.log_event(
            db,
            action="AUTH_INVALID_TOKEN",
            status="FAILURE",
            ip_address=get_client_ip(request),
            details=f"Rejected invalid or expired token on {request.url.path}",
            commit=True,
        )
        raise

    user_id: Optional[str] = payload.get("sub")
    jti: Optional[str] = payload.get("jti")
    token_ver: Optional[int] = payload.get("ver")

    if not user_id or not jti:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token payload.")

    # Check token revocation list
    revoked_res = await db.execute(select(RevokedToken).where(RevokedToken.jti == jti))
    if revoked_res.scalars().first():
        await audit_service.log_event(
            db,
            action="AUTH_REVOKED_TOKEN",
            user_id=user_id,
            status="FAILURE",
            ip_address=get_client_ip(request),
            details=f"Rejected revoked token on {request.url.path}",
            commit=True,
        )
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session has been revoked.")

    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalars().first()
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User does not exist.")

    if not user.is_active:
        await audit_service.log_event(
            db,
            action="AUTH_INACTIVE_ACCOUNT",
            user_id=user.id,
            user_name=user.name,
            user_role=user.role,
            status="DENIED",
            ip_address=get_client_ip(request),
            details=f"Disabled user attempted access to {request.url.path}",
            commit=True,
        )
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="User account is deactivated.")

    if user.role == UserRole.CUSTOMER.value:
        from app.services.security.customer_account_service import customer_account_service

        if await customer_account_service.is_suspended(db, user):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="User account is suspended.")

    if token_ver != user.token_version:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session invalidated due to credential or role update.",
        )

    return user


def require_role(allowed_roles: List[str]):
    async def role_checker(
        request: Request,
        current_user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
    ) -> User:
        if current_user.role not in allowed_roles and current_user.role != UserRole.ADMINISTRATOR.value:
            await audit_service.log_event(
                db,
                action="ACCESS_DENIED",
                user_id=current_user.id,
                user_name=current_user.name,
                user_role=current_user.role,
                resource=request.url.path,
                status="DENIED",
                ip_address=get_client_ip(request),
                details=f"Role {current_user.role} lacks permission; requires one of {allowed_roles}",
                commit=True,
            )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Operation not permitted. Requires one of roles: {allowed_roles}",
            )
        return current_user

    return role_checker


async def verify_case_access(
    case: ScreeningCase,
    current_user: User,
    db: AsyncSession,
    request: Optional[Request] = None,
    require_write: bool = False,
    allow_deleted: bool = False,
) -> None:
    """Enforces role + ownership/assignment rules on case-scoped resources."""
    if current_user.role == UserRole.ADMINISTRATOR.value:
        if case.is_deleted and not allow_deleted:
            raise HTTPException(status_code=status.HTTP_410_GONE, detail="This screening case has been deleted.")
        return

    is_owner_or_assigned = (
        case.created_by == current_user.id or case.assigned_to == current_user.id
    )

    if current_user.role == UserRole.INVESTIGATOR.value:
        if not is_owner_or_assigned:
            await audit_service.log_event(
                db,
                action="ACCESS_DENIED",
                user_id=current_user.id,
                user_name=current_user.name,
                user_role=current_user.role,
                resource=case.case_id,
                status="DENIED",
                ip_address=get_client_ip(request) if request else None,
                details="Investigator attempted unauthorized access to another user's case.",
                commit=True,
            )
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied to this screening case.")
        if case.is_deleted and not allow_deleted:
            raise HTTPException(status_code=status.HTTP_410_GONE, detail="This screening case has been deleted.")
        return

    if current_user.role == UserRole.VERIFICATION_OFFICER.value:
        if require_write or not is_owner_or_assigned:
            await audit_service.log_event(
                db,
                action="ACCESS_DENIED",
                user_id=current_user.id,
                user_name=current_user.name,
                user_role=current_user.role,
                resource=case.case_id,
                status="DENIED",
                ip_address=get_client_ip(request) if request else None,
                details="Verification officer lacked write or assignment authorization for case.",
                commit=True,
            )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Verification officers cannot modify cases or view unassigned cases.",
            )
        if case.is_deleted and not allow_deleted:
            raise HTTPException(status_code=status.HTTP_410_GONE, detail="This screening case has been deleted.")
        return

    if current_user.role == UserRole.CUSTOMER.value:
        if case.created_by != current_user.id:
            await audit_service.log_event(
                db,
                action="ACCESS_DENIED",
                user_id=current_user.id,
                user_name=current_user.name,
                user_role=current_user.role,
                resource=case.case_id,
                status="DENIED",
                ip_address=get_client_ip(request) if request else None,
                details="Customer attempted unauthorized access to another user's case.",
                commit=True,
            )
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied to this screening case.")
        if case.is_deleted and not allow_deleted:
            raise HTTPException(status_code=status.HTTP_410_GONE, detail="This screening case has been deleted.")
        return

    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Unrecognized role.")

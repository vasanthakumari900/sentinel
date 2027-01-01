from typing import List, Optional, Tuple
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.api.deps import get_client_ip, get_current_user
from app.database.session import get_db
from app.models.api_key import ApiKey
from app.models.user import User, UserRole
from app.schemas.api_key import (
    ApiKeyCreate,
    ApiKeyCreatedResponse,
    ApiKeyRegenerateRequest,
    ApiKeyResponse,
    ApiKeyScopeInfo,
    ApiKeyScopesResponse,
    IntegrationStatusResponse,
)
from app.services.security.api_key_service import (
    compute_effective_status,
    create_api_key,
    list_scopes_for_role,
    mask_api_key,
    regenerate_api_key,
    revoke_api_key,
    verify_api_key,
)
from app.services.security.audit_service import audit_service

router = APIRouter(prefix="/api-keys", tags=["API Key Management"])
integrations_router = APIRouter(prefix="/integrations", tags=["External Integrations"])


def _serialize_key(row: ApiKey, owner_email: Optional[str] = None) -> ApiKeyResponse:
    return ApiKeyResponse(
        id=row.id,
        owner_user_id=row.owner_user_id,
        owner_email=owner_email,
        name=row.name,
        key_prefix=row.key_prefix,
        masked_key=mask_api_key(row.key_prefix),
        scopes=[str(s) for s in (row.scopes or [])],
        status=row.status,
        effective_status=compute_effective_status(row),
        rate_limit_per_minute=int(row.rate_limit_per_minute or 60),
        expires_at=row.expires_at,
        last_used_at=row.last_used_at,
        usage_count=int(row.usage_count or 0),
        revoked_at=row.revoked_at,
        created_at=row.created_at,
    )


def require_api_key_scope(required_scope: str):
    """Reusable dependency for future API-key authenticated integration routes."""

    async def _dependency(
        request: Request,
        db: AsyncSession = Depends(get_db),
    ) -> Tuple[ApiKey, User]:
        raw_key = request.headers.get("X-API-Key")
        client_ip = get_client_ip(request)
        try:
            key_row, owner = await verify_api_key(
                db,
                raw_key,
                required_scope=required_scope,
                client_ip=client_ip,
            )
        except HTTPException as exc:
            await audit_service.log_event(
                db,
                action="API_KEY_AUTH_FAILED",
                resource=request.url.path,
                status="FAILURE",
                ip_address=client_ip,
                details=f"API key rejected on {request.url.path} (HTTP {exc.status_code}, required={required_scope})",
                commit=True,
            )
            raise
        await audit_service.log_event(
            db,
            action="API_KEY_USED",
            user_id=owner.id,
            user_name=owner.name,
            user_role=owner.role,
            resource=key_row.key_prefix,
            status="SUCCESS",
            ip_address=client_ip,
            details=f"Authenticated {request.method} {request.url.path} with scope {required_scope}",
            commit=True,
        )
        return key_row, owner

    return _dependency


@router.get("/scopes", response_model=ApiKeyScopesResponse)
async def get_available_scopes(
    current_user: User = Depends(get_current_user),
):
    scopes = [ApiKeyScopeInfo(**item) for item in list_scopes_for_role(current_user.role)]
    return ApiKeyScopesResponse(scopes=scopes)


@router.get("", response_model=List[ApiKeyResponse])
async def list_api_keys(
    include_all: bool = Query(default=False, alias="all"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    is_admin = current_user.role == UserRole.ADMINISTRATOR.value
    if include_all and not is_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only administrators can list API keys across all accounts.",
        )
    stmt = select(ApiKey).order_by(desc(ApiKey.created_at))
    if not (include_all and is_admin):
        stmt = stmt.where(ApiKey.owner_user_id == current_user.id)
    rows = list((await db.execute(stmt)).scalars().all())
    email_map = {current_user.id: current_user.email}
    if include_all and is_admin and rows:
        owner_ids = list({r.owner_user_id for r in rows})
        owners = (await db.execute(select(User).where(User.id.in_(owner_ids)))).scalars().all()
        email_map = {u.id: u.email for u in owners}
    return [_serialize_key(r, owner_email=email_map.get(r.owner_user_id)) for r in rows]


@router.post("", response_model=ApiKeyCreatedResponse, status_code=status.HTTP_201_CREATED)
async def generate_api_key(
    payload: ApiKeyCreate,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    row, plaintext = await create_api_key(
        db,
        owner=current_user,
        name=payload.name,
        scopes=payload.scopes,
        expires_in_days=payload.expires_in_days,
        rate_limit_per_minute=payload.rate_limit_per_minute,
        commit=True,
    )
    await audit_service.log_event(
        db,
        action="API_KEY_CREATED",
        user_id=current_user.id,
        user_name=current_user.name,
        user_role=current_user.role,
        resource=row.key_prefix,
        status="SUCCESS",
        ip_address=get_client_ip(request),
        details=(
            f"Created API key '{row.name}' ({row.key_prefix}) scopes={','.join(row.scopes or [])} "
            f"ttl={payload.expires_in_days}d rate_limit={row.rate_limit_per_minute}/min"
        ),
        commit=True,
    )
    base = _serialize_key(row, owner_email=current_user.email)
    return ApiKeyCreatedResponse(**base.model_dump(), plaintext_key=plaintext)


async def _get_owned_or_admin_key(
    key_id: str,
    current_user: User,
    db: AsyncSession,
) -> ApiKey:
    row = (await db.execute(select(ApiKey).where(ApiKey.id == key_id))).scalars().first()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="API key not found.")
    if row.owner_user_id != current_user.id and current_user.role != UserRole.ADMINISTRATOR.value:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized to manage this API key.")
    return row


@router.post("/{key_id}/revoke", response_model=ApiKeyResponse)
async def revoke_key_endpoint(
    key_id: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    row = await _get_owned_or_admin_key(key_id, current_user, db)
    row = await revoke_api_key(db, row, actor_user_id=current_user.id, commit=True)
    await audit_service.log_event(
        db,
        action="API_KEY_REVOKED",
        user_id=current_user.id,
        user_name=current_user.name,
        user_role=current_user.role,
        resource=row.key_prefix,
        status="SUCCESS",
        ip_address=get_client_ip(request),
        details=f"Revoked API key '{row.name}' ({row.key_prefix})",
        commit=True,
    )
    owner_email = current_user.email if row.owner_user_id == current_user.id else None
    return _serialize_key(row, owner_email=owner_email)


@router.post("/{key_id}/regenerate", response_model=ApiKeyCreatedResponse)
async def regenerate_key_endpoint(
    key_id: str,
    request: Request,
    payload: Optional[ApiKeyRegenerateRequest] = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    old_row = await _get_owned_or_admin_key(key_id, current_user, db)
    owner = current_user
    if old_row.owner_user_id != current_user.id:
        owner = (await db.execute(select(User).where(User.id == old_row.owner_user_id))).scalars().first()
        if owner is None or not owner.is_active:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Key owner account is inactive.")
    new_row, plaintext = await regenerate_api_key(
        db,
        old_key=old_row,
        owner=owner,
        actor_user_id=current_user.id,
        expires_in_days=payload.expires_in_days if payload else None,
    )
    await audit_service.log_event(
        db,
        action="API_KEY_REGENERATED",
        user_id=current_user.id,
        user_name=current_user.name,
        user_role=current_user.role,
        resource=new_row.key_prefix,
        status="SUCCESS",
        ip_address=get_client_ip(request),
        details=f"Regenerated API key '{new_row.name}': revoked {old_row.key_prefix}, issued {new_row.key_prefix}",
        commit=True,
    )
    base = _serialize_key(new_row, owner_email=owner.email)
    return ApiKeyCreatedResponse(**base.model_dump(), plaintext_key=plaintext)


@integrations_router.get("/status", response_model=IntegrationStatusResponse)
async def integration_status(
    auth: Tuple[ApiKey, User] = Depends(require_api_key_scope("analytics:read")),
):
    key_row, _owner = auth
    return IntegrationStatusResponse(
        service="SENTINEL ID Integration API",
        status="AUTHENTICATED",
        key_id=key_row.id,
        key_prefix=key_row.key_prefix,
        scopes=[str(s) for s in (key_row.scopes or [])],
        rate_limit_per_minute=int(key_row.rate_limit_per_minute or 60),
        usage_count=int(key_row.usage_count or 0),
        expires_at=key_row.expires_at,
        disclosure=(
            "Foundation status probe authenticated via scoped X-API-Key. "
            "No unrestricted document or PII export is exposed by this endpoint."
        ),
    )

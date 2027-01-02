import hashlib
import hmac
import re
import secrets
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional, Tuple
from fastapi import HTTPException, status
from sqlalchemy import func as sa_func, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.config import settings
from app.core.rate_limiter import distributed_rate_limiter
from app.models.api_key import ApiKey
from app.models.customer_account import CustomerAccount, CustomerAccountStatus
from app.models.user import User, UserRole

API_KEY_PREFIX_TAG = "sid_live"
_API_KEY_FORMAT_RE = re.compile(r"^(sid_live_[0-9a-f]{12})_[A-Za-z0-9_-]{32,}$")
_MAX_ACTIVE_KEYS_PER_USER = 20
_VALID_EXPIRY_DAYS = (30, 90, 180, 365)

SCOPE_DEFINITIONS: Dict[str, Dict[str, object]] = {
    "analytics:read": {
        "label": "Analytics & Status Read",
        "description": "Read integration health status and non-PII service metadata.",
        "admin_only": False,
    },
    "cases:read": {
        "label": "Cases Read",
        "description": "Scoped permission reserved for reading authorized screening case metadata.",
        "admin_only": False,
    },
    "cases:write": {
        "label": "Cases Write",
        "description": "Scoped permission reserved for creating or updating screening cases.",
        "admin_only": False,
    },
    "documents:read": {
        "label": "Documents Metadata Read",
        "description": "Scoped permission reserved for reading document metadata (no unrestricted file export).",
        "admin_only": False,
    },
    "verify:hash": {
        "label": "Hash Verification",
        "description": "Scoped permission reserved for SHA-256 lookup against the internal hash ledger.",
        "admin_only": False,
    },
    "audit:read": {
        "label": "Audit Log Read",
        "description": "Administrator-only permission reserved for HMAC-chained audit log inspection.",
        "admin_only": True,
    },
}


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def hash_api_key(raw_key: str) -> str:
    """Domain-separated keyed HMAC-SHA256 digest. Plaintext is never persisted."""
    secret = settings.SECRET_KEY.encode("utf-8")
    payload = f"sentinel-api-key-v1:{raw_key}".encode("utf-8")
    return hmac.new(secret, payload, hashlib.sha256).hexdigest()


def mask_api_key(key_prefix: str) -> str:
    return f"{key_prefix}_••••••••••••"


def compute_effective_status(key_row: ApiKey, now: Optional[datetime] = None) -> str:
    if key_row.status == "REVOKED":
        return "REVOKED"
    ref = now or datetime.now(timezone.utc)
    if _as_utc(key_row.expires_at) <= ref:
        return "EXPIRED"
    return "ACTIVE"


def list_scopes_for_role(role: str) -> List[Dict[str, object]]:
    is_admin = role == UserRole.ADMINISTRATOR.value
    result: List[Dict[str, object]] = []
    for scope_id, meta in SCOPE_DEFINITIONS.items():
        admin_only = bool(meta["admin_only"])
        result.append(
            {
                "scope": scope_id,
                "label": str(meta["label"]),
                "description": str(meta["description"]),
                "admin_only": admin_only,
                "selectable": is_admin or not admin_only,
            }
        )
    return result


def validate_scopes(scopes: List[str], user_role: str) -> List[str]:
    if not scopes:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Select at least one API key scope.",
        )
    deduped: List[str] = []
    for raw in scopes:
        scope = str(raw or "").strip()
        if not scope:
            continue
        if scope not in SCOPE_DEFINITIONS:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Unsupported API key scope: {scope}",
            )
        if bool(SCOPE_DEFINITIONS[scope]["admin_only"]) and user_role != UserRole.ADMINISTRATOR.value:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Scope '{scope}' requires ADMINISTRATOR privileges.",
            )
        if scope not in deduped:
            deduped.append(scope)
    if not deduped:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Select at least one valid API key scope.",
        )
    return deduped


def validate_expiry_days(expires_in_days: int) -> int:
    if expires_in_days not in _VALID_EXPIRY_DAYS:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"expires_in_days must be one of {list(_VALID_EXPIRY_DAYS)}.",
        )
    return expires_in_days


def _generate_key_pair() -> Tuple[str, str, str]:
    prefix = f"{API_KEY_PREFIX_TAG}_{secrets.token_hex(6)}"
    secret_part = secrets.token_urlsafe(32)
    plaintext = f"{prefix}_{secret_part}"
    digest = hash_api_key(plaintext)
    return prefix, plaintext, digest


async def create_api_key(
    db: AsyncSession,
    owner: User,
    name: str,
    scopes: List[str],
    expires_in_days: int,
    rate_limit_per_minute: int,
    commit: bool = True,
) -> Tuple[ApiKey, str]:
    clean_name = name.strip()
    if len(clean_name) < 2 or len(clean_name) > 100:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="API key name must be between 2 and 100 characters.",
        )
    validated_scopes = validate_scopes(scopes, owner.role)
    valid_days = validate_expiry_days(expires_in_days)
    if rate_limit_per_minute < 1 or rate_limit_per_minute > 600:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="rate_limit_per_minute must be between 1 and 600.",
        )

    now = datetime.now(timezone.utc)
    if owner.role != UserRole.ADMINISTRATOR.value:
        active_count = (
            await db.execute(
                select(sa_func.count(ApiKey.id)).where(
                    ApiKey.owner_user_id == owner.id,
                    ApiKey.status == "ACTIVE",
                    ApiKey.expires_at > now,
                )
            )
        ).scalar() or 0
        if int(active_count) >= _MAX_ACTIVE_KEYS_PER_USER:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Maximum of {_MAX_ACTIVE_KEYS_PER_USER} active API keys reached. Revoke an unused key first.",
            )

    key_prefix, plaintext, key_hash = _generate_key_pair()
    row = ApiKey(
        owner_user_id=owner.id,
        name=clean_name,
        key_prefix=key_prefix,
        key_hash=key_hash,
        scopes=validated_scopes,
        status="ACTIVE",
        rate_limit_per_minute=rate_limit_per_minute,
        expires_at=now + timedelta(days=valid_days),
        usage_count=0,
        created_at=now,
    )
    db.add(row)
    if commit:
        await db.commit()
        await db.refresh(row)
    else:
        await db.flush()
    return row, plaintext


async def revoke_api_key(
    db: AsyncSession,
    key_row: ApiKey,
    actor_user_id: str,
    commit: bool = True,
) -> ApiKey:
    if key_row.status == "REVOKED":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="API key is already revoked.",
        )
    key_row.status = "REVOKED"
    key_row.revoked_at = datetime.now(timezone.utc)
    key_row.revoked_by = actor_user_id
    if commit:
        await db.commit()
        await db.refresh(key_row)
    else:
        await db.flush()
    return key_row


async def regenerate_api_key(
    db: AsyncSession,
    old_key: ApiKey,
    owner: User,
    actor_user_id: str,
    expires_in_days: Optional[int] = None,
) -> Tuple[ApiKey, str]:
    now = datetime.now(timezone.utc)
    if old_key.status == "REVOKED" or _as_utc(old_key.expires_at) <= now:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only active, unexpired API keys can be regenerated. Create a new key instead.",
        )
    if expires_in_days is not None:
        days = validate_expiry_days(expires_in_days)
    else:
        span_days = max(1, round((_as_utc(old_key.expires_at) - _as_utc(old_key.created_at)).total_seconds() / 86400))
        # Snap to nearest supported TTL bucket so regenerated keys stay policy-compliant.
        days = min(_VALID_EXPIRY_DAYS, key=lambda bucket: abs(bucket - span_days))

    validated_scopes = validate_scopes(list(old_key.scopes or []), owner.role)
    if old_key.status != "REVOKED":
        old_key.status = "REVOKED"
        old_key.revoked_at = now
        old_key.revoked_by = actor_user_id

    key_prefix, plaintext, key_hash = _generate_key_pair()
    new_row = ApiKey(
        owner_user_id=owner.id,
        name=old_key.name,
        key_prefix=key_prefix,
        key_hash=key_hash,
        scopes=validated_scopes,
        status="ACTIVE",
        rate_limit_per_minute=old_key.rate_limit_per_minute,
        expires_at=now + timedelta(days=days),
        usage_count=0,
        created_at=now,
    )
    db.add(new_row)
    await db.commit()
    await db.refresh(new_row)
    return new_row, plaintext


async def verify_api_key(
    db: AsyncSession,
    raw_key: Optional[str],
    required_scope: Optional[str] = None,
    client_ip: Optional[str] = None,
) -> Tuple[ApiKey, User]:
    if not raw_key or not raw_key.strip():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing X-API-Key header.",
        )
    candidate = raw_key.strip()
    match = _API_KEY_FORMAT_RE.match(candidate)
    if not match:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid API key.",
        )
    key_prefix = match.group(1)
    row = (
        await db.execute(select(ApiKey).where(ApiKey.key_prefix == key_prefix))
    ).scalars().first()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid API key.",
        )

    expected_hash = hash_api_key(candidate)
    if not hmac.compare_digest(row.key_hash, expected_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid API key.",
        )

    if row.status == "REVOKED":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="API key has been revoked.",
        )

    now = datetime.now(timezone.utc)
    if _as_utc(row.expires_at) <= now:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="API key has expired.",
        )

    owner = (
        await db.execute(select(User).where(User.id == row.owner_user_id))
    ).scalars().first()
    if owner is None or not owner.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="API key owner account is inactive.",
        )

    if owner.role == UserRole.CUSTOMER.value:
        cust = (
            await db.execute(select(CustomerAccount).where(CustomerAccount.user_id == owner.id))
        ).scalars().first()
        if cust is not None and cust.account_status == CustomerAccountStatus.SUSPENDED.value:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="API key owner account is suspended.",
            )

    scopes = [str(s) for s in (row.scopes or [])]
    if required_scope and required_scope not in scopes:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"API key lacks required scope '{required_scope}'.",
        )

    allowed, _remaining, reset_seconds, _backend, unavailable = (
        await distributed_rate_limiter.check_async(
            f"apikey:{row.id}",
            limit=max(1, int(row.rate_limit_per_minute or 60)),
            window_seconds=60.0,
        )
    )
    if unavailable:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Rate limiting service temporarily unavailable.",
        )
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="API key rate limit exceeded.",
            headers={"Retry-After": str(max(1, int(reset_seconds) + 1))},
        )

    row.usage_count = int(row.usage_count or 0) + 1
    row.last_used_at = now
    row.last_used_ip = (client_ip or "")[:64] or None
    await db.commit()
    return row, owner

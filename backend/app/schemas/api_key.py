from datetime import datetime
from typing import List, Optional
from pydantic import BaseModel, Field


class ApiKeyScopeInfo(BaseModel):
    scope: str
    label: str
    description: str
    admin_only: bool
    selectable: bool


class ApiKeyScopesResponse(BaseModel):
    scopes: List[ApiKeyScopeInfo]
    valid_expiry_days: List[int] = Field(default_factory=lambda: [30, 90, 180, 365])


class ApiKeyCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=100)
    scopes: List[str] = Field(..., min_length=1)
    expires_in_days: int = Field(default=90, ge=30, le=365)
    rate_limit_per_minute: int = Field(default=60, ge=1, le=600)


class ApiKeyRegenerateRequest(BaseModel):
    expires_in_days: Optional[int] = Field(default=None, ge=30, le=365)


class ApiKeyResponse(BaseModel):
    id: str
    owner_user_id: str
    owner_email: Optional[str] = None
    name: str
    key_prefix: str
    masked_key: str
    scopes: List[str]
    status: str
    effective_status: str
    rate_limit_per_minute: int
    expires_at: datetime
    last_used_at: Optional[datetime] = None
    usage_count: int
    revoked_at: Optional[datetime] = None
    created_at: datetime


class ApiKeyCreatedResponse(ApiKeyResponse):
    plaintext_key: str
    warning: str = (
        "Copy this API key now. For security reasons it is stored only as a keyed HMAC-SHA256 "
        "digest and will never be shown again."
    )


class IntegrationStatusResponse(BaseModel):
    service: str
    status: str
    key_id: str
    key_prefix: str
    scopes: List[str]
    rate_limit_per_minute: int
    usage_count: int
    expires_at: datetime
    disclosure: str

from datetime import datetime
from typing import Optional
from pydantic import BaseModel, ConfigDict, EmailStr, field_validator
from app.core.security import validate_password_strength
from app.models.user import UserRole


class UserBase(BaseModel):
    name: str
    email: EmailStr
    role: str = UserRole.VERIFICATION_OFFICER.value

    @field_validator("role")
    @classmethod
    def validate_role(cls, v: str) -> str:
        allowed = {r.value for r in UserRole}
        if v not in allowed:
            raise ValueError(f"Role must be one of {sorted(allowed)}")
        return v


class UserCreate(UserBase):
    password: str

    @field_validator("password")
    @classmethod
    def check_password(cls, v: str) -> str:
        ok, err = validate_password_strength(v)
        if not ok:
            raise ValueError(err)
        return v


class UserLogin(BaseModel):
    email: EmailStr
    password: str
    totp_code: Optional[str] = None


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: dict


class TokenPayload(BaseModel):
    sub: Optional[str] = None
    role: Optional[str] = None
    exp: Optional[int] = None
    jti: Optional[str] = None
    ver: Optional[int] = None


class UserResponse(UserBase):
    id: str
    is_active: bool = True
    mfa_enabled: bool = False
    must_change_password: bool = False
    created_at: datetime
    last_login: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


class PasswordChangeRequest(BaseModel):
    current_password: str
    new_password: str

    @field_validator("new_password")
    @classmethod
    def check_new_password(cls, v: str) -> str:
        ok, err = validate_password_strength(v)
        if not ok:
            raise ValueError(err)
        return v


class MFACodeVerify(BaseModel):
    code: str


class MFADisableRequest(BaseModel):
    password: str
    code: str

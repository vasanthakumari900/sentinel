from datetime import datetime
from typing import Optional
from pydantic import BaseModel, ConfigDict, EmailStr, field_validator, model_validator
from app.core.security import validate_password_strength
from app.models.user import UserRole


class UserBase(BaseModel):
    name: str
    email: EmailStr
    role: str = UserRole.VERIFICATION_OFFICER.value

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email(cls, v: object) -> object:
        if isinstance(v, str):
            return v.strip().lower()
        return v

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


class CustomerSignupRequest(BaseModel):
    """Public customer self-registration schema (forbids role/privilege fields)."""

    model_config = ConfigDict(extra="forbid")

    full_name: str
    email: EmailStr
    password: str
    confirm_password: str

    @field_validator("full_name")
    @classmethod
    def validate_full_name(cls, v: str) -> str:
        cleaned = " ".join(str(v or "").strip().split())
        if len(cleaned) < 2 or len(cleaned) > 100:
            raise ValueError("Full name must be between 2 and 100 characters.")
        return cleaned

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email(cls, v: object) -> object:
        if isinstance(v, str):
            return v.strip().lower()
        return v

    @field_validator("password")
    @classmethod
    def check_password(cls, v: str) -> str:
        ok, err = validate_password_strength(v)
        if not ok:
            raise ValueError(err)
        return v

    @model_validator(mode="after")
    def passwords_match(self) -> "CustomerSignupRequest":
        if self.password != self.confirm_password:
            raise ValueError("Passwords do not match.")
        return self


class CustomerSignupResponse(BaseModel):
    """Non-authenticated registration confirmation (no OTP sent, no session issued)."""

    status: str = "REGISTERED"
    email_verified: bool = False
    account_status: str = "ACTIVE"
    message: str = (
        "Registration successful. Please log in using your registered email address and password."
    )


class ForgotPasswordRequest(BaseModel):
    email: EmailStr

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email(cls, v: object) -> object:
        if isinstance(v, str):
            return v.strip().lower()
        return v


class ResetPasswordRequest(BaseModel):
    token: str
    new_password: str
    confirm_password: str

    @field_validator("token")
    @classmethod
    def validate_token(cls, v: str) -> str:
        cleaned = str(v or "").strip()
        if len(cleaned) < 20:
            raise ValueError("Invalid password reset token.")
        return cleaned

    @field_validator("new_password")
    @classmethod
    def check_password(cls, v: str) -> str:
        ok, err = validate_password_strength(v)
        if not ok:
            raise ValueError(err)
        return v

    @model_validator(mode="after")
    def passwords_match(self) -> "ResetPasswordRequest":
        if self.new_password != self.confirm_password:
            raise ValueError("Passwords do not match.")
        return self


class UserLogin(BaseModel):
    email: EmailStr
    password: str
    totp_code: Optional[str] = None

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email(cls, v: object) -> object:
        if isinstance(v, str):
            return v.strip().lower()
        return v


class LoginChallengeResponse(BaseModel):
    status: str  # OTP_REQUIRED | MFA_REQUIRED
    challenge_id: str
    challenge_token: str
    masked_email: str
    expires_in_seconds: int
    resend_cooldown_seconds: int = 0
    mfa_required: bool = False
    message: str


class VerifyEmailOtpRequest(BaseModel):
    challenge_id: str
    challenge_token: str
    otp_code: str
    totp_code: Optional[str] = None

    @field_validator("otp_code")
    @classmethod
    def validate_otp_format(cls, v: str) -> str:
        cleaned = v.strip()
        if len(cleaned) != 6 or not cleaned.isdigit():
            raise ValueError("Verification code must be exactly 6 numeric digits.")
        return cleaned


class ResendEmailOtpRequest(BaseModel):
    challenge_id: str
    challenge_token: str


class VerifyMfaChallengeRequest(BaseModel):
    challenge_id: str
    challenge_token: str
    totp_code: str

    @field_validator("totp_code")
    @classmethod
    def validate_totp_format(cls, v: str) -> str:
        cleaned = v.strip()
        if len(cleaned) != 6 or not cleaned.isdigit():
            raise ValueError("Authenticator code must be exactly 6 numeric digits.")
        return cleaned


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
    email: str  # Preserve stored legacy/internal addresses (e.g., .local) without 500 on response serialization
    is_active: bool = True
    mfa_enabled: bool = False
    must_change_password: bool = False
    email_verified: Optional[bool] = None
    account_status: Optional[str] = None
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

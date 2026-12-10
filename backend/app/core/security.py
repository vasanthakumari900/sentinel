import base64
import hashlib
import hmac
import re
import secrets
import struct
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Optional, Tuple, Union
import bcrypt
import jwt
from jwt import InvalidTokenError
from fastapi import HTTPException, status
from app.core.config import settings

# Common weak passwords rejected regardless of character substitutions
_COMMON_WEAK_PASSWORDS = {
    "password1234",
    "password123!",
    "sentineladmin@2026",
    "investigator@2026",
    "officer@2026",
    "admin1234567",
    "qwertyuiop12",
    "123456789012",
}


def validate_password_strength(password: str) -> Tuple[bool, str]:
    """Enforces NIST SP 800-63-4 / OWASP ASVS L2 memorized-secret rules."""
    if not password or len(password) < 12:
        return False, "Password must be at least 12 characters long."
    if len(password.encode("utf-8")) > 72:
        return False, "Password must not exceed 72 bytes."
    normalized = re.sub(r"\s+", "", password).lower()
    if normalized in _COMMON_WEAK_PASSWORDS:
        return False, "Password is too common or compromised. Choose a unique passphrase."

    has_upper = any(c.isupper() for c in password)
    has_lower = any(c.islower() for c in password)
    has_digit = any(c.isdigit() for c in password)
    has_symbol = any(not c.isalnum() for c in password)
    classes = sum([has_upper, has_lower, has_digit, has_symbol])
    if len(password) < 16 and classes < 3:
        return False, "Passwords under 16 characters must include at least 3 of: uppercase, lowercase, digit, symbol."
    return True, ""


def verify_password(plain_password: str, hashed_password: str) -> bool:
    if not plain_password or not hashed_password:
        return False
    plain_bytes = plain_password.encode("utf-8")
    if len(plain_bytes) > 72:
        return False
    try:
        return bcrypt.checkpw(plain_bytes, hashed_password.encode("utf-8"))
    except ValueError:
        return False


def get_password_hash(password: str) -> str:
    pw_bytes = password.encode("utf-8")
    if len(pw_bytes) > 72:
        raise ValueError("Password exceeds bcrypt 72-byte limit.")
    salt = bcrypt.gensalt(rounds=12)
    return bcrypt.hashpw(pw_bytes, salt).decode("utf-8")


def _build_token(payload_extra: dict, expires_delta: timedelta) -> str:
    now = datetime.now(timezone.utc)
    to_encode = {
        "iat": int(now.timestamp()),
        "exp": int((now + expires_delta).timestamp()),
        "iss": settings.TOKEN_ISSUER,
        "aud": settings.TOKEN_AUDIENCE,
        "jti": uuid.uuid4().hex,
        **payload_extra,
    }
    return jwt.encode(to_encode, settings.resolved_secret_key, algorithm=settings.ALGORITHM)


def create_access_token(
    subject: Union[str, Any],
    role: str,
    token_version: int = 1,
    expires_delta: Optional[timedelta] = None,
) -> str:
    delta = expires_delta or timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    return _build_token(
        {
            "sub": str(subject),
            "role": role,
            "ver": int(token_version),
            "type": "access",
        },
        delta,
    )


def create_refresh_token(
    subject: Union[str, Any],
    token_version: int = 1,
    expires_delta: Optional[timedelta] = None,
) -> str:
    delta = expires_delta or timedelta(minutes=settings.REFRESH_TOKEN_EXPIRE_MINUTES)
    return _build_token(
        {
            "sub": str(subject),
            "ver": int(token_version),
            "type": "refresh",
        },
        delta,
    )


def decode_token(token: str, expected_type: str = "access") -> dict:
    credentials_exc = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(
            token,
            settings.resolved_secret_key,
            algorithms=[settings.ALGORITHM],
            audience=settings.TOKEN_AUDIENCE,
            issuer=settings.TOKEN_ISSUER,
            options={"require": ["exp", "sub", "iat", "jti", "iss", "aud"]},
        )
    except InvalidTokenError:
        raise credentials_exc

    if payload.get("type") != expected_type or payload.get("ver") is None:
        raise credentials_exc
    return payload


# ---------------------------------------------------------------------------
# RFC 6238 TOTP (AAL2 Multi-Factor Authentication)
# ---------------------------------------------------------------------------

def generate_totp_secret() -> str:
    """Generates a 160-bit Base32-encoded TOTP secret."""
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")


def get_totp_uri(secret: str, account_email: str, issuer: str = "SENTINEL ID") -> str:
    from urllib.parse import quote
    label = quote(f"{issuer}:{account_email}")
    return f"otpauth://totp/{label}?secret={secret}&issuer={quote(issuer)}&algorithm=SHA1&digits=6&period=30"


def _totp_at(secret: str, counter: int) -> str:
    padded = secret.upper() + "=" * ((8 - len(secret) % 8) % 8)
    key = base64.b32decode(padded, casefold=True)
    msg = struct.pack(">Q", counter)
    digest = hmac.new(key, msg, hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code_int = struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF
    return str(code_int % 1_000_000).zfill(6)


def verify_totp_code(secret: str, code: str, window: int = 1) -> bool:
    if not secret or not code:
        return False
    clean_code = re.sub(r"\s+", "", code)
    if not re.fullmatch(r"\d{6}", clean_code):
        return False
    current_step = int(time.time()) // 30
    for offset in range(-window, window + 1):
        expected = _totp_at(secret, current_step + offset)
        if hmac.compare_digest(expected, clean_code):
            return True
    return False

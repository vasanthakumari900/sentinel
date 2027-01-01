import re
from typing import Any, Optional

# Key-value secret & PII patterns (high-precision: preserves UUIDs, CAS-* IDs, key_ids, timestamps)
_KV_SECRET_RE = re.compile(
    r"(?i)(?:[\"'])?\b(password|passwd|pwd|current_password|new_password|smtp_password|secret|totp_secret|"
    r"manual_key|otpauth_uri|otp|otp_code|email_otp|verification_code|challenge_token|otp_verifier|pre_auth_token|"
    r"token|access_token|refresh_token|csrf_token|api_key|apikey|"
    r"private_key|data_encryption_key|secret_key|encryption_key|audit_hmac_key|"
    r"redis_password|postgres_password|blockchain_private_key|authorization|cookie|set-cookie)"
    r"(?:[\"'])?(\s*[:=]\s*)"
    r"(?:\"((?:\\.|[^\"\\])*)\"|'((?:\\.|[^'\\])*)'|([^\s,;}\]]+))"
)

_KV_PII_RE = re.compile(
    r"(?i)(?:[\"'])?\b(aadhaar(?:_number|_no)?|uidai|pan(?:_number|_no)?|passport(?:_number|_no)?|"
    r"driving_licen[cs]e|dl_number|phone(?:_number|_no)?|mobile(?:_number|_no)?|email|"
    r"identity_number|id_number|document_number|ssn)"
    r"(?:[\"'])?(\s*[:=]\s*)"
    r"(?:\"([^\"]*)\"|'([^']*)'|([^\s,;}\]]+))"
)

_BEARER_RE = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9\-._~+/]+=*")
_API_KEY_RE = re.compile(r"\bsid_live_[0-9a-fA-F]{12}_[A-Za-z0-9_-]{12,}\b|\bsid_live_[A-Za-z0-9_-]{24,}\b")
_JWT_RE = re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b")
_OTPAUTH_RE = re.compile(r"(?i)otpauth://[^\s\"']+")
_DB_CRED_URI_RE = re.compile(
    r"(?i)\b([a-z][a-z0-9+.-]*://[^:/\s@]*:)([^@/\s]+)(@)"
)

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
# Indian Aadhaar numbers start with digits 2-9 and have 12 digits (optional spaces/hyphens)
_AADHAAR_RE = re.compile(r"(?<![A-Za-z0-9_-])[2-9]\d{3}(?:[\s-]?\d{4}){2}(?![A-Za-z0-9_-])")
# Indian PAN: 5 uppercase letters + 4 digits + 1 uppercase letter
_PAN_RE = re.compile(r"(?<![A-Za-z0-9])[A-Z]{5}[0-9]{4}[A-Z](?![A-Za-z0-9])")
# Labeled identity numbers (avoids case_id / document_id / user_id / key_id / correlation_id)
_LABELED_ID_RE = re.compile(
    r"(?i)\b((?:passport|driving\s+licen[cs]e|dl|identity|voter\s*id|epic|national\s*id)"
    r"(?:\s*(?:no|number|#))?)"
    r"(\s*[:=#-]?\s*)(?!CAS-|REDACTED)(?=[A-Z0-9/-]*\d)([A-Z0-9][A-Z0-9/-]{4,20})\b"
)
# Standalone passport number (1 uppercase letter followed by 7 digits, not inside UUID/hex)
_PASSPORT_RE = re.compile(r"(?<![A-Za-z0-9-])[A-Z][0-9]{7}(?![A-Za-z0-9-])")
# ICAO MRZ line markers
_MRZ_RE = re.compile(r"(?<![A-Za-z0-9])[PIACV][<A-Z][A-Z0-9<]{25,}")
# Phone numbers (E.164/international, Indian 10-digit mobile, formatted xxx-xxx-xxxx / (xxx) xxx-xxxx)
_INTL_PHONE_RE = re.compile(
    r"(?<![A-Za-z0-9.-])\+\d{1,3}[\s.-]?(?:\(?\d{1,5}\)?[\s.-]?){2,4}\d{2,5}(?![A-Za-z0-9.-])"
)
_FORMATTED_PHONE_RE = re.compile(
    r"(?<![A-Za-z0-9.-])(?:\(\d{3}\)[\s.-]?\d{3}[\s.-]?\d{4}|\d{3}[\s.-]\d{3}[\s.-]\d{4})(?![A-Za-z0-9.-])"
)
_INDIAN_MOBILE_RE = re.compile(r"(?<![A-Za-z0-9.-])[6-9]\d{9}(?![A-Za-z0-9.-])")


def _mask_kv_secret(match: re.Match) -> str:
    raw = match.group(0)
    key, sep = match.group(1), match.group(2)
    is_json_quoted = raw.startswith('"')
    key_out = f'"{key}"' if is_json_quoted else (f"'{key}'" if raw.startswith("'") else key)
    val_out = '"[REDACTED_SECRET]"' if match.group(3) is not None else ("[REDACTED_SECRET]" if match.group(4) is None else "'[REDACTED_SECRET]'")
    return f"{key_out}{sep}{val_out}"


def _mask_kv_pii(match: re.Match) -> str:
    raw = match.group(0)
    key, sep = match.group(1), match.group(2)
    lower = key.lower()
    if "aadhaar" in lower or "uid" in lower:
        tag = "[REDACTED_AADHAAR]"
    elif "pan" in lower:
        tag = "[REDACTED_PAN]"
    elif "phone" in lower or "mobile" in lower:
        tag = "[REDACTED_PHONE]"
    elif "email" in lower:
        tag = "[REDACTED_EMAIL]"
    else:
        tag = "[REDACTED_ID_NUMBER]"
    is_json_quoted = raw.startswith('"')
    key_out = f'"{key}"' if is_json_quoted else (f"'{key}'" if raw.startswith("'") else key)
    val_out = f'"{tag}"' if match.group(3) is not None else (tag if match.group(4) is None else f"'{tag}'")
    return f"{key_out}{sep}{val_out}"


def redact_pii(value: Optional[str]) -> Optional[str]:
    """Redacts credentials, tokens, emails, phones, Aadhaar, PAN, passport, and ID numbers."""
    if value is None:
        return None
    text = str(value)
    if not text:
        return text

    text = _DB_CRED_URI_RE.sub(r"\1[REDACTED_PASSWORD]\3", text)
    text = _OTPAUTH_RE.sub("[REDACTED_OTPAUTH_URI]", text)
    text = _BEARER_RE.sub("Bearer [REDACTED_TOKEN]", text)
    text = _API_KEY_RE.sub("[REDACTED_API_KEY]", text)
    text = _JWT_RE.sub("[REDACTED_JWT]", text)
    text = _KV_SECRET_RE.sub(_mask_kv_secret, text)
    text = _KV_PII_RE.sub(_mask_kv_pii, text)
    text = _EMAIL_RE.sub("[REDACTED_EMAIL]", text)
    text = _MRZ_RE.sub("[REDACTED_MRZ]", text)
    text = _AADHAAR_RE.sub("[REDACTED_AADHAAR]", text)
    text = _PAN_RE.sub("[REDACTED_PAN]", text)
    text = _LABELED_ID_RE.sub(lambda m: f"{m.group(1)}{m.group(2)}[REDACTED_ID_NUMBER]", text)
    text = _PASSPORT_RE.sub("[REDACTED_ID_NUMBER]", text)
    text = _INTL_PHONE_RE.sub("[REDACTED_PHONE]", text)
    text = _FORMATTED_PHONE_RE.sub("[REDACTED_PHONE]", text)
    text = _INDIAN_MOBILE_RE.sub("[REDACTED_PHONE]", text)
    return text


def sanitize_control_chars(value: Optional[str], max_len: Optional[int] = None) -> Optional[str]:
    if value is None:
        return None
    cleaned = re.sub(r"[\r\n\x00-\x1f\x7f]+", " ", str(value)).strip()
    return cleaned[:max_len] if max_len is not None else cleaned


def sanitize_audit_text(value: Optional[str], max_len: int = 1000) -> Optional[str]:
    if value is None:
        return None
    redacted = redact_pii(str(value))
    return sanitize_control_chars(redacted, max_len=max_len)


def sanitize_log_value(value: Any, max_len: int = 2000) -> str:
    redacted = redact_pii(str(value if value is not None else "")) or ""
    return (sanitize_control_chars(redacted, max_len=max_len) or "")


def sanitize_exception_message(exc: BaseException, max_len: int = 400) -> str:
    exc_type = type(exc).__name__
    msg = sanitize_log_value(str(exc), max_len=max_len)
    return f"{exc_type}: {msg}" if msg else exc_type

import os
import json
import re
import secrets
import base64
from typing import Any, Dict, List, Optional
from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings

_KEY_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,32}$")


class Settings(BaseSettings):
    PROJECT_NAME: str = "SENTINEL ID"
    TAGLINE: str = "Intelligence for a Safer Tomorrow"
    VERSION: str = "1.1.0"
    API_V1_STR: str = "/api/v1"
    ENVIRONMENT: str = "development"  # development | test | production

    # Security & JWT
    SECRET_KEY: Optional[str] = None
    DATA_ENCRYPTION_KEY: Optional[str] = None
    ENCRYPTION_ACTIVE_KEY_ID: str = "k1"
    DATA_ENCRYPTION_KEYS_JSON: Optional[str] = None
    AUDIT_HMAC_KEY: Optional[str] = None
    AUDIT_HMAC_PREVIOUS_KEYS_JSON: Optional[str] = None
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 15
    REFRESH_TOKEN_EXPIRE_MINUTES: int = 60 * 8
    TOKEN_ISSUER: str = "sentinel-id"
    TOKEN_AUDIENCE: str = "sentinel-id-api"

    # Document Retention & Secure Deletion Policies
    EVIDENCE_RETENTION_DAYS: int = 90
    REPORT_RETENTION_DAYS: int = 30
    RETENTION_JOB_ENABLED: bool = True
    RETENTION_JOB_INTERVAL_SECONDS: int = 3600
    RETENTION_LOCK_LEASE_SECONDS: int = 300
    RETENTION_RETRY_DELAY_SECONDS: int = 60
    SECURE_DELETE_PASSES: int = 1

    # Authentication & Registration Policy
    ALLOW_PUBLIC_REGISTRATION: bool = False
    LOGIN_MAX_ATTEMPTS: int = 5
    LOGIN_LOCKOUT_MINUTES: int = 15
    EXPOSE_API_DOCS: Optional[bool] = None
    COOKIE_SECURE: Optional[bool] = None
    TRUSTED_PROXY_IPS: List[str] = ["127.0.0.1", "::1"]

    # Base directory (always resolves to backend/)
    BASE_DIR: str = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

    # Database
    DATABASE_URL: str = (
        f"sqlite+aiosqlite:///"
        f"{os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), 'sentinel.db').replace(os.sep, '/')}"
    )

    # Storage & Upload Limits
    STORAGE_DIR: str = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "storage", "evidence")
    DERIVED_DIR: str = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "storage", "derived")
    REPORTS_DIR: str = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "storage", "reports")
    MODELS_DIR: str = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "models")
    MAX_UPLOAD_SIZE_MB: int = 15
    MAX_IMAGE_PIXELS: int = 25_000_000
    MAX_IMAGE_DIMENSION: int = 8000
    ALLOWED_EXTENSIONS: List[str] = [".jpg", ".jpeg", ".png", ".webp", ".pdf"]

    # Blockchain / Integrity
    BLOCKCHAIN_RPC_URL: Optional[str] = None
    BLOCKCHAIN_CONTRACT_ADDRESS: Optional[str] = None
    BLOCKCHAIN_PRIVATE_KEY: Optional[str] = None

    # Distributed Rate Limiting (Redis-backed when configured; bounded in-memory fallback otherwise)
    REDIS_URL: Optional[str] = None
    RATE_LIMIT_BACKEND: str = "auto"  # auto | redis | memory
    RATE_LIMIT_FAIL_CLOSED: bool = False
    RATE_LIMIT_REDIS_KEY_PREFIX: str = "sentinel:rl"
    RATE_LIMIT_REDIS_TIMEOUT_SECONDS: float = 1.5
    READINESS_REQUIRE_REDIS: bool = False

    # OCR & AI
    TESSERACT_CMD: Optional[str] = None
    USE_EASYOCR: bool = True
    EASYOCR_MODEL_DIR: Optional[str] = None
    EASYOCR_DOWNLOAD_ENABLED: Optional[bool] = None

    # Risk & Forensic Thresholds
    FACE_SIMILARITY_THRESHOLD: float = 0.60
    ELA_ANOMALY_THRESHOLD: float = 18.0
    NOISE_ANOMALY_THRESHOLD: float = 22.0

    # Strict CORS Origin Allowlist (JSON array or comma-separated; never wildcard '*')
    BACKEND_CORS_ORIGINS: List[str] = ["http://localhost:3000", "http://127.0.0.1:3000"]

    model_config = {
        "case_sensitive": True,
        "env_file": ".env",
        "extra": "ignore",
    }

    @field_validator("BACKEND_CORS_ORIGINS", mode="before")
    @classmethod
    def _parse_cors_origins(cls, v: Any) -> Any:
        if isinstance(v, str):
            raw = v.strip()
            if not raw:
                return []
            if raw.startswith("["):
                return json.loads(raw)
            return [item.strip() for item in raw.split(",") if item.strip()]
        return v

    @field_validator("COOKIE_SECURE", mode="before")
    @classmethod
    def _cookie_secure_before(cls, v: Any) -> Any:
        # docker-compose substitutes an empty string when the variable is unset.
        # Treat that as "not set" so the model_validator default applies.
        if v == "" or v is None:
            return None
        return v

    @staticmethod
    def _load_or_create_dev_key(filepath: str, byte_length: int = 32, as_base64: bool = False) -> str:
        """Loads or creates a local gitignored key file for non-production development only."""
        if os.path.exists(filepath):
            with open(filepath, "r", encoding="utf-8") as f:
                existing = f.read().strip()
                if len(existing) >= 32:
                    return existing
        raw = secrets.token_bytes(byte_length)
        value = base64.urlsafe_b64encode(raw).decode("ascii") if as_base64 else raw.hex()
        with open(filepath, "w", encoding="utf-8") as f:
            f.write(value)
        try:
            os.chmod(filepath, 0o600)
        except OSError:
            pass
        return value

    @model_validator(mode="after")
    def validate_security_settings(self) -> "Settings":
        env = (self.ENVIRONMENT or "development").lower()
        self.ENVIRONMENT = env
        self.ENCRYPTION_ACTIVE_KEY_ID = (self.ENCRYPTION_ACTIVE_KEY_ID or "k1").strip()
        if not _KEY_ID_PATTERN.match(self.ENCRYPTION_ACTIVE_KEY_ID):
            raise ValueError("ENCRYPTION_ACTIVE_KEY_ID must match ^[A-Za-z0-9_-]{1,32}$.")

        # Reject wildcard CORS origins when credentials are allowed
        self.BACKEND_CORS_ORIGINS = [
            origin.strip().rstrip("/")
            for origin in self.BACKEND_CORS_ORIGINS
            if origin.strip() and origin.strip() != "*"
        ]

        rl_backend = (self.RATE_LIMIT_BACKEND or "auto").strip().lower()
        if rl_backend not in {"auto", "redis", "memory"}:
            raise ValueError("RATE_LIMIT_BACKEND must be one of: auto, redis, memory.")
        self.RATE_LIMIT_BACKEND = rl_backend
        if self.EASYOCR_DOWNLOAD_ENABLED is None:
            self.EASYOCR_DOWNLOAD_ENABLED = env != "production"

        if self.EXPOSE_API_DOCS is None:
            self.EXPOSE_API_DOCS = env != "production"
        # Treat empty string as unset so docker-compose can omit the variable
        # and let the environment-driven default apply.
        cookie_secure_raw = self.COOKIE_SECURE
        if cookie_secure_raw == "":
            cookie_secure_raw = None
        if cookie_secure_raw is None:
            self.COOKIE_SECURE = env == "production"

        parsed_keys = self._parse_keys_json(self.DATA_ENCRYPTION_KEYS_JSON)
        parsed_prev_hmac_keys = self._parse_hmac_previous_keys(self.AUDIT_HMAC_PREVIOUS_KEYS_JSON)

        if env == "production":
            if not self.SECRET_KEY or len(self.SECRET_KEY) < 32:
                raise ValueError("SECRET_KEY must be set via environment (>=32 chars) in production.")
            active_secret = self.DATA_ENCRYPTION_KEY or parsed_keys.get(self.ENCRYPTION_ACTIVE_KEY_ID)
            if not active_secret or len(active_secret) < 32:
                raise ValueError(
                    "DATA_ENCRYPTION_KEY (or DATA_ENCRYPTION_KEYS_JSON[ENCRYPTION_ACTIVE_KEY_ID]) "
                    "must be set via environment (>=32 chars) in production."
                )
            for kid, key_val in parsed_keys.items():
                if not key_val or len(key_val) < 32:
                    raise ValueError(f"Key '{kid}' in DATA_ENCRYPTION_KEYS_JSON must be at least 32 characters.")
            if not self.DATA_ENCRYPTION_KEY:
                self.DATA_ENCRYPTION_KEY = active_secret

            if not self.AUDIT_HMAC_KEY or len(self.AUDIT_HMAC_KEY) < 32:
                raise ValueError("AUDIT_HMAC_KEY must be set via environment (>=32 chars) in production.")
            if (
                self.AUDIT_HMAC_KEY == self.DATA_ENCRYPTION_KEY
                or self.AUDIT_HMAC_KEY in parsed_keys.values()
                or self.AUDIT_HMAC_KEY == self.SECRET_KEY
            ):
                raise ValueError(
                    "AUDIT_HMAC_KEY must be independent from DATA_ENCRYPTION_KEY and SECRET_KEY in production."
                )
            for prev_hk in parsed_prev_hmac_keys:
                if len(prev_hk) < 32:
                    raise ValueError("All entries in AUDIT_HMAC_PREVIOUS_KEYS_JSON must be at least 32 characters.")

            if self.ALLOW_PUBLIC_REGISTRATION:
                raise ValueError("ALLOW_PUBLIC_REGISTRATION cannot be enabled in production.")

            # Secure cookies are mandatory in production (HttpOnly + Secure + SameSite=lax).
            if not self.COOKIE_SECURE:
                raise ValueError(
                    "COOKIE_SECURE must be true in production. Set COOKIE_SECURE=true in the environment."
                )
        elif env == "test":
            if not self.SECRET_KEY:
                self.SECRET_KEY = secrets.token_hex(32)
            if not self.DATA_ENCRYPTION_KEY:
                self.DATA_ENCRYPTION_KEY = parsed_keys.get(
                    self.ENCRYPTION_ACTIVE_KEY_ID,
                    base64.urlsafe_b64encode(secrets.token_bytes(32)).decode("ascii"),
                )
            if not self.AUDIT_HMAC_KEY:
                self.AUDIT_HMAC_KEY = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode("ascii")
        else:
            if not self.SECRET_KEY:
                self.SECRET_KEY = self._load_or_create_dev_key(os.path.join(self.BASE_DIR, ".dev_secret"), 32, False)
            if not self.DATA_ENCRYPTION_KEY:
                self.DATA_ENCRYPTION_KEY = parsed_keys.get(self.ENCRYPTION_ACTIVE_KEY_ID) or self._load_or_create_dev_key(
                    os.path.join(self.BASE_DIR, ".dev_enc_key"), 32, True
                )
            if not self.AUDIT_HMAC_KEY:
                self.AUDIT_HMAC_KEY = self._load_or_create_dev_key(
                    os.path.join(self.BASE_DIR, ".dev_audit_hmac_key"), 32, True
                )
        return self

    @staticmethod
    def _parse_hmac_previous_keys(raw_json: Optional[str]) -> List[str]:
        if not raw_json or not raw_json.strip():
            return []
        data = json.loads(raw_json)
        values: List[str] = []
        if isinstance(data, list):
            for item in data:
                if isinstance(item, str) and item.strip():
                    values.append(item.strip())
                else:
                    raise ValueError("AUDIT_HMAC_PREVIOUS_KEYS_JSON list items must be non-empty strings.")
        elif isinstance(data, dict):
            for item in data.values():
                if isinstance(item, str) and item.strip():
                    values.append(item.strip())
                else:
                    raise ValueError("AUDIT_HMAC_PREVIOUS_KEYS_JSON mapping values must be non-empty strings.")
        else:
            raise ValueError("AUDIT_HMAC_PREVIOUS_KEYS_JSON must be a JSON array or object.")
        return values

    def resolved_audit_hmac_keys(self) -> List[str]:
        """Returns active AUDIT_HMAC_KEY first followed by optional prior audit keys for verification."""
        if not self.AUDIT_HMAC_KEY:
            raise RuntimeError("AUDIT_HMAC_KEY is not configured.")
        keys = [self.AUDIT_HMAC_KEY]
        for prev in self._parse_hmac_previous_keys(self.AUDIT_HMAC_PREVIOUS_KEYS_JSON):
            if prev not in keys:
                keys.append(prev)
        return keys

    @staticmethod
    def _parse_keys_json(raw_json: Optional[str]) -> Dict[str, str]:
        if not raw_json or not raw_json.strip():
            return {}
        data = json.loads(raw_json)
        if not isinstance(data, dict):
            raise ValueError("DATA_ENCRYPTION_KEYS_JSON must be a JSON object mapping key_id to secret material.")
        cleaned: Dict[str, str] = {}
        for kid, secret_val in data.items():
            kid_str = str(kid).strip()
            if not _KEY_ID_PATTERN.match(kid_str):
                raise ValueError(f"Invalid key identifier '{kid_str}' in DATA_ENCRYPTION_KEYS_JSON.")
            if not isinstance(secret_val, str) or not secret_val.strip():
                raise ValueError(f"Empty key material for key identifier '{kid_str}'.")
            cleaned[kid_str] = secret_val.strip()
        return cleaned

    def resolved_encryption_keyring(self) -> Dict[str, str]:
        """Resolves active + previous key material from environment settings without storing keys in code/DB."""
        keyring = self._parse_keys_json(self.DATA_ENCRYPTION_KEYS_JSON)
        active_id = (self.ENCRYPTION_ACTIVE_KEY_ID or "k1").strip()
        if not _KEY_ID_PATTERN.match(active_id):
            raise ValueError("ENCRYPTION_ACTIVE_KEY_ID must match ^[A-Za-z0-9_-]{1,32}$.")
        if self.DATA_ENCRYPTION_KEY and active_id not in keyring:
            keyring[active_id] = self.DATA_ENCRYPTION_KEY
        if active_id not in keyring:
            raise RuntimeError(f"Active encryption key ID '{active_id}' is not present in configured keyring.")
        return keyring

    @property
    def resolved_secret_key(self) -> str:
        if not self.SECRET_KEY:
            raise RuntimeError("SECRET_KEY is not configured.")
        return self.SECRET_KEY

    @property
    def resolved_encryption_key(self) -> str:
        keyring = self.resolved_encryption_keyring()
        active_id = (self.ENCRYPTION_ACTIVE_KEY_ID or "k1").strip()
        return keyring[active_id]


settings = Settings()

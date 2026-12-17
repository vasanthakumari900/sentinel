import os
import secrets
import sys
import pytest
from pydantic import ValidationError

# Force test environment before importing settings.
os.environ["ENVIRONMENT"] = "test"
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from app.core.config import Settings  # noqa: E402


def _base_env() -> dict:
    return {
        "ENVIRONMENT": "production",
        "SECRET_KEY": secrets.token_hex(32),
        "DATA_ENCRYPTION_KEY": secrets.token_hex(32),
        "AUDIT_HMAC_KEY": secrets.token_hex(32),
        "POSTGRES_USER": "sentinel_admin",
        "POSTGRES_PASSWORD": secrets.token_hex(16),
        "POSTGRES_DB": "sentinel_db",
    }


def test_cookie_secure_defaults_true_in_production():
    """In production, COOKIE_SECURE defaults to true when not explicitly set."""
    env = _base_env()
    env.pop("COOKIE_SECURE", None)
    s = Settings(**env)
    assert s.COOKIE_SECURE is True


def test_cookie_secure_explicit_false_rejected_in_production():
    """COOKIE_SECURE=false must be rejected in production."""
    env = _base_env()
    env["COOKIE_SECURE"] = "false"
    with pytest.raises(ValueError, match="COOKIE_SECURE must be true in production"):
        Settings(**env)


def test_cookie_secure_empty_string_defaults_true_in_production():
    """An empty COOKIE_SECURE (as passed by docker-compose when unset) defaults to true in production."""
    env = _base_env()
    env["COOKIE_SECURE"] = ""
    s = Settings(**env)
    assert s.COOKIE_SECURE is True


def test_cookie_secure_explicit_true_accepted_in_production():
    """COOKIE_SECURE=true is accepted in production."""
    env = _base_env()
    env["COOKIE_SECURE"] = "true"
    s = Settings(**env)
    assert s.COOKIE_SECURE is True


def test_cookie_secure_false_allowed_in_development():
    """COOKIE_SECURE=false is allowed in local development (HTTP-compatible)."""
    env = _base_env()
    env["ENVIRONMENT"] = "development"
    env["COOKIE_SECURE"] = "false"
    s = Settings(**env)
    assert s.COOKIE_SECURE is False


def test_cookie_secure_defaults_false_in_development():
    """In development, COOKIE_SECURE defaults to false when not set."""
    env = _base_env()
    env["ENVIRONMENT"] = "development"
    env.pop("COOKIE_SECURE", None)
    s = Settings(**env)
    assert s.COOKIE_SECURE is False


def test_cookie_secure_defaults_false_in_test():
    """In test, COOKIE_SECURE defaults to false."""
    env = _base_env()
    env["ENVIRONMENT"] = "test"
    env.pop("COOKIE_SECURE", None)
    s = Settings(**env)
    assert s.COOKIE_SECURE is False


def test_missing_secret_key_rejected_in_production():
    env = _base_env()
    env.pop("SECRET_KEY")
    with pytest.raises(ValueError, match="SECRET_KEY must be set via environment"):
        Settings(**env)


def test_weak_secret_key_rejected_in_production():
    env = _base_env()
    env["SECRET_KEY"] = "weak"
    with pytest.raises(ValueError, match="SECRET_KEY must be set via environment"):
        Settings(**env)


def test_audit_hmac_key_must_be_independent_in_production():
    key = secrets.token_hex(32)
    env = _base_env()
    env["SECRET_KEY"] = key
    env["AUDIT_HMAC_KEY"] = key  # Same as SECRET_KEY -> must be rejected
    with pytest.raises(ValueError, match="independent"):
        Settings(**env)


def test_public_registration_rejected_in_production():
    env = _base_env()
    env["ALLOW_PUBLIC_REGISTRATION"] = "true"
    with pytest.raises(ValueError, match="cannot be enabled in production"):
        Settings(**env)

"""Focused regression tests for Stage 4C-1B residual security hardening (F-05..F-12)."""
import hashlib
import json
import logging
import os
import secrets
import stat
from types import SimpleNamespace

import pytest

from app.core.config import Settings, settings
from app.core.logging_utils import PIIRedactionFilter, RedactingFormatter
from app.core.rate_limiter import DistributedRateLimiter, RateLimiter, distributed_rate_limiter
from app.services.ai.integration_interfaces import ONNXSyntheticMediaAdapter
from app.services.ai.onnx_providers import PinnedViTSyntheticMediaProvider, _verify_pinned_model
from app.services.security.icao_passive_auth import ICAOPassiveAuthVerifier
from app.services.security.path_safety import (
    UnsafePathError,
    open_regular_file_no_follow,
    validate_no_symlink_path,
)
from app.services.security.pii_redactor import redact_pii
from evaluation.risk_calibration import (
    CALIBRATION_STATUS_NOT_CONFIGURED,
    load_and_validate_calibration_manifest,
)


def _prod_base() -> dict:
    return {
        "ENVIRONMENT": "production",
        "SECRET_KEY": secrets.token_hex(32),
        "DATA_ENCRYPTION_KEY": secrets.token_hex(32),
        "AUDIT_HMAC_KEY": secrets.token_hex(32),
    }


def _fake_stat(mode: int, *, attrs: int = 0, dev: int = 1, ino: int = 100):
    return SimpleNamespace(st_mode=mode, st_file_attributes=attrs, st_dev=dev, st_ino=ino)


# ---------------------------------------------------------------------------
# Task 1: PII & Secret Redaction (F-08)
# ---------------------------------------------------------------------------

def test_pii_redactor_covers_new_secret_keys_and_mixed_case():
    tok_hmac = f"synth-hmac-{secrets.token_hex(8)}"
    tok_redis = f"synth-redis-{secrets.token_hex(8)}"
    tok_pg = f"synth-pg-{secrets.token_hex(8)}"
    tok_chain = f"synth-chain-{secrets.token_hex(8)}"

    raw = (
        f"AUDIT_HMAC_KEY={tok_hmac} "
        f"Redis_Password={tok_redis} "
        f"postgres_password={tok_pg} "
        f"Blockchain_Private_Key={tok_chain} "
        "case=CAS-1A2B3C4D"
    )
    red = redact_pii(raw)
    assert tok_hmac not in red
    assert tok_redis not in red
    assert tok_pg not in red
    assert tok_chain not in red
    assert red.count("[REDACTED_SECRET]") == 4
    assert "CAS-1A2B3C4D" in red


def test_pii_redactor_handles_json_nested_and_escaped_credentials():
    tok_hmac = f"h_{secrets.token_hex(6)}\"q"
    tok_redis = f"r_{secrets.token_hex(6)}"
    tok_pg = f"p_{secrets.token_hex(6)}"
    tok_chain = f"c_{secrets.token_hex(6)}"

    payload = {
        "service": "sentinel",
        "case_id": "CAS-99AA11BB",
        "config": {
            "audit_hmac_key": tok_hmac,
            "nested": {
                "REDIS_PASSWORD": tok_redis,
                "postgres_password": tok_pg,
                "blockchain_private_key": tok_chain,
            },
        },
    }
    raw = json.dumps(payload)
    red = redact_pii(raw)
    for secret_part in (tok_hmac.split('"')[0], tok_redis, tok_pg, tok_chain):
        assert secret_part not in red
    assert "CAS-99AA11BB" in red
    parsed = json.loads(red)
    assert parsed["config"]["audit_hmac_key"] == "[REDACTED_SECRET]"
    assert parsed["config"]["nested"]["REDIS_PASSWORD"] == "[REDACTED_SECRET]"
    assert parsed["config"]["nested"]["postgres_password"] == "[REDACTED_SECRET]"
    assert parsed["config"]["nested"]["blockchain_private_key"] == "[REDACTED_SECRET]"


def test_pii_redactor_handles_db_and_usernameless_redis_uris():
    pg_pw = f"pgpw_{secrets.token_hex(6)}"
    redis_pw = f"rdpw_{secrets.token_hex(6)}"
    raw = (
        f"db=postgresql+asyncpg://sentinel_user:{pg_pw}@db.internal:5432/sentinel_db "
        f"cache=redis://:{redis_pw}@redis.internal:6379/0 "
        "safe=https://example.org/status"
    )
    red = redact_pii(raw)
    assert pg_pw not in red
    assert redis_pw not in red
    assert red.count("[REDACTED_PASSWORD]") == 2
    assert "https://example.org/status" in red


def test_pii_redactor_filter_and_formatter_scrub_embedded_log_secrets():
    tok = f"logtok_{secrets.token_hex(8)}"
    record = logging.LogRecord(
        name="sentinel.test",
        level=logging.WARNING,
        pathname=__file__,
        lineno=1,
        msg="Config load failed: audit_hmac_key=%s redis_password=%s",
        args=(tok, f"rd_{tok}"),
        exc_info=None,
    )
    assert PIIRedactionFilter().filter(record) is True
    fmt = RedactingFormatter(logging.Formatter("%(levelname)s:%(message)s"))
    rendered = fmt.format(record)
    assert tok not in rendered
    assert "[REDACTED_SECRET]" in rendered


# ---------------------------------------------------------------------------
# Task 2: Symlink & Path Safety (F-09, F-10)
# ---------------------------------------------------------------------------

def test_path_safety_allows_legitimate_external_mount_dir(tmp_path):
    model_dir = tmp_path / "external_models" / "deepfake"
    model_dir.mkdir(parents=True)
    model_file = model_dir / "model.onnx"
    model_bytes = b"fake-onnx-bytes-for-path-test"
    model_file.write_bytes(model_bytes)
    digest = hashlib.sha256(model_bytes).hexdigest()

    safe = validate_no_symlink_path(str(model_file), expect_dir=False)
    assert os.path.normcase(safe) == os.path.normcase(str(model_file))

    fh, opened_path = open_regular_file_no_follow(str(model_file), mode="rb")
    with fh:
        assert fh.read() == model_bytes
    assert opened_path == safe

    res = _verify_pinned_model(str(model_file), digest)
    assert res["ok"] is True
    assert res["model_hash_verified"] is True

    adapter = ONNXSyntheticMediaAdapter(str(model_file), digest)
    ar = adapter.get_readiness()
    assert ar["model_hash_verified"] is True


def test_path_safety_rejects_traversal_directory_nul_and_missing(tmp_path):
    real_dir = tmp_path / "models"
    real_dir.mkdir()
    real_file = real_dir / "m.onnx"
    real_file.write_bytes(b"abc")

    # Raw '..' segment rejected even if it resolves to an existing file.
    traversal = os.path.join(str(real_dir), "sub", "..", "m.onnx")
    with pytest.raises(UnsafePathError, match="traversal"):
        validate_no_symlink_path(traversal, expect_dir=False)

    # Directory passed when expecting regular file.
    with pytest.raises(UnsafePathError, match="regular file"):
        validate_no_symlink_path(str(real_dir), expect_dir=False)

    # NUL byte rejected.
    with pytest.raises(UnsafePathError, match="NUL"):
        validate_no_symlink_path(str(real_file) + "\x00.onnx", expect_dir=False)

    # Missing file rejected.
    with pytest.raises(UnsafePathError, match="missing"):
        validate_no_symlink_path(str(real_dir / "nope.onnx"), expect_dir=False)


def test_path_safety_rejects_symlink_leaf_and_parent_directory(tmp_path, monkeypatch):
    parent = tmp_path / "parent_dir"
    parent.mkdir()
    target = parent / "model.onnx"
    target.write_bytes(b"data")
    digest = hashlib.sha256(b"data").hexdigest()

    real_lstat = os.lstat

    # 1. Symlinked leaf file (deterministic simulation across OS privilege levels)
    monkeypatch.setattr(
        os,
        "lstat",
        lambda p: _fake_stat(stat.S_IFLNK | 0o777) if os.path.normcase(str(p)) == os.path.normcase(str(target)) else real_lstat(p),
    )
    with pytest.raises(UnsafePathError, match="Target path is a symlink"):
        validate_no_symlink_path(str(target), expect_dir=False)
    assert _verify_pinned_model(str(target), digest)["status"] == "MODEL_MISSING"
    assert ONNXSyntheticMediaAdapter(str(target), digest).get_readiness()["status"] == "MODEL_MISSING"
    assert ICAOPassiveAuthVerifier.from_configured_settings(
        master_list_path=str(target),
        mlsc_anchor_path=str(target),
    ) is None

    # 2. Symlinked / reparse-point parent directory
    monkeypatch.setattr(
        os,
        "lstat",
        lambda p: _fake_stat(stat.S_IFLNK | 0o777) if os.path.normcase(str(p)) == os.path.normcase(str(parent)) else real_lstat(p),
    )
    with pytest.raises(UnsafePathError, match="parent directory"):
        validate_no_symlink_path(str(target), expect_dir=False)
    assert _verify_pinned_model(str(target), digest)["ok"] is False
    assert ONNXSyntheticMediaAdapter(str(target), digest).get_readiness()["ready"] is False
    assert PinnedViTSyntheticMediaProvider(str(target), digest).get_readiness()["status"] == "MODEL_MISSING"
    assert ICAOPassiveAuthVerifier.from_configured_settings(
        master_list_path=str(target),
        mlsc_anchor_path=str(target),
    ) is None
    cal_res = load_and_validate_calibration_manifest(str(target))
    assert cal_res["valid"] is False
    assert cal_res["status"] == CALIBRATION_STATUS_NOT_CONFIGURED

    # 3. Non-regular file (FIFO)
    monkeypatch.setattr(
        os,
        "lstat",
        lambda p: _fake_stat(stat.S_IFIFO | 0o600) if os.path.normcase(str(p)) == os.path.normcase(str(target)) else real_lstat(p),
    )
    with pytest.raises(UnsafePathError, match="not a regular file"):
        validate_no_symlink_path(str(target), expect_dir=False)

    # 4. Unexpected realpath redirection
    monkeypatch.setattr(os, "lstat", real_lstat)
    monkeypatch.setattr(os.path, "realpath", lambda p: str(tmp_path / "elsewhere" / "model.onnx"))
    with pytest.raises(UnsafePathError, match="resolves unexpectedly"):
        validate_no_symlink_path(str(target), expect_dir=False)


def test_path_safety_rejects_windows_reparse_point_and_toctou_swap(tmp_path, monkeypatch):
    parent = tmp_path / "junc_parent"
    parent.mkdir()
    target = parent / "cert.pem"
    target.write_bytes(b"cert-placeholder")

    reparse_attr = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    real_lstat = os.lstat
    if reparse_attr:
        monkeypatch.setattr(
            os,
            "lstat",
            lambda p: _fake_stat(stat.S_IFDIR | 0o755, attrs=reparse_attr)
            if os.path.normcase(str(p)) == os.path.normcase(str(parent))
            else real_lstat(p),
        )
        with pytest.raises(UnsafePathError, match="reparse point"):
            validate_no_symlink_path(str(target), expect_dir=False)

    # TOCTOU inode mismatch between lstat and fstat (scoped so pytest teardown is unaffected)
    real_fstat = os.fstat
    with monkeypatch.context() as mp:
        mp.setattr(os, "lstat", real_lstat)
        mp.setattr(
            os,
            "fstat",
            lambda fd: _fake_stat(stat.S_IFREG | 0o600, dev=99, ino=real_fstat(fd).st_ino + 999),
        )
        with pytest.raises(UnsafePathError, match="TOCTOU"):
            open_regular_file_no_follow(str(target), mode="rb")


def test_path_safety_real_os_symlink_if_supported(tmp_path):
    real_dir = tmp_path / "real"
    real_dir.mkdir()
    real_file = real_dir / "model.onnx"
    real_file.write_bytes(b"real-content")
    link_file = tmp_path / "link.onnx"
    link_dir = tmp_path / "link_dir"
    try:
        os.symlink(real_file, link_file)
        os.symlink(real_dir, link_dir, target_is_directory=True)
    except OSError:
        pytest.skip("OS environment does not grant symlink creation privileges to current user.")

    with pytest.raises(UnsafePathError):
        validate_no_symlink_path(str(link_file), expect_dir=False)
    with pytest.raises(UnsafePathError):
        validate_no_symlink_path(str(link_dir / "model.onnx"), expect_dir=False)


# ---------------------------------------------------------------------------
# Task 3: Rate Limiting Default Policy (F-07)
# ---------------------------------------------------------------------------

def test_rate_limit_fail_closed_defaults_and_overrides(caplog, tmp_path):
    env = _prod_base()
    env.pop("RATE_LIMIT_FAIL_CLOSED", None)
    assert Settings(**env).RATE_LIMIT_FAIL_CLOSED is True

    # Empty string (docker-compose unset variable) still defaults True in production.
    env_empty = _prod_base()
    env_empty["RATE_LIMIT_FAIL_CLOSED"] = ""
    assert Settings(**env_empty).RATE_LIMIT_FAIL_CLOSED is True

    # Explicit operator override False in production is honored WITH warning log.
    env_override = _prod_base()
    env_override["RATE_LIMIT_FAIL_CLOSED"] = "false"
    with caplog.at_level(logging.WARNING, logger="sentinel.config"):
        s_ovr = Settings(**env_override)
    assert s_ovr.RATE_LIMIT_FAIL_CLOSED is False
    assert any("RATE_LIMIT_FAIL_CLOSED is explicitly disabled" in r.message for r in caplog.records)

    # Local development and test default to False, and explicit True is honored.
    assert Settings(ENVIRONMENT="development", BASE_DIR=str(tmp_path)).RATE_LIMIT_FAIL_CLOSED is False
    assert Settings(ENVIRONMENT="test").RATE_LIMIT_FAIL_CLOSED is False
    assert Settings(ENVIRONMENT="development", BASE_DIR=str(tmp_path), RATE_LIMIT_FAIL_CLOSED="true").RATE_LIMIT_FAIL_CLOSED is True


class _FailingRedis:
    async def eval(self, *args, **kwargs):
        raise ConnectionError("redis unreachable")

    async def ping(self):
        raise ConnectionError("redis unreachable")


@pytest.mark.asyncio
async def test_middleware_returns_503_on_redis_outage_when_fail_closed(client, monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_BACKEND", "redis")
    monkeypatch.setattr(settings, "RATE_LIMIT_FAIL_CLOSED", True)
    prev_client = distributed_rate_limiter._redis_client
    distributed_rate_limiter.set_redis_client(_FailingRedis())
    try:
        res = await client.post("/api/v1/auth/login", json={"email": "x@example.org", "password": "pw"})
        assert res.status_code == 503
        assert res.headers.get("X-RateLimit-Backend") == "redis_unavailable"
        # Health endpoint remains exempt so orchestrators can probe readiness.
        h = await client.get("/health")
        assert h.status_code == 200
    finally:
        distributed_rate_limiter.set_redis_client(prev_client)

    # Normal memory-mode auth behavior stays operational (401 invalid creds, not 503).
    monkeypatch.setattr(settings, "RATE_LIMIT_BACKEND", "memory")
    monkeypatch.setattr(settings, "RATE_LIMIT_FAIL_CLOSED", False)
    auth_res = await client.post(
        "/api/v1/auth/login",
        json={"email": "nonexistent@example.org", "password": "wrong-password-123"},
    )
    assert auth_res.status_code == 401


def test_redis_password_file_injection_and_symlink_rejection(tmp_path, monkeypatch):
    from urllib.parse import quote

    pw_file = tmp_path / "redis_pw"
    synth_pw = f"s!@{secrets.token_hex(6)}#/:?"
    pw_file.write_text(synth_pw + "\n", encoding="utf-8")

    s = Settings(
        ENVIRONMENT="test",
        REDIS_URL="redis://redis.internal:6379/0",
        REDIS_PASSWORD_FILE=str(pw_file),
    )
    assert synth_pw not in (s.REDIS_URL or "")
    resolved = s.resolved_redis_url()
    assert resolved == f"redis://:{quote(synth_pw, safe='')}@redis.internal:6379/0"

    s_acl = Settings(
        ENVIRONMENT="test",
        REDIS_URL="redis://redis.internal:6379/0",
        REDIS_PASSWORD_FILE=str(pw_file),
        REDIS_ACL_USER="sentinel_rl",
    )
    assert s_acl.resolved_redis_url() == f"redis://sentinel_rl:{quote(synth_pw, safe='')}@redis.internal:6379/0"

    # Empty secret file fails closed
    empty_file = tmp_path / "empty_pw"
    empty_file.write_text("   \n", encoding="utf-8")
    with pytest.raises(ValueError, match="empty"):
        Settings(
            ENVIRONMENT="test",
            REDIS_URL="redis://redis.internal:6379/0",
            REDIS_PASSWORD_FILE=str(empty_file),
        ).resolved_redis_url()

    # Symlinked secret file fails closed
    real_lstat = os.lstat
    with monkeypatch.context() as mp:
        mp.setattr(
            os,
            "lstat",
            lambda p: _fake_stat(stat.S_IFLNK | 0o777)
            if os.path.normcase(str(p)) == os.path.normcase(str(pw_file))
            else real_lstat(p),
        )
        with pytest.raises(UnsafePathError, match="symlink"):
            s.resolved_redis_url()


def test_hist01_legacy_token_claims_rejected_by_current_decode_token():
    from datetime import datetime, timedelta, timezone
    import jwt
    from fastapi import HTTPException
    from app.core.security import decode_token

    legacy_payload = {
        "sub": "00000000-0000-0000-0000-000000000001",
        "role": "ADMINISTRATOR",
        "type": "access",
        "exp": int((datetime.now(timezone.utc) + timedelta(minutes=30)).timestamp()),
    }
    legacy_shaped_tok = jwt.encode(legacy_payload, settings.resolved_secret_key, algorithm=settings.ALGORITHM)
    with pytest.raises(HTTPException) as exc_info:
        decode_token(legacy_shaped_tok, expected_type="access")
    assert exc_info.value.status_code == 401


@pytest.mark.asyncio
async def test_redis_secret_file_rotation_reloads_on_auth_error_without_leaking_secret(tmp_path, monkeypatch, caplog):
    import logging
    from urllib.parse import quote
    from app.core import rate_limiter as rl_mod

    old_secret = "OldRotateFixture!123456"
    new_secret = "NewRotateFixture!789012"
    pw_file = tmp_path / "redis_pw"
    pw_file.write_text(old_secret, encoding="utf-8")

    monkeypatch.setattr(settings, "REDIS_URL", "redis://redis.internal:6379/0")
    monkeypatch.setattr(settings, "REDIS_PASSWORD_FILE", str(pw_file))
    monkeypatch.setattr(settings, "RATE_LIMIT_BACKEND", "redis")
    monkeypatch.setattr(settings, "RATE_LIMIT_FAIL_CLOSED", True)

    created_urls = []
    closed_count = 0
    # config.resolved_redis_url() percent-encodes the secret per RFC 3986.
    expected_encoded_secret = quote(new_secret, safe="")

    class _FakeRotatedRedis:
        def __init__(self, url: str):
            self.url = url

        async def eval(self, *args, **kwargs):
            if expected_encoded_secret not in self.url:
                raise rl_mod.RedisAuthenticationError("WRONGPASS invalid username-password pair")
            return [1, 3, 60000]

        async def ping(self):
            if expected_encoded_secret not in self.url:
                raise rl_mod.RedisAuthenticationError("WRONGPASS invalid username-password pair")
            return True

        async def aclose(self):
            nonlocal closed_count
            closed_count += 1

    class _FakeRedisModule:
        @staticmethod
        def from_url(url, **kwargs):
            created_urls.append(url)
            return _FakeRotatedRedis(url)

    monkeypatch.setattr(rl_mod, "_HAS_REDIS_CLIENT", True)
    monkeypatch.setattr(rl_mod, "redis_async", _FakeRedisModule)
    if not rl_mod.RedisAuthenticationError:
        class _AuthErr(Exception):
            pass
        monkeypatch.setattr(rl_mod, "RedisAuthenticationError", _AuthErr)

    limiter = rl_mod.DistributedRateLimiter(rl_mod.RateLimiter())
    # Rotate secret file on disk before next request triggers AuthenticationError.
    pw_file.write_text(new_secret, encoding="utf-8")
    # First call initializes with new_secret; simulate stale client by resetting to old_secret first.
    pw_file.write_text(old_secret, encoding="utf-8")
    client0 = limiter._get_or_init_redis_client()
    assert client0 is not None
    pw_file.write_text(new_secret, encoding="utf-8")

    with caplog.at_level(logging.INFO, logger="sentinel.ratelimit"):
        allowed, remaining, _, backend, unavailable = await limiter.check_async("rot-key", 4, 60.0)
        assert (allowed, remaining, backend, unavailable) == (True, 3, "redis", False)
        health = await limiter.get_health()
        assert health["redis_reachable"] is True
        assert health["status"] == "HEALTHY"

    assert len(created_urls) == 2
    assert closed_count == 1
    combined_logs = " ".join(r.getMessage() for r in caplog.records)
    assert old_secret not in combined_logs
    assert new_secret not in combined_logs
    assert "Reloaded Redis client credentials" in combined_logs

    # Cooldown prevents reload storm if auth keeps failing immediately.
    pw_file.write_text("WrongThirdFixture!000", encoding="utf-8")
    limiter._redis_client = _FakeRotatedRedis(f"redis://:{old_secret}@redis.internal:6379/0")
    limiter._redis_client_managed = True
    allowed2, _, _, backend2, unavailable2 = await limiter.check_async("rot-key-2", 4, 60.0)
    assert (allowed2, backend2, unavailable2) == (False, "redis_unavailable", True)
    assert len(created_urls) == 2


def test_pii_redactor_preserves_uvicorn_access_5_tuple():
    import logging
    from app.core.logging_utils import PIIRedactionFilter

    rec = logging.LogRecord(
        name="uvicorn.access",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg='%s - "%s %s HTTP/%s" %d',
        args=("127.0.0.1:50000", "GET", "/api/v1/health?redis_password=TopSecretVal!123", "1.1", 200),
        exc_info=None,
    )
    assert PIIRedactionFilter().filter(rec) is True
    assert isinstance(rec.args, tuple) and len(rec.args) == 5
    assert "TopSecretVal!123" not in str(rec.args[2])
    assert "200" in rec.getMessage()


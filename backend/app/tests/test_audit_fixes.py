import io
import secrets

import pytest
from fastapi import HTTPException
from sqlalchemy import select
from starlette.requests import Request

from app.api.deps import _verify_cookie_csrf
from app.core.config import settings
from app.core.rate_limiter import RateLimiter, RateLimitMiddleware
from app.core.security import get_password_hash
from app.models.audit import AuditLog
from app.models.manual_risk_override import ManualRiskOverride
from app.models.user import User, UserRole
from app.services.blockchain.ledger_service import ledger_service
from app.services.security.file_validator import calculate_sha256


from app.tests.auth_test_helpers import login_with_email_otp

async def _create_and_login_user(client, db_session, *, role: str, active: bool = True):
    email = f"auditfix_{secrets.token_hex(6)}@sentinel.gov.in"
    password = f"Sec!{secrets.token_hex(8)}9A"
    user = User(
        name=f"Audit Fix {role}",
        email=email,
        role=role,
        password_hash=get_password_hash(password),
        is_active=active,
    )
    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(user)
    if not active:
        return user, {}
    res = await login_with_email_otp(client, email, password)
    assert res.status_code == 200
    token = res.json()["access_token"]
    return user, {"Authorization": f"Bearer {token}"}


@pytest.mark.asyncio
async def test_mfa_setup_blocked_when_already_enabled(client, db_session):
    user, headers = await _create_and_login_user(
        client, db_session, role=UserRole.INVESTIGATOR.value
    )
    user.mfa_enabled = True
    user.mfa_secret = "JBSWY3DPEHPK3PXP"
    await db_session.commit()

    res = await client.post("/api/v1/auth/mfa/setup", headers=headers)
    assert res.status_code == 409
    assert "already enabled" in res.json()["detail"].lower()


@pytest.mark.asyncio
async def test_failed_refresh_clears_auth_cookies(client):
    client.cookies.set("sentinel_access_token", "stale-access")
    client.cookies.set("sentinel_refresh_token", "invalid-refresh")
    client.cookies.set("sentinel_csrf", "stale-csrf")
    try:
        res = await client.post("/api/v1/auth/refresh", headers={"X-CSRF-Token": "stale-csrf"})
        assert res.status_code == 401
        set_cookies = [v for k, v in res.headers.multi_items() if k.lower() == "set-cookie"]
        for cookie_name in ("sentinel_access_token", "sentinel_refresh_token", "sentinel_csrf"):
            assert any(
                c.startswith(f"{cookie_name}=") and ("Max-Age=0" in c or '=""' in c)
                for c in set_cookies
            ), f"Expected cookie {cookie_name} to be cleared in {set_cookies}"
    finally:
        client.cookies.clear()


@pytest.mark.asyncio
async def test_blockchain_verify_and_status_enforce_authorization(
    client, admin_headers, db_session, monkeypatch
):
    other_user, other_headers = await _create_and_login_user(
        client, db_session, role=UserRole.INVESTIGATOR.value
    )
    owner_user, owner_headers = await _create_and_login_user(
        client, db_session, role=UserRole.INVESTIGATOR.value
    )

    case_res = await client.post(
        "/api/v1/cases",
        json={"title": "Owner Ledger Case"},
        headers=owner_headers,
    )
    assert case_res.status_code == 200
    case_id = case_res.json()["case_id"]

    payload_bytes = b"sentinel-ledger-authorization-test-" + secrets.token_bytes(16)
    file_hash = calculate_sha256(payload_bytes)
    await ledger_service.record_document_hash(
        db=db_session,
        document_id=f"DOC-{secrets.token_hex(6)}",
        document_hash=file_hash,
        case_reference=case_id,
        commit=True,
    )

    # Unauthorized investigator gets status match without cross-case metadata.
    unauth_hash = await client.post(
        "/api/v1/blockchain/verify-hash",
        json={"sha256_hash": file_hash},
        headers=other_headers,
    )
    assert unauth_hash.status_code == 200
    assert unauth_hash.json()["record"] is None
    assert "restricted" in unauth_hash.json()["message"].lower()

    unauth_file = await client.post(
        "/api/v1/blockchain/verify-file",
        files={"file": ("probe.bin", io.BytesIO(payload_bytes), "application/octet-stream")},
        headers=other_headers,
    )
    assert unauth_file.status_code == 200
    assert unauth_file.json()["record"] is None
    assert "restricted" in unauth_file.json()["message"].lower()

    # Owner and admin still receive the full record.
    owner_hash = await client.post(
        "/api/v1/blockchain/verify-hash",
        json={"sha256_hash": file_hash},
        headers=owner_headers,
    )
    assert owner_hash.status_code == 200
    assert owner_hash.json()["record"]["case_reference"] == case_id

    admin_hash = await client.post(
        "/api/v1/blockchain/verify-hash",
        json={"sha256_hash": file_hash},
        headers=admin_headers,
    )
    assert admin_hash.status_code == 200
    assert admin_hash.json()["record"]["case_reference"] == case_id

    # Denied audit entries were recorded.
    denied_rows = (
        await db_session.execute(
            select(AuditLog).where(
                AuditLog.user_id == other_user.id,
                AuditLog.status == "DENIED",
                AuditLog.action.in_(["VERIFY_DOCUMENT_HASH", "VERIFY_DOCUMENT_FILE"]),
            )
        )
    ).scalars().all()
    assert len(denied_rows) == 2

    # Raw RPC endpoint & contract address are hidden from non-admins.
    monkeypatch.setattr(settings, "BLOCKCHAIN_RPC_URL", "https://rpc.example.internal/secret")
    monkeypatch.setattr(settings, "BLOCKCHAIN_CONTRACT_ADDRESS", "0x1234567890abcdef")

    non_admin_status = await client.get("/api/v1/blockchain/status", headers=other_headers)
    assert non_admin_status.status_code == 200
    assert non_admin_status.json()["rpc_endpoint"] == "CONFIGURED_RESTRICTED"
    assert non_admin_status.json()["contract_address"] is None

    admin_status = await client.get("/api/v1/blockchain/status", headers=admin_headers)
    assert admin_status.status_code == 200
    assert admin_status.json()["rpc_endpoint"] == "https://rpc.example.internal/secret"
    assert admin_status.json()["contract_address"] == "0x1234567890abcdef"


def test_rate_limiter_longest_prefix_and_bucket_cap():
    mw = RateLimitMiddleware(app=lambda *_: None)
    assert mw._policy_for_path("/api/v1/auth/mfa/verify")[0] == "/api/v1/auth/mfa/"
    assert mw._policy_for_path("/api/v1/auth/refresh")[0] == "/api/v1/auth/refresh"
    assert mw._policy_for_path("/api/v1/auth/logout")[0] == "/api/v1/auth/logout"
    assert mw._policy_for_path("/api/v1/cases")[0] == "/api/"

    limiter = RateLimiter(max_buckets=128)
    for i in range(250):
        limiter.check(f"ip:{i}", limit=5, window_seconds=60.0)
    assert len(limiter._buckets) <= 128


@pytest.mark.asyncio
async def test_rate_limit_independent_buckets_and_cors_on_429(client):
    origin = settings.BACKEND_CORS_ORIGINS[0]
    # OPTIONS preflight must be exempt and pass through CORS.
    preflight = await client.options(
        "/api/v1/auth/refresh",
        headers={"Origin": origin, "Access-Control-Request-Method": "POST"},
    )
    assert preflight.status_code in (200, 204)
    assert "X-RateLimit-Limit" not in preflight.headers

    # Exhaust /auth/refresh (15/60s); /auth/logout must retain its independent quota.
    for _ in range(15):
        r = await client.post("/api/v1/auth/refresh", headers={"Origin": origin})
        assert r.status_code == 401
    blocked = await client.post("/api/v1/auth/refresh", headers={"Origin": origin})
    assert blocked.status_code == 429
    assert blocked.headers.get("access-control-allow-origin") == origin

    logout_res = await client.post("/api/v1/auth/logout", headers={"Origin": origin})
    assert logout_res.status_code != 429


def test_csrf_verify_rejects_mismatched_and_missing_tokens():
    def _make_request(cookies: dict, headers: list):
        cookie_header = "; ".join(f"{k}={v}" for k, v in cookies.items()).encode("latin-1")
        raw_headers = [(b"cookie", cookie_header)] if cookie_header else []
        raw_headers.extend((k.lower().encode("latin-1"), v.encode("latin-1")) for k, v in headers)
        return Request({"type": "http", "method": "POST", "path": "/api/v1/cases", "headers": raw_headers})

    with pytest.raises(HTTPException) as exc:
        _verify_cookie_csrf(_make_request({"sentinel_csrf": "abc123"}, [("X-CSRF-Token", "abc124")]))
    assert exc.value.status_code == 403

    with pytest.raises(HTTPException) as exc2:
        _verify_cookie_csrf(_make_request({"sentinel_csrf": "abc123"}, []))
    assert exc2.value.status_code == 403

    # Matching tokens pass.
    _verify_cookie_csrf(_make_request({"sentinel_csrf": "abc123"}, [("X-CSRF-Token", "abc123")]))


@pytest.mark.asyncio
async def test_case_update_assign_and_list_overrides(client, admin_headers, db_session):
    owner, owner_headers = await _create_and_login_user(
        client, db_session, role=UserRole.INVESTIGATOR.value
    )
    other, other_headers = await _create_and_login_user(
        client, db_session, role=UserRole.INVESTIGATOR.value
    )
    officer, officer_headers = await _create_and_login_user(
        client, db_session, role=UserRole.VERIFICATION_OFFICER.value
    )
    inactive_user, _ = await _create_and_login_user(
        client, db_session, role=UserRole.INVESTIGATOR.value, active=False
    )

    create_res = await client.post(
        "/api/v1/cases",
        json={"title": "Initial Title", "notes": "Private intake note"},
        headers=owner_headers,
    )
    assert create_res.status_code == 200
    case_id = create_res.json()["case_id"]

    # Blank title rejected.
    bad_patch = await client.patch(
        f"/api/v1/cases/{case_id}",
        json={"title": "   "},
        headers=owner_headers,
    )
    assert bad_patch.status_code == 422

    # Unrelated investigator and officer denied write.
    assert (
        await client.patch(f"/api/v1/cases/{case_id}", json={"title": "Nope"}, headers=other_headers)
    ).status_code == 403
    assert (
        await client.patch(f"/api/v1/cases/{case_id}", json={"title": "Nope"}, headers=officer_headers)
    ).status_code == 403

    # Owner updates title and notes without leaking note content into audit trail.
    secret_note = "DO_NOT_LOG_NOTE_CONTENT_9911"
    ok_patch = await client.patch(
        f"/api/v1/cases/{case_id}",
        json={"title": "Updated Case Title", "summary_notes": secret_note},
        headers=owner_headers,
    )
    assert ok_patch.status_code == 200
    assert ok_patch.json()["title"] == "Updated Case Title"
    assert ok_patch.json()["summary_notes"] == secret_note

    audit_update = (
        await db_session.execute(
            select(AuditLog).where(AuditLog.action == "CASE_UPDATED", AuditLog.resource == case_id)
        )
    ).scalars().first()
    assert audit_update is not None
    assert secret_note not in (audit_update.details or "")

    # Only admin can assign.
    assert (
        await client.patch(
            f"/api/v1/cases/{case_id}/assign",
            json={"assigned_to": other.id},
            headers=owner_headers,
        )
    ).status_code == 403
    assert (
        await client.patch(
            f"/api/v1/cases/{case_id}/assign",
            json={"assigned_to": inactive_user.id},
            headers=admin_headers,
        )
    ).status_code == 400
    assert (
        await client.patch(
            f"/api/v1/cases/{case_id}/assign",
            json={"assigned_to": "nonexistent-user-id"},
            headers=admin_headers,
        )
    ).status_code == 404

    assign_res = await client.patch(
        f"/api/v1/cases/{case_id}/assign",
        json={"assigned_to": other.id},
        headers=admin_headers,
    )
    assert assign_res.status_code == 200
    assert assign_res.json()["assigned_to"] == other.id

    # Now assigned investigator can read case risk overrides; officer cannot.
    ov = ManualRiskOverride(
        case_id=case_id,
        original_risk_level="REQUIRES_REVIEW",
        requested_risk_level="SUSPICIOUS",
        reason="Investigator verified discrepancy across attached evidence.",
        requested_by=other.id,
        status="PENDING",
    )
    db_session.add(ov)
    await db_session.commit()

    ov_list = await client.get(f"/api/v1/cases/{case_id}/risk-overrides", headers=other_headers)
    assert ov_list.status_code == 200
    assert len(ov_list.json()) == 1
    assert ov_list.json()[0]["requested_risk_level"] == "SUSPICIOUS"

    assert (
        await client.get(f"/api/v1/cases/{case_id}/risk-overrides", headers=officer_headers)
    ).status_code == 403

    # Admin can unassign.
    unassign_res = await client.patch(
        f"/api/v1/cases/{case_id}/assign",
        json={"assigned_to": None},
        headers=admin_headers,
    )
    assert unassign_res.status_code == 200
    assert unassign_res.json()["assigned_to"] is None

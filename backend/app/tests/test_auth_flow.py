import secrets

import pytest
from httpx import ASGITransport, AsyncClient
from app.core.security import get_password_hash, generate_totp_secret
from app.main import app
from app.models.user import User, UserRole
from app.tests.auth_test_helpers import get_latest_test_otp, login_with_email_otp


def _random_strong_pw() -> str:
    return f"Inv!{secrets.token_hex(8)}9A"


@pytest.mark.asyncio
async def test_login_sets_cookies_and_returns_access_token(client, admin_headers):
    pw = _random_strong_pw()
    reg = await client.post(
        "/api/v1/auth/register",
        json={"name": "Flow Tester", "email": "flow_tester@sentinel.gov.in", "password": pw, "role": "INVESTIGATOR"},
        headers=admin_headers,
    )
    assert reg.status_code in (200, 201)

    res = await login_with_email_otp(client, "flow_tester@sentinel.gov.in", pw)
    assert res.status_code == 200
    body = res.json()
    assert "access_token" in body
    assert body["token_type"] == "bearer"
    assert "sentinel_access_token" in res.cookies
    assert "sentinel_refresh_token" in res.cookies
    assert "sentinel_csrf" in res.cookies
    assert body["user"]["email"] == "flow_tester@sentinel.gov.in"
    assert body["user"]["role"] == "INVESTIGATOR"


@pytest.mark.asyncio
async def test_bearer_token_accesses_protected_endpoint(client, admin_headers):
    me = await client.get("/api/v1/auth/me", headers=admin_headers)
    assert me.status_code == 200
    assert me.json()["email"] == "test_admin@sentinel.gov.in"


@pytest.mark.asyncio
async def test_missing_token_is_rejected(client):
    res = await client.get("/api/v1/auth/me")
    assert res.status_code == 401
    assert res.json()["detail"] == "Authentication required."


@pytest.mark.asyncio
async def test_invalid_token_is_rejected(client):
    res = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": "Bearer not-a-real-token"},
    )
    assert res.status_code == 401


@pytest.mark.asyncio
async def test_refresh_rotates_tokens(client, db_session):
    pw = _random_strong_pw()
    user = User(
        name="Refresh Tester",
        email="refresh_tester@sentinel.gov.in",
        role=UserRole.VERIFICATION_OFFICER.value,
        password_hash=get_password_hash(pw),
        is_active=True,
    )
    db_session.add(user)
    await db_session.commit()

    login_res = await login_with_email_otp(client, "refresh_tester@sentinel.gov.in", pw)
    assert login_res.status_code == 200
    assert login_res.cookies.get("sentinel_refresh_token")

    csrf_token = login_res.cookies.get("sentinel_csrf")
    assert csrf_token
    refresh_res = await client.post("/api/v1/auth/refresh", headers={"X-CSRF-Token": csrf_token})
    assert refresh_res.status_code == 200
    new_body = refresh_res.json()
    assert "access_token" in new_body
    assert "sentinel_access_token" in refresh_res.cookies
    assert "sentinel_refresh_token" in refresh_res.cookies
    # Refresh must issue a distinct access token (rotation).
    assert new_body["access_token"] != login_res.json()["access_token"]


@pytest.mark.asyncio
async def test_logout_revokes_token_and_clears_cookies(client, db_session):
    pw = _random_strong_pw()
    user = User(
        name="Logout Tester",
        email="logout_tester@sentinel.gov.in",
        role=UserRole.INVESTIGATOR.value,
        password_hash=get_password_hash(pw),
        is_active=True,
    )
    db_session.add(user)
    await db_session.commit()

    login_res = await login_with_email_otp(client, "logout_tester@sentinel.gov.in", pw)
    assert login_res.status_code == 200
    token = login_res.json()["access_token"]

    logout_res = await client.post("/api/v1/auth/logout", headers={"Authorization": f"Bearer {token}"})
    assert logout_res.status_code == 200

    me_after = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me_after.status_code == 401


@pytest.mark.asyncio
async def test_mfa_required_enforced(db_session):
    # Insert an MFA-enabled officer directly.
    secret = generate_totp_secret()
    pw = _random_strong_pw()
    user = User(
        name="MFA Officer",
        email="mfa_officer@sentinel.gov.in",
        role=UserRole.VERIFICATION_OFFICER.value,
        password_hash=get_password_hash(pw),
        is_active=True,
        mfa_enabled=True,
        totp_secret=secret,
    )
    db_session.add(user)
    await db_session.commit()

    # Step 1 returns OTP challenge (does not leak MFA status yet); Step 2 returns MFA_REQUIRED (no tokens).
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as c:
        ch = await c.post(
            "/api/v1/auth/login",
            json={"email": "mfa_officer@sentinel.gov.in", "password": pw},
        )
        assert ch.status_code == 200
        assert ch.json()["status"] == "OTP_REQUIRED"
        otp = get_latest_test_otp("mfa_officer@sentinel.gov.in")
        res = await c.post(
            "/api/v1/auth/verify-email-otp",
            json={
                "challenge_id": ch.json()["challenge_id"],
                "challenge_token": ch.json()["challenge_token"],
                "otp_code": otp,
            },
        )
        assert res.status_code == 200
        assert res.json()["status"] == "MFA_REQUIRED"
        assert "access_token" not in res.json()


@pytest.mark.asyncio
async def test_role_based_dashboard_access(client, admin_headers):
    # Investigators/officers can reach the analytics summary endpoint when authenticated.
    res = await client.get("/api/v1/analytics/summary", headers=admin_headers)
    assert res.status_code == 200
    assert "total_cases" in res.json()

    # Unauthenticated access is rejected (fresh client, no session cookie).
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as unauth_client:
        unauth = await unauth_client.get("/api/v1/analytics/summary")
        assert unauth.status_code == 401

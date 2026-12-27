import secrets
import pytest
from app.tests.auth_test_helpers import get_latest_test_otp, login_with_email_otp


def _random_strong_pw() -> str:
    return f"Inv!{secrets.token_hex(8)}9A"


@pytest.mark.asyncio
async def test_register_and_login_flow(client, admin_headers):
    pw = _random_strong_pw()
    reg_payload = {
        "name": "Test Officer",
        "email": "test_officer@sentinel.gov.in",
        "password": pw,
        "role": "INVESTIGATOR",
    }
    res = await client.post("/api/v1/auth/register", json=reg_payload, headers=admin_headers)
    assert res.status_code in [200, 201]
    data = res.json()
    assert data["email"] == reg_payload["email"]
    assert data["role"] == "INVESTIGATOR"

    ch_res = await client.post(
        "/api/v1/auth/login",
        json={"email": reg_payload["email"], "password": pw},
    )
    assert ch_res.status_code == 200
    assert ch_res.json()["status"] == "OTP_REQUIRED"
    assert "access_token" not in ch_res.json()
    assert "sentinel_access_token" not in ch_res.cookies

    otp = get_latest_test_otp(reg_payload["email"])
    login_res = await client.post(
        "/api/v1/auth/verify-email-otp",
        json={
            "challenge_id": ch_res.json()["challenge_id"],
            "challenge_token": ch_res.json()["challenge_token"],
            "otp_code": otp,
        },
    )
    assert login_res.status_code == 200
    token_data = login_res.json()
    assert "access_token" in token_data
    assert token_data["token_type"] == "bearer"
    assert "sentinel_access_token" in login_res.cookies

    headers = {"Authorization": f"Bearer {token_data['access_token']}"}
    me_res = await client.get("/api/v1/auth/me", headers=headers)
    assert me_res.status_code == 200
    assert me_res.json()["email"] == reg_payload["email"]

    # Logout revokes the token immediately
    logout_res = await client.post("/api/v1/auth/logout", headers=headers)
    assert logout_res.status_code == 200

    revoked_me = await client.get("/api/v1/auth/me", headers=headers)
    assert revoked_me.status_code == 401

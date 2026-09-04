import pytest


@pytest.mark.asyncio
async def test_register_and_login_flow(client):
    # 1. Register investigator
    reg_payload = {
        "name": "Test Officer",
        "email": "test_officer@sentinel.gov.in",
        "password": "SecurePassword123!",
        "role": "INVESTIGATOR"
    }
    res = await client.post("/api/v1/auth/register", json=reg_payload)
    assert res.status_code in [200, 201]
    data = res.json()
    assert data["email"] == reg_payload["email"]
    assert data["role"] == "INVESTIGATOR"

    # 2. Login
    login_payload = {
        "email": "test_officer@sentinel.gov.in",
        "password": "SecurePassword123!"
    }
    login_res = await client.post("/api/v1/auth/login", json=login_payload)
    assert login_res.status_code == 200
    token_data = login_res.json()
    assert "access_token" in token_data
    assert token_data["token_type"] == "bearer"

    # 3. Test /me with token
    headers = {"Authorization": f"Bearer {token_data['access_token']}"}
    me_res = await client.get("/api/v1/auth/me", headers=headers)
    assert me_res.status_code == 200
    assert me_res.json()["email"] == "test_officer@sentinel.gov.in"

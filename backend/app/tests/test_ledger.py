import secrets
import pytest
from app.services.security.file_validator import calculate_sha256


def test_sha256_hashing_consistency():
    test_bytes = b"CONFIDENTIAL_GOVERNMENT_SCREENING_EVIDENCE"
    h1 = calculate_sha256(test_bytes)
    h2 = calculate_sha256(test_bytes)
    assert h1 == h2
    assert len(h1) == 64

    altered = b"CONFIDENTIAL_GOVERNMENT_SCREENING_EVIDENCF"
    h3 = calculate_sha256(altered)
    assert h1 != h3


@pytest.mark.asyncio
async def test_ledger_verification_flow(client, admin_headers):
    pw = f"Vo!{secrets.token_hex(8)}9A"
    reg = {
        "name": "Verification Officer",
        "email": "vo_ledger@sentinel.gov.in",
        "password": pw,
        "role": "VERIFICATION_OFFICER",
    }
    reg_res = await client.post("/api/v1/auth/register", json=reg, headers=admin_headers)
    assert reg_res.status_code == 200

    login_res = await client.post("/api/v1/auth/login", json={"email": reg["email"], "password": pw})
    assert login_res.status_code == 200
    token = login_res.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    fake_hash = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
    res = await client.post("/api/v1/blockchain/verify-hash", json={"sha256_hash": fake_hash}, headers=headers)
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "NO_PREVIOUS_RECORD"

import io
import secrets
from datetime import datetime, timedelta, timezone
import cv2
import numpy as np
import pytest
from sqlalchemy import text
from app.core.security import _totp_at
from app.tests.auth_test_helpers import get_latest_test_otp, login_with_email_otp


def _make_png_bytes() -> bytes:
    img = np.ones((220, 360, 3), dtype=np.uint8) * 255
    cv2.putText(img, "GOVERNMENT OF INDIA", (20, 40), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 0), 2)
    cv2.putText(img, "PAN: ABCDE1234F", (20, 90), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 0), 2)
    cv2.putText(img, "NAME: ANANYA RAO", (20, 140), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 0), 2)
    cv2.putText(img, "DOB: 01/01/1992", (20, 185), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 0), 2)
    ok, enc = cv2.imencode(".png", img)
    assert ok
    return enc.tobytes()


@pytest.mark.asyncio
async def test_unauthenticated_registration_and_seed_removed(client):
    pw = f"Sec!{secrets.token_hex(8)}9A"
    res = await client.post(
        "/api/v1/auth/register",
        json={"name": "Rogue", "email": "rogue@example.com", "password": pw, "role": "ADMINISTRATOR"},
    )
    assert res.status_code == 403

    seed_res = await client.get("/api/v1/auth/seed-demo-users")
    assert seed_res.status_code == 404


@pytest.mark.asyncio
async def test_weak_password_rejected_and_lockout_enforced(client, admin_headers):
    weak_res = await client.post(
        "/api/v1/auth/register",
        json={"name": "Weak", "email": "weak@example.com", "password": "short", "role": "VERIFICATION_OFFICER"},
        headers=admin_headers,
    )
    assert weak_res.status_code == 422

    pw = f"Lock!{secrets.token_hex(8)}9A"
    email = "locktest@example.com"
    reg = await client.post(
        "/api/v1/auth/register",
        json={"name": "Lock User", "email": email, "password": pw, "role": "VERIFICATION_OFFICER"},
        headers=admin_headers,
    )
    assert reg.status_code == 200
    uid = reg.json()["id"]

    for _ in range(5):
        bad = await client.post("/api/v1/auth/login", json={"email": email, "password": "WrongPassword123!"})
        assert bad.status_code == 401

    locked = await client.post("/api/v1/auth/login", json={"email": email, "password": pw})
    assert locked.status_code == 423

    unlock = await client.post(f"/api/v1/users/{uid}/unlock", headers=admin_headers)
    assert unlock.status_code == 200

    ok = await login_with_email_otp(client, email, pw)
    assert ok.status_code == 200


@pytest.mark.asyncio
async def test_totp_mfa_enrollment_and_login(client, admin_headers):
    pw = f"Mfa!{secrets.token_hex(8)}9A"
    email = "mfa_user@example.com"
    reg = await client.post(
        "/api/v1/auth/register",
        json={"name": "MFA User", "email": email, "password": pw, "role": "INVESTIGATOR"},
        headers=admin_headers,
    )
    assert reg.status_code == 200

    login1 = await login_with_email_otp(client, email, pw)
    hdrs = {"Authorization": f"Bearer {login1.json()['access_token']}"}

    setup = await client.post("/api/v1/auth/mfa/setup", headers=hdrs)
    assert setup.status_code == 200
    secret = setup.json()["manual_key"]

    import time
    code = _totp_at(secret, int(time.time()) // 30)
    enable = await client.post("/api/v1/auth/mfa/enable", json={"code": code}, headers=hdrs)
    assert enable.status_code == 200

    # Step 1 returns OTP challenge; Step 2 returns MFA_REQUIRED (no access token yet)
    ch1 = await client.post("/api/v1/auth/login", json={"email": email, "password": pw})
    assert ch1.status_code == 200
    assert ch1.json()["status"] == "OTP_REQUIRED"
    challenge = await client.post(
        "/api/v1/auth/verify-email-otp",
        json={
            "challenge_id": ch1.json()["challenge_id"],
            "challenge_token": ch1.json()["challenge_token"],
            "otp_code": get_latest_test_otp(email),
        },
    )
    assert challenge.status_code == 200
    assert challenge.json()["status"] == "MFA_REQUIRED"
    assert "access_token" not in challenge.json()

    # Completing enrolled TOTP MFA succeeds
    login2 = await client.post(
        "/api/v1/auth/verify-mfa",
        json={
            "challenge_id": ch1.json()["challenge_id"],
            "challenge_token": ch1.json()["challenge_token"],
            "totp_code": code,
        },
    )
    assert login2.status_code == 200


@pytest.mark.asyncio
async def test_rbac_idor_encryption_and_chains(client, admin_headers, db_session):
    inv_pw = f"Inv!{secrets.token_hex(8)}9A"
    vo_pw = f"Vo!{secrets.token_hex(8)}9A"

    await client.post(
        "/api/v1/auth/register",
        json={"name": "Investigator One", "email": "inv1@example.com", "password": inv_pw, "role": "INVESTIGATOR"},
        headers=admin_headers,
    )
    await client.post(
        "/api/v1/auth/register",
        json={"name": "Verifier One", "email": "vo1@example.com", "password": vo_pw, "role": "VERIFICATION_OFFICER"},
        headers=admin_headers,
    )

    inv_tok = (await login_with_email_otp(client, "inv1@example.com", inv_pw)).json()["access_token"]
    vo_tok = (await login_with_email_otp(client, "vo1@example.com", vo_pw)).json()["access_token"]
    inv_hdr = {"Authorization": f"Bearer {inv_tok}"}
    vo_hdr = {"Authorization": f"Bearer {vo_tok}"}

    # Verification officer cannot create cases or update settings
    assert (await client.post("/api/v1/cases", json={"title": "Blocked"}, headers=vo_hdr)).status_code == 403
    assert (await client.get("/api/v1/audit", headers=vo_hdr)).status_code == 403
    assert (
        await client.put(
            "/api/v1/settings",
            json={
                "face_similarity_threshold": 0.65,
                "ela_anomaly_threshold": 18.0,
                "noise_anomaly_threshold": 22.0,
                "preferred_ocr_engine": "AUTO_SELECT",
                "blockchain_rpc_url": "",
            },
            headers=inv_hdr,
        )
    ).status_code == 403

    # Investigator creates case & uploads valid PNG
    case_res = await client.post(
        "/api/v1/cases",
        json={"title": "Security Audit Case", "biometric_consent_granted": True},
        headers=inv_hdr,
    )
    assert case_res.status_code == 200
    case_id = case_res.json()["case_id"]

    png_bytes = _make_png_bytes()
    upload_res = await client.post(
        "/api/v1/documents/upload",
        data={"case_id": case_id, "doc_type": "PRIMARY_IDENTITY"},
        files={"file": ("id.png", io.BytesIO(png_bytes), "image/png")},
        headers=inv_hdr,
    )
    assert upload_res.status_code == 200
    doc_id = upload_res.json()["document_id"]

    # Reject mismatched extension vs magic bytes (PNG bytes named .pdf)
    bad_ext = await client.post(
        "/api/v1/documents/upload",
        data={"case_id": case_id, "doc_type": "PRIMARY_IDENTITY"},
        files={"file": ("fake.pdf", io.BytesIO(png_bytes), "application/pdf")},
        headers=inv_hdr,
    )
    assert bad_ext.status_code == 400

    # Reject PDF with embedded /JavaScript
    bad_pdf = b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog /JavaScript (app.alert(1)) >>\nendobj\n%%EOF"
    bad_pdf_res = await client.post(
        "/api/v1/documents/upload",
        data={"case_id": case_id, "doc_type": "PRIMARY_IDENTITY"},
        files={"file": ("evil.pdf", io.BytesIO(bad_pdf), "application/pdf")},
        headers=inv_hdr,
    )
    assert bad_pdf_res.status_code == 400

    # Run screening pipeline twice (verify idempotency + encryption + chains)
    proc1 = await client.post(f"/api/v1/screening/process/{case_id}", headers=inv_hdr)
    assert proc1.status_code == 200
    proc2 = await client.post(f"/api/v1/screening/process/{case_id}", headers=inv_hdr)
    assert proc2.status_code == 200

    # Verification officer blocked from unassigned case files and PDF report (IDOR guard)
    assert (await client.get(f"/api/v1/documents/{doc_id}/file", headers=vo_hdr)).status_code == 403
    assert (await client.get(f"/api/v1/reports/{case_id}/download", headers=vo_hdr)).status_code == 403

    # Investigator can fetch decrypted evidence image & PDF dossier
    img_dl = await client.get(f"/api/v1/documents/{doc_id}/file", headers=inv_hdr)
    assert img_dl.status_code == 200
    assert img_dl.content.startswith(b"\x89PNG\r\n\x1a\n")

    pdf_dl = await client.get(f"/api/v1/reports/{case_id}/download", headers=inv_hdr)
    assert pdf_dl.status_code == 200
    assert pdf_dl.content.startswith(b"%PDF")

    # Verify disk encryption & DB column encryption directly
    doc_row = (await db_session.execute(text("SELECT storage_path FROM documents WHERE document_id = :d"), {"d": doc_id})).first()
    assert doc_row is not None
    with open(doc_row[0], "rb") as f:
        raw_disk = f.read()
    assert raw_disk.startswith(b"SENTINEL_ENC_V2:")

    ocr_row = (await db_session.execute(text("SELECT extracted_text, structured_fields FROM ocr_results WHERE document_id = :d"), {"d": doc_id})).first()
    assert ocr_row is not None
    assert str(ocr_row[0]).startswith("enc:v2:")
    assert str(ocr_row[1]).startswith("enc:v2:")

    # Verify Audit HMAC chain & Blockchain hash chain
    audit_chain = await client.get("/api/v1/audit/verify-chain", headers=admin_headers)
    assert audit_chain.status_code == 200
    assert audit_chain.json()["valid"] is True

    ledger_chain = await client.get("/api/v1/blockchain/verify-chain", headers=admin_headers)
    assert ledger_chain.status_code == 200
    assert ledger_chain.json()["valid"] is True

    # Other investigator/officer cannot delete; owner can delete & remove encrypted files
    assert (await client.delete(f"/api/v1/cases/{case_id}", headers=vo_hdr)).status_code == 403
    expired_at = datetime.now(timezone.utc) - timedelta(days=1)
    await db_session.execute(
        text("UPDATE cases SET retention_expires_at = :expiry WHERE case_id = :cid"),
        {"expiry": expired_at, "cid": case_id},
    )
    await db_session.execute(
        text("UPDATE documents SET expires_at = :expiry WHERE case_id = :cid"),
        {"expiry": expired_at, "cid": case_id},
    )
    await db_session.execute(
        text("UPDATE report_artifacts SET expires_at = :expiry WHERE case_id = :cid"),
        {"expiry": expired_at, "cid": case_id},
    )
    await db_session.commit()
    del_res = await client.delete(f"/api/v1/cases/{case_id}", headers=inv_hdr)
    assert del_res.status_code == 200


@pytest.mark.asyncio
async def test_health_endpoint_security_headers_and_postgres_ddl(client):
    res = await client.get("/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "HEALTHY"
    assert res.headers.get("x-content-type-options") == "nosniff"
    assert res.headers.get("x-frame-options") == "DENY"
    assert res.headers.get("referrer-policy") == "strict-origin-when-cross-origin"
    assert "camera=(self)" in (res.headers.get("permissions-policy") or "")

    from sqlalchemy.dialects import postgresql
    from sqlalchemy.schema import CreateTable
    from app.database.base import Base

    pg_dialect = postgresql.dialect()
    for table in Base.metadata.sorted_tables:
        ddl = str(CreateTable(table).compile(dialect=pg_dialect))
        assert "DATETIME" not in ddl.upper()
    forensics_ddl = str(CreateTable(Base.metadata.tables["document_forensics"]).compile(dialect=pg_dialect))
    assert "VARCHAR(64)" in forensics_ddl.upper()

import base64
import io
import json
import logging
import os
import secrets
import time
from datetime import datetime, timedelta, timezone
import cv2
import numpy as np
import pytest
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool
from app.core.config import Settings, settings
from app.core.crypto import (
    FILE_MAGIC_HEADER_V1,
    FILE_MAGIC_HEADER_V2,
    TEXT_PREFIX_V1,
    _derive_subkey,
    crypto_service,
)
from app.core.logging_utils import PIIRedactionFilter
from app.core.security import _totp_at, get_password_hash
from app.database.base import Base
from app.database.session import get_db
from app.main import app
from app.models.audit import AuditLog
from app.models.case import ScreeningCase
from app.models.document import Document
from app.models.report import ReportArtifact
from app.models.user import User, UserRole
from app.services.security.audit_service import audit_service
from app.services.security.pii_redactor import redact_pii
from app.services.security.retention_service import retention_service
from app.services.storage.storage_service import storage_service


def _make_sample_png() -> bytes:
    img = np.ones((220, 360, 3), dtype=np.uint8) * 255
    cv2.putText(img, "IDENTITY DOCUMENT TEST", (20, 40), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (0, 0, 0), 2)
    cv2.putText(img, "PAN: ABCDE1234F", (20, 95), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (0, 0, 0), 2)
    cv2.putText(img, "REF: PHASE2B", (20, 145), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (0, 0, 0), 2)
    ok, enc = cv2.imencode(".png", img)
    assert ok
    return enc.tobytes()


def _encrypt_legacy_v1_bytes(plaintext: bytes, secret_key: str) -> bytes:
    nonce = os.urandom(12)
    key = _derive_subkey(b"sentinel-aes256-gcm-data-at-rest", secret_key)
    ct = AESGCM(key).encrypt(nonce, plaintext, None)
    return FILE_MAGIC_HEADER_V1 + nonce + ct


def _encrypt_legacy_v1_text(plaintext: str, secret_key: str) -> str:
    nonce = os.urandom(12)
    key = _derive_subkey(b"sentinel-aes256-gcm-data-at-rest", secret_key)
    ct = AESGCM(key).encrypt(nonce, plaintext.encode("utf-8"), None)
    return TEXT_PREFIX_V1 + base64.urlsafe_b64encode(nonce + ct).decode("ascii")


def test_v1_backward_compatibility_and_v2_gcm_integrity(monkeypatch):
    k1_secret = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode("ascii")
    k2_secret = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode("ascii")

    monkeypatch.setattr(settings, "ENCRYPTION_ACTIVE_KEY_ID", "k1")
    monkeypatch.setattr(settings, "DATA_ENCRYPTION_KEY", k1_secret)
    monkeypatch.setattr(settings, "DATA_ENCRYPTION_KEYS_JSON", None)

    legacy_file_cipher = _encrypt_legacy_v1_bytes(b"LEGACY_EVIDENCE_BYTES", k1_secret)
    legacy_text_cipher = _encrypt_legacy_v1_text("LEGACY_OCR_FIELD", k1_secret)

    assert crypto_service.decrypt_bytes(legacy_file_cipher) == b"LEGACY_EVIDENCE_BYTES"
    assert crypto_service.decrypt_text(legacy_text_cipher) == "LEGACY_OCR_FIELD"

    # Rotate active key to k2 while retaining k1 in env keyring
    monkeypatch.setattr(settings, "ENCRYPTION_ACTIVE_KEY_ID", "k2")
    monkeypatch.setattr(settings, "DATA_ENCRYPTION_KEY", k2_secret)
    monkeypatch.setattr(settings, "DATA_ENCRYPTION_KEYS_JSON", json.dumps({"k1": k1_secret, "k2": k2_secret}))

    # Legacy V1 records remain readable after key rotation
    assert crypto_service.decrypt_bytes(legacy_file_cipher) == b"LEGACY_EVIDENCE_BYTES"
    assert crypto_service.decrypt_text(legacy_text_cipher) == "LEGACY_OCR_FIELD"

    # New encryptions use V2 with key identifier metadata
    v2_bytes = crypto_service.encrypt_bytes(b"CURRENT_EVIDENCE_BYTES")
    assert v2_bytes.startswith(FILE_MAGIC_HEADER_V2)
    assert crypto_service.inspect_bytes_metadata(v2_bytes)["kid"] == "k2"
    assert crypto_service.decrypt_bytes(v2_bytes) == b"CURRENT_EVIDENCE_BYTES"

    v2_text = crypto_service.encrypt_text("CURRENT_SECRET_TEXT")
    assert v2_text.startswith("enc:v2:k2:")
    assert crypto_service.inspect_text_metadata(v2_text)["kid"] == "k2"
    assert crypto_service.decrypt_text(v2_text) == "CURRENT_SECRET_TEXT"

    # Tampering with V2 metadata header ('k2' -> 'k1') must fail GCM tag verification
    tampered_bytes = v2_bytes.replace(b'"kid":"k2"', b'"kid":"k1"', 1)
    with pytest.raises((InvalidTag, ValueError)):
        crypto_service.decrypt_bytes(tampered_bytes)

    tampered_text = v2_text.replace("enc:v2:k2:", "enc:v2:k1:", 1)
    with pytest.raises((InvalidTag, ValueError)):
        crypto_service.decrypt_text(tampered_text)

    # Re-encrypt V1 payloads to active V2 key
    rotated_bytes, changed_b = crypto_service.reencrypt_bytes(legacy_file_cipher)
    rotated_text, changed_t = crypto_service.reencrypt_text(legacy_text_cipher)
    assert changed_b is True and changed_t is True
    assert crypto_service.inspect_bytes_metadata(rotated_bytes)["kid"] == "k2"
    assert crypto_service.inspect_text_metadata(rotated_text)["kid"] == "k2"
    assert crypto_service.decrypt_bytes(rotated_bytes) == b"LEGACY_EVIDENCE_BYTES"
    assert crypto_service.decrypt_text(rotated_text) == "LEGACY_OCR_FIELD"

    # Idempotent re-encryption skips already current records
    _, changed_again = crypto_service.reencrypt_bytes(rotated_bytes)
    assert changed_again is False


def test_production_keyring_validation_rejects_weak_or_missing_keys():
    k1 = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode("ascii")
    k2 = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode("ascii")
    hmac_key = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode("ascii")
    jwt_sec = secrets.token_hex(32)

    cfg = Settings(
        ENVIRONMENT="production",
        SECRET_KEY=jwt_sec,
        AUDIT_HMAC_KEY=hmac_key,
        ENCRYPTION_ACTIVE_KEY_ID="k2",
        DATA_ENCRYPTION_KEYS_JSON=json.dumps({"k1": k1, "k2": k2}),
    )
    assert cfg.resolved_encryption_keyring() == {"k1": k1, "k2": k2}

    with pytest.raises(ValueError):
        Settings(
            ENVIRONMENT="production",
            SECRET_KEY=jwt_sec,
            AUDIT_HMAC_KEY=hmac_key,
            ENCRYPTION_ACTIVE_KEY_ID="../bad",
            DATA_ENCRYPTION_KEY=k1,
        )

    with pytest.raises(ValueError):
        Settings(
            ENVIRONMENT="production",
            SECRET_KEY=jwt_sec,
            AUDIT_HMAC_KEY=hmac_key,
            ENCRYPTION_ACTIVE_KEY_ID="k2",
            DATA_ENCRYPTION_KEYS_JSON=json.dumps({"k1": "short", "k2": k2}),
        )


@pytest.mark.asyncio
async def test_key_rotation_api_reencryption_and_no_key_exposure(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "STORAGE_DIR", str(tmp_path / "evidence"))
    monkeypatch.setattr(settings, "DERIVED_DIR", str(tmp_path / "derived"))
    monkeypatch.setattr(settings, "REPORTS_DIR", str(tmp_path / "reports"))

    k1_secret = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode("ascii")
    k2_secret = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode("ascii")
    audit_hmac_secret = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode("ascii")
    monkeypatch.setattr(settings, "AUDIT_HMAC_KEY", audit_hmac_secret)
    monkeypatch.setattr(settings, "ENCRYPTION_ACTIVE_KEY_ID", "k1")
    monkeypatch.setattr(settings, "DATA_ENCRYPTION_KEY", k1_secret)
    monkeypatch.setattr(settings, "DATA_ENCRYPTION_KEYS_JSON", None)

    iso_engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        echo=False,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    IsoSessionLocal = async_sessionmaker(bind=iso_engine, class_=AsyncSession, expire_on_commit=False)

    async def iso_override_get_db():
        async with IsoSessionLocal() as session:
            try:
                yield session
                await session.commit()
            except Exception:
                await session.rollback()
                raise

    async with iso_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    iso_admin_pw = f"RotAdm!{secrets.token_hex(8)}9A"
    async with IsoSessionLocal() as s:
        s.add(
            User(
                name="Rotation Security Admin",
                email="rot_admin@example.com",
                role=UserRole.ADMINISTRATOR.value,
                password_hash=get_password_hash(iso_admin_pw),
                is_active=True,
            )
        )
        await s.commit()

    prev_override = app.dependency_overrides.get(get_db)
    app.dependency_overrides[get_db] = iso_override_get_db
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as iso_client:
            adm_tok = (
                await iso_client.post(
                    "/api/v1/auth/login", json={"email": "rot_admin@example.com", "password": iso_admin_pw}
                )
            ).json()["access_token"]
            iso_admin_headers = {"Authorization": f"Bearer {adm_tok}"}

            inv_pw = f"Rot!{secrets.token_hex(8)}9A"
            reg = await iso_client.post(
                "/api/v1/auth/register",
                json={
                    "name": "Rotation Inv",
                    "email": "rot_inv@example.com",
                    "password": inv_pw,
                    "role": "INVESTIGATOR",
                },
                headers=iso_admin_headers,
            )
            assert reg.status_code == 200
            inv_tok = (
                await iso_client.post(
                    "/api/v1/auth/login", json={"email": "rot_inv@example.com", "password": inv_pw}
                )
            ).json()["access_token"]
            inv_hdr = {"Authorization": f"Bearer {inv_tok}"}

            # Enable MFA under k1 so user totp_secret is encrypted under k1
            setup = await iso_client.post("/api/v1/auth/mfa/setup", headers=inv_hdr)
            assert setup.status_code == 200
            totp_secret = setup.json()["manual_key"]
            assert (
                await iso_client.post(
                    "/api/v1/auth/mfa/enable",
                    json={"code": _totp_at(totp_secret, int(time.time()) // 30)},
                    headers=inv_hdr,
                )
            ).status_code == 200

            # Create case, upload file, run screening, and export report under k1
            case_res = await iso_client.post("/api/v1/cases", json={"title": "Key Rotation Case"}, headers=inv_hdr)
            case_id = case_res.json()["case_id"]
            up_res = await iso_client.post(
                "/api/v1/documents/upload",
                data={"case_id": case_id, "doc_type": "PRIMARY_IDENTITY"},
                files={"file": ("rot.png", io.BytesIO(_make_sample_png()), "image/png")},
                headers=inv_hdr,
            )
            assert up_res.status_code == 200
            doc_id = up_res.json()["document_id"]
            assert (await iso_client.post(f"/api/v1/screening/process/{case_id}", headers=inv_hdr)).status_code == 200
            rep_res = await iso_client.get(f"/api/v1/reports/{case_id}/download", headers=inv_hdr)
            assert rep_res.status_code == 200
            report_id = rep_res.headers["x-report-artifact-id"]

            # Rotate active key to k2 while retaining k1 as previous valid key
            monkeypatch.setattr(settings, "ENCRYPTION_ACTIVE_KEY_ID", "k2")
            monkeypatch.setattr(settings, "DATA_ENCRYPTION_KEY", k2_secret)
            monkeypatch.setattr(
                settings, "DATA_ENCRYPTION_KEYS_JSON", json.dumps({"k1": k1_secret, "k2": k2_secret})
            )

            # Investigator forbidden from key management endpoints
            assert (await iso_client.get("/api/v1/security/keys/status", headers=inv_hdr)).status_code == 403
            assert (
                await iso_client.post("/api/v1/security/keys/reencrypt", json={"dry_run": True}, headers=inv_hdr)
            ).status_code == 403

            # Existing k1 document and report remain readable after rotation
            dl_before = await iso_client.get(f"/api/v1/documents/{doc_id}/file", headers=inv_hdr)
            assert dl_before.status_code == 200
            assert dl_before.content.startswith(b"\x89PNG")
            rep_before = await iso_client.get(f"/api/v1/reports/artifacts/{report_id}/download", headers=inv_hdr)
            assert rep_before.status_code == 200
            assert rep_before.content.startswith(b"%PDF")

            # Status must list key IDs only and never expose secret values
            status_res = await iso_client.get("/api/v1/security/keys/status", headers=iso_admin_headers)
            assert status_res.status_code == 200
            status_text = json.dumps(status_res.json())
            assert k1_secret not in status_text and k2_secret not in status_text
            assert status_res.json()["active_key_id"] == "k2"
            assert status_res.json()["pending_reencryption"]["documents"] >= 1

            # Dry-run reports pending items without altering files
            dry_res = await iso_client.post(
                "/api/v1/security/keys/reencrypt", json={"dry_run": True}, headers=iso_admin_headers
            )
            assert dry_res.status_code == 200
            assert dry_res.json()["dry_run"] is True
            assert dry_res.json()["reencrypted"]["documents"] >= 1

            async with IsoSessionLocal() as check_session:
                doc_path = (
                    await check_session.execute(
                        text("SELECT storage_path FROM documents WHERE document_id = :d"), {"d": doc_id}
                    )
                ).scalar()
            assert crypto_service.inspect_bytes_metadata(storage_service.read_raw_bytes(doc_path))["kid"] == "k1"

            # Controlled re-encryption moves disk files & encrypted DB columns to k2
            rot_res = await iso_client.post(
                "/api/v1/security/keys/reencrypt", json={"dry_run": False}, headers=iso_admin_headers
            )
            assert rot_res.status_code == 200
            rot_body = rot_res.json()
            assert rot_body["reencrypted"]["documents"] >= 1
            assert rot_body["reencrypted"]["ocr_records"] >= 1
            assert rot_body["reencrypted"]["reports"] >= 1
            assert rot_body["reencrypted"]["user_mfa_secrets"] >= 1

            assert crypto_service.inspect_bytes_metadata(storage_service.read_raw_bytes(doc_path))["kid"] == "k2"
            async with IsoSessionLocal() as check_session2:
                ocr_raw = (
                    await check_session2.execute(
                        text("SELECT extracted_text FROM ocr_results WHERE document_id = :d"), {"d": doc_id}
                    )
                ).scalar()
            assert str(ocr_raw).startswith("enc:v2:k2:")

            # Retire k1 completely; k2 must still decrypt re-encrypted document, report, and MFA TOTP
            monkeypatch.setattr(settings, "DATA_ENCRYPTION_KEYS_JSON", json.dumps({"k2": k2_secret}))
            dl_after = await iso_client.get(f"/api/v1/documents/{doc_id}/file", headers=inv_hdr)
            assert dl_after.status_code == 200
            assert dl_after.content.startswith(b"\x89PNG")
            rep_after = await iso_client.get(f"/api/v1/reports/artifacts/{report_id}/download", headers=inv_hdr)
            assert rep_after.status_code == 200
            assert rep_after.content.startswith(b"%PDF")
            mfa_login = await iso_client.post(
                "/api/v1/auth/login",
                json={
                    "email": "rot_inv@example.com",
                    "password": inv_pw,
                    "totp_code": _totp_at(totp_secret, int(time.time()) // 30),
                },
            )
            assert mfa_login.status_code == 200

            # Verify audit chain remains valid
            audit_chain = await iso_client.get("/api/v1/audit/verify-chain", headers=iso_admin_headers)
            assert audit_chain.status_code == 200 and audit_chain.json()["valid"] is True

            expired_at = datetime.now(timezone.utc) - timedelta(days=1)
            async with IsoSessionLocal() as session:
                retained_case = (
                    await session.execute(
                        select(ScreeningCase).where(ScreeningCase.case_id == case_id)
                    )
                ).scalar_one()
                retained_case.retention_expires_at = expired_at
                retained_documents = (
                    await session.execute(select(Document).where(Document.case_id == case_id))
                ).scalars().all()
                for document in retained_documents:
                    document.expires_at = expired_at
                retained_reports = (
                    await session.execute(select(ReportArtifact).where(ReportArtifact.case_id == case_id))
                ).scalars().all()
                for artifact in retained_reports:
                    artifact.expires_at = expired_at
                await session.commit()
            assert (await iso_client.delete(f"/api/v1/cases/{case_id}", headers=iso_admin_headers)).status_code == 200
    finally:
        if prev_override is not None:
            app.dependency_overrides[get_db] = prev_override
        else:
            app.dependency_overrides.pop(get_db, None)
        await iso_engine.dispose()


@pytest.mark.asyncio
async def test_retention_policy_legal_hold_dry_run_and_secure_deletion(
    client, admin_headers, db_session, tmp_path, monkeypatch
):
    monkeypatch.setattr(settings, "STORAGE_DIR", str(tmp_path / "evidence"))
    monkeypatch.setattr(settings, "DERIVED_DIR", str(tmp_path / "derived"))
    monkeypatch.setattr(settings, "REPORTS_DIR", str(tmp_path / "reports"))
    monkeypatch.setattr(settings, "SECURE_DELETE_PASSES", 2)

    # Configure custom retention policy
    cfg_res = await client.put(
        "/api/v1/settings",
        json={
            "face_similarity_threshold": 0.60,
            "ela_anomaly_threshold": 18.0,
            "noise_anomaly_threshold": 22.0,
            "preferred_ocr_engine": "AUTO_SELECT",
            "blockchain_rpc_url": "",
            "evidence_retention_days": 14,
            "report_retention_days": 5,
            "auto_purge_enabled": True,
        },
        headers=admin_headers,
    )
    assert cfg_res.status_code == 200
    assert cfg_res.json()["evidence_retention_days"] == 14
    assert cfg_res.json()["report_retention_days"] == 5

    case_res = await client.post("/api/v1/cases", json={"title": "Retention Lifecycle Case"}, headers=admin_headers)
    case_id = case_res.json()["case_id"]
    up_res = await client.post(
        "/api/v1/documents/upload",
        data={"case_id": case_id, "doc_type": "PRIMARY_IDENTITY"},
        files={"file": ("ret.png", io.BytesIO(_make_sample_png()), "image/png")},
        headers=admin_headers,
    )
    assert up_res.status_code == 200
    doc_id = up_res.json()["document_id"]
    assert up_res.json()["expires_at"] is not None

    assert (await client.post(f"/api/v1/screening/process/{case_id}", headers=admin_headers)).status_code == 200
    rep_res = await client.get(f"/api/v1/reports/{case_id}/download", headers=admin_headers)
    assert rep_res.status_code == 200
    report_id = rep_res.headers["x-report-artifact-id"]

    # Record paths before expiration
    doc_obj = (await db_session.execute(select(Document).where(Document.document_id == doc_id))).scalars().first()
    rep_obj = (await db_session.execute(select(ReportArtifact).where(ReportArtifact.id == report_id))).scalars().first()
    storage_file = doc_obj.storage_path
    derived_file = doc_obj.derived_path
    report_file = rep_obj.file_path
    assert os.path.exists(storage_file)
    assert os.path.exists(report_file)

    # Place authorized legal hold on case & verify delete is blocked (423)
    hold_res = await client.post(
        f"/api/v1/retention/cases/{case_id}/legal-hold",
        json={"hold": True, "reason": "Pending judicial inquiry"},
        headers=admin_headers,
    )
    assert hold_res.status_code == 200
    assert hold_res.json()["legal_hold"] is True
    assert (await client.delete(f"/api/v1/cases/{case_id}", headers=admin_headers)).status_code == 423

    # Simulate past expiration for both document and report while under legal hold
    past_time = datetime.now(timezone.utc) - timedelta(days=2)
    doc_obj.expires_at = past_time
    rep_obj.expires_at = past_time
    retained_case = (
        await db_session.execute(select(ScreeningCase).where(ScreeningCase.case_id == case_id))
    ).scalar_one()
    retained_case.retention_expires_at = past_time
    await db_session.commit()

    # Dry-run shows held items skipped
    dry_res = await client.post("/api/v1/retention/purge", json={"dry_run": True}, headers=admin_headers)
    assert dry_res.status_code == 200
    assert any(d["document_id"] == doc_id for d in dry_res.json()["skipped_legal_hold_documents"])
    assert any(r["report_id"] == report_id for r in dry_res.json()["skipped_legal_hold_reports"])

    # Live purge while held must NOT delete files
    held_purge = await client.post("/api/v1/retention/purge", json={"dry_run": False}, headers=admin_headers)
    assert held_purge.status_code == 200
    assert os.path.exists(storage_file)
    assert os.path.exists(report_file)
    assert (await client.get(f"/api/v1/documents/{doc_id}/file", headers=admin_headers)).status_code == 200

    # Release legal hold, test dry-run shows WOULD_DELETE without deleting yet
    rel_res = await client.post(
        f"/api/v1/retention/cases/{case_id}/legal-hold",
        json={"hold": False, "reason": "Hold lifted"},
        headers=admin_headers,
    )
    assert rel_res.status_code == 200
    db_session.expire_all()

    dry2 = await client.post("/api/v1/retention/purge", json={"dry_run": True}, headers=admin_headers)
    assert dry2.status_code == 200
    assert any(d["document_id"] == doc_id for d in dry2.json()["deleted_documents"])
    assert any(r["report_id"] == report_id for r in dry2.json()["deleted_reports"])
    assert os.path.exists(storage_file)

    # Simulate scheduled background deletion job (actor_user=None)
    sched_res = await retention_service.run_purge_cycle(db_session, dry_run=False, actor_user=None)
    assert any(d["document_id"] == doc_id for d in sched_res["deleted_documents"])
    assert any(r["report_id"] == report_id for r in sched_res["deleted_reports"])

    # Files securely removed from disk
    assert not os.path.exists(storage_file)
    if derived_file:
        assert not os.path.exists(derived_file)
    assert not os.path.exists(report_file)

    # API access to deleted evidence, deleted report artifact, and re-export/re-screen blocked (410 Gone)
    assert (await client.get(f"/api/v1/documents/{doc_id}/file", headers=admin_headers)).status_code == 410
    assert (await client.get(f"/api/v1/reports/artifacts/{report_id}/download", headers=admin_headers)).status_code == 410
    assert (await client.get(f"/api/v1/reports/{case_id}/download", headers=admin_headers)).status_code == 410
    assert (await client.post(f"/api/v1/screening/process/{case_id}", headers=admin_headers)).status_code == 410

    # Audit log recorded secure deletions & passes integrity chain
    actions = (
        await db_session.execute(select(AuditLog.action).order_by(AuditLog.sequence_num.desc()).limit(25))
    ).scalars().all()
    assert "SECURE_DELETE_DOCUMENT" in actions
    assert "SECURE_DELETE_REPORT" in actions
    assert "RETENTION_PURGE_EXECUTED" in actions
    assert (await client.get("/api/v1/audit/verify-chain", headers=admin_headers)).json()["valid"] is True

    assert (await client.delete(f"/api/v1/cases/{case_id}", headers=admin_headers)).status_code == 200


@pytest.mark.asyncio
async def test_audit_and_application_log_pii_redaction(client, admin_headers, db_session, caplog):
    sample_email = "citizen.test@example.org"
    sample_aadhaar = "2345 6789 0123"
    sample_pan = "ABCDE1234F"
    sample_phone = "+91 9876543210"
    sample_passport = "Z1234567"
    sample_pwd = "SecretPassphrase#99"
    sample_jwt = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.signaturevalue123"

    raw_text = (
        f"email={sample_email}, aadhaar={sample_aadhaar}, pan={sample_pan}, "
        f"phone={sample_phone}, passport={sample_passport}, password={sample_pwd}, "
        f"Authorization: Bearer {sample_jwt}, "
        f"db=postgresql+asyncpg://sentinel_admin:SuperDbPass99@localhost:5432/sentinel_db, "
        f"case=CAS-1A2B3C4D, doc_id=550e8400-e29b-41d4-a716-446655440000"
    )
    redacted = redact_pii(raw_text)
    assert sample_email not in redacted
    assert sample_aadhaar not in redacted
    assert sample_pan not in redacted
    assert "9876543210" not in redacted
    assert sample_passport not in redacted
    assert sample_pwd not in redacted
    assert sample_jwt not in redacted
    assert "SuperDbPass99" not in redacted
    # Operational identifiers remain intact for investigations
    assert "CAS-1A2B3C4D" in redacted
    assert "550e8400-e29b-41d4-a716-446655440000" in redacted

    # Write an audit entry containing accidental PII and verify persistence + HMAC chain
    await audit_service.log_event(
        db_session,
        action="INVESTIGATION_NOTE",
        user_id="550e8400-e29b-41d4-a716-446655440000",
        user_name="Investigator Alpha",
        user_role="INVESTIGATOR",
        resource="CAS-1A2B3C4D",
        status="SUCCESS",
        ip_address="127.0.0.1",
        details=f"Subject phone {sample_phone}, Aadhaar {sample_aadhaar}, email {sample_email}, token={sample_jwt}",
        commit=True,
    )

    audit_res = await client.get("/api/v1/audit?limit=5", headers=admin_headers)
    assert audit_res.status_code == 200
    latest = audit_res.json()[0]
    assert latest["resource"] == "CAS-1A2B3C4D"
    assert sample_email not in (latest["details"] or "")
    assert sample_aadhaar not in (latest["details"] or "")
    assert "9876543210" not in (latest["details"] or "")
    assert sample_jwt not in (latest["details"] or "")
    assert "[REDACTED_EMAIL]" in (latest["details"] or "")
    assert "[REDACTED_AADHAAR]" in (latest["details"] or "")

    assert (await client.get("/api/v1/audit/verify-chain", headers=admin_headers)).json()["valid"] is True

    # Application logger + exception traceback redaction
    test_logger = logging.getLogger("sentinel.app")
    if not any(isinstance(f, PIIRedactionFilter) for f in test_logger.filters):
        test_logger.addFilter(PIIRedactionFilter())

    with caplog.at_level(logging.ERROR, logger="sentinel.app"):
        try:
            raise RuntimeError(f"OCR crash on email={sample_email} pan={sample_pan} password={sample_pwd}")
        except RuntimeError:
            test_logger.exception("Pipeline error for %s", sample_aadhaar)

    log_blob = "\n".join(r.message + "\n" + (r.exc_text or "") for r in caplog.records)
    assert sample_email not in log_blob
    assert sample_pan not in log_blob
    assert sample_pwd not in log_blob
    assert sample_aadhaar not in log_blob
    assert "[REDACTED_EMAIL]" in log_blob
    assert "[REDACTED_AADHAAR]" in log_blob

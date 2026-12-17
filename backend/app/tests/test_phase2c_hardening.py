import base64
import io
import json
import secrets
from datetime import datetime, timedelta, timezone
import cv2
import numpy as np
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool
from app.main import app as fastapi_app
from app.core.config import Settings, settings
from app.core.crypto import crypto_service
from app.core.security import get_password_hash
from app.database.base import Base
from app.database.session import get_db
from app.models.document import Document
from app.models.report import ReportArtifact
from app.models.user import User, UserRole
from app.services.security.audit_service import audit_service
from app.services.security.retention_service import RetentionService, retention_service


def _make_synthetic_png() -> bytes:
    img = np.ones((200, 320, 3), dtype=np.uint8) * 255
    cv2.putText(img, "SYNTHETIC SAMPLE DOC", (15, 45), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 0), 2)
    cv2.putText(img, "REF: PHASE2C TEST", (15, 100), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 0), 2)
    ok, enc = cv2.imencode(".png", img)
    assert ok
    return enc.tobytes()


@pytest_asyncio.fixture
async def isolated_encryption_env(tmp_path, monkeypatch):
    """Isolated database + storage for the bulk re-encrypt test.

    The shared session-scoped test DB accumulates rows from other test modules;
    a bulk re-encrypt would then attempt to touch files stored outside the
    current test's designated storage root and be correctly rejected. This
    fixture gives the test its own engine/session/client so the bulk operation
    only ever sees its own evidence.
    """
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        echo=False,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    IsoSession = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    admin_email = f"phase2c_iso_{secrets.token_hex(4)}@example.com"
    admin_password = f"P2C!{secrets.token_hex(8)}9A"
    async with IsoSession() as session:
        session.add(
            User(
                name="Phase2C Isolated Admin",
                email=admin_email,
                role=UserRole.ADMINISTRATOR.value,
                password_hash=get_password_hash(admin_password),
                is_active=True,
            )
        )
        await session.commit()

    async def override_get_db():
        async with IsoSession() as session:
            try:
                yield session
                await session.commit()
            except Exception:
                await session.rollback()
                raise

    previous_override = fastapi_app.dependency_overrides.get(get_db)
    fastapi_app.dependency_overrides[get_db] = override_get_db

    monkeypatch.setattr(settings, "STORAGE_DIR", str(tmp_path / "evidence"))
    monkeypatch.setattr(settings, "DERIVED_DIR", str(tmp_path / "derived"))
    monkeypatch.setattr(settings, "REPORTS_DIR", str(tmp_path / "reports"))

    try:
        async with AsyncClient(
            transport=ASGITransport(app=fastapi_app), base_url="http://testserver"
        ) as client:
            login = await client.post(
                "/api/v1/auth/login",
                json={"email": admin_email, "password": admin_password},
            )
            assert login.status_code == 200
            headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
            async with IsoSession() as session:
                yield client, headers, session, tmp_path
    finally:
        fastapi_app.dependency_overrides[get_db] = previous_override
        await engine.dispose()


@pytest.mark.asyncio
async def test_sensitive_case_and_analysis_fields_encrypted_at_rest_and_searchable(
    isolated_encryption_env,
):
    client, admin_headers, db_session, tmp_path = isolated_encryption_env

    case_title = "Phase2C Encrypted Case Alpha"
    case_notes = "Confidential synthetic assessment notes 2C"
    create_res = await client.post(
        "/api/v1/cases",
        json={"title": case_title, "notes": case_notes, "biometric_consent_granted": True},
        headers=admin_headers,
    )
    assert create_res.status_code == 200
    case_id = create_res.json()["case_id"]

    up_res = await client.post(
        "/api/v1/documents/upload",
        data={"case_id": case_id, "doc_type": "PRIMARY_IDENTITY"},
        files={"file": ("p2c.png", io.BytesIO(_make_synthetic_png()), "image/png")},
        headers=admin_headers,
    )
    assert up_res.status_code == 200
    assert (await client.post(f"/api/v1/screening/process/{case_id}", headers=admin_headers)).status_code == 200

    # Raw DB columns for case title, summary_notes, face_analysis, qr_mrz_analysis, cross_document_analysis must be V2 encrypted
    raw_case = (
        await db_session.execute(
            text("SELECT title, summary_notes FROM cases WHERE case_id = :cid"), {"cid": case_id}
        )
    ).first()
    assert raw_case is not None
    assert str(raw_case[0]).startswith("enc:v2:")
    assert str(raw_case[1]).startswith("enc:v2:")
    assert case_title not in str(raw_case[0])
    assert case_notes not in str(raw_case[1])

    raw_analysis = (
        await db_session.execute(
            text(
                "SELECT face_analysis, qr_mrz_analysis, cross_document_analysis "
                "FROM case_analyses WHERE case_id = :cid"
            ),
            {"cid": case_id},
        )
    ).first()
    assert raw_analysis is not None
    assert str(raw_analysis[0]).startswith("enc:v2:")
    assert str(raw_analysis[1]).startswith("enc:v2:")
    assert str(raw_analysis[2]).startswith("enc:v2:")

    # Encrypted title search filtering remains functional
    search_hit = await client.get("/api/v1/cases?search=Encrypted+Case+Alpha", headers=admin_headers)
    assert search_hit.status_code == 200
    assert any(c["case_id"] == case_id and c["title"] == case_title for c in search_hit.json())

    search_miss = await client.get("/api/v1/cases?search=NonexistentToken999", headers=admin_headers)
    assert search_miss.status_code == 200
    assert not any(c["case_id"] == case_id for c in search_miss.json())

    # Decrypted API view & DocumentForensic telemetry remain intact
    get_res = await client.get(f"/api/v1/cases/{case_id}", headers=admin_headers)
    assert get_res.status_code == 200
    body = get_res.json()
    assert body["title"] == case_title
    assert body["summary_notes"] == case_notes
    assert body["analysis"]["face_analysis"]["match_status"]
    assert "qr_analysis" in body["analysis"]["qr_mrz_analysis"]
    assert body["documents"][0]["forensic_result"]["ela_anomaly_detected"]

    # Backward compatibility: legacy unencrypted plaintext rows remain readable & upgrade cleanly on re-encrypt
    await db_session.execute(
        text("UPDATE cases SET title = :t WHERE case_id = :cid"),
        {"t": "Legacy Plaintext Title", "cid": case_id},
    )
    await db_session.execute(
        text("UPDATE case_analyses SET face_analysis = :fa WHERE case_id = :cid"),
        {"fa": json.dumps({"match_status": "INCONCLUSIVE", "confidence": 0.0}), "cid": case_id},
    )
    await db_session.commit()

    legacy_get = await client.get(f"/api/v1/cases/{case_id}", headers=admin_headers)
    assert legacy_get.status_code == 200
    assert legacy_get.json()["title"] == "Legacy Plaintext Title"
    assert legacy_get.json()["analysis"]["face_analysis"]["match_status"] == "INCONCLUSIVE"

    reenc = await client.post("/api/v1/security/keys/reencrypt", json={"dry_run": False}, headers=admin_headers)
    assert reenc.status_code == 200, reenc.text
    assert reenc.json()["reencrypted"]["cases"] >= 1
    assert reenc.json()["reencrypted"]["case_analyses"] >= 1

    upgraded_title = (
        await db_session.execute(text("SELECT title FROM cases WHERE case_id = :cid"), {"cid": case_id})
    ).scalar()
    assert str(upgraded_title).startswith("enc:v2:")

    expired_at = datetime.now(timezone.utc) - timedelta(days=1)
    await db_session.execute(
        text("UPDATE cases SET retention_expires_at = :expiry WHERE case_id = :cid"),
        {"expiry": expired_at, "cid": case_id},
    )
    await db_session.execute(
        text("UPDATE documents SET expires_at = :expiry WHERE case_id = :cid"),
        {"expiry": expired_at, "cid": case_id},
    )
    await db_session.commit()
    assert (await client.delete(f"/api/v1/cases/{case_id}", headers=admin_headers)).status_code == 200


@pytest.mark.asyncio
async def test_independent_audit_hmac_key_enforcement_and_dek_rotation_isolation(monkeypatch):
    jwt_key = secrets.token_hex(32)
    dek1 = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode("ascii")
    dek2 = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode("ascii")
    hmac1 = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode("ascii")
    hmac2 = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode("ascii")

    # Production must reject missing, shared, or weak AUDIT_HMAC_KEY
    with pytest.raises(ValueError):
        Settings(ENVIRONMENT="production", SECRET_KEY=jwt_key, DATA_ENCRYPTION_KEY=dek1, AUDIT_HMAC_KEY=None)
    with pytest.raises(ValueError):
        Settings(ENVIRONMENT="production", SECRET_KEY=jwt_key, DATA_ENCRYPTION_KEY=dek1, AUDIT_HMAC_KEY="short")
    with pytest.raises(ValueError):
        Settings(ENVIRONMENT="production", SECRET_KEY=jwt_key, DATA_ENCRYPTION_KEY=dek1, AUDIT_HMAC_KEY=dek1)
    with pytest.raises(ValueError):
        Settings(ENVIRONMENT="production", SECRET_KEY=jwt_key, DATA_ENCRYPTION_KEY=dek1, AUDIT_HMAC_KEY=jwt_key)

    valid_prod = Settings(
        ENVIRONMENT="production",
        SECRET_KEY=jwt_key,
        DATA_ENCRYPTION_KEY=dek1,
        AUDIT_HMAC_KEY=hmac1,
    )
    assert valid_prod.resolved_audit_hmac_keys() == [hmac1]

    # Isolate audit DB to verify cryptographic key independence across DEK and Audit Key rotations
    iso_engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        echo=False,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    IsoSession = async_sessionmaker(bind=iso_engine, class_=AsyncSession, expire_on_commit=False)
    async with iso_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    try:
        monkeypatch.setattr(settings, "ENCRYPTION_ACTIVE_KEY_ID", "k1")
        monkeypatch.setattr(settings, "DATA_ENCRYPTION_KEY", dek1)
        monkeypatch.setattr(settings, "DATA_ENCRYPTION_KEYS_JSON", None)
        monkeypatch.setattr(settings, "AUDIT_HMAC_KEY", hmac1)
        monkeypatch.setattr(settings, "AUDIT_HMAC_PREVIOUS_KEYS_JSON", None)

        # HMAC computed using DEK must NOT verify under independent AUDIT_HMAC_KEY
        monkeypatch.setattr(settings, "AUDIT_HMAC_KEY", dek1)
        forged_with_dek = crypto_service.compute_chain_hmac("1|0|ts|TEST||res|SUCCESS|ok")
        monkeypatch.setattr(settings, "AUDIT_HMAC_KEY", hmac1)
        assert crypto_service.verify_chain_hmac("1|0|ts|TEST||res|SUCCESS|ok", forged_with_dek) is False

        async with IsoSession() as db:
            await audit_service.log_event(db, action="PRE_DEK_ROTATION", resource="CAS-1", details="entry1")

            # Rotate DEK from k1 to k2 and retire k1 completely; audit chain must remain 100% valid
            monkeypatch.setattr(settings, "ENCRYPTION_ACTIVE_KEY_ID", "k2")
            monkeypatch.setattr(settings, "DATA_ENCRYPTION_KEY", dek2)
            monkeypatch.setattr(settings, "DATA_ENCRYPTION_KEYS_JSON", json.dumps({"k2": dek2}))

            await audit_service.log_event(db, action="POST_DEK_ROTATION", resource="CAS-2", details="entry2")
            verify1 = await audit_service.verify_audit_chain(db)
            assert verify1["valid"] is True and verify1["checked_entries"] == 2

            # Rotate AUDIT_HMAC_KEY h1 -> h2 while retaining h1 in AUDIT_HMAC_PREVIOUS_KEYS_JSON
            monkeypatch.setattr(settings, "AUDIT_HMAC_KEY", hmac2)
            monkeypatch.setattr(settings, "AUDIT_HMAC_PREVIOUS_KEYS_JSON", json.dumps([hmac1]))
            await audit_service.log_event(db, action="POST_HMAC_ROTATION", resource="CAS-3", details="entry3")

            verify2 = await audit_service.verify_audit_chain(db)
            assert verify2["valid"] is True and verify2["checked_entries"] == 3
    finally:
        await iso_engine.dispose()


@pytest.mark.asyncio
async def test_coordinated_retention_scheduler_locks_prevents_duplicates_and_retries_safely(monkeypatch):
    iso_engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        echo=False,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    IsoSession = async_sessionmaker(bind=iso_engine, class_=AsyncSession, expire_on_commit=False)
    async with iso_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    try:
        t0 = datetime(2026, 12, 10, 12, 0, 0, tzinfo=timezone.utc)
        async with IsoSession() as db_a, IsoSession() as db_b:
            # First worker succeeds and sets cooldown interval
            res_a = await retention_service.run_coordinated_purge(
                db_a, dry_run=False, force=False, owner_id="worker-a", now=t0
            )
            assert res_a["lock_acquired"] is True
            assert res_a["executed"] is True

            # Duplicate peer worker running immediately within cooldown interval is skipped
            res_b = await retention_service.run_coordinated_purge(
                db_b,
                dry_run=False,
                force=False,
                owner_id="worker-b",
                now=t0 + timedelta(seconds=5),
            )
            assert res_b["lock_acquired"] is False
            assert res_b["executed"] is False
            assert res_b["skipped_reason"] == "LOCKED_OR_COOLDOWN"

            # Concurrent lock contention: active lease blocks even forced worker
            t_later = t0 + timedelta(hours=2)
            assert (
                await retention_service.acquire_scheduler_lock(
                    db_a, owner_id="worker-live", lease_seconds=120, force=True, now=t_later
                )
            ) is True
            assert (
                await retention_service.acquire_scheduler_lock(
                    db_b, owner_id="worker-contender", lease_seconds=120, force=True, now=t_later + timedelta(seconds=30)
                )
            ) is False

            # Stale lease after simulated worker crash (>120s) can be safely recovered
            assert (
                await retention_service.acquire_scheduler_lock(
                    db_b, owner_id="worker-recovery", lease_seconds=120, force=True, now=t_later + timedelta(seconds=125)
                )
            ) is True
            await retention_service.release_scheduler_lock(
                db_b, owner_id="worker-recovery", succeeded=True, now=t_later + timedelta(seconds=126)
            )

            # Failure marks FAILED, releases lock, sets retry backoff, and allows safe retry afterwards
            t_fail = t_later + timedelta(hours=2)

            async def _failing_cycle(*args, **kwargs):
                raise OSError("Simulated transient IO error")

            monkeypatch.setattr(RetentionService, "run_purge_cycle", _failing_cycle)
            with pytest.raises(OSError):
                await retention_service.run_coordinated_purge(
                    db_a, dry_run=False, force=True, owner_id="worker-fail", now=t_fail
                )

            lock_status = await retention_service.get_scheduler_lock_status(db_b)
            assert lock_status["last_run_status"] == "FAILED"
            assert lock_status["currently_locked"] is False
            assert lock_status["consecutive_failures"] == 1
            assert "Simulated transient IO error" in (lock_status["last_error"] or "")

            # Backoff blocks immediate unforced retry before retry delay elapses
            monkeypatch.undo()
            early_retry = await retention_service.run_coordinated_purge(
                db_b,
                dry_run=False,
                force=False,
                owner_id="worker-early",
                now=t_fail + timedelta(seconds=5),
            )
            assert early_retry["lock_acquired"] is False

            # Retry after backoff succeeds cleanly and resets failure counter
            ok_retry = await retention_service.run_coordinated_purge(
                db_b,
                dry_run=False,
                force=False,
                owner_id="worker-retry",
                now=t_fail + timedelta(minutes=5),
            )
            assert ok_retry["lock_acquired"] is True
            assert ok_retry["executed"] is True
            status_after = await retention_service.get_scheduler_lock_status(db_b)
            assert status_after["last_run_status"] == "SUCCEEDED"
            assert status_after["consecutive_failures"] == 0
    finally:
        await iso_engine.dispose()


@pytest.mark.asyncio
async def test_deleted_case_and_document_pii_scrubbed_and_api_access_blocked(
    client, admin_headers, db_session, tmp_path, monkeypatch
):
    monkeypatch.setattr(settings, "STORAGE_DIR", str(tmp_path / "evidence"))
    monkeypatch.setattr(settings, "DERIVED_DIR", str(tmp_path / "derived"))
    monkeypatch.setattr(settings, "REPORTS_DIR", str(tmp_path / "reports"))

    case_res = await client.post(
        "/api/v1/cases",
        json={"title": "PII Scrub Target Case", "notes": "Sensitive notes to scrub"},
        headers=admin_headers,
    )
    case_id = case_res.json()["case_id"]
    up_res = await client.post(
        "/api/v1/documents/upload",
        data={"case_id": case_id, "doc_type": "PRIMARY_IDENTITY"},
        files={"file": ("scrub.png", io.BytesIO(_make_synthetic_png()), "image/png")},
        headers=admin_headers,
    )
    doc_id = up_res.json()["document_id"]
    assert (await client.post(f"/api/v1/screening/process/{case_id}", headers=admin_headers)).status_code == 200
    rep_res = await client.get(f"/api/v1/reports/{case_id}/download", headers=admin_headers)
    report_id = rep_res.headers["x-report-artifact-id"]

    doc_obj = (await db_session.execute(select(Document).where(Document.document_id == doc_id))).scalars().first()
    rep_obj = (await db_session.execute(select(ReportArtifact).where(ReportArtifact.id == report_id))).scalars().first()
    past = datetime.now(timezone.utc) - timedelta(days=1)
    doc_obj.expires_at = past
    rep_obj.expires_at = past
    await db_session.commit()

    purge_res = await client.post("/api/v1/retention/purge", json={"dry_run": False}, headers=admin_headers)
    assert purge_res.status_code == 200
    assert purge_res.json()["lock_acquired"] is True
    assert any(d["document_id"] == doc_id for d in purge_res.json()["deleted_documents"])

    # API file/report/re-screen endpoints all block access (410 Gone)
    assert (await client.get(f"/api/v1/documents/{doc_id}/file", headers=admin_headers)).status_code == 410
    assert (await client.get(f"/api/v1/reports/artifacts/{report_id}/download", headers=admin_headers)).status_code == 410
    assert (await client.get(f"/api/v1/reports/{case_id}/download", headers=admin_headers)).status_code == 410
    assert (await client.post(f"/api/v1/screening/process/{case_id}", headers=admin_headers)).status_code == 410

    # Deleted OCR row removed, DB tombstone scrubbed, & deleted doc excluded from normal CaseResponse
    ocr_count = (
        await db_session.execute(text("SELECT COUNT(*) FROM ocr_results WHERE document_id = :d"), {"d": doc_id})
    ).scalar()
    assert ocr_count == 0
    doc_scrub_row = (
        await db_session.execute(
            text("SELECT original_filename, is_deleted FROM documents WHERE document_id = :d"), {"d": doc_id}
        )
    ).first()
    assert doc_scrub_row is not None
    assert doc_scrub_row[0] == "[DELETED]"
    assert bool(doc_scrub_row[1]) is True

    case_view = await client.get(f"/api/v1/cases/{case_id}", headers=admin_headers)
    assert case_view.status_code == 200
    case_json = case_view.json()
    assert case_json["title"] == f"[PURGED:{case_id}]"
    assert case_json["summary_notes"] is None
    assert case_json["analysis"]["face_analysis"] == {}
    assert case_json["analysis"]["qr_mrz_analysis"] == {}
    assert case_json["analysis"]["cross_document_analysis"] == {}
    assert case_json["documents"] == []
    assert case_json["active_document_count"] == 0
    assert case_json["deleted_document_count"] == 1

    await db_session.execute(
        text("UPDATE cases SET retention_expires_at = :expiry WHERE case_id = :cid"),
        {"expiry": datetime.now(timezone.utc) - timedelta(days=1), "cid": case_id},
    )
    await db_session.commit()
    assert (await client.delete(f"/api/v1/cases/{case_id}", headers=admin_headers)).status_code == 200

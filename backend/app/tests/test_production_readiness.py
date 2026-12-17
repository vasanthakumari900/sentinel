import io
import json
import os
import secrets
import sqlite3
import sys
import time
from pathlib import Path

import pytest
from sqlalchemy import create_engine, select

from app.core.config import Settings, settings
from app.core.rate_limiter import DistributedRateLimiter, RateLimiter
from app.core.security import get_password_hash
from app.database.base import Base
from app.models.audit import AuditLog
from app.models.user import User, UserRole
from app.services.ai.ocr_service import ocr_service
from app.services.security.audit_service import audit_service
from app.services.security.file_validator import calculate_sha256

SCRIPTS_DIR = str(Path(__file__).resolve().parents[2] / "scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)


class _FakeAsyncRedis:
    """In-process atomic sliding-window stand-in for Redis Lua eval (unit test only)."""

    def __init__(self) -> None:
        self.store: dict[str, list[tuple[str, int]]] = {}
        self.fail_next = False
        self.eval_calls = 0

    async def ping(self) -> bool:
        if self.fail_next:
            raise ConnectionError("simulated redis outage")
        return True

    async def eval(self, script, numkeys, key, now_ms, window_ms, limit, member):
        self.eval_calls += 1
        if self.fail_next:
            raise ConnectionError("simulated redis outage")
        now_i = int(now_ms)
        win_i = int(window_ms)
        lim_i = int(limit)
        items = [(m, ts) for m, ts in self.store.get(key, []) if ts > now_i - win_i]
        if len(items) >= lim_i:
            oldest_ts = min(ts for _, ts in items) if items else now_i
            reset_ms = max(0, oldest_ts + win_i - now_i)
            self.store[key] = items
            return [0, 0, reset_ms]
        items.append((member, now_i))
        self.store[key] = items
        return [1, max(0, lim_i - len(items)), win_i]


async def _make_user(client, db_session, *, role: str):
    email = f"prod_{secrets.token_hex(6)}@sentinel.gov.in"
    pw = f"Prod!{secrets.token_hex(8)}9A"
    user = User(
        name=f"Prod Test {role}",
        email=email,
        role=role,
        password_hash=get_password_hash(pw),
        is_active=True,
    )
    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(user)
    res = await client.post("/api/v1/auth/login", json={"email": email, "password": pw})
    assert res.status_code == 200
    return user, {"Authorization": f"Bearer {res.json()['access_token']}"}


def _make_png_bytes(text: str) -> bytes:
    import cv2
    import numpy as np

    img = np.ones((180, 320, 3), dtype=np.uint8) * 250
    cv2.putText(img, text, (16, 80), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 0), 2)
    ok, buf = cv2.imencode(".png", img)
    assert ok
    return buf.tobytes()


@pytest.mark.asyncio
async def test_distributed_rate_limiter_shared_workers_and_outage_modes(monkeypatch):
    fake_redis = _FakeAsyncRedis()
    worker_a = DistributedRateLimiter(RateLimiter(), redis_client=fake_redis)
    worker_b = DistributedRateLimiter(RateLimiter(), redis_client=fake_redis)
    monkeypatch.setattr(settings, "RATE_LIMIT_BACKEND", "redis")
    monkeypatch.setattr(settings, "RATE_LIMIT_FAIL_CLOSED", False)

    # Shared quota of 3 across two separate worker limiter instances.
    assert (await worker_a.check_async("shared-key", 3, 60.0))[0] is True
    assert (await worker_b.check_async("shared-key", 3, 60.0))[0] is True
    assert (await worker_a.check_async("shared-key", 3, 60.0))[0] is True
    allowed, remaining, _, backend, unavailable = await worker_b.check_async("shared-key", 3, 60.0)
    assert allowed is False
    assert remaining == 0
    assert backend == "redis"
    assert unavailable is False

    # Outage with fail_closed=False falls back to bounded memory and surfaces degraded state.
    fake_redis.fail_next = True
    allowed_fb, _, _, backend_fb, unavail_fb = await worker_a.check_async("outage-key", 2, 60.0)
    assert allowed_fb is True
    assert backend_fb == "memory_fallback"
    assert unavail_fb is False
    health_deg = await worker_a.get_health()
    assert health_deg["status"] == "DEGRADED"
    assert health_deg["degraded_fallback_active"] is True

    # Outage with fail_closed=True refuses traffic instead of disabling limits.
    monkeypatch.setattr(settings, "RATE_LIMIT_FAIL_CLOSED", True)
    allowed_fc, _, _, backend_fc, unavail_fc = await worker_a.check_async("fc-key", 2, 60.0)
    assert allowed_fc is False
    assert backend_fc == "redis_unavailable"
    assert unavail_fc is True


@pytest.mark.asyncio
async def test_refresh_endpoint_enforces_csrf_origin_and_token(client, db_session):
    email = f"csrf_{secrets.token_hex(6)}@sentinel.gov.in"
    pw = f"Csrf!{secrets.token_hex(8)}9A"
    user = User(
        name="Refresh CSRF User",
        email=email,
        role=UserRole.INVESTIGATOR.value,
        password_hash=get_password_hash(pw),
        is_active=True,
    )
    db_session.add(user)
    await db_session.commit()

    login_res = await client.post("/api/v1/auth/login", json={"email": email, "password": pw})
    assert login_res.status_code == 200
    csrf_tok = login_res.cookies.get("sentinel_csrf")
    assert csrf_tok

    # Missing CSRF header with active refresh cookie must be blocked with 403.
    missing = await client.post("/api/v1/auth/refresh")
    assert missing.status_code == 403

    # Mismatched CSRF header must be blocked with 403.
    wrong = await client.post("/api/v1/auth/refresh", headers={"X-CSRF-Token": "wrong-token"})
    assert wrong.status_code == 403

    # Disallowed cross-origin Origin header must be blocked with 403.
    cross_origin = await client.post(
        "/api/v1/auth/refresh",
        headers={"Origin": "https://attacker.example", "X-CSRF-Token": csrf_tok},
    )
    assert cross_origin.status_code == 403

    # Valid matching CSRF token succeeds and rotates access token.
    ok_res = await client.post("/api/v1/auth/refresh", headers={"X-CSRF-Token": csrf_tok})
    assert ok_res.status_code == 200
    assert ok_res.json()["access_token"] != login_res.json()["access_token"]


def test_cors_origins_csv_and_wildcard_rejected():
    cfg = Settings(
        ENVIRONMENT="test",
        BACKEND_CORS_ORIGINS="https://a.example/, *, https://b.example",
    )
    assert cfg.BACKEND_CORS_ORIGINS == ["https://a.example", "https://b.example"]


@pytest.mark.asyncio
async def test_health_ready_and_runtime_health_rbac(client, admin_headers, db_session):
    _, inv_headers = await _make_user(client, db_session, role=UserRole.INVESTIGATOR.value)

    ready = await client.get("/health/ready")
    assert ready.status_code == 200
    body = ready.json()
    assert body["database"] == "HEALTHY"
    assert "rate_limiter" in body
    assert "ocr_runtime" in body

    # Non-admin denied runtime health details.
    denied = await client.get("/api/v1/settings/runtime-health", headers=inv_headers)
    assert denied.status_code == 403

    adm = await client.get("/api/v1/settings/runtime-health", headers=admin_headers)
    assert adm.status_code == 200
    rt = adm.json()
    assert rt["ocr_runtime"]["pdf_native_extraction_ready"] is True
    assert rt["advanced_verification"]["external_blockchain_anchoring"] == "NOT_IMPLEMENTED"
    assert rt["advanced_verification"]["onnx_synthetic_media_inference"] == "NOT_IMPLEMENTED"


@pytest.mark.asyncio
async def test_cross_case_duplicate_detection_preserves_privacy(
    client, admin_headers, db_session, monkeypatch, tmp_path
):
    monkeypatch.setattr(settings, "STORAGE_DIR", str(tmp_path / "evidence"))
    monkeypatch.setattr(settings, "DERIVED_DIR", str(tmp_path / "derived"))
    monkeypatch.setattr(settings, "REPORTS_DIR", str(tmp_path / "reports"))

    _, inv_a_headers = await _make_user(client, db_session, role=UserRole.INVESTIGATOR.value)
    _, inv_b_headers = await _make_user(client, db_session, role=UserRole.INVESTIGATOR.value)

    case_a = (await client.post("/api/v1/cases", json={"title": "Dup A"}, headers=inv_a_headers)).json()["case_id"]
    case_b = (await client.post("/api/v1/cases", json={"title": "Dup B"}, headers=inv_b_headers)).json()["case_id"]

    shared_png = _make_png_bytes("DUPLICATE TEST DOC")
    doc_a = (
        await client.post(
            "/api/v1/documents/upload",
            data={"case_id": case_a, "doc_type": "PRIMARY_IDENTITY"},
            files={"file": ("doc_a.png", io.BytesIO(shared_png), "image/png")},
            headers=inv_a_headers,
        )
    ).json()["document_id"]
    doc_b = (
        await client.post(
            "/api/v1/documents/upload",
            data={"case_id": case_b, "doc_type": "PRIMARY_IDENTITY"},
            files={"file": ("doc_b.png", io.BytesIO(shared_png), "image/png")},
            headers=inv_b_headers,
        )
    ).json()["document_id"]

    # Investigator A sees duplicate detected as restricted count without leaking Case B's ID or doc ID.
    inv_res = await client.get(f"/api/v1/documents/{doc_a}/duplicates", headers=inv_a_headers)
    assert inv_res.status_code == 200
    inv_body = inv_res.json()
    assert inv_body["duplicate_detected_other_cases"] is True
    assert inv_body["authorized_match_count"] == 0
    assert inv_body["restricted_match_count"] == 1
    assert inv_body["authorized_matches"] == []
    assert case_b not in json.dumps(inv_body)
    assert doc_b not in json.dumps(inv_body)

    # Admin sees full authorized match.
    adm_res = await client.get(f"/api/v1/documents/{doc_a}/duplicates", headers=admin_headers)
    assert adm_res.status_code == 200
    assert adm_res.json()["authorized_match_count"] == 1
    assert adm_res.json()["authorized_matches"][0]["case_id"] == case_b


@pytest.mark.asyncio
async def test_case_closure_is_distinct_from_deletion_and_analytics_tracks_it(
    client, admin_headers, db_session
):
    _, owner_headers = await _make_user(client, db_session, role=UserRole.INVESTIGATOR.value)
    case_id = (await client.post("/api/v1/cases", json={"title": "Close Test"}, headers=owner_headers)).json()["case_id"]

    # Put case under legal hold; closing must still succeed because it retains all evidence.
    hold_res = await client.post(
        f"/api/v1/retention/cases/{case_id}/legal-hold",
        json={"hold": True, "reason": "Preserve evidence during closure test"},
        headers=admin_headers,
    )
    assert hold_res.status_code == 200

    close_res = await client.post(f"/api/v1/cases/{case_id}/close", headers=owner_headers)
    assert close_res.status_code == 200
    assert close_res.json()["status"] == "CLOSED"

    # Re-closing returns 409; deleting under legal hold still fails with 423.
    assert (await client.post(f"/api/v1/cases/{case_id}/close", headers=owner_headers)).status_code == 409
    assert (await client.delete(f"/api/v1/cases/{case_id}", headers=owner_headers)).status_code == 423

    summary = (await client.get("/api/v1/analytics/summary", headers=owner_headers)).json()
    assert summary["closed_cases"] >= 1
    assert summary["status_distribution"]["CLOSED"] >= 1

    closed_audit = (
        await db_session.execute(
            select(AuditLog).where(AuditLog.action == "CASE_CLOSED", AuditLog.resource == case_id)
        )
    ).scalars().first()
    assert closed_audit is not None


@pytest.mark.asyncio
async def test_audit_export_rbac_json_and_csv_formula_neutralization(client, admin_headers, db_session):
    _, inv_headers = await _make_user(client, db_session, role=UserRole.INVESTIGATOR.value)
    assert (await client.get("/api/v1/audit/export?format=csv", headers=inv_headers)).status_code == 403

    # Log via audit_service so the HMAC audit chain remains intact across the test session.
    await audit_service.log_event(
        db_session,
        action="CSV_FORMULA_TEST",
        resource="=cmd|' /C calc'!A0",
        status="SUCCESS",
        details="+SUM(1,2)",
        commit=True,
    )

    csv_res = await client.get("/api/v1/audit/export?format=csv&action=CSV_FORMULA_TEST", headers=admin_headers)
    assert csv_res.status_code == 200
    assert "text/csv" in csv_res.headers["content-type"]
    assert "'=cmd|" in csv_res.text
    assert "'+SUM(1,2)" in csv_res.text

    json_res = await client.get("/api/v1/audit/export?format=json&action=CSV_FORMULA_TEST", headers=admin_headers)
    assert json_res.status_code == 200
    rows = json_res.json()
    assert len(rows) >= 1
    assert rows[0]["action"] == "CSV_FORMULA_TEST"


def test_schema_drift_checker_and_backup_restore_scripts(tmp_path):
    from backup_verify import create_backup, restore_to_isolated_dir, verify_backup
    from check_schema_drift import detect_schema_drift

    db_file = tmp_path / "disposable.sqlite"
    storage_dir = tmp_path / "storage"
    storage_dir.mkdir()
    (storage_dir / "evidence.enc").write_bytes(b"encrypted-ciphertext-payload")
    (storage_dir / ".dev_enc_key").write_text("MUST_NEVER_BE_COPIED", encoding="utf-8")

    eng = create_engine(f"sqlite:///{db_file.as_posix()}")
    Base.metadata.create_all(eng)
    eng.dispose()

    drift_ok = detect_schema_drift(f"sqlite:///{db_file.as_posix()}")
    assert drift_ok["has_drift"] is False
    assert drift_ok["expected_table_count"] == 17

    backup_dir = tmp_path / "backup_out"
    manifest = create_backup(
        sqlite_db_path=str(db_file),
        storage_dir=str(storage_dir),
        output_dir=str(backup_dir),
    )
    assert manifest["key_material_included"] is False
    assert not any(".dev_enc_key" in f["path"] for f in manifest["files"])

    ver_ok = verify_backup(str(backup_dir))
    assert ver_ok["valid"] is True

    restore_dir = tmp_path / "restore_target"
    restored = restore_to_isolated_dir(str(backup_dir), str(restore_dir))
    assert restored["restored"] is True
    assert (restore_dir / "database.sqlite").is_file()
    assert (restore_dir / "storage" / "evidence.enc").read_bytes() == b"encrypted-ciphertext-payload"

    # Tampering with a backed-up file must fail verification.
    (backup_dir / "storage" / "evidence.enc").write_bytes(b"tampered")
    ver_bad = verify_backup(str(backup_dir))
    assert ver_bad["valid"] is False
    assert any("Integrity mismatch" in err for err in ver_bad["errors"])


def test_ocr_runtime_status_requires_readable_weights(monkeypatch, tmp_path):
    empty_dir = tmp_path / "empty_models"
    empty_dir.mkdir()
    monkeypatch.setattr(settings, "EASYOCR_MODEL_DIR", str(empty_dir))
    monkeypatch.setattr(ocr_service, "_last_init_error", None)
    status_empty = ocr_service.get_runtime_status()
    assert status_empty["easyocr_weights_readable"] is False
    if not status_empty["tesseract_binary_found"]:
        assert status_empty["image_ocr_ready"] is False

    # Even if a weight file exists, reader init failure must prevent reporting ready.
    fake_pth = empty_dir / "craft_mlt_25k.pth"
    fake_pth.write_bytes(b"weights")
    monkeypatch.setattr(ocr_service, "_last_init_error", "PermissionError")
    status_err = ocr_service.get_runtime_status()
    assert status_err["easyocr_weights_present"] is True
    assert status_err["easyocr_weights_readable"] is True
    assert status_err["easyocr_last_init_error"] == "PermissionError"
    if not status_err["tesseract_binary_found"]:
        assert status_err["image_ocr_ready"] is False


@pytest.mark.asyncio
async def test_closed_case_guards_reopen_and_integration_prerequisites(
    client, admin_headers, db_session, monkeypatch, tmp_path
):
    monkeypatch.setattr(settings, "STORAGE_DIR", str(tmp_path / "evidence"))
    monkeypatch.setattr(settings, "DERIVED_DIR", str(tmp_path / "derived"))
    monkeypatch.setattr(settings, "REPORTS_DIR", str(tmp_path / "reports"))

    _, owner_headers = await _make_user(client, db_session, role=UserRole.INVESTIGATOR.value)
    case_id = (
        await client.post("/api/v1/cases", json={"title": "Lifecycle Guard Case"}, headers=owner_headers)
    ).json()["case_id"]

    # Non-closed reopen returns 409.
    assert (await client.post(f"/api/v1/cases/{case_id}/reopen", headers=admin_headers)).status_code == 409

    # Close case; mutations (edit, upload, reprocess) must fail closed with 409.
    assert (await client.post(f"/api/v1/cases/{case_id}/close", headers=owner_headers)).status_code == 200
    assert (
        await client.patch(f"/api/v1/cases/{case_id}", json={"title": "Blocked Edit"}, headers=owner_headers)
    ).status_code == 409
    assert (
        await client.post(
            "/api/v1/documents/upload",
            data={"case_id": case_id, "doc_type": "PRIMARY_IDENTITY"},
            files={"file": ("blocked.png", io.BytesIO(_make_png_bytes("CLOSED DOC")), "image/png")},
            headers=owner_headers,
        )
    ).status_code == 409
    assert (
        await client.post(f"/api/v1/screening/process/{case_id}", headers=owner_headers)
    ).status_code == 409

    # Only administrators can reopen a closed case.
    assert (await client.post(f"/api/v1/cases/{case_id}/reopen", headers=owner_headers)).status_code == 403
    reopen_res = await client.post(f"/api/v1/cases/{case_id}/reopen", headers=admin_headers)
    assert reopen_res.status_code == 200
    assert reopen_res.json()["status"] == "PENDING"

    reopened_audit = (
        await db_session.execute(
            select(AuditLog).where(AuditLog.action == "CASE_REOPENED", AuditLog.resource == case_id)
        )
    ).scalars().first()
    assert reopened_audit is not None

    # Runtime health exposes structured prerequisites for postponed integrations.
    rt = (await client.get("/api/v1/settings/runtime-health", headers=admin_headers)).json()
    prereqs = rt.get("integration_prerequisites", [])
    assert len(prereqs) == 4
    assert all(item["status"] == "NOT_IMPLEMENTED" and item["implemented"] is False for item in prereqs)


def test_mrz_expiry_status_evaluation():
    from app.services.ai.mrz_service import MRZService

    expired = MRZService._evaluate_expiry_status("200101")
    assert expired["expiry_status"] == "EXPIRED"
    assert expired["is_expired"] is True
    assert expired["expiry_date_iso"] == "2020-01-01"

    future = MRZService._evaluate_expiry_status("351231")
    assert future["expiry_status"] == "VALID_DATE"
    assert future["is_expired"] is False
    assert future["expiry_date_iso"] == "2035-12-31"

    invalid = MRZService._evaluate_expiry_status("251332")
    assert invalid["expiry_status"] == "INVALID_DATE"
    assert invalid["is_expired"] is None
    assert invalid["expiry_date_iso"] is None

    # Full TD3 parse preserves non-cryptographic boundary while flagging expired date.
    doc_part = "P12345678"
    doc_cd = MRZService.compute_check_digit(doc_part)
    dob_part = "900101"
    dob_cd = MRZService.compute_check_digit(dob_part)
    exp_part = "200101"
    exp_cd = MRZService.compute_check_digit(exp_part)
    l1 = "P<INDTEST<<SYNTHETIC<<<<<<<<<<<<<<<<<<<<<<<<"
    l2 = f"{doc_part}{doc_cd}IND{dob_part}{dob_cd}M{exp_part}{exp_cd}<<<<<<<<<<<<<<00"
    parsed = MRZService.find_and_parse_mrz(f"{l1}\n{l2}", {})
    assert parsed["document_authenticity_verified"] is False
    assert parsed["checksum_valid"] is True
    assert parsed["expiry_status"] == "EXPIRED"
    assert parsed["parsed_fields"]["is_expired"] is True
    assert "expiry date has passed" in parsed["notes"].lower()



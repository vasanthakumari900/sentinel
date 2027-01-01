"""Comprehensive tests for document original_filename persistence, filename search, and scoped API key management."""
import hashlib
import io
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from httpx import ASGITransport, AsyncClient
from PIL import Image
from sqlalchemy import select

from app.core.security import get_password_hash
from app.main import app
from app.models.api_key import ApiKey
from app.models.audit import AuditLog
from app.models.document import Document
from app.models.user import User, UserRole
from app.services.security.api_key_service import hash_api_key
from app.services.security.pii_redactor import redact_pii
from app.tests.auth_test_helpers import login_with_email_otp


def _make_png_bytes(color=(30, 80, 140)) -> bytes:
    buf = io.BytesIO()
    img = Image.new("RGB", (120, 80), color=color)
    img.save(buf, format="PNG")
    return buf.getvalue()


async def _create_and_login_user(client, db_session, role: str):
    email = f"apikey_user_{uuid.uuid4().hex[:8]}@sentinel.gov.in"
    password = f"Str0ng!{uuid.uuid4().hex[:10]}"
    user = User(
        name=f"Test {role.title()}",
        email=email,
        role=role,
        password_hash=get_password_hash(password),
        is_active=True,
    )
    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(user)
    res = await login_with_email_otp(client, email, password)
    assert res.status_code == 200, res.text
    return user, {"Authorization": f"Bearer {res.json()['access_token']}"}


@pytest.mark.asyncio
async def test_document_filename_persistence_and_search(client, db_session, admin_headers):
    # Create case and upload 2 distinct documents (single + multi-document persistence)
    create_res = await client.post(
        "/api/v1/cases",
        json={"title": "Filename Persistence Verification"},
        headers=admin_headers,
    )
    assert create_res.status_code == 200, create_res.text
    case_id = create_res.json()["case_id"]

    fn_one = f"Aadhaar_Applicant_{uuid.uuid4().hex[:6]}.png"
    fn_two = f"Passport_BioPage_{uuid.uuid4().hex[:6]}.png"
    fn_deleted = f"Deleted_Artifact_{uuid.uuid4().hex[:6]}.png"

    up1 = await client.post(
        "/api/v1/documents/upload",
        data={"case_id": case_id, "doc_type": "AADHAAR"},
        files={"file": (fn_one, _make_png_bytes((20, 60, 120)), "image/png")},
        headers=admin_headers,
    )
    assert up1.status_code == 200, up1.text
    d1 = up1.json()
    assert d1["original_filename"] == fn_one
    assert d1["case_id"] == case_id
    assert d1["mime_type"] == "image/png"
    assert d1["file_size"] > 0
    assert len(d1["sha256_hash"]) == 64
    assert "upload_timestamp" in d1
    assert "processing_status" in d1
    assert "storage_path" not in d1

    up2 = await client.post(
        "/api/v1/documents/upload",
        data={"case_id": case_id, "doc_type": "PASSPORT"},
        files={"file": (fn_two, _make_png_bytes((90, 40, 100)), "image/png")},
        headers=admin_headers,
    )
    assert up2.status_code == 200, up2.text
    assert up2.json()["original_filename"] == fn_two
    assert "storage_path" not in up2.json()

    up_del = await client.post(
        "/api/v1/documents/upload",
        data={"case_id": case_id, "doc_type": "OTHER"},
        files={"file": (fn_deleted, _make_png_bytes((10, 10, 10)), "image/png")},
        headers=admin_headers,
    )
    assert up_del.status_code == 200, up_del.text
    del_doc = (
        await db_session.execute(
            select(Document).where(Document.document_id == up_del.json()["document_id"])
        )
    ).scalars().first()
    del_doc.is_deleted = True
    await db_session.commit()

    # Get case returns original filenames and never exposes storage_path
    case_res = await client.get(f"/api/v1/cases/{case_id}", headers=admin_headers)
    assert case_res.status_code == 200
    docs = case_res.json()["documents"]
    assert {d["original_filename"] for d in docs} >= {fn_one, fn_two}
    assert all("storage_path" not in d for d in docs)

    # Case-insensitive substring search matches both filenames with zero duplicates
    s1 = await client.get(f"/api/v1/cases?search={fn_one.lower()[:18]}", headers=admin_headers)
    assert s1.status_code == 200
    ids1 = [c["case_id"] for c in s1.json()]
    assert ids1.count(case_id) == 1

    s2 = await client.get(f"/api/v1/cases?search={fn_two[9:]}", headers=admin_headers)
    assert s2.status_code == 200
    ids2 = [c["case_id"] for c in s2.json()]
    assert ids2.count(case_id) == 1

    # Soft-deleted document filename must not match search
    s_del = await client.get(f"/api/v1/cases?search={fn_deleted}", headers=admin_headers)
    assert s_del.status_code == 200
    assert case_id not in [c["case_id"] for c in s_del.json()]


@pytest.mark.asyncio
async def test_legacy_case_without_documents_remains_valid(client, admin_headers):
    create_res = await client.post(
        "/api/v1/cases",
        json={"title": "Legacy Empty Case"},
        headers=admin_headers,
    )
    assert create_res.status_code == 200
    case_id = create_res.json()["case_id"]
    listed = await client.get(f"/api/v1/cases?search={case_id}", headers=admin_headers)
    assert listed.status_code == 200
    match = [c for c in listed.json() if c["case_id"] == case_id]
    assert len(match) == 1
    assert match[0]["documents"] == []


@pytest.mark.asyncio
async def test_api_key_lifecycle_security_and_redaction(client, db_session, admin_headers):
    # Scopes endpoint lists audit:read selectable for admin
    scopes_res = await client.get("/api/v1/api-keys/scopes", headers=admin_headers)
    assert scopes_res.status_code == 200
    scope_map = {s["scope"]: s for s in scopes_res.json()["scopes"]}
    assert scope_map["audit:read"]["selectable"] is True
    assert scope_map["analytics:read"]["selectable"] is True

    # Generate key
    gen_res = await client.post(
        "/api/v1/api-keys",
        json={
            "name": "CI Status Monitor",
            "scopes": ["analytics:read"],
            "expires_in_days": 30,
            "rate_limit_per_minute": 3,
        },
        headers=admin_headers,
    )
    assert gen_res.status_code == 201, gen_res.text
    created = gen_res.json()
    plaintext = created["plaintext_key"]
    key_id = created["id"]
    key_prefix = created["key_prefix"]
    assert plaintext.startswith(f"{key_prefix}_")
    assert created["effective_status"] == "ACTIVE"
    assert "••••" in created["masked_key"]
    assert plaintext not in created["masked_key"]

    # DB stores keyed HMAC-SHA256 hash only (never plaintext or raw sha256)
    db_row = (await db_session.execute(select(ApiKey).where(ApiKey.id == key_id))).scalars().first()
    assert db_row is not None
    assert db_row.key_hash == hash_api_key(plaintext)
    assert db_row.key_hash != plaintext
    assert db_row.key_hash != hashlib.sha256(plaintext.encode("utf-8")).hexdigest()

    # Redactor masks full secret key while keeping non-secret prefix traceable
    redacted = redact_pii(f"Auth failed with key {plaintext} for prefix {key_prefix}")
    assert plaintext not in redacted
    assert "[REDACTED_API_KEY]" in redacted
    assert key_prefix in redacted

    # Subsequent GET never exposes plaintext or hash
    list_res = await client.get("/api/v1/api-keys", headers=admin_headers)
    assert list_res.status_code == 200
    listed_item = next(x for x in list_res.json() if x["id"] == key_id)
    assert "plaintext_key" not in listed_item
    assert "key_hash" not in listed_item
    assert plaintext not in str(listed_item)

    # Management endpoint MUST reject X-API-Key without session JWT/cookie (use fresh client without cookies)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as anon_client:
        mgmt_with_key = await anon_client.get("/api/v1/api-keys", headers={"X-API-Key": plaintext})
        assert mgmt_with_key.status_code == 401

        # Missing or invalid API key rejected on integration endpoint
        assert (await anon_client.get("/api/v1/integrations/status")).status_code == 401
        assert (
            await anon_client.get(
                "/api/v1/integrations/status",
                headers={"X-API-Key": f"{key_prefix}_wrongsecretvalue0000000000000000000000"},
            )
        ).status_code == 401

    # Valid API key succeeds and increments usage count (rate limit = 3/min)
    ok1 = await client.get("/api/v1/integrations/status", headers={"X-API-Key": plaintext})
    assert ok1.status_code == 200, ok1.text
    assert ok1.json()["status"] == "AUTHENTICATED"
    assert ok1.json()["usage_count"] == 1
    assert ok1.json()["key_prefix"] == key_prefix

    ok2 = await client.get("/api/v1/integrations/status", headers={"X-API-Key": plaintext})
    assert ok2.status_code == 200
    ok3 = await client.get("/api/v1/integrations/status", headers={"X-API-Key": plaintext})
    assert ok3.status_code == 200

    # 4th call within 60s trips per-key rate limiter (HTTP 429)
    rl4 = await client.get("/api/v1/integrations/status", headers={"X-API-Key": plaintext})
    assert rl4.status_code == 429
    assert "retry-after" in {k.lower() for k in rl4.headers.keys()}

    # Regenerate atomically revokes old key and returns new plaintext key
    regen_res = await client.post(
        f"/api/v1/api-keys/{key_id}/regenerate",
        json={"expires_in_days": 90},
        headers=admin_headers,
    )
    assert regen_res.status_code == 200, regen_res.text
    regen_data = regen_res.json()
    new_key_id = regen_data["id"]
    new_plaintext = regen_data["plaintext_key"]
    assert new_key_id != key_id
    assert new_plaintext != plaintext

    # Old key is now rejected (401 revoked)
    old_after = await client.get("/api/v1/integrations/status", headers={"X-API-Key": plaintext})
    assert old_after.status_code == 401

    # New key works (200)
    new_ok = await client.get("/api/v1/integrations/status", headers={"X-API-Key": new_plaintext})
    assert new_ok.status_code == 200

    # Revoke new key -> rejected (401)
    rev_res = await client.post(f"/api/v1/api-keys/{new_key_id}/revoke", headers=admin_headers)
    assert rev_res.status_code == 200
    assert rev_res.json()["effective_status"] == "REVOKED"
    rev_after = await client.get("/api/v1/integrations/status", headers={"X-API-Key": new_plaintext})
    assert rev_after.status_code == 401

    # Double revoke returns 409
    rev_twice = await client.post(f"/api/v1/api-keys/{new_key_id}/revoke", headers=admin_headers)
    assert rev_twice.status_code == 409

    # Expired key rejected (401)
    exp_res = await client.post(
        "/api/v1/api-keys",
        json={"name": "Soon Expired Key", "scopes": ["analytics:read"], "expires_in_days": 30},
        headers=admin_headers,
    )
    assert exp_res.status_code == 201
    exp_id = exp_res.json()["id"]
    exp_plain = exp_res.json()["plaintext_key"]
    exp_row = (await db_session.execute(select(ApiKey).where(ApiKey.id == exp_id))).scalars().first()
    exp_row.expires_at = datetime.now(timezone.utc) - timedelta(minutes=5)
    await db_session.commit()
    assert (
        await client.get("/api/v1/integrations/status", headers={"X-API-Key": exp_plain})
    ).status_code == 401

    # Audit logs record all lifecycle actions with ZERO plaintext secrets
    audit_rows = (await db_session.execute(select(AuditLog))).scalars().all()
    actions = {a.action for a in audit_rows}
    for expected in (
        "API_KEY_CREATED",
        "API_KEY_USED",
        "API_KEY_AUTH_FAILED",
        "API_KEY_REGENERATED",
        "API_KEY_REVOKED",
    ):
        assert expected in actions, f"Missing audit event {expected}"
    for a in audit_rows:
        combined = f"{a.resource or ''} {a.details or ''}"
        assert plaintext not in combined
        assert new_plaintext not in combined
        assert exp_plain not in combined


@pytest.mark.asyncio
async def test_api_key_scope_rbac_and_idor_protection(client, db_session):
    _user_a, headers_a = await _create_and_login_user(client, db_session, UserRole.CUSTOMER.value)
    _user_b, headers_b = await _create_and_login_user(client, db_session, UserRole.CUSTOMER.value)

    # Non-admin cannot see audit:read as selectable or mint it
    scopes_a = await client.get("/api/v1/api-keys/scopes", headers=headers_a)
    assert scopes_a.status_code == 200
    smap = {s["scope"]: s for s in scopes_a.json()["scopes"]}
    assert smap["audit:read"]["selectable"] is False

    forbid_scope = await client.post(
        "/api/v1/api-keys",
        json={"name": "Escalation Attempt", "scopes": ["audit:read"], "expires_in_days": 30},
        headers=headers_a,
    )
    assert forbid_scope.status_code == 403

    bad_scope = await client.post(
        "/api/v1/api-keys",
        json={"name": "Invalid Scope", "scopes": ["god:mode"], "expires_in_days": 30},
        headers=headers_a,
    )
    assert bad_scope.status_code == 422

    # Key without analytics:read gets 403 on /integrations/status
    limited_res = await client.post(
        "/api/v1/api-keys",
        json={"name": "Cases Only Key", "scopes": ["cases:read"], "expires_in_days": 30},
        headers=headers_a,
    )
    assert limited_res.status_code == 201
    limited_id = limited_res.json()["id"]
    limited_key = limited_res.json()["plaintext_key"]
    status_403 = await client.get("/api/v1/integrations/status", headers={"X-API-Key": limited_key})
    assert status_403.status_code == 403

    # Non-admin cannot list all users' keys or revoke/regenerate another user's key (IDOR)
    assert (await client.get("/api/v1/api-keys?all=true", headers=headers_b)).status_code == 403
    assert (await client.post(f"/api/v1/api-keys/{limited_id}/revoke", headers=headers_b)).status_code == 403
    assert (await client.post(f"/api/v1/api-keys/{limited_id}/regenerate", headers=headers_b)).status_code == 403

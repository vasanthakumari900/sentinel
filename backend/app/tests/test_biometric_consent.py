import io
import secrets
from typing import Dict, Tuple

import cv2
import numpy as np
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.api.v1 import screening as screening_module
from app.core.config import settings
from app.core.security import get_password_hash
from app.database.base import Base
from app.database.session import get_db
from app.main import app as fastapi_app
from app.models.audit import AuditLog
from app.models.case import ScreeningCase
from app.models.document import Document
from app.models.user import User, UserRole


def _make_synthetic_png_bytes(width: int = 360, height: int = 240, label: str = "SYNTHETIC ID") -> bytes:
    img = np.ones((height, width, 3), dtype=np.uint8) * 240
    cv2.putText(img, "INCOME TAX DEPARTMENT PAN", (20, 45), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (20, 20, 20), 2)
    cv2.putText(img, "PAN: SYNP0001A", (20, 95), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (20, 20, 20), 2)
    cv2.putText(img, f"NAME: {label}", (20, 145), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (20, 20, 20), 2)
    cv2.putText(img, "DOB: 11/05/1991", (20, 190), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (20, 20, 20), 2)
    ok, enc = cv2.imencode(".png", img)
    assert ok
    return enc.tobytes()


@pytest.fixture(autouse=True)
def _isolate_consent_test_storage(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "STORAGE_DIR", str(tmp_path / "evidence"))
    monkeypatch.setattr(settings, "DERIVED_DIR", str(tmp_path / "derived"))
    monkeypatch.setattr(settings, "REPORTS_DIR", str(tmp_path / "reports"))


@pytest_asyncio.fixture(scope="module")
async def isolated_consent_db():
    """Creates a dedicated in-memory SQLite DB so consent tests never pollute shared session suites."""
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        echo=False,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    session_local = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    admin_email = f"consent_admin_{secrets.token_hex(4)}@sentinel.gov.in"
    admin_pw = f"Adm!{secrets.token_hex(8)}9A"
    async with session_local() as seed_session:
        seed_session.add(
            User(
                name="Consent Isolated Admin",
                email=admin_email,
                role=UserRole.ADMINISTRATOR.value,
                password_hash=get_password_hash(admin_pw),
                is_active=True,
            )
        )
        await seed_session.commit()

    prev_override = fastapi_app.dependency_overrides.get(get_db)

    async def _override_isolated_db():
        async with session_local() as session:
            try:
                yield session
                await session.commit()
            except Exception:
                await session.rollback()
                raise

    fastapi_app.dependency_overrides[get_db] = _override_isolated_db
    try:
        yield session_local, admin_email, admin_pw
    finally:
        if prev_override is not None:
            fastapi_app.dependency_overrides[get_db] = prev_override
        else:
            fastapi_app.dependency_overrides.pop(get_db, None)
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
        await engine.dispose()


@pytest_asyncio.fixture
async def iso_db_session(isolated_consent_db):
    session_local, _, _ = isolated_consent_db
    async with session_local() as session:
        yield session


@pytest_asyncio.fixture
async def iso_client(isolated_consent_db):
    async with AsyncClient(transport=ASGITransport(app=fastapi_app), base_url="http://testserver") as c:
        yield c


@pytest_asyncio.fixture
async def iso_admin_headers(iso_client, isolated_consent_db):
    _, admin_email, admin_pw = isolated_consent_db
    res = await iso_client.post(
        "/api/v1/auth/login",
        json={"email": admin_email, "password": admin_pw},
    )
    assert res.status_code == 200
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


async def _register_and_login(
    client, admin_headers, role: str = "INVESTIGATOR", label: str = "cons"
) -> Tuple[str, Dict[str, str], str]:
    email = f"{label}_{secrets.token_hex(4)}@sentinel.gov.in"
    pw = f"Cns!{secrets.token_hex(8)}9A"
    reg = await client.post(
        "/api/v1/auth/register",
        json={"name": f"Consent {label}", "email": email, "password": pw, "role": role},
        headers=admin_headers,
    )
    assert reg.status_code == 200
    uid = reg.json()["id"]

    login = await client.post("/api/v1/auth/login", json={"email": email, "password": pw})
    assert login.status_code == 200
    token = login.json()["access_token"]
    return uid, {"Authorization": f"Bearer {token}"}, pw


@pytest.mark.asyncio
async def test_live_selfie_upload_and_biometric_processing_succeed_with_consent(
    iso_client, iso_admin_headers, monkeypatch
):
    _, inv_hdr, _ = await _register_and_login(iso_client, iso_admin_headers, label="granted")

    case_res = await iso_client.post(
        "/api/v1/cases",
        json={"title": "Consented Biometric Case", "biometric_consent_granted": True},
        headers=inv_hdr,
    )
    assert case_res.status_code == 200
    case_body = case_res.json()
    assert case_body["biometric_consent_granted"] is True
    case_id = case_body["case_id"]

    id_upload = await iso_client.post(
        "/api/v1/documents/upload",
        data={"case_id": case_id, "doc_type": "PRIMARY_IDENTITY"},
        files={"file": ("id.png", io.BytesIO(_make_synthetic_png_bytes()), "image/png")},
        headers=inv_hdr,
    )
    assert id_upload.status_code == 200

    selfie_upload = await iso_client.post(
        "/api/v1/documents/upload",
        data={"case_id": case_id, "doc_type": "LIVE_SELFIE"},
        files={"file": ("selfie.png", io.BytesIO(_make_synthetic_png_bytes(300, 300, "PORTRAIT")), "image/png")},
        headers=inv_hdr,
    )
    assert selfie_upload.status_code == 200
    assert selfie_upload.json()["doc_type"] == "LIVE_SELFIE"

    face_calls = []
    synth_calls = []
    monkeypatch.setattr(
        screening_module.face_service,
        "compare_faces",
        lambda a, b, similarity_threshold=None: (
            face_calls.append(True),
            {
                "face_detected_document": True,
                "document_face_count": 1,
                "face_detected_secondary": True,
                "similarity_score": 78.5,
                "match_status": "MATCH",
                "analysis_state": "EXECUTED",
                "confidence": None,
                "calibrated": False,
                "calibrated_probability": False,
                "biometric_identity_verified": False,
                "method": "OPENCV_HAAR_HOG_GRAYSCALE_UNCALIBRATED",
                "verification_scope": "UNCALIBRATED_HEURISTIC_SIMILARITY_ONLY",
                "details": "Synthetic test face comparison",
            },
        )[1],
    )
    monkeypatch.setattr(
        screening_module.synthetic_service,
        "analyze_synthetic_artifacts",
        lambda img: (
            synth_calls.append(True),
            {
                "synthetic_risk": "LOW_SYNTHETIC_RISK",
                "analysis_state": "EXECUTED",
                "confidence": None,
                "calibrated": False,
                "calibrated_probability": False,
                "method": "2D_FFT_SPECTRAL_HEURISTIC_UNCALIBRATED",
                "onnx_inference_executed": False,
                "azimuthal_variance": 1.1,
                "high_freq_ratio": 0.12,
            },
        )[1],
    )

    proc = await iso_client.post(f"/api/v1/screening/process/{case_id}?require_selfie=true", headers=inv_hdr)
    assert proc.status_code == 200
    assert len(face_calls) == 1
    assert len(synth_calls) == 1

    analysis = proc.json()["analysis"]
    assert analysis["face_analysis"]["biometric_consent_granted"] is True
    assert analysis["face_analysis"]["biometric_processing_blocked"] is False
    assert analysis["face_analysis"]["selfie_uploaded"] is True
    assert analysis["synthetic_media_analysis"]["applicable"] is True
    assert analysis["synthetic_media_analysis"]["biometric_consent_granted"] is True


@pytest.mark.asyncio
async def test_live_selfie_upload_rejected_when_consent_denied_or_missing_and_ignores_client_spoof(
    iso_client, iso_admin_headers, iso_db_session
):
    _, inv_hdr, _ = await _register_and_login(iso_client, iso_admin_headers, label="deny_up")

    # 1. Explicit biometric_consent_granted=False
    denied_case = await iso_client.post(
        "/api/v1/cases",
        json={"title": "Denied Consent Case", "biometric_consent_granted": False},
        headers=inv_hdr,
    )
    assert denied_case.status_code == 200
    denied_cid = denied_case.json()["case_id"]

    # Attempt direct upload + spoofed client form/query parameter bypasses + mixed case
    for bad_doc_type, extra_qs in [
        ("LIVE_SELFIE", ""),
        (" live_selfie ", "?biometric_consent_granted=true"),
    ]:
        resp = await iso_client.post(
            f"/api/v1/documents/upload{extra_qs}",
            data={
                "case_id": denied_cid,
                "doc_type": bad_doc_type,
                "biometric_consent_granted": "true",
            },
            files={"file": ("selfie.png", io.BytesIO(_make_synthetic_png_bytes()), "image/png")},
            headers=inv_hdr,
        )
        assert resp.status_code == 403
        assert "biometric consent" in resp.json()["detail"].lower()

    # 2. Missing biometric_consent_granted in CaseCreate (must fail closed to False, never auto-grant)
    missing_case = await iso_client.post(
        "/api/v1/cases",
        json={"title": "Omitted Consent Case"},
        headers=inv_hdr,
    )
    assert missing_case.status_code == 200
    assert missing_case.json()["biometric_consent_granted"] is False
    missing_cid = missing_case.json()["case_id"]

    resp_missing = await iso_client.post(
        "/api/v1/documents/upload",
        data={"case_id": missing_cid, "doc_type": "LIVE_SELFIE"},
        files={"file": ("selfie.png", io.BytesIO(_make_synthetic_png_bytes()), "image/png")},
        headers=inv_hdr,
    )
    assert resp_missing.status_code == 403

    stored_docs = (
        await iso_db_session.execute(
            select(Document).where(Document.case_id.in_([denied_cid, missing_cid]))
        )
    ).scalars().all()
    assert stored_docs == []

    denied_audits = (
        await iso_db_session.execute(
            select(AuditLog).where(
                AuditLog.resource.in_([denied_cid, missing_cid]),
                AuditLog.action == "BIOMETRIC_UPLOAD_DENIED",
            )
        )
    ).scalars().all()
    assert len(denied_audits) >= 3


@pytest.mark.asyncio
async def test_non_selfie_uploads_and_document_screening_continue_while_biometrics_stay_blocked(
    iso_client, iso_admin_headers, monkeypatch
):
    _, inv_hdr, _ = await _register_and_login(iso_client, iso_admin_headers, label="doconly")

    case_res = await iso_client.post(
        "/api/v1/cases",
        json={"title": "Document Only Denied Consent", "biometric_consent_granted": False},
        headers=inv_hdr,
    )
    assert case_res.status_code == 200
    case_id = case_res.json()["case_id"]

    # Non-selfie documents must upload cleanly without biometric consent
    for role_val in ("PRIMARY_IDENTITY", "SUPPORTING_DOCUMENT"):
        up = await iso_client.post(
            "/api/v1/documents/upload",
            data={"case_id": case_id, "doc_type": role_val},
            files={"file": (f"{role_val.lower()}.png", io.BytesIO(_make_synthetic_png_bytes()), "image/png")},
            headers=inv_hdr,
        )
        assert up.status_code == 200

    face_calls = []
    synth_calls = []
    monkeypatch.setattr(
        screening_module.face_service,
        "compare_faces",
        lambda *a, **kw: (face_calls.append(True), {})[1],
    )
    monkeypatch.setattr(
        screening_module.synthetic_service,
        "analyze_synthetic_artifacts",
        lambda *a, **kw: (synth_calls.append(True), {})[1],
    )

    proc = await iso_client.post(
        f"/api/v1/screening/process/{case_id}?biometric_consent_granted=true",
        headers=inv_hdr,
    )
    assert proc.status_code == 200
    assert face_calls == []
    assert synth_calls == []

    body = proc.json()
    assert body["status"] == "COMPLETED"
    assert len(body["documents"]) == 2
    assert all(d["forensic_result"] is not None for d in body["documents"])
    assert all(d["ocr_result"] is not None for d in body["documents"])

    face = body["analysis"]["face_analysis"]
    synth = body["analysis"]["synthetic_media_analysis"]
    assert face["match_status"] == "CONSENT_REQUIRED"
    assert face["analysis_state"] == "CONSENT_REQUIRED"
    assert face["similarity_score"] is None
    assert face["confidence"] is None
    assert face["biometric_consent_granted"] is False
    assert face["biometric_processing_blocked"] is True
    assert synth["applicable"] is False


@pytest.mark.asyncio
async def test_biometric_processing_blocked_when_consent_missing_or_revoked_after_selfie_upload(
    iso_client, iso_admin_headers, iso_db_session, monkeypatch
):
    _, inv_hdr, _ = await _register_and_login(iso_client, iso_admin_headers, label="revoke")

    # 1. Case created WITHOUT consent field -> face analysis blocked
    omitted_res = await iso_client.post(
        "/api/v1/cases",
        json={"title": "Omitted Consent Processing"},
        headers=inv_hdr,
    )
    assert omitted_res.status_code == 200
    omitted_cid = omitted_res.json()["case_id"]
    assert (
        await iso_client.post(
            "/api/v1/documents/upload",
            data={"case_id": omitted_cid, "doc_type": "PRIMARY_IDENTITY"},
            files={"file": ("id.png", io.BytesIO(_make_synthetic_png_bytes()), "image/png")},
            headers=inv_hdr,
        )
    ).status_code == 200

    face_calls = []
    synth_calls = []
    monkeypatch.setattr(
        screening_module.face_service,
        "compare_faces",
        lambda *a, **kw: (face_calls.append(True), {})[1],
    )
    monkeypatch.setattr(
        screening_module.synthetic_service,
        "analyze_synthetic_artifacts",
        lambda *a, **kw: (synth_calls.append(True), {})[1],
    )

    proc_omitted = await iso_client.post(f"/api/v1/screening/process/{omitted_cid}", headers=inv_hdr)
    assert proc_omitted.status_code == 200
    assert face_calls == []
    assert synth_calls == []
    assert proc_omitted.json()["analysis"]["face_analysis"]["match_status"] == "CONSENT_REQUIRED"
    assert proc_omitted.json()["analysis"]["face_analysis"]["confidence"] is None

    # 2. Case created with consent, selfie + ID uploaded, then DB consent toggled False (simulating withdrawal)
    rev_res = await iso_client.post(
        "/api/v1/cases",
        json={"title": "Revoked Mid-Flow Case", "biometric_consent_granted": True},
        headers=inv_hdr,
    )
    assert rev_res.status_code == 200
    rev_cid = rev_res.json()["case_id"]

    assert (
        await iso_client.post(
            "/api/v1/documents/upload",
            data={"case_id": rev_cid, "doc_type": "PRIMARY_IDENTITY"},
            files={"file": ("id.png", io.BytesIO(_make_synthetic_png_bytes()), "image/png")},
            headers=inv_hdr,
        )
    ).status_code == 200
    selfie_up = await iso_client.post(
        "/api/v1/documents/upload",
        data={"case_id": rev_cid, "doc_type": "LIVE_SELFIE"},
        files={"file": ("selfie.png", io.BytesIO(_make_synthetic_png_bytes(300, 300, "SELFIE")), "image/png")},
        headers=inv_hdr,
    )
    assert selfie_up.status_code == 200
    selfie_doc_id = selfie_up.json()["document_id"]

    await iso_db_session.execute(
        update(ScreeningCase)
        .where(ScreeningCase.case_id == rev_cid)
        .values(biometric_consent_granted=False, biometric_consent_at=None)
    )
    await iso_db_session.commit()

    proc_rev = await iso_client.post(f"/api/v1/screening/process/{rev_cid}?require_selfie=true", headers=inv_hdr)
    assert proc_rev.status_code == 200
    assert face_calls == []
    assert synth_calls == []

    rev_body = proc_rev.json()
    assert rev_body["status"] == "COMPLETED"
    assert rev_body["analysis"]["face_analysis"]["match_status"] == "CONSENT_REQUIRED"
    assert rev_body["analysis"]["face_analysis"]["biometric_processing_blocked"] is True
    assert rev_body["analysis"]["synthetic_media_analysis"]["analysis_state"] == "CONSENT_REQUIRED"
    assert rev_body["analysis"]["synthetic_media_analysis"]["applicable"] is False
    assert rev_body["analysis"]["synthetic_media_analysis"]["confidence"] is None

    docs_map = {d["document_id"]: d for d in rev_body["documents"]}
    assert docs_map[selfie_doc_id]["forensic_result"]["ela_anomaly_detected"] == "CONSENT_REQUIRED"
    assert docs_map[selfie_doc_id]["forensic_result"]["ela_heatmap_path"] is None

    # 3. Selfie-only case with revoked/absent consent is rejected cleanly with 403
    selfie_only_res = await iso_client.post(
        "/api/v1/cases",
        json={"title": "Selfie Only Revoked", "biometric_consent_granted": True},
        headers=inv_hdr,
    )
    selfie_only_cid = selfie_only_res.json()["case_id"]
    assert (
        await iso_client.post(
            "/api/v1/documents/upload",
            data={"case_id": selfie_only_cid, "doc_type": "LIVE_SELFIE"},
            files={"file": ("selfie.png", io.BytesIO(_make_synthetic_png_bytes()), "image/png")},
            headers=inv_hdr,
        )
    ).status_code == 200
    await iso_db_session.execute(
        update(ScreeningCase)
        .where(ScreeningCase.case_id == selfie_only_cid)
        .values(biometric_consent_granted=False)
    )
    await iso_db_session.commit()

    proc_selfie_only_denied = await iso_client.post(
        f"/api/v1/screening/process/{selfie_only_cid}", headers=inv_hdr
    )
    assert proc_selfie_only_denied.status_code == 403
    assert face_calls == []
    assert synth_calls == []


@pytest.mark.asyncio
async def test_unauthorized_users_and_missing_csrf_cannot_bypass_consent_or_access_controls(
    iso_client, iso_admin_headers, iso_db_session
):
    owner_id, owner_hdr, owner_pw = await _register_and_login(
        iso_client, iso_admin_headers, role="INVESTIGATOR", label="own"
    )
    _, other_inv_hdr, _ = await _register_and_login(
        iso_client, iso_admin_headers, role="INVESTIGATOR", label="oth"
    )
    vo_id, vo_hdr, _ = await _register_and_login(
        iso_client, iso_admin_headers, role="VERIFICATION_OFFICER", label="vo"
    )

    case_res = await iso_client.post(
        "/api/v1/cases",
        json={"title": "RBAC Consent Guard", "assigned_to": vo_id, "biometric_consent_granted": True},
        headers=owner_hdr,
    )
    assert case_res.status_code == 200
    case_id = case_res.json()["case_id"]

    # 1. Truly unauthenticated upload/process (fresh client with zero cookies/headers) blocked with 401
    async with AsyncClient(transport=ASGITransport(app=fastapi_app), base_url="http://testserver") as anon_client:
        unauth_up = await anon_client.post(
            "/api/v1/documents/upload",
            data={"case_id": case_id, "doc_type": "LIVE_SELFIE"},
            files={"file": ("selfie.png", io.BytesIO(_make_synthetic_png_bytes()), "image/png")},
        )
        assert unauth_up.status_code == 401

        unauth_proc = await anon_client.post(f"/api/v1/screening/process/{case_id}")
        assert unauth_proc.status_code == 401

    # 2. Assigned VERIFICATION_OFFICER cannot upload LIVE_SELFIE or trigger processing (403)
    vo_up = await iso_client.post(
        "/api/v1/documents/upload",
        data={"case_id": case_id, "doc_type": "LIVE_SELFIE"},
        files={"file": ("selfie.png", io.BytesIO(_make_synthetic_png_bytes()), "image/png")},
        headers=vo_hdr,
    )
    assert vo_up.status_code == 403

    # 3. Unassigned other INVESTIGATOR cannot upload LIVE_SELFIE or trigger processing (403 IDOR)
    oth_up = await iso_client.post(
        "/api/v1/documents/upload",
        data={"case_id": case_id, "doc_type": "LIVE_SELFIE"},
        files={"file": ("selfie.png", io.BytesIO(_make_synthetic_png_bytes()), "image/png")},
        headers=other_inv_hdr,
    )
    assert oth_up.status_code == 403

    oth_proc = await iso_client.post(f"/api/v1/screening/process/{case_id}", headers=other_inv_hdr)
    assert oth_proc.status_code == 403

    # 4. Cookie-based authentication still requires matching CSRF header/cookie for LIVE_SELFIE upload
    owner_row = (await iso_db_session.execute(select(ScreeningCase).where(ScreeningCase.case_id == case_id))).scalar()
    assert owner_row is not None and owner_row.created_by == owner_id
    owner_email = (await iso_db_session.execute(select(User.email).where(User.id == owner_id))).scalar()

    async with AsyncClient(transport=ASGITransport(app=fastapi_app), base_url="http://testserver") as cookie_client:
        cookie_login = await cookie_client.post(
            "/api/v1/auth/login", json={"email": owner_email, "password": owner_pw}
        )
        assert cookie_login.status_code == 200
        csrf_cookie = cookie_client.cookies.get("sentinel_csrf")
        assert cookie_client.cookies.get("sentinel_access_token") and csrf_cookie

        no_csrf = await cookie_client.post(
            "/api/v1/documents/upload",
            data={"case_id": case_id, "doc_type": "LIVE_SELFIE"},
            files={"file": ("selfie.png", io.BytesIO(_make_synthetic_png_bytes()), "image/png")},
        )
        assert no_csrf.status_code == 403
        assert "csrf" in no_csrf.json()["detail"].lower()

        with_csrf = await cookie_client.post(
            "/api/v1/documents/upload",
            data={"case_id": case_id, "doc_type": "LIVE_SELFIE"},
            files={"file": ("selfie.png", io.BytesIO(_make_synthetic_png_bytes()), "image/png")},
            headers={"X-CSRF-Token": csrf_cookie},
        )
        assert with_csrf.status_code == 200

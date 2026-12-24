import asyncio
import io
import os
import secrets
from typing import Dict, Tuple

import cv2
import pymupdf as fitz
import numpy as np
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, text, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.api.v1 import screening as screening_module
from app.core.config import settings
from app.core.security import get_password_hash
from app.database.base import Base
from app.database.session import get_db
from app.main import app as fastapi_app
from app.models.analysis import CaseAnalysis, DocumentForensic, OCRResult
from app.models.analysis_run import CaseAnalysisRun
from app.models.audit import AuditLog
from app.models.blockchain import BlockchainRecord
from app.models.case import ScreeningCase
from app.models.consent import BiometricConsentEvent, BiometricErasureStatus
from app.models.document import Document
from app.models.report import ReportArtifact
from app.models.user import User, UserRole
from app.services.security.audit_service import audit_service
from app.services.security.retention_service import retention_service
from app.services.storage.storage_service import storage_service


def _make_id_png(text_line: str = "PAN: SYNPT0001A", label: str = "SYNTH HOLDER") -> bytes:
    img = np.ones((260, 420, 3), dtype=np.uint8) * 242
    cv2.putText(img, "GOVERNMENT IDENTITY TEST", (18, 45), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (20, 20, 20), 2)
    cv2.putText(img, text_line, (18, 95), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (20, 20, 20), 2)
    cv2.putText(img, f"NAME: {label}", (18, 145), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (20, 20, 20), 2)
    cv2.putText(img, "DOB: 11/05/1991", (18, 195), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (20, 20, 20), 2)
    ok, buf = cv2.imencode(".png", img)
    assert ok
    return buf.tobytes()


def _make_selfie_png(seed: int = 1) -> bytes:
    img = np.ones((300, 300, 3), dtype=np.uint8) * (200 + (seed % 30))
    cv2.circle(img, (150, 140), 70, (120, 120, 120), -1)
    cv2.circle(img, (125, 120), 8, (30, 30, 30), -1)
    cv2.circle(img, (175, 120), 8, (30, 30, 30), -1)
    cv2.ellipse(img, (150, 165), (25, 12), 0, 0, 180, (40, 40, 40), 2)
    ok, buf = cv2.imencode(".png", img)
    assert ok
    return buf.tobytes()


def _stub_biometric_pipeline(monkeypatch, *, similarity: float = 82.5, match_status: str = "MATCH"):
    monkeypatch.setattr(
        screening_module.face_service,
        "compare_faces",
        lambda primary, secondary, similarity_threshold=None: {
            "face_detected_document": True,
            "document_face_count": 1,
            "document_face_boxes": [{"x": 10, "y": 20, "w": 60, "h": 60}],
            "face_detected_secondary": secondary is not None,
            "similarity_score": similarity if secondary is not None else None,
            "match_status": match_status if secondary is not None else "SINGLE_FACE_ISOLATED",
            "analysis_state": "EXECUTED" if secondary is not None else "PARTIAL_SINGLE_FACE",
            "confidence": None,
            "calibrated": False,
            "calibrated_probability": False,
            "biometric_identity_verified": False,
            "method": "OPENCV_HAAR_HOG_GRAYSCALE_UNCALIBRATED",
            "verification_scope": "UNCALIBRATED_HEURISTIC_SIMILARITY_ONLY",
            "details": "Uncalibrated HOG test stub similarity",
        },
    )
    monkeypatch.setattr(
        screening_module.synthetic_service,
        "analyze_synthetic_artifacts",
        lambda img: {
            "synthetic_risk": "LOW_SYNTHETIC_RISK",
            "analysis_state": "EXECUTED",
            "confidence": None,
            "calibrated": False,
            "calibrated_probability": False,
            "method": "2D_FFT_SPECTRAL_HEURISTIC_UNCALIBRATED",
            "onnx_inference_executed": False,
            "onnx_model_status": "NOT_CONFIGURED",
            "azimuthal_variance": 2.345,
            "high_freq_ratio": 0.19,
            "explanation": "Uncalibrated 2D FFT spectral stub.",
            "status_text": "Uncalibrated 2D FFT Spectral Heuristic Executed",
            "model_info": "Test stub",
        },
    )


@pytest.fixture(autouse=True)
def _isolated_withdrawal_storage(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "STORAGE_DIR", str(tmp_path / "evidence"))
    monkeypatch.setattr(settings, "DERIVED_DIR", str(tmp_path / "derived"))
    monkeypatch.setattr(settings, "REPORTS_DIR", str(tmp_path / "reports"))


@pytest_asyncio.fixture(scope="module")
async def withdrawal_db():
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        echo=False,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    session_local = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    admin_email = f"w_admin_{secrets.token_hex(4)}@example.com"
    admin_pw = f"WAdm!{secrets.token_hex(8)}9A"
    async with session_local() as seed:
        seed.add(
            User(
                name="Withdrawal Admin",
                email=admin_email,
                role=UserRole.ADMINISTRATOR.value,
                password_hash=get_password_hash(admin_pw),
                is_active=True,
            )
        )
        await seed.commit()

    prev_override = fastapi_app.dependency_overrides.get(get_db)

    async def _override_db():
        async with session_local() as session:
            try:
                yield session
                await session.commit()
            except Exception:
                await session.rollback()
                raise

    fastapi_app.dependency_overrides[get_db] = _override_db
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
async def w_db(withdrawal_db):
    session_local, _, _ = withdrawal_db
    async with session_local() as session:
        yield session


@pytest_asyncio.fixture
async def w_client(withdrawal_db):
    async with AsyncClient(transport=ASGITransport(app=fastapi_app), base_url="http://testserver") as c:
        yield c


@pytest_asyncio.fixture
async def w_admin_hdr(w_client, withdrawal_db):
    _, email, pw = withdrawal_db
    res = await w_client.post("/api/v1/auth/login", json={"email": email, "password": pw})
    assert res.status_code == 200
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


async def _create_user(client, admin_hdr, *, role: str, tag: str) -> Tuple[str, Dict[str, str], str, str]:
    email = f"{tag}_{secrets.token_hex(4)}@example.com"
    pw = f"WUsr!{secrets.token_hex(8)}9A"
    reg = await client.post(
        "/api/v1/auth/register",
        json={"name": f"User {tag}", "email": email, "password": pw, "role": role},
        headers=admin_hdr,
    )
    assert reg.status_code == 200
    uid = reg.json()["id"]
    login = await client.post("/api/v1/auth/login", json={"email": email, "password": pw})
    assert login.status_code == 200
    return uid, {"Authorization": f"Bearer {login.json()['access_token']}"}, email, pw


@pytest.mark.asyncio
async def test_authorization_csrf_initial_grant_and_not_requested_withdrawal(
    w_client, w_admin_hdr, w_db
):
    owner_id, owner_hdr, owner_email, owner_pw = await _create_user(w_client, w_admin_hdr, role="INVESTIGATOR", tag="own")
    assigned_id, assigned_hdr, _, _ = await _create_user(w_client, w_admin_hdr, role="INVESTIGATOR", tag="asgn")
    other_id, other_hdr, _, _ = await _create_user(w_client, w_admin_hdr, role="INVESTIGATOR", tag="oth")
    vo_id, vo_hdr, _, _ = await _create_user(w_client, w_admin_hdr, role="VERIFICATION_OFFICER", tag="vo")

    # 1. Policy E: create_case with consent=True records granted_by + initial GRANTED event
    granted_case = await w_client.post(
        "/api/v1/cases",
        json={"title": "Auth & Initial Grant", "assigned_to": vo_id, "biometric_consent_granted": True},
        headers=owner_hdr,
    )
    assert granted_case.status_code == 200
    g_body = granted_case.json()
    g_cid = g_body["case_id"]
    assert g_body["biometric_consent_granted"] is True
    assert g_body["biometric_consent_status"] == "GRANTED"
    assert g_body["biometric_consent_version"] == 1
    assert g_body["biometric_consent_granted_by"] == owner_id

    evts = await w_client.get(f"/api/v1/cases/{g_cid}/biometric-consent/events", headers=owner_hdr)
    assert evts.status_code == 200
    assert len(evts.json()) == 1
    assert evts.json()[0]["action"] == "GRANTED"
    assert evts.json()[0]["consent_version"] == 1
    assert evts.json()[0]["actor_user_id"] == owner_id

    # Upload a selfie to confirm unauthorized actors cannot withdraw or disturb it
    up_selfie = await w_client.post(
        "/api/v1/documents/upload",
        data={"case_id": g_cid, "doc_type": "LIVE_SELFIE"},
        files={"file": ("selfie.png", io.BytesIO(_make_selfie_png()), "image/png")},
        headers=owner_hdr,
    )
    assert up_selfie.status_code == 200

    # Unauthenticated request -> 401
    async with AsyncClient(transport=ASGITransport(app=fastapi_app), base_url="http://testserver") as anon:
        assert (await anon.post(f"/api/v1/cases/{g_cid}/biometric-consent/withdraw")).status_code == 401

    # Assigned VERIFICATION_OFFICER strictly forbidden -> 403
    vo_res = await w_client.post(
        f"/api/v1/cases/{g_cid}/biometric-consent/withdraw",
        json={"reason": "VO attempt"},
        headers=vo_hdr,
    )
    assert vo_res.status_code == 403

    # Unassigned INVESTIGATOR strictly forbidden -> 403 (IDOR blocked)
    oth_res = await w_client.post(
        f"/api/v1/cases/{g_cid}/biometric-consent/withdraw",
        json={"reason": "IDOR attempt"},
        headers=other_hdr,
    )
    assert oth_res.status_code == 403

    # Spoofed extra fields rejected -> 422
    spoof_res = await w_client.post(
        f"/api/v1/cases/{g_cid}/biometric-consent/withdraw",
        json={"biometric_consent_version": 99},
        headers=owner_hdr,
    )
    assert spoof_res.status_code == 422

    # Cookie auth without CSRF -> 403; with CSRF -> 200
    async with AsyncClient(transport=ASGITransport(app=fastapi_app), base_url="http://testserver") as cookie_c:
        cl = await cookie_c.post("/api/v1/auth/login", json={"email": owner_email, "password": owner_pw})
        assert cl.status_code == 200
        csrf = cookie_c.cookies.get("sentinel_csrf")
        assert csrf

        no_csrf = await cookie_c.post(
            f"/api/v1/cases/{g_cid}/biometric-consent/withdraw",
            json={"reason": "No CSRF"},
        )
        assert no_csrf.status_code == 403

        # Confirm consent is STILL GRANTED before valid CSRF request
        st_before = (await w_client.get(f"/api/v1/cases/{g_cid}/biometric-consent", headers=owner_hdr)).json()
        assert st_before["consent_state"]["biometric_consent_status"] == "GRANTED"

        ok_csrf = await cookie_c.post(
            f"/api/v1/cases/{g_cid}/biometric-consent/withdraw",
            json={"reason": "Contact user@example.com or 9876543210 revoked consent"},
            headers={"X-CSRF-Token": csrf},
        )
        assert ok_csrf.status_code == 200
        ok_body = ok_csrf.json()
        assert ok_body["biometric_consent_status"] == "WITHDRAWN"
        assert ok_body["biometric_consent_version"] == 2
        assert ok_body["biometric_erasure_status"] == "ERASED"
        # PII in withdrawal reason must be sanitized
        assert "user@example.com" not in (ok_body["biometric_consent_withdrawal_reason"] or "")
        assert "9876543210" not in (ok_body["biometric_consent_withdrawal_reason"] or "")

    # Assigned INVESTIGATOR (non-creator assigned_to) IS authorized to withdraw
    asgn_case = await w_client.post(
        "/api/v1/cases",
        json={"title": "Assigned Inv Withdraw", "assigned_to": assigned_id, "biometric_consent_granted": True},
        headers=owner_hdr,
    )
    asgn_cid = asgn_case.json()["case_id"]
    asgn_w = await w_client.post(f"/api/v1/cases/{asgn_cid}/biometric-consent/withdraw", headers=assigned_hdr)
    assert asgn_w.status_code == 200
    assert asgn_w.json()["biometric_consent_withdrawn_by"] == assigned_id
    assert asgn_w.json()["biometric_consent_version"] == 2

    # ADMINISTRATOR IS authorized to withdraw any investigator's case
    adm_case = await w_client.post(
        "/api/v1/cases",
        json={"title": "Admin Override Withdraw", "biometric_consent_granted": True},
        headers=owner_hdr,
    )
    adm_cid = adm_case.json()["case_id"]
    adm_w = await w_client.post(
        f"/api/v1/cases/{adm_cid}/biometric-consent/withdraw",
        json={"reason": "Administrator compliance withdrawal"},
        headers=w_admin_hdr,
    )
    assert adm_w.status_code == 200
    assert adm_w.json()["biometric_consent_status"] == "WITHDRAWN"
    assert adm_w.json()["biometric_consent_version"] == 2

    # 2. Policy C: Preventive withdrawal from NOT_REQUESTED (v0 -> WITHDRAWN v1)
    not_req_case = await w_client.post(
        "/api/v1/cases",
        json={"title": "Preventive Opt-Out Case", "biometric_consent_granted": False},
        headers=owner_hdr,
    )
    nr_cid = not_req_case.json()["case_id"]
    assert not_req_case.json()["biometric_consent_status"] == "NOT_REQUESTED"
    assert not_req_case.json()["biometric_consent_version"] == 0

    nr_w = await w_client.post(f"/api/v1/cases/{nr_cid}/biometric-consent/withdraw", headers=owner_hdr)
    assert nr_w.status_code == 200
    nr_body = nr_w.json()
    assert nr_body["biometric_consent_status"] == "WITHDRAWN"
    assert nr_body["biometric_consent_granted"] is False
    assert nr_body["biometric_consent_version"] == 1
    assert nr_body["biometric_erasure_status"] == "NONE"
    assert nr_body["latest_consent_event"]["status_before"] == "NOT_REQUESTED"
    assert nr_body["latest_consent_event"]["status_after"] == "WITHDRAWN"

    # Subsequent selfie upload blocked
    up_blocked = await w_client.post(
        "/api/v1/documents/upload",
        data={"case_id": nr_cid, "doc_type": "LIVE_SELFIE"},
        files={"file": ("selfie.png", io.BytesIO(_make_selfie_png()), "image/png")},
        headers=owner_hdr,
    )
    assert up_blocked.status_code == 403
    assert "withdrawn" in up_blocked.json()["detail"].lower()

    # AuditLog ACCESS_DENIED entries exist for forbidden callers
    denied_logs = (
        await w_db.execute(
            select(AuditLog).where(AuditLog.resource == g_cid, AuditLog.action == "ACCESS_DENIED")
        )
    ).scalars().all()
    assert len(denied_logs) >= 2


@pytest.mark.asyncio
async def test_disposal_scrubbing_reports_risk_preservation_and_idempotency(
    w_client, w_admin_hdr, w_db, monkeypatch
):
    _, inv_hdr, _, _ = await _create_user(w_client, w_admin_hdr, role="INVESTIGATOR", tag="disp")
    _stub_biometric_pipeline(monkeypatch, similarity=86.0, match_status="MATCH")

    case_res = await w_client.post(
        "/api/v1/cases",
        json={"title": "Full Disposal & Recalculation", "biometric_consent_granted": True},
        headers=inv_hdr,
    )
    cid = case_res.json()["case_id"]

    # Upload 1 non-biometric identity doc + 1 LIVE_SELFIE
    up_id = await w_client.post(
        "/api/v1/documents/upload",
        data={"case_id": cid, "doc_type": "PRIMARY_IDENTITY"},
        files={"file": ("id_card.png", io.BytesIO(_make_id_png()), "image/png")},
        headers=inv_hdr,
    )
    assert up_id.status_code == 200
    id_doc_id = up_id.json()["document_id"]

    up_selfie = await w_client.post(
        "/api/v1/documents/upload",
        data={"case_id": cid, "doc_type": "LIVE_SELFIE"},
        files={"file": ("selfie.png", io.BytesIO(_make_selfie_png(2)), "image/png")},
        headers=inv_hdr,
    )
    assert up_selfie.status_code == 200
    selfie_doc_id = up_selfie.json()["document_id"]

    proc = await w_client.post(f"/api/v1/screening/process/{cid}?require_selfie=true", headers=inv_hdr)
    assert proc.status_code == 200
    proc_body = proc.json()
    assert proc_body["analysis"]["face_analysis"]["similarity_score"] == 86.0
    assert proc_body["analysis"]["synthetic_media_analysis"]["azimuthal_variance"] == 2.345

    # Capture physical file paths before withdrawal
    w_db.expire_all()
    id_doc_row = (await w_db.execute(select(Document).where(Document.document_id == id_doc_id))).scalars().first()
    selfie_doc_row = (await w_db.execute(select(Document).where(Document.document_id == selfie_doc_id))).scalars().first()
    id_path = id_doc_row.storage_path
    id_derived = id_doc_row.derived_path
    selfie_path = selfie_doc_row.storage_path
    selfie_derived = selfie_doc_row.derived_path
    assert selfie_path and os.path.exists(selfie_path)
    assert selfie_derived and os.path.exists(selfie_derived)
    assert id_path and os.path.exists(id_path)

    # Generate a pre-withdrawal PDF report (contains biometric match & synthetic telemetry)
    rep_before = await w_client.get(f"/api/v1/reports/{cid}/download", headers=inv_hdr)
    assert rep_before.status_code == 200
    pre_rep_id = rep_before.headers["X-Report-Artifact-Id"]
    pre_rep_row = (await w_db.execute(select(ReportArtifact).where(ReportArtifact.id == pre_rep_id))).scalars().first()
    pre_rep_path = pre_rep_row.file_path
    assert pre_rep_path and os.path.exists(pre_rep_path)

    # Record pre-withdrawal ledger entries
    ledger_before = (
        await w_db.execute(select(BlockchainRecord).where(BlockchainRecord.case_reference == cid))
    ).scalars().all()
    assert len(ledger_before) == 2

    # Withdraw biometric consent
    w_res = await w_client.post(
        f"/api/v1/cases/{cid}/biometric-consent/withdraw",
        json={"reason": "Subject requested erasure"},
        headers=inv_hdr,
    )
    assert w_res.status_code == 200
    wb = w_res.json()
    assert wb["biometric_consent_status"] == "WITHDRAWN"
    assert wb["biometric_consent_version"] == 2
    assert wb["biometric_erasure_status"] == "ERASED"
    assert wb["idempotent_replay"] is False
    assert wb["disposal_summary"]["selfie_documents_erased"] == 1
    assert wb["disposal_summary"]["derived_files_erased"] == 1
    assert wb["disposal_summary"]["ocr_records_deleted"] == 1
    assert wb["disposal_summary"]["forensic_records_deleted"] == 1
    assert wb["disposal_summary"]["reports_invalidated"] == 1
    assert wb["disposal_summary"]["case_analysis_scrubbed"] is True
    assert wb["disposal_summary"]["case_analysis_recalculated"] is True
    assert wb["disposal_summary"]["non_biometric_documents_preserved"] == 1
    assert wb["disposal_summary"]["ledger_records_preserved"] == 2
    assert wb["updated_case_risk"]["final_risk_level"] in ("REQUIRES_REVIEW", "INCONCLUSIVE")
    assert wb["updated_case_risk"]["final_risk_level"] != "LOW_RISK"

    # Physical selfie original, derived heatmap, and pre-withdrawal report PDF must be unlinked
    assert not os.path.exists(selfie_path)
    assert not os.path.exists(selfie_derived)
    assert not os.path.exists(pre_rep_path)
    # Non-biometric ID document & its heatmap remain intact on disk
    assert os.path.exists(id_path)
    if id_derived:
        assert os.path.exists(id_derived)

    # DB state assertions: selfie doc soft-deleted & scrubbed; OCR & DocumentForensic deleted
    w_db.expire_all()
    s_after = (await w_db.execute(select(Document).where(Document.document_id == selfie_doc_id))).scalars().first()
    assert s_after.is_deleted is True
    assert s_after.original_filename == "[DELETED]"
    assert s_after.storage_path == ""
    assert s_after.derived_path is None
    assert (await w_db.execute(select(OCRResult).where(OCRResult.document_id == selfie_doc_id))).scalars().first() is None
    assert (
        await w_db.execute(select(DocumentForensic).where(DocumentForensic.document_id == selfie_doc_id))
    ).scalars().first() is None

    # Pre-withdrawal report artifact soft-deleted -> 410 on download
    r_after = (await w_db.execute(select(ReportArtifact).where(ReportArtifact.id == pre_rep_id))).scalars().first()
    assert r_after.is_deleted is True
    assert r_after.deletion_reason == "BIOMETRIC_CONSENT_WITHDRAWN"
    assert (await w_client.get(f"/api/v1/reports/artifacts/{pre_rep_id}/download", headers=inv_hdr)).status_code == 410
    assert (await w_client.get(f"/api/v1/documents/{selfie_doc_id}/file", headers=inv_hdr)).status_code == 410
    # Non-biometric ID file remains downloadable
    assert (await w_client.get(f"/api/v1/documents/{id_doc_id}/file", headers=inv_hdr)).status_code == 200

    # Active CaseAnalysis scrubbed and risk recalculated without biometric points
    a_after = (await w_db.execute(select(CaseAnalysis).where(CaseAnalysis.case_id == cid))).scalars().first()
    assert a_after.face_analysis["match_status"] == "CONSENT_WITHDRAWN"
    assert a_after.face_analysis["similarity_score"] is None
    assert a_after.face_analysis["document_face_boxes"] == []
    assert a_after.synthetic_media_analysis["analysis_state"] == "CONSENT_WITHDRAWN"
    assert a_after.synthetic_media_analysis["azimuthal_variance"] is None
    assert a_after.synthetic_media_analysis["high_freq_ratio"] is None
    for chk in a_after.risk_breakdown.get("evidence_checks", []):
        if chk.get("check_id") in ("face_comparison", "synthetic_media_fft"):
            assert chk["points_earned"] == 0.0
            assert chk["scoring_eligible"] is False

    # Generating a NEW post-withdrawal report succeeds for surviving ID document & excludes biometric scores
    rep_after = await w_client.get(f"/api/v1/reports/{cid}/download", headers=inv_hdr)
    assert rep_after.status_code == 200
    post_rep_id = rep_after.headers["X-Report-Artifact-Id"]
    assert post_rep_id != pre_rep_id
    pdf_doc = fitz.open(stream=rep_after.content, filetype="pdf")
    pdf_txt = "\n".join(page.get_text("text") for page in pdf_doc)
    pdf_doc.close()
    assert "CONSENT_WITHDRAWN" in pdf_txt
    assert "86.0%" not in pdf_txt
    assert "2.345" not in pdf_txt
    assert (await w_client.get(f"/api/v1/reports/artifacts/{post_rep_id}/download", headers=inv_hdr)).status_code == 200

    # Idempotent repeated withdrawal does not increment version or duplicate consent events
    rep_w = await w_client.post(f"/api/v1/cases/{cid}/biometric-consent/withdraw", headers=inv_hdr)
    assert rep_w.status_code == 200
    rwb = rep_w.json()
    assert rwb["idempotent_replay"] is True
    assert rwb["biometric_consent_version"] == 2
    assert rwb["biometric_erasure_status"] == "ERASED"
    events_now = (
        await w_db.execute(select(BiometricConsentEvent).where(BiometricConsentEvent.case_id == cid))
    ).scalars().all()
    assert [e.action for e in events_now] == ["GRANTED", "WITHDRAWN"]

    # Blockchain integrity ledger preserved intact & valid
    ledger_after = (
        await w_db.execute(select(BlockchainRecord).where(BlockchainRecord.case_reference == cid))
    ).scalars().all()
    assert [r.id for r in ledger_after] == [r.id for r in ledger_before]
    assert (await w_client.get("/api/v1/blockchain/verify-chain", headers=inv_hdr)).json()["valid"] is True


@pytest.mark.asyncio
async def test_selfie_only_and_contradictory_doc_risk_recalculation(
    w_client, w_admin_hdr, w_db, monkeypatch
):
    _, inv_hdr, _, _ = await _create_user(w_client, w_admin_hdr, role="INVESTIGATOR", tag="risk")
    _stub_biometric_pipeline(monkeypatch, similarity=91.0, match_status="MATCH")

    # 1. Withdrawal candidate is INCONCLUSIVE, while effective risk remains sticky.
    c1 = (
        await w_client.post(
            "/api/v1/cases",
            json={"title": "Selfie Only Recalc", "biometric_consent_granted": True},
            headers=inv_hdr,
        )
    ).json()["case_id"]
    await w_client.post(
        "/api/v1/documents/upload",
        data={"case_id": c1, "doc_type": "LIVE_SELFIE"},
        files={"file": ("only_selfie.png", io.BytesIO(_make_selfie_png(3)), "image/png")},
        headers=inv_hdr,
    )
    screening_response = await w_client.post(
        f"/api/v1/screening/process/{c1}?require_selfie=true",
        headers=inv_hdr,
    )
    assert screening_response.status_code == 200
    previous_run = (
        await w_db.execute(
            select(CaseAnalysisRun)
            .where(CaseAnalysisRun.case_id == c1)
            .order_by(CaseAnalysisRun.run_number.desc())
            .limit(1)
        )
    ).scalars().one()
    assert previous_run.effective_risk_level == "REQUIRES_REVIEW"
    previous_effective_score = previous_run.effective_trust_score
    assert previous_effective_score is not None

    w1 = await w_client.post(f"/api/v1/cases/{c1}/biometric-consent/withdraw", headers=inv_hdr)
    assert w1.status_code == 200
    updated_risk = w1.json()["updated_case_risk"]
    assert updated_risk["final_risk_level"] == previous_run.effective_risk_level
    assert updated_risk["trust_score"] == previous_effective_score

    withdrawal_run = (
        await w_db.execute(
            select(CaseAnalysisRun)
            .where(
                CaseAnalysisRun.case_id == c1,
                CaseAnalysisRun.trigger == "CONSENT_WITHDRAWAL",
            )
            .order_by(CaseAnalysisRun.run_number.desc())
            .limit(1)
        )
    ).scalars().one()
    assert withdrawal_run.risk_level == "INCONCLUSIVE"
    assert withdrawal_run.trust_score is None
    assert withdrawal_run.effective_risk_level == previous_run.effective_risk_level
    assert withdrawal_run.effective_trust_score == previous_effective_score
    assert withdrawal_run.downgrade_blocked is True

    updated_case = (
        await w_db.execute(
            select(ScreeningCase)
            .where(ScreeningCase.case_id == c1)
            .execution_options(populate_existing=True)
        )
    ).scalars().one()
    updated_analysis = (
        await w_db.execute(
            select(CaseAnalysis)
            .where(CaseAnalysis.case_id == c1)
            .execution_options(populate_existing=True)
        )
    ).scalars().one()
    assert updated_case.final_risk_level == "REQUIRES_REVIEW"
    assert updated_case.trust_score == previous_effective_score
    assert updated_case.risk_downgrade_blocked is True
    assert updated_analysis.final_risk_level == updated_case.final_risk_level
    assert updated_analysis.trust_score == updated_case.trust_score

    blocked_event = (
        await w_db.execute(
            select(AuditLog).where(
                AuditLog.action == "RISK_DOWNGRADE_BLOCKED",
                AuditLog.resource == c1,
            )
        )
    ).scalars().first()
    assert blocked_event is not None
    assert (await w_client.get(f"/api/v1/reports/{c1}/download", headers=inv_hdr)).status_code == 410

    # 2. Case with non-biometric critical contradiction + selfie -> withdrawal preserves non-biometric fraud flag
    c2 = (
        await w_client.post(
            "/api/v1/cases",
            json={"title": "Contradictory ID Preserved", "biometric_consent_granted": True},
            headers=inv_hdr,
        )
    ).json()["case_id"]
    await w_client.post(
        "/api/v1/documents/upload",
        data={"case_id": c2, "doc_type": "PRIMARY_IDENTITY"},
        files={"file": ("id1.png", io.BytesIO(_make_id_png("PAN: ABCDE1234F", "ALICE TEST")), "image/png")},
        headers=inv_hdr,
    )
    await w_client.post(
        "/api/v1/documents/upload",
        data={"case_id": c2, "doc_type": "LIVE_SELFIE"},
        files={"file": ("s2.png", io.BytesIO(_make_selfie_png(4)), "image/png")},
        headers=inv_hdr,
    )
    assert (await w_client.post(f"/api/v1/screening/process/{c2}?require_selfie=true", headers=inv_hdr)).status_code == 200

    # Inject a non-biometric cross-document mismatch into CaseAnalysis before withdrawing selfie consent
    an_row = (await w_db.execute(select(CaseAnalysis).where(CaseAnalysis.case_id == c2))).scalars().first()
    an_row.cross_document_analysis = {
        "cross_check_status": "MISMATCH_DETECTED",
        "discrepancies": ["DOB mismatch across ID documents"],
        "provenance_verified": False,
        "documents_evaluated_count": 2,
    }
    await w_db.commit()

    w2 = await w_client.post(f"/api/v1/cases/{c2}/biometric-consent/withdraw", headers=inv_hdr)
    assert w2.status_code == 200
    assert w2.json()["updated_case_risk"]["final_risk_level"] in ("SUSPICIOUS", "HIGH_FRAUD_RISK")
    assert (w2.json()["updated_case_risk"]["trust_score"] or 0.0) <= 49.0


@pytest.mark.asyncio
async def test_legal_hold_suspension_admin_disclosure_and_post_hold_disposal(
    w_client, w_admin_hdr, w_db, monkeypatch
):
    _, inv_hdr, _, _ = await _create_user(w_client, w_admin_hdr, role="INVESTIGATOR", tag="hold")
    _, vo_hdr, _, _ = await _create_user(w_client, w_admin_hdr, role="VERIFICATION_OFFICER", tag="hold_vo")
    _stub_biometric_pipeline(monkeypatch, similarity=79.5, match_status="MATCH")

    # 1. Case-level legal hold preserves selfie + report, blocks ALL normal downloads (incl ADMIN), scrubs CaseAnalysis
    c_hold = (
        await w_client.post(
            "/api/v1/cases",
            json={"title": "Case Legal Hold Test", "biometric_consent_granted": True},
            headers=inv_hdr,
        )
    ).json()["case_id"]
    up_id = await w_client.post(
        "/api/v1/documents/upload",
        data={"case_id": c_hold, "doc_type": "PRIMARY_IDENTITY"},
        files={"file": ("id.png", io.BytesIO(_make_id_png()), "image/png")},
        headers=inv_hdr,
    )
    up_s = await w_client.post(
        "/api/v1/documents/upload",
        data={"case_id": c_hold, "doc_type": "LIVE_SELFIE"},
        files={"file": ("held_selfie.png", io.BytesIO(_make_selfie_png(5)), "image/png")},
        headers=inv_hdr,
    )
    s_doc_id = up_s.json()["document_id"]
    assert (await w_client.post(f"/api/v1/screening/process/{c_hold}?require_selfie=true", headers=inv_hdr)).status_code == 200
    pre_rep = await w_client.get(f"/api/v1/reports/{c_hold}/download", headers=inv_hdr)
    pre_rep_id = pre_rep.headers["X-Report-Artifact-Id"]

    assert (
        await w_client.post(
            f"/api/v1/retention/cases/{c_hold}/legal-hold",
            json={"hold": True, "reason": "Litigation hold order 2026-01"},
            headers=w_admin_hdr,
        )
    ).status_code == 200

    w_db.expire_all()
    s_row = (await w_db.execute(select(Document).where(Document.document_id == s_doc_id))).scalars().first()
    r_row = (await w_db.execute(select(ReportArtifact).where(ReportArtifact.id == pre_rep_id))).scalars().first()
    s_disk_path = s_row.storage_path
    s_heat_path = s_row.derived_path
    r_disk_path = r_row.file_path

    w_res = await w_client.post(f"/api/v1/cases/{c_hold}/biometric-consent/withdraw", headers=inv_hdr)
    assert w_res.status_code == 200
    wb = w_res.json()
    assert wb["biometric_consent_status"] == "WITHDRAWN"
    assert wb["biometric_erasure_status"] == "SUSPENDED_LEGAL_HOLD"
    assert wb["legal_hold_active"] is True
    assert wb["legal_hold_scope"] == "CASE"
    assert wb["disposal_summary"]["selfie_documents_held"] == 1
    assert wb["disposal_summary"]["reports_held"] == 1
    assert wb["disposal_summary"]["selfie_documents_erased"] == 0
    assert wb["disposal_summary"]["case_analysis_scrubbed"] is True
    assert wb["latest_consent_event"]["retention_action"] == "DEFERRED_LEGAL_HOLD"
    assert wb["latest_consent_event"]["legal_hold_active"] is True

    # Held files remain encrypted on disk
    assert os.path.exists(s_disk_path)
    assert os.path.exists(s_heat_path)
    assert os.path.exists(r_disk_path)

    # Normal API access restricts held selfie telemetry & blocks downloads for ALL roles (including ADMIN)
    case_view = (await w_client.get(f"/api/v1/cases/{c_hold}", headers=w_admin_hdr)).json()
    assert case_view["analysis"]["face_analysis"]["similarity_score"] is None
    assert case_view["analysis"]["face_analysis"]["match_status"] == "CONSENT_WITHDRAWN"
    held_selfie_json = next(d for d in case_view["documents"] if d["document_id"] == s_doc_id)
    assert held_selfie_json["derived_path"] is None
    assert held_selfie_json["ocr_result"] is None
    assert held_selfie_json["forensic_result"] is None

    for hdr in (inv_hdr, w_admin_hdr):
        assert (await w_client.get(f"/api/v1/documents/{s_doc_id}/file", headers=hdr)).status_code == 403
        assert (await w_client.get(f"/api/v1/reports/artifacts/{pre_rep_id}/download", headers=hdr)).status_code == 403

    # Policy B: Dedicated admin-only legal-hold disclosure endpoint
    assert (
        await w_client.post(
            f"/api/v1/cases/{c_hold}/legal-hold/biometrics/documents/{s_doc_id}/access",
            json={"justification": "Investigator check", "confirm_legal_hold_access": True},
            headers=inv_hdr,
        )
    ).status_code == 403
    assert (
        await w_client.post(
            f"/api/v1/cases/{c_hold}/legal-hold/biometrics/documents/{s_doc_id}/access",
            json={"justification": "VO check attempt", "confirm_legal_hold_access": True},
            headers=vo_hdr,
        )
    ).status_code == 403
    assert (
        await w_client.post(
            f"/api/v1/cases/{c_hold}/legal-hold/biometrics/documents/{s_doc_id}/access",
            json={"justification": "Missing bool check", "confirm_legal_hold_access": False},
            headers=w_admin_hdr,
        )
    ).status_code == 422

    # Legal-hold disclosure endpoint rejects unheld cases/documents (409)
    unheld_case = (
        await w_client.post(
            "/api/v1/cases",
            json={"title": "No Hold Case", "biometric_consent_granted": True},
            headers=inv_hdr,
        )
    ).json()["case_id"]
    unheld_selfie = (
        await w_client.post(
            "/api/v1/documents/upload",
            data={"case_id": unheld_case, "doc_type": "LIVE_SELFIE"},
            files={"file": ("no_hold.png", io.BytesIO(_make_selfie_png(11)), "image/png")},
            headers=inv_hdr,
        )
    ).json()["document_id"]
    assert (
        await w_client.post(
            f"/api/v1/cases/{unheld_case}/legal-hold/biometrics/documents/{unheld_selfie}/access",
            json={"justification": "No legal hold active test", "confirm_legal_hold_access": True},
            headers=w_admin_hdr,
        )
    ).status_code == 409

    adm_doc_ok = await w_client.post(
        f"/api/v1/cases/{c_hold}/legal-hold/biometrics/documents/{s_doc_id}/access",
        json={"justification": "Court subpoena inspection reference #2026-88", "confirm_legal_hold_access": True},
        headers=w_admin_hdr,
    )
    assert adm_doc_ok.status_code == 200
    assert adm_doc_ok.headers["X-Legal-Hold-Disclosure"] == "AUDITED"

    adm_rep_ok = await w_client.post(
        f"/api/v1/cases/{c_hold}/legal-hold/biometrics/reports/{pre_rep_id}/access",
        json={"justification": "Court subpoena inspection reference #2026-88", "confirm_legal_hold_access": True},
        headers=w_admin_hdr,
    )
    assert adm_rep_ok.status_code == 200
    assert adm_rep_ok.content.startswith(b"%PDF")

    # Release legal hold -> retention purge sweep disposes held biometric files & reports
    assert (
        await w_client.post(
            f"/api/v1/retention/cases/{c_hold}/legal-hold",
            json={"hold": False, "reason": "Subpoena concluded"},
            headers=w_admin_hdr,
        )
    ).status_code == 200

    purge_res = await retention_service.run_purge_cycle(w_db, dry_run=False, actor_user=None)
    assert any(item["case_id"] == c_hold and item["erasure_status"] == "ERASED" for item in purge_res["withdrawn_biometrics_disposed"])
    assert not os.path.exists(s_disk_path)
    assert not os.path.exists(s_heat_path)
    assert not os.path.exists(r_disk_path)

    # 2. Document-level mixed hold: Selfie 1 held, Selfie 2 unheld -> Selfie 2 erased, Selfie 1 kept
    c_mix = (
        await w_client.post(
            "/api/v1/cases",
            json={"title": "Doc Level Mixed Hold", "biometric_consent_granted": True},
            headers=inv_hdr,
        )
    ).json()["case_id"]
    s1_id = (
        await w_client.post(
            "/api/v1/documents/upload",
            data={"case_id": c_mix, "doc_type": "LIVE_SELFIE"},
            files={"file": ("selfie1.png", io.BytesIO(_make_selfie_png(6)), "image/png")},
            headers=inv_hdr,
        )
    ).json()["document_id"]
    s2_id = (
        await w_client.post(
            "/api/v1/documents/upload",
            data={"case_id": c_mix, "doc_type": "LIVE_SELFIE"},
            files={"file": ("selfie2.png", io.BytesIO(_make_selfie_png(7)), "image/png")},
            headers=inv_hdr,
        )
    ).json()["document_id"]
    assert (
        await w_client.post(
            f"/api/v1/retention/documents/{s1_id}/legal-hold",
            json={"hold": True, "reason": "Hold selfie 1 only"},
            headers=w_admin_hdr,
        )
    ).status_code == 200

    mix_w = await w_client.post(f"/api/v1/cases/{c_mix}/biometric-consent/withdraw", headers=inv_hdr)
    assert mix_w.status_code == 200
    mb = mix_w.json()
    assert mb["biometric_erasure_status"] == "SUSPENDED_LEGAL_HOLD"
    assert mb["legal_hold_scope"] == "DOCUMENT"
    assert mb["disposal_summary"]["selfie_documents_erased"] == 1
    assert mb["disposal_summary"]["selfie_documents_held"] == 1
    w_db.expire_all()
    assert (await w_db.execute(select(Document.is_deleted).where(Document.document_id == s1_id))).scalar() is False
    assert (await w_db.execute(select(Document.is_deleted).where(Document.document_id == s2_id))).scalar() is True


@pytest.mark.asyncio
async def test_partial_deletion_failure_returns_207_and_recovers_on_retry(
    w_client, w_admin_hdr, w_db, monkeypatch
):
    _, inv_hdr, _, _ = await _create_user(w_client, w_admin_hdr, role="INVESTIGATOR", tag="part")

    c_part = (
        await w_client.post(
            "/api/v1/cases",
            json={"title": "Partial Delete Failure Test", "biometric_consent_granted": True},
            headers=inv_hdr,
        )
    ).json()["case_id"]
    s_fail = (
        await w_client.post(
            "/api/v1/documents/upload",
            data={"case_id": c_part, "doc_type": "LIVE_SELFIE"},
            files={"file": ("fail_selfie.png", io.BytesIO(_make_selfie_png(8)), "image/png")},
            headers=inv_hdr,
        )
    ).json()["document_id"]
    s_ok = (
        await w_client.post(
            "/api/v1/documents/upload",
            data={"case_id": c_part, "doc_type": "LIVE_SELFIE"},
            files={"file": ("ok_selfie.png", io.BytesIO(_make_selfie_png(9)), "image/png")},
            headers=inv_hdr,
        )
    ).json()["document_id"]

    w_db.expire_all()
    fail_row = (await w_db.execute(select(Document).where(Document.document_id == s_fail))).scalars().first()
    fail_path = fail_row.storage_path

    real_verify_del = storage_service.verify_and_secure_delete

    def _flaky_delete(filepath, passes=None):
        if filepath == fail_path:
            return {
                "status": "FAILED",
                "verified_absent": False,
                "deleted": False,
                "error": "OSError: Simulated permission lock on disk",
            }
        return real_verify_del(filepath, passes=passes)

    monkeypatch.setattr(storage_service, "verify_and_secure_delete", _flaky_delete)

    part_res = await w_client.post(f"/api/v1/cases/{c_part}/biometric-consent/withdraw", headers=inv_hdr)
    assert part_res.status_code == 207
    pb = part_res.json()
    assert pb["biometric_consent_status"] == "WITHDRAWN"
    assert pb["biometric_consent_granted"] is False
    assert pb["biometric_consent_version"] == 2
    assert pb["biometric_erasure_status"] == BiometricErasureStatus.PARTIAL_FAILURE.value
    assert pb["disposal_summary"]["selfie_documents_erased"] == 1
    assert pb["disposal_summary"]["selfie_documents_failed"] == 1
    assert len(pb["disposal_summary"]["failed_artifacts"]) == 1
    assert pb["disposal_summary"]["failed_artifacts"][0]["artifact_id"] == s_fail

    # Consent stays WITHDRAWN and failed file/DB pointer stay intact for retry
    w_db.expire_all()
    fail_after = (await w_db.execute(select(Document).where(Document.document_id == s_fail))).scalars().first()
    ok_after = (await w_db.execute(select(Document).where(Document.document_id == s_ok))).scalars().first()
    assert fail_after.is_deleted is False
    assert fail_after.storage_path == fail_path
    assert os.path.exists(fail_path)
    assert ok_after.is_deleted is True

    # Restore normal deletion & retry withdrawal -> completes erasure cleanly without incrementing version
    monkeypatch.setattr(storage_service, "verify_and_secure_delete", real_verify_del)
    retry_res = await w_client.post(f"/api/v1/cases/{c_part}/biometric-consent/withdraw", headers=inv_hdr)
    assert retry_res.status_code == 200
    rb = retry_res.json()
    assert rb["idempotent_replay"] is True
    assert rb["biometric_consent_version"] == 2
    assert rb["biometric_erasure_status"] == "ERASED"
    assert rb["disposal_summary"]["selfie_documents_erased"] == 1
    assert rb["disposal_summary"]["selfie_documents_failed"] == 0
    assert not os.path.exists(fail_path)

    # Also test partial failure during ReportArtifact invalidation -> 207, stays blocked on download, retry clears
    _stub_biometric_pipeline(monkeypatch, similarity=77.0, match_status="MATCH")
    c_rep_fail = (
        await w_client.post(
            "/api/v1/cases",
            json={"title": "Report Partial Failure", "biometric_consent_granted": True},
            headers=inv_hdr,
        )
    ).json()["case_id"]
    await w_client.post(
        "/api/v1/documents/upload",
        data={"case_id": c_rep_fail, "doc_type": "PRIMARY_IDENTITY"},
        files={"file": ("id_rep.png", io.BytesIO(_make_id_png()), "image/png")},
        headers=inv_hdr,
    )
    await w_client.post(
        "/api/v1/documents/upload",
        data={"case_id": c_rep_fail, "doc_type": "LIVE_SELFIE"},
        files={"file": ("s_rep.png", io.BytesIO(_make_selfie_png(12)), "image/png")},
        headers=inv_hdr,
    )
    assert (await w_client.post(f"/api/v1/screening/process/{c_rep_fail}?require_selfie=true", headers=inv_hdr)).status_code == 200
    pre_rep = await w_client.get(f"/api/v1/reports/{c_rep_fail}/download", headers=inv_hdr)
    rep_id = pre_rep.headers["X-Report-Artifact-Id"]
    w_db.expire_all()
    rep_path = (await w_db.execute(select(ReportArtifact.file_path).where(ReportArtifact.id == rep_id))).scalar()

    def _flaky_rep_del(filepath, passes=None):
        if filepath == rep_path:
            return {"status": "FAILED", "verified_absent": False, "deleted": False, "error": "OSError: locked pdf"}
        return real_verify_del(filepath, passes=passes)

    monkeypatch.setattr(storage_service, "verify_and_secure_delete", _flaky_rep_del)
    part_rep_res = await w_client.post(f"/api/v1/cases/{c_rep_fail}/biometric-consent/withdraw", headers=inv_hdr)
    assert part_rep_res.status_code == 207
    assert part_rep_res.json()["biometric_erasure_status"] == "PARTIAL_FAILURE"
    assert part_rep_res.json()["disposal_summary"]["reports_failed"] == 1
    assert (await w_client.get(f"/api/v1/reports/artifacts/{rep_id}/download", headers=inv_hdr)).status_code == 403

    monkeypatch.setattr(storage_service, "verify_and_secure_delete", real_verify_del)
    retry_rep_res = await w_client.post(f"/api/v1/cases/{c_rep_fail}/biometric-consent/withdraw", headers=inv_hdr)
    assert retry_rep_res.status_code == 200
    assert retry_rep_res.json()["biometric_erasure_status"] == "ERASED"
    assert retry_rep_res.json()["disposal_summary"]["reports_invalidated"] == 1
    assert (await w_client.get(f"/api/v1/reports/artifacts/{rep_id}/download", headers=inv_hdr)).status_code == 410

    # AuditLog HMAC chain remains intact across all withdrawal, partial failure, hold & access events
    chain_check = await audit_service.verify_audit_chain(w_db)
    assert chain_check["valid"] is True


@pytest.mark.asyncio
async def test_rescreening_withdrawn_mixed_case_preserves_held_legal_hold_selfie(
    w_client, w_admin_hdr, w_db, monkeypatch
):
    """Fix 1 regression: re-screening a WITHDRAWN mixed case never destroys held LIVE_SELFIE evidence."""
    _, inv_hdr, _, _ = await _create_user(w_client, w_admin_hdr, role="INVESTIGATOR", tag="rescr")
    _stub_biometric_pipeline(monkeypatch, similarity=84.0, match_status="MATCH")

    cid = (
        await w_client.post(
            "/api/v1/cases",
            json={"title": "Rescreen Held Selfie Preservation", "biometric_consent_granted": True},
            headers=inv_hdr,
        )
    ).json()["case_id"]
    id_doc_id = (
        await w_client.post(
            "/api/v1/documents/upload",
            data={"case_id": cid, "doc_type": "PRIMARY_IDENTITY"},
            files={"file": ("id.png", io.BytesIO(_make_id_png()), "image/png")},
            headers=inv_hdr,
        )
    ).json()["document_id"]
    selfie_doc_id = (
        await w_client.post(
            "/api/v1/documents/upload",
            data={"case_id": cid, "doc_type": "LIVE_SELFIE"},
            files={"file": ("selfie_hold.png", io.BytesIO(_make_selfie_png(21)), "image/png")},
            headers=inv_hdr,
        )
    ).json()["document_id"]

    assert (await w_client.post(f"/api/v1/screening/process/{cid}?require_selfie=true", headers=inv_hdr)).status_code == 200

    # Place document-level legal hold on LIVE_SELFIE only, then withdraw consent
    assert (
        await w_client.post(
            f"/api/v1/retention/documents/{selfie_doc_id}/legal-hold",
            json={"hold": True, "reason": "Preserve selfie evidence during re-screening"},
            headers=w_admin_hdr,
        )
    ).status_code == 200
    w_res = await w_client.post(f"/api/v1/cases/{cid}/biometric-consent/withdraw", headers=inv_hdr)
    assert w_res.status_code == 200
    assert w_res.json()["biometric_erasure_status"] == "SUSPENDED_LEGAL_HOLD"

    w_db.expire_all()
    held_doc_before = (await w_db.execute(select(Document).where(Document.document_id == selfie_doc_id))).scalars().first()
    held_ocr_before = (await w_db.execute(select(OCRResult).where(OCRResult.document_id == selfie_doc_id))).scalars().first()
    held_for_before = (await w_db.execute(select(DocumentForensic).where(DocumentForensic.document_id == selfie_doc_id))).scalars().first()
    assert held_doc_before is not None and held_ocr_before is not None and held_for_before is not None
    orig_storage_path = held_doc_before.storage_path
    orig_derived_path = held_doc_before.derived_path
    orig_ocr_id = held_ocr_before.id
    orig_for_id = held_for_before.id
    assert orig_storage_path and os.path.exists(orig_storage_path)
    assert orig_derived_path and os.path.exists(orig_derived_path)

    # Re-screen the mixed case after withdrawal: non-biometric ID processes, held selfie stays completely untouched
    re_proc = await w_client.post(f"/api/v1/screening/process/{cid}?require_selfie=true", headers=inv_hdr)
    assert re_proc.status_code == 200
    re_json = re_proc.json()
    assert re_json["status"] == "COMPLETED"
    assert re_json["analysis"]["face_analysis"]["match_status"] == "CONSENT_WITHDRAWN"
    assert re_json["analysis"]["face_analysis"]["similarity_score"] is None
    assert re_json["analysis"]["synthetic_media_analysis"]["analysis_state"] == "CONSENT_WITHDRAWN"
    assert re_json["analysis"]["synthetic_media_analysis"]["azimuthal_variance"] is None

    # Held selfie API view remains redacted while physical files and DB records stay intact
    held_doc_view = next(d for d in re_json["documents"] if d["document_id"] == selfie_doc_id)
    assert held_doc_view["derived_path"] is None
    assert held_doc_view["ocr_result"] is None
    assert held_doc_view["forensic_result"] is None
    id_doc_view = next(d for d in re_json["documents"] if d["document_id"] == id_doc_id)
    assert id_doc_view["forensic_result"] is not None

    w_db.expire_all()
    held_doc_after = (await w_db.execute(select(Document).where(Document.document_id == selfie_doc_id))).scalars().first()
    held_ocr_after = (await w_db.execute(select(OCRResult).where(OCRResult.document_id == selfie_doc_id))).scalars().first()
    held_for_after = (await w_db.execute(select(DocumentForensic).where(DocumentForensic.document_id == selfie_doc_id))).scalars().first()
    assert held_doc_after.is_deleted is False
    assert held_doc_after.storage_path == orig_storage_path
    assert held_doc_after.derived_path == orig_derived_path
    assert os.path.exists(orig_storage_path)
    assert os.path.exists(orig_derived_path)
    assert held_ocr_after is not None and held_ocr_after.id == orig_ocr_id
    assert held_for_after is not None and held_for_after.id == orig_for_id
    assert held_for_after.ela_heatmap_path == orig_derived_path

    # Normal download remains forbidden for both investigator and admin
    assert (await w_client.get(f"/api/v1/documents/{selfie_doc_id}/file", headers=inv_hdr)).status_code == 403
    assert (await w_client.get(f"/api/v1/documents/{selfie_doc_id}/file?derived=true", headers=w_admin_hdr)).status_code == 403


@pytest.mark.asyncio
async def test_fail_closed_report_access_on_inconsistent_consent_and_missing_timestamps(
    w_client, w_admin_hdr, w_db, monkeypatch
):
    """Fix 2 regression: inconsistent consent or missing withdrawn_at fails closed on report downloads & reads."""
    _, inv_hdr, _, _ = await _create_user(w_client, w_admin_hdr, role="INVESTIGATOR", tag="fc_rep")
    _stub_biometric_pipeline(monkeypatch, similarity=89.0, match_status="MATCH")

    cid = (
        await w_client.post(
            "/api/v1/cases",
            json={"title": "Fail Closed Drift Report", "biometric_consent_granted": True},
            headers=inv_hdr,
        )
    ).json()["case_id"]
    await w_client.post(
        "/api/v1/documents/upload",
        data={"case_id": cid, "doc_type": "PRIMARY_IDENTITY"},
        files={"file": ("id.png", io.BytesIO(_make_id_png()), "image/png")},
        headers=inv_hdr,
    )
    await w_client.post(
        "/api/v1/documents/upload",
        data={"case_id": cid, "doc_type": "LIVE_SELFIE"},
        files={"file": ("s.png", io.BytesIO(_make_selfie_png(22)), "image/png")},
        headers=inv_hdr,
    )
    assert (await w_client.post(f"/api/v1/screening/process/{cid}?require_selfie=true", headers=inv_hdr)).status_code == 200
    pre_rep = await w_client.get(f"/api/v1/reports/{cid}/download", headers=inv_hdr)
    assert pre_rep.status_code == 200
    rep_id = pre_rep.headers["X-Report-Artifact-Id"]

    # Scenario 1: Direct SQL revocation drift (granted=False, status='GRANTED', withdrawn_at=None)
    await w_db.execute(
        update(ScreeningCase)
        .where(ScreeningCase.case_id == cid)
        .values(biometric_consent_granted=False, biometric_consent_status="GRANTED", biometric_consent_withdrawn_at=None)
    )
    await w_db.commit()

    assert (await w_client.get(f"/api/v1/reports/artifacts/{rep_id}/download", headers=inv_hdr)).status_code == 403
    arts_1 = (await w_client.get(f"/api/v1/reports/{cid}/artifacts", headers=inv_hdr)).json()
    assert next(a for a in arts_1 if a["id"] == rep_id)["biometric_restricted"] is True

    # Normal case read & fresh dossier must redact residual biometric CaseAnalysis fields cleanly
    case_read = (await w_client.get(f"/api/v1/cases/{cid}", headers=inv_hdr)).json()
    assert case_read["biometric_consent_status"] == "WITHDRAWN"
    assert case_read["analysis"]["face_analysis"]["similarity_score"] is None
    assert case_read["analysis"]["face_analysis"]["match_status"] == "CONSENT_WITHDRAWN"
    for chk in case_read["analysis"]["risk_breakdown"].get("evidence_checks", []):
        if chk.get("check_id") in ("face_comparison", "synthetic_media_fft"):
            assert chk["points_earned"] == 0.0

    fresh_pdf_resp = await w_client.get(f"/api/v1/reports/{cid}/download", headers=inv_hdr)
    assert fresh_pdf_resp.status_code == 200
    fresh_doc = fitz.open(stream=fresh_pdf_resp.content, filetype="pdf")
    fresh_txt = "\n".join(p.get_text("text") for p in fresh_doc)
    fresh_doc.close()
    assert "CONSENT_WITHDRAWN" in fresh_txt
    assert "89.0%" not in fresh_txt
    assert "2.345" not in fresh_txt

    # Scenario 2: status='WITHDRAWN' with missing biometric_consent_withdrawn_at (None) -> still blocked (403)
    await w_db.execute(
        update(ScreeningCase)
        .where(ScreeningCase.case_id == cid)
        .values(biometric_consent_granted=False, biometric_consent_status="WITHDRAWN", biometric_consent_withdrawn_at=None)
    )
    await w_db.commit()
    assert (await w_client.get(f"/api/v1/reports/artifacts/{rep_id}/download", headers=inv_hdr)).status_code == 403

    # Scenario 3: Contradictory granted=True + status='WITHDRAWN' fails closed even if rep_created > withdrawn_at
    await w_db.execute(
        text(
            "UPDATE cases SET biometric_consent_granted = TRUE, biometric_consent_status = 'WITHDRAWN', "
            "biometric_consent_withdrawn_at = '2000-01-01 00:00:00' WHERE case_id = :cid"
        ),
        {"cid": cid},
    )
    await w_db.commit()
    assert (await w_client.get(f"/api/v1/reports/artifacts/{rep_id}/download", headers=inv_hdr)).status_code == 403


@pytest.mark.asyncio
async def test_sqlite_concurrent_withdrawal_atomic_cas_prevents_duplicate_events(
    tmp_path, monkeypatch
):
    """Fix 3 regression: concurrent SQLite withdrawal requests transition once with zero duplicate events."""
    db_file = tmp_path / "concurrent_withdraw.db"
    conc_engine = create_async_engine(
        f"sqlite+aiosqlite:///{db_file.as_posix()}",
        echo=False,
        connect_args={"check_same_thread": False},
    )
    conc_session_local = async_sessionmaker(bind=conc_engine, class_=AsyncSession, expire_on_commit=False)

    async with conc_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    adm_email = f"conc_adm_{secrets.token_hex(4)}@example.com"
    adm_pw = f"CAdm!{secrets.token_hex(8)}9A"
    async with conc_session_local() as seed:
        seed.add(
            User(
                name="Concurrent Admin",
                email=adm_email,
                role=UserRole.ADMINISTRATOR.value,
                password_hash=get_password_hash(adm_pw),
                is_active=True,
            )
        )
        await seed.commit()

    prev_override = fastapi_app.dependency_overrides.get(get_db)

    async def _conc_db():
        async with conc_session_local() as session:
            try:
                yield session
                await session.commit()
            except Exception:
                await session.rollback()
                raise

    fastapi_app.dependency_overrides[get_db] = _conc_db
    try:
        async with AsyncClient(transport=ASGITransport(app=fastapi_app), base_url="http://testserver") as client:
            login = await client.post("/api/v1/auth/login", json={"email": adm_email, "password": adm_pw})
            assert login.status_code == 200
            hdr = {"Authorization": f"Bearer {login.json()['access_token']}"}

            case_res = await client.post(
                "/api/v1/cases",
                json={"title": "Concurrent CAS Race Case", "biometric_consent_granted": True},
                headers=hdr,
            )
            assert case_res.status_code == 200
            cid = case_res.json()["case_id"]

            selfie_res = await client.post(
                "/api/v1/documents/upload",
                data={"case_id": cid, "doc_type": "LIVE_SELFIE"},
                files={"file": ("race_selfie.png", io.BytesIO(_make_selfie_png(30)), "image/png")},
                headers=hdr,
            )
            assert selfie_res.status_code == 200

            async def _do_withdraw():
                async with AsyncClient(transport=ASGITransport(app=fastapi_app), base_url="http://testserver") as rc:
                    return await rc.post(
                        f"/api/v1/cases/{cid}/biometric-consent/withdraw",
                        json={"reason": "Concurrent withdrawal race check"},
                        headers=hdr,
                    )

            r1, r2 = await asyncio.gather(_do_withdraw(), _do_withdraw())
            assert r1.status_code == 200 and r2.status_code == 200
            b1, b2 = r1.json(), r2.json()
            assert b1["biometric_consent_status"] == "WITHDRAWN"
            assert b2["biometric_consent_status"] == "WITHDRAWN"
            assert b1["biometric_consent_version"] == 2
            assert b2["biometric_consent_version"] == 2
            assert sorted([b1["idempotent_replay"], b2["idempotent_replay"]]) == [False, True]

        async with conc_session_local() as check_sess:
            events = (
                await check_sess.execute(
                    select(BiometricConsentEvent)
                    .where(BiometricConsentEvent.case_id == cid)
                    .order_by(BiometricConsentEvent.consent_version.asc(), BiometricConsentEvent.created_at.asc())
                )
            ).scalars().all()
            assert [e.action for e in events] == ["GRANTED", "WITHDRAWN"]
            assert [e.consent_version for e in events] == [1, 2]
            selfie_row = (
                await check_sess.execute(select(Document).where(Document.case_id == cid))
            ).scalars().first()
            assert selfie_row is not None and selfie_row.is_deleted is True
    finally:
        if prev_override is not None:
            fastapi_app.dependency_overrides[get_db] = prev_override
        else:
            fastapi_app.dependency_overrides.pop(get_db, None)
        async with conc_engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
        await conc_engine.dispose()


@pytest.mark.asyncio
async def test_withdrawal_fails_closed_when_case_vanishes_after_commit(w_client, w_admin_hdr, w_db, monkeypatch):
    """Post-commit reload returning None must raise an explicit HTTP 404, never AssertionError/TypeError."""
    from fastapi import HTTPException
    from app.services.security.consent_service import ConsentService

    uid, _, _, _ = await _create_user(w_client, w_admin_hdr, role="INVESTIGATOR", tag="vanish")
    created = await w_client.post(
        "/api/v1/cases",
        json={"title": "Vanishing Case", "assigned_to": uid, "biometric_consent_granted": True},
        headers=w_admin_hdr,
    )
    assert created.status_code == 200
    cid = created.json()["case_id"]

    case_row = (await w_db.execute(select(ScreeningCase).where(ScreeningCase.case_id == cid))).scalars().first()
    actor_row = (await w_db.execute(select(User).where(User.id == uid))).scalars().first()
    assert case_row is not None and actor_row is not None

    real_execute = w_db.execute
    real_commit = w_db.commit
    commits = 0

    class _EmptyReload:
        def scalars(self):
            return self

        def first(self):
            return None

    async def execute_with_vanishing_reload(stmt, *args, **kwargs):
        nonlocal commits
        result = await real_execute(stmt, *args, **kwargs)
        sql = str(stmt).lower()
        if commits == 1 and sql.lstrip().startswith("select") and "from cases" in sql:
            return _EmptyReload()
        return result

    async def count_commit():
        nonlocal commits
        commits += 1
        return await real_commit()

    monkeypatch.setattr(w_db, "execute", execute_with_vanishing_reload)
    monkeypatch.setattr(w_db, "commit", count_commit)

    with pytest.raises(HTTPException) as exc:
        await ConsentService.withdraw_biometric_consent(w_db, case_id=cid, actor_user=actor_row)
    assert exc.value.status_code == 404
    assert "after consent withdrawal commit" in exc.value.detail

    # Durable revocation persisted despite the simulated reload anomaly.
    persisted = (await real_execute(select(ScreeningCase).where(ScreeningCase.case_id == cid))).scalars().first()
    assert persisted.biometric_consent_status == "WITHDRAWN"

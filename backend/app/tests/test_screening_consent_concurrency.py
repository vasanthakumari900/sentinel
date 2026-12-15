import asyncio
import io
import os
import secrets
import threading
import time
from typing import Any, Dict, Tuple

import cv2
import numpy as np
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, update
from sqlalchemy.dialects import postgresql
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.api.v1 import screening as screening_module
from app.core.config import settings
from app.core.security import get_password_hash
from app.database.base import Base
from app.database.session import get_db
from app.main import app as fastapi_app
from app.models.analysis import CaseAnalysis, DocumentForensic, OCRResult
from app.models.audit import AuditLog
from app.models.blockchain import BlockchainRecord
from app.models.case import ScreeningCase
from app.models.consent import BiometricConsentEvent, BiometricErasureStatus
from app.models.document import Document
from app.models.user import User, UserRole
from app.services.security.audit_service import audit_service
from app.services.security.consent_service import ConsentService, consent_service


def _make_id_png(doc_num: str = "SYNPT0001A", label: str = "SYNTH HOLDER") -> bytes:
    img = np.ones((260, 420, 3), dtype=np.uint8) * 242
    cv2.putText(img, "GOVERNMENT IDENTITY TEST", (18, 45), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (20, 20, 20), 2)
    cv2.putText(img, f"PAN: {doc_num}", (18, 95), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (20, 20, 20), 2)
    cv2.putText(img, f"NAME: {label}", (18, 145), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (20, 20, 20), 2)
    cv2.putText(img, "DOB: 11/05/1991", (18, 195), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (20, 20, 20), 2)
    ok, buf = cv2.imencode(".png", img)
    assert ok
    return buf.tobytes()


def _make_selfie_png(seed: int = 1) -> bytes:
    img = np.ones((300, 300, 3), dtype=np.uint8) * (195 + (seed % 35))
    cv2.circle(img, (150, 140), 70, (115, 115, 115), -1)
    cv2.circle(img, (125, 120), 8, (25, 25, 25), -1)
    cv2.circle(img, (175, 120), 8, (25, 25, 25), -1)
    cv2.ellipse(img, (150, 165), (25, 12), 0, 0, 180, (40, 40, 40), 2)
    ok, buf = cv2.imencode(".png", img)
    assert ok
    return buf.tobytes()


def _stub_biometric_pipeline(monkeypatch, *, similarity: float = 83.5, azimuth: float = 2.45):
    monkeypatch.setattr(
        screening_module.face_service,
        "compare_faces",
        lambda primary, secondary, similarity_threshold=None: {
            "face_detected_document": True,
            "document_face_count": 1,
            "document_face_boxes": [{"x": 12, "y": 18, "w": 64, "h": 64}],
            "face_detected_secondary": secondary is not None,
            "similarity_score": similarity if secondary is not None else None,
            "match_status": "MATCH" if secondary is not None else "SINGLE_FACE_ISOLATED",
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
            "azimuthal_variance": azimuth,
            "high_freq_ratio": 0.21,
            "explanation": "Uncalibrated 2D FFT spectral stub.",
            "status_text": "Uncalibrated 2D FFT Spectral Heuristic Executed",
            "model_info": "Test stub",
        },
    )


@pytest.fixture(autouse=True)
def _isolated_concurrency_storage(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "STORAGE_DIR", str(tmp_path / "evidence"))
    monkeypatch.setattr(settings, "DERIVED_DIR", str(tmp_path / "derived"))
    monkeypatch.setattr(settings, "REPORTS_DIR", str(tmp_path / "reports"))


@pytest_asyncio.fixture(scope="module")
async def conc_module_db():
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        echo=False,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    session_local = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    admin_email = f"c2c_admin_{secrets.token_hex(4)}@example.com"
    admin_pw = f"C2c!{secrets.token_hex(8)}9A"
    async with session_local() as seed:
        seed.add(
            User(
                name="Stage2C Admin",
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
async def c_db(conc_module_db):
    session_local, _, _ = conc_module_db
    async with session_local() as sess:
        yield sess


@pytest_asyncio.fixture
async def c_client(conc_module_db):
    async with AsyncClient(transport=ASGITransport(app=fastapi_app), base_url="http://testserver") as c:
        yield c


@pytest_asyncio.fixture
async def c_admin_hdr(c_client, conc_module_db):
    _, email, pw = conc_module_db
    res = await c_client.post("/api/v1/auth/login", json={"email": email, "password": pw})
    assert res.status_code == 200
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


async def _create_inv(client, admin_hdr, tag: str) -> Dict[str, str]:
    email = f"c2c_{tag}_{secrets.token_hex(4)}@example.com"
    pw = f"Inv!{secrets.token_hex(8)}9A"
    reg = await client.post(
        "/api/v1/auth/register",
        json={"name": f"Inv {tag}", "email": email, "password": pw, "role": "INVESTIGATOR"},
        headers=admin_hdr,
    )
    assert reg.status_code == 200
    login = await client.post("/api/v1/auth/login", json={"email": email, "password": pw})
    assert login.status_code == 200
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def _find_selfie_heatmaps(pipeline_out: Dict[str, Any], selfie_doc_id: str) -> list[str]:
    paths: list[str] = []
    for item in pipeline_out.get("per_doc_results") or []:
        if item.get("document_id") == selfie_doc_id or str(item.get("doc_type") or "").upper() == "LIVE_SELFIE":
            hp = (item.get("forensic_out") or {}).get("ela_heatmap_path")
            if hp:
                paths.append(str(hp))
    return paths


@pytest.mark.asyncio
async def test_consent_snapshot_immutability_and_unchanged_granted_screening_succeeds(
    c_client, c_admin_hdr, c_db, monkeypatch
):
    """ConsentSnapshot is immutable; unchanged GRANTED screening completes normally."""
    inv_hdr = await _create_inv(c_client, c_admin_hdr, "unchanged")
    _stub_biometric_pipeline(monkeypatch, similarity=84.2, azimuth=2.11)

    cid = (
        await c_client.post(
            "/api/v1/cases",
            json={"title": "Unchanged Consented Screening", "biometric_consent_granted": True},
            headers=inv_hdr,
        )
    ).json()["case_id"]
    await c_client.post(
        "/api/v1/documents/upload",
        data={"case_id": cid, "doc_type": "PRIMARY_IDENTITY"},
        files={"file": ("id.png", io.BytesIO(_make_id_png()), "image/png")},
        headers=inv_hdr,
    )
    selfie_id = (
        await c_client.post(
            "/api/v1/documents/upload",
            data={"case_id": cid, "doc_type": "LIVE_SELFIE"},
            files={"file": ("s.png", io.BytesIO(_make_selfie_png(1)), "image/png")},
            headers=inv_hdr,
        )
    ).json()["document_id"]

    c_row = (await c_db.execute(select(ScreeningCase).where(ScreeningCase.case_id == cid))).scalars().first()
    snap = consent_service.capture_consent_snapshot(c_row)
    assert snap.biometric_consent_status == "GRANTED"
    assert snap.biometric_consent_version == 1
    assert snap.biometric_processing_allowed is True
    with pytest.raises(AttributeError):
        snap.biometric_consent_version = 999  # type: ignore[misc]

    proc = await c_client.post(f"/api/v1/screening/process/{cid}?require_selfie=true", headers=inv_hdr)
    assert proc.status_code == 200
    body = proc.json()
    assert body["status"] == "COMPLETED"
    assert body["biometric_consent_status"] == "GRANTED"
    assert body["biometric_consent_version"] == 1
    assert body["analysis"]["face_analysis"]["similarity_score"] == 84.2
    assert body["analysis"]["synthetic_media_analysis"]["azimuthal_variance"] == 2.11
    s_doc = next(d for d in body["documents"] if d["document_id"] == selfie_id)
    assert s_doc["derived_path"] and os.path.exists(s_doc["derived_path"])


@pytest.mark.asyncio
async def test_withdrawal_while_screening_running_discards_biometrics_and_preserves_non_biometric(
    conc_module_db, c_client, c_admin_hdr, c_db, monkeypatch
):
    """
    Mid-pipeline consent withdrawal on a mixed case aborts with 409, deletes new selfie derived files,
    preserves non-biometric OCR/Forensic/QR/Ledger records, and never overwrites scrubbed CaseAnalysis.
    """
    session_local, _, _ = conc_module_db
    inv_hdr = await _create_inv(c_client, c_admin_hdr, "mid_withdraw")
    _stub_biometric_pipeline(monkeypatch, similarity=79.0, azimuth=1.95)

    cid = (
        await c_client.post(
            "/api/v1/cases",
            json={"title": "Mid-Run Withdraw Mixed", "biometric_consent_granted": True},
            headers=inv_hdr,
        )
    ).json()["case_id"]
    id_doc_id = (
        await c_client.post(
            "/api/v1/documents/upload",
            data={"case_id": cid, "doc_type": "PRIMARY_IDENTITY"},
            files={"file": ("id.png", io.BytesIO(_make_id_png()), "image/png")},
            headers=inv_hdr,
        )
    ).json()["document_id"]
    selfie_doc_id = (
        await c_client.post(
            "/api/v1/documents/upload",
            data={"case_id": cid, "doc_type": "LIVE_SELFIE"},
            files={"file": ("selfie.png", io.BytesIO(_make_selfie_png(2)), "image/png")},
            headers=inv_hdr,
        )
    ).json()["document_id"]

    # Baseline Run 1 establishes persisted non-biometric docs & initial biometric analysis
    r1 = await c_client.post(f"/api/v1/screening/process/{cid}?require_selfie=true", headers=inv_hdr)
    assert r1.status_code == 200
    c_db.expire_all()
    id_ocr_before = (await c_db.execute(select(OCRResult).where(OCRResult.document_id == id_doc_id))).scalars().first()
    id_for_before = (await c_db.execute(select(DocumentForensic).where(DocumentForensic.document_id == id_doc_id))).scalars().first()
    id_doc_before = (await c_db.execute(select(Document).where(Document.document_id == id_doc_id))).scalars().first()
    id_ledger_before = (
        await c_db.execute(select(BlockchainRecord).where(BlockchainRecord.document_id == id_doc_id))
    ).scalars().all()
    assert id_ocr_before is not None and id_for_before is not None and len(id_ledger_before) == 1
    orig_id_ocr_id = id_ocr_before.id
    orig_id_for_id = id_for_before.id
    orig_id_heatmap = id_doc_before.derived_path
    assert orig_id_heatmap and os.path.exists(orig_id_heatmap)

    # Switch to distinct stale Run-2 values so any overwrite is immediately detectable
    _stub_biometric_pipeline(monkeypatch, similarity=94.5, azimuth=4.88)

    loop = asyncio.get_running_loop()
    real_pipeline = screening_module._run_document_pipeline
    run2_selfie_heatmaps: list[str] = []
    withdrawn_risk_summary: Dict[str, Any] = {}

    def _racy_pipeline(*args, **kwargs):
        out = real_pipeline(*args, **kwargs)
        run2_selfie_heatmaps.extend(_find_selfie_heatmaps(out, selfie_doc_id))

        # Simulate concurrent consent withdrawal completing BEFORE worker output commits
        async def _withdraw_in_peer():
            async with AsyncClient(transport=ASGITransport(app=fastapi_app), base_url="http://testserver") as peer_client:
                return await peer_client.post(
                    f"/api/v1/cases/{cid}/biometric-consent/withdraw",
                    json={"reason": "Withdrawn during active screening"},
                    headers=inv_hdr,
                )

        fut = asyncio.run_coroutine_threadsafe(_withdraw_in_peer(), loop)
        w_resp = fut.result(timeout=15)
        assert w_resp.status_code == 200
        withdrawn_risk_summary.update(w_resp.json()["updated_case_risk"])
        return out

    monkeypatch.setattr(screening_module, "_run_document_pipeline", _racy_pipeline)

    r2 = await c_client.post(f"/api/v1/screening/process/{cid}?require_selfie=true", headers=inv_hdr)
    assert r2.status_code == 409
    assert "biometric consent" in r2.json()["detail"].lower()
    assert len(run2_selfie_heatmaps) == 1
    assert not os.path.exists(run2_selfie_heatmaps[0])

    # Scrubbed CaseAnalysis & non-biometric artifacts must stay intact without stale biometric results
    c_db.expire_all()
    case_after = (await c_db.execute(select(ScreeningCase).where(ScreeningCase.case_id == cid))).scalars().first()
    assert case_after.status == "FAILED"
    assert case_after.biometric_consent_status == "WITHDRAWN"
    assert case_after.biometric_consent_granted is False
    assert case_after.biometric_consent_version == 2
    assert case_after.biometric_erasure_status == BiometricErasureStatus.ERASED.value
    assert case_after.trust_score == withdrawn_risk_summary["trust_score"]
    assert case_after.final_risk_level == withdrawn_risk_summary["final_risk_level"]

    analysis_after = (await c_db.execute(select(CaseAnalysis).where(CaseAnalysis.case_id == cid))).scalars().first()
    assert analysis_after is not None
    assert analysis_after.trust_score == withdrawn_risk_summary["trust_score"]
    assert analysis_after.final_risk_level == withdrawn_risk_summary["final_risk_level"]
    assert len((analysis_after.qr_mrz_analysis or {}).get("per_document_qr") or []) == 1
    assert (analysis_after.cross_document_analysis or {}).get("cross_check_status") is not None
    assert analysis_after.face_analysis["match_status"] == "CONSENT_WITHDRAWN"
    assert analysis_after.face_analysis["similarity_score"] is None
    assert analysis_after.synthetic_media_analysis["analysis_state"] == "CONSENT_WITHDRAWN"
    assert analysis_after.synthetic_media_analysis["azimuthal_variance"] is None
    for chk in analysis_after.risk_breakdown.get("evidence_checks", []):
        if chk.get("check_id") in ("face_comparison", "synthetic_media_fft"):
            assert chk["points_earned"] == 0.0
            assert chk["scoring_eligible"] is False

    # Permitted non-biometric OCR/Forensic/Document/Heatmap/Ledger preserved intact
    id_doc_after = (await c_db.execute(select(Document).where(Document.document_id == id_doc_id))).scalars().first()
    id_ocr_after = (await c_db.execute(select(OCRResult).where(OCRResult.document_id == id_doc_id))).scalars().first()
    id_for_after = (await c_db.execute(select(DocumentForensic).where(DocumentForensic.document_id == id_doc_id))).scalars().first()
    id_ledger_after = (
        await c_db.execute(select(BlockchainRecord).where(BlockchainRecord.document_id == id_doc_id))
    ).scalars().all()
    assert id_doc_after.is_deleted is False
    assert os.path.exists(id_doc_after.storage_path)
    assert id_ocr_after.id == orig_id_ocr_id
    assert id_for_after.id == orig_id_for_id
    assert [r.id for r in id_ledger_after] == [r.id for r in id_ledger_before]
    assert os.path.exists(orig_id_heatmap)

    # Unheld LIVE_SELFIE stays deleted with zero stale biometric OCR/Forensic re-inserted
    selfie_after = (await c_db.execute(select(Document).where(Document.document_id == selfie_doc_id))).scalars().first()
    assert selfie_after.is_deleted is True
    assert (await c_db.execute(select(OCRResult).where(OCRResult.document_id == selfie_doc_id))).scalars().first() is None
    assert (await c_db.execute(select(DocumentForensic).where(DocumentForensic.document_id == selfie_doc_id))).scalars().first() is None

    abort_audits = (
        await c_db.execute(
            select(AuditLog).where(
                AuditLog.resource == cid,
                AuditLog.action == "BIOMETRIC_SCREENING_ABORTED_CONSENT_CHANGED",
            )
        )
    ).scalars().all()
    assert len(abort_audits) >= 1
    assert abort_audits[-1].status == "FAILURE"
    assert (await audit_service.verify_audit_chain(c_db))["valid"] is True


@pytest.mark.asyncio
async def test_consent_version_changes_while_screening_running_fails_closed(
    conc_module_db, c_client, c_admin_hdr, c_db, monkeypatch
):
    """
    If biometric_consent_version increments while status stays GRANTED during worker execution,
    post-pipeline validation discards biometric outputs, deletes new selfie heatmap, and returns 409.
    """
    session_local, _, _ = conc_module_db
    inv_hdr = await _create_inv(c_client, c_admin_hdr, "ver_bump")
    _stub_biometric_pipeline(monkeypatch, similarity=88.8, azimuth=2.77)

    cid = (
        await c_client.post(
            "/api/v1/cases",
            json={"title": "Version Bump Mid-Screening", "biometric_consent_granted": True},
            headers=inv_hdr,
        )
    ).json()["case_id"]
    selfie_doc_id = (
        await c_client.post(
            "/api/v1/documents/upload",
            data={"case_id": cid, "doc_type": "LIVE_SELFIE"},
            files={"file": ("s_ver.png", io.BytesIO(_make_selfie_png(4)), "image/png")},
            headers=inv_hdr,
        )
    ).json()["document_id"]

    loop = asyncio.get_running_loop()
    real_pipeline = screening_module._run_document_pipeline
    generated_heatmaps: list[str] = []

    def _bump_version_pipeline(*args, **kwargs):
        out = real_pipeline(*args, **kwargs)
        generated_heatmaps.extend(_find_selfie_heatmaps(out, selfie_doc_id))

        async def _bump():
            async with session_local() as s:
                await s.execute(
                    update(ScreeningCase)
                    .where(ScreeningCase.case_id == cid)
                    .values(biometric_consent_version=2)
                )
                await s.commit()

        asyncio.run_coroutine_threadsafe(_bump(), loop).result(timeout=10)
        return out

    monkeypatch.setattr(screening_module, "_run_document_pipeline", _bump_version_pipeline)

    proc = await c_client.post(f"/api/v1/screening/process/{cid}?require_selfie=true", headers=inv_hdr)
    assert proc.status_code == 409
    assert len(generated_heatmaps) == 1
    assert not os.path.exists(generated_heatmaps[0])

    c_db.expire_all()
    case_after = (await c_db.execute(select(ScreeningCase).where(ScreeningCase.case_id == cid))).scalars().first()
    assert case_after.status == "FAILED"
    assert case_after.biometric_consent_version == 2
    assert (await c_db.execute(select(CaseAnalysis).where(CaseAnalysis.case_id == cid))).scalars().first() is None
    assert (await c_db.execute(select(OCRResult).where(OCRResult.document_id == selfie_doc_id))).scalars().first() is None
    assert (await c_db.execute(select(DocumentForensic).where(DocumentForensic.document_id == selfie_doc_id))).scalars().first() is None


@pytest.mark.asyncio
async def test_pre_worker_withdrawal_aborts_before_selfie_decryption_or_pipeline(
    conc_module_db, c_client, c_admin_hdr, c_db, monkeypatch
):
    """If consent withdraws between request entry and worker launch, selfie bytes are never decrypted or processed."""
    session_local, _, _ = conc_module_db
    inv_hdr = await _create_inv(c_client, c_admin_hdr, "pre_worker")

    cid = (
        await c_client.post(
            "/api/v1/cases",
            json={"title": "Pre-Worker Drift Guard", "biometric_consent_granted": True},
            headers=inv_hdr,
        )
    ).json()["case_id"]
    await c_client.post(
        "/api/v1/documents/upload",
        data={"case_id": cid, "doc_type": "LIVE_SELFIE"},
        files={"file": ("pre_s.png", io.BytesIO(_make_selfie_png(5)), "image/png")},
        headers=inv_hdr,
    )

    pipeline_called = []
    monkeypatch.setattr(
        screening_module,
        "_run_document_pipeline",
        lambda *a, **kw: (pipeline_called.append(True), {})[1],
    )

    orig_validate = consent_service.validate_snapshot_against_case
    tripped = False

    def _withdraw_before_precheck(snapshot, current_case):
        nonlocal tripped
        if not tripped and current_case is not None and current_case.case_id == cid:
            tripped = True
            # Simulate concurrent DB transition committed right before pre-worker validation
            current_case.biometric_consent_granted = False
            current_case.biometric_consent_status = "WITHDRAWN"
            current_case.biometric_consent_version = 2
        return orig_validate(snapshot, current_case)

    monkeypatch.setattr(consent_service, "validate_snapshot_against_case", _withdraw_before_precheck)

    resp = await c_client.post(f"/api/v1/screening/process/{cid}?require_selfie=true", headers=inv_hdr)
    assert resp.status_code == 409
    assert pipeline_called == []
    c_db.expire_all()
    assert (await c_db.execute(select(ScreeningCase.status).where(ScreeningCase.case_id == cid))).scalar() == "FAILED"


@pytest.mark.asyncio
async def test_legal_hold_original_and_persisted_derived_untouched_while_new_biometric_derived_deleted(
    c_client, c_admin_hdr, c_db, monkeypatch
):
    """
    On a legal-hold case withdrawn during re-screening: Run-2 temp selfie heatmap is verified-deleted,
    while held Run-1 original selfie, Run-1 heatmap, OCRResult, DocumentForensic, and scrubbed CaseAnalysis stay untouched.
    """
    inv_hdr = await _create_inv(c_client, c_admin_hdr, "hold_race")
    _stub_biometric_pipeline(monkeypatch, similarity=81.0, azimuth=2.05)

    cid = (
        await c_client.post(
            "/api/v1/cases",
            json={"title": "Legal Hold Mid-Screening Withdraw", "biometric_consent_granted": True},
            headers=inv_hdr,
        )
    ).json()["case_id"]
    id_doc_id = (
        await c_client.post(
            "/api/v1/documents/upload",
            data={"case_id": cid, "doc_type": "PRIMARY_IDENTITY"},
            files={"file": ("id.png", io.BytesIO(_make_id_png()), "image/png")},
            headers=inv_hdr,
        )
    ).json()["document_id"]
    selfie_doc_id = (
        await c_client.post(
            "/api/v1/documents/upload",
            data={"case_id": cid, "doc_type": "LIVE_SELFIE"},
            files={"file": ("held_selfie.png", io.BytesIO(_make_selfie_png(9)), "image/png")},
            headers=inv_hdr,
        )
    ).json()["document_id"]

    # Run 1 + apply legal hold on LIVE_SELFIE
    assert (await c_client.post(f"/api/v1/screening/process/{cid}?require_selfie=true", headers=inv_hdr)).status_code == 200
    assert (
        await c_client.post(
            f"/api/v1/retention/documents/{selfie_doc_id}/legal-hold",
            json={"hold": True, "reason": "Litigation preservation #2C-99"},
            headers=c_admin_hdr,
        )
    ).status_code == 200

    c_db.expire_all()
    held_doc_r1 = (await c_db.execute(select(Document).where(Document.document_id == selfie_doc_id))).scalars().first()
    held_ocr_r1 = (await c_db.execute(select(OCRResult).where(OCRResult.document_id == selfie_doc_id))).scalars().first()
    held_for_r1 = (await c_db.execute(select(DocumentForensic).where(DocumentForensic.document_id == selfie_doc_id))).scalars().first()
    held_orig_path = held_doc_r1.storage_path
    held_r1_heatmap = held_doc_r1.derived_path
    assert held_orig_path and os.path.exists(held_orig_path)
    assert held_r1_heatmap and os.path.exists(held_r1_heatmap)

    _stub_biometric_pipeline(monkeypatch, similarity=96.0, azimuth=4.99)
    loop = asyncio.get_running_loop()
    real_pipeline = screening_module._run_document_pipeline
    run2_temp_selfie_heatmaps: list[str] = []

    def _hold_racy_pipeline(*args, **kwargs):
        out = real_pipeline(*args, **kwargs)
        run2_temp_selfie_heatmaps.extend(_find_selfie_heatmaps(out, selfie_doc_id))

        async def _withdraw_held():
            async with AsyncClient(transport=ASGITransport(app=fastapi_app), base_url="http://testserver") as peer:
                return await peer.post(f"/api/v1/cases/{cid}/biometric-consent/withdraw", headers=inv_hdr)

        res = asyncio.run_coroutine_threadsafe(_withdraw_held(), loop).result(timeout=15)
        assert res.status_code == 200
        assert res.json()["biometric_erasure_status"] == "SUSPENDED_LEGAL_HOLD"
        return out

    monkeypatch.setattr(screening_module, "_run_document_pipeline", _hold_racy_pipeline)

    r2 = await c_client.post(f"/api/v1/screening/process/{cid}?require_selfie=true", headers=inv_hdr)
    assert r2.status_code == 409

    # New Run-2 biometric heatmap is distinct & deleted, while Run-1 held artifacts remain intact
    assert len(run2_temp_selfie_heatmaps) == 1
    assert run2_temp_selfie_heatmaps[0] != held_r1_heatmap
    assert not os.path.exists(run2_temp_selfie_heatmaps[0])

    c_db.expire_all()
    held_doc_after = (await c_db.execute(select(Document).where(Document.document_id == selfie_doc_id))).scalars().first()
    held_ocr_after = (await c_db.execute(select(OCRResult).where(OCRResult.document_id == selfie_doc_id))).scalars().first()
    held_for_after = (await c_db.execute(select(DocumentForensic).where(DocumentForensic.document_id == selfie_doc_id))).scalars().first()
    assert held_doc_after.is_deleted is False
    assert held_doc_after.storage_path == held_orig_path
    assert held_doc_after.derived_path == held_r1_heatmap
    assert os.path.exists(held_orig_path)
    assert os.path.exists(held_r1_heatmap)
    assert held_ocr_after.id == held_ocr_r1.id
    assert held_for_after.id == held_for_r1.id
    assert held_for_after.ela_heatmap_path == held_r1_heatmap

    # CaseAnalysis remains scrubbed (no Run-2 stale 96.0/4.99 telemetry)
    an_after = (await c_db.execute(select(CaseAnalysis).where(CaseAnalysis.case_id == cid))).scalars().first()
    assert an_after.face_analysis["match_status"] == "CONSENT_WITHDRAWN"
    assert an_after.face_analysis["similarity_score"] is None
    assert an_after.synthetic_media_analysis["azimuthal_variance"] is None
    # Non-biometric document still intact
    assert (await c_db.execute(select(Document.is_deleted).where(Document.document_id == id_doc_id))).scalar() is False


@pytest.mark.asyncio
async def test_sqlite_true_concurrent_screening_and_withdrawal_both_interleavings(
    tmp_path, monkeypatch
):
    """
    True file-backed SQLite concurrency without StaticPool testing BOTH interleavings of
    POST /screening/process/{cid} vs POST /cases/{cid}/biometric-consent/withdraw.
    """
    db_file = tmp_path / "stage2c_concurrent.db"
    conc_engine = create_async_engine(
        f"sqlite+aiosqlite:///{db_file.as_posix()}",
        echo=False,
        connect_args={"check_same_thread": False},
    )
    conc_session_local = async_sessionmaker(bind=conc_engine, class_=AsyncSession, expire_on_commit=False)
    async with conc_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    adm_email = f"s2c_adm_{secrets.token_hex(4)}@example.com"
    adm_pw = f"S2c!{secrets.token_hex(8)}9A"
    async with conc_session_local() as seed:
        seed.add(
            User(
                name="SQLite Conc Admin",
                email=adm_email,
                role=UserRole.ADMINISTRATOR.value,
                password_hash=get_password_hash(adm_pw),
                is_active=True,
            )
        )
        await seed.commit()

    prev_override = fastapi_app.dependency_overrides.get(get_db)

    async def _conc_db():
        async with conc_session_local() as sess:
            try:
                yield sess
                await sess.commit()
            except Exception:
                await sess.rollback()
                raise

    fastapi_app.dependency_overrides[get_db] = _conc_db
    real_pipeline = screening_module._run_document_pipeline
    try:
        _stub_biometric_pipeline(monkeypatch, similarity=87.3, azimuth=2.34)
        async with AsyncClient(transport=ASGITransport(app=fastapi_app), base_url="http://testserver") as client:
            login = await client.post("/api/v1/auth/login", json={"email": adm_email, "password": adm_pw})
            assert login.status_code == 200
            hdr = {"Authorization": f"Bearer {login.json()['access_token']}"}

            # Interleaving A: withdraw finishes WHILE screening worker thread is mid-execution -> screening returns 409
            cid_a = (
                await client.post(
                    "/api/v1/cases",
                    json={"title": "SQLite Conc Interleaving A", "biometric_consent_granted": True},
                    headers=hdr,
                )
            ).json()["case_id"]
            id_a = (
                await client.post(
                    "/api/v1/documents/upload",
                    data={"case_id": cid_a, "doc_type": "PRIMARY_IDENTITY"},
                    files={"file": ("id_a.png", io.BytesIO(_make_id_png()), "image/png")},
                    headers=hdr,
                )
            ).json()["document_id"]
            selfie_a = (
                await client.post(
                    "/api/v1/documents/upload",
                    data={"case_id": cid_a, "doc_type": "LIVE_SELFIE"},
                    files={"file": ("s_a.png", io.BytesIO(_make_selfie_png(12)), "image/png")},
                    headers=hdr,
                )
            ).json()["document_id"]

            worker_entered = threading.Event()
            withdraw_finished = threading.Event()
            heatmaps_a: list[str] = []

            def _sync_pipeline_a(*args, **kwargs):
                out = real_pipeline(*args, **kwargs)
                heatmaps_a.extend(_find_selfie_heatmaps(out, selfie_a))
                worker_entered.set()
                assert withdraw_finished.wait(timeout=15)
                return out

            monkeypatch.setattr(screening_module, "_run_document_pipeline", _sync_pipeline_a)

            async def _screen_a():
                async with AsyncClient(transport=ASGITransport(app=fastapi_app), base_url="http://testserver") as sc:
                    return await sc.post(f"/api/v1/screening/process/{cid_a}?require_selfie=true", headers=hdr)

            async def _withdraw_a():
                deadline = time.monotonic() + 15.0
                while not worker_entered.is_set():
                    assert time.monotonic() < deadline, "Timed out waiting for screening worker entry"
                    await asyncio.sleep(0.01)
                async with AsyncClient(transport=ASGITransport(app=fastapi_app), base_url="http://testserver") as wc:
                    res = await wc.post(f"/api/v1/cases/{cid_a}/biometric-consent/withdraw", headers=hdr)
                withdraw_finished.set()
                return res

            resp_sa, resp_wa = await asyncio.gather(_screen_a(), _withdraw_a())
            assert resp_wa.status_code == 200
            assert resp_wa.json()["biometric_consent_status"] == "WITHDRAWN"
            assert resp_wa.json()["biometric_consent_version"] == 2
            assert resp_sa.status_code == 409
            assert len(heatmaps_a) == 1
            assert not os.path.exists(heatmaps_a[0])

            # Interleaving B: screening finishes post-pipeline commit BEFORE withdraw runs immediately after -> final state still erased
            monkeypatch.setattr(screening_module, "_run_document_pipeline", real_pipeline)
            cid_b = (
                await client.post(
                    "/api/v1/cases",
                    json={"title": "SQLite Conc Interleaving B", "biometric_consent_granted": True},
                    headers=hdr,
                )
            ).json()["case_id"]
            id_b = (
                await client.post(
                    "/api/v1/documents/upload",
                    data={"case_id": cid_b, "doc_type": "PRIMARY_IDENTITY"},
                    files={"file": ("id_b.png", io.BytesIO(_make_id_png()), "image/png")},
                    headers=hdr,
                )
            ).json()["document_id"]
            selfie_b = (
                await client.post(
                    "/api/v1/documents/upload",
                    data={"case_id": cid_b, "doc_type": "LIVE_SELFIE"},
                    files={"file": ("s_b.png", io.BytesIO(_make_selfie_png(14)), "image/png")},
                    headers=hdr,
                )
            ).json()["document_id"]

            screen_done = asyncio.Event()

            async def _screen_b():
                async with AsyncClient(transport=ASGITransport(app=fastapi_app), base_url="http://testserver") as sc:
                    res = await sc.post(f"/api/v1/screening/process/{cid_b}?require_selfie=true", headers=hdr)
                screen_done.set()
                return res

            async def _withdraw_b():
                await screen_done.wait()
                async with AsyncClient(transport=ASGITransport(app=fastapi_app), base_url="http://testserver") as wc:
                    return await wc.post(f"/api/v1/cases/{cid_b}/biometric-consent/withdraw", headers=hdr)

            resp_sb, resp_wb = await asyncio.gather(_screen_b(), _withdraw_b())
            assert resp_sb.status_code == 200
            assert resp_wb.status_code == 200

            async with conc_session_local() as chk:
                for cid_chk, id_chk, s_chk in ((cid_a, id_a, selfie_a), (cid_b, id_b, selfie_b)):
                    c_row = (await chk.execute(select(ScreeningCase).where(ScreeningCase.case_id == cid_chk))).scalars().first()
                    assert c_row.biometric_consent_status == "WITHDRAWN"
                    assert c_row.biometric_consent_version == 2
                    assert c_row.biometric_consent_granted is False
                    s_row = (await chk.execute(select(Document).where(Document.document_id == s_chk))).scalars().first()
                    assert s_row.is_deleted is True
                    id_row = (await chk.execute(select(Document).where(Document.document_id == id_chk))).scalars().first()
                    assert id_row.is_deleted is False
                    assert os.path.exists(id_row.storage_path)
                    evts = (
                        await chk.execute(
                            select(BiometricConsentEvent)
                            .where(BiometricConsentEvent.case_id == cid_chk)
                            .order_by(BiometricConsentEvent.consent_version.asc())
                        )
                    ).scalars().all()
                    assert [e.action for e in evts] == ["GRANTED", "WITHDRAWN"]
                    an_row = (await chk.execute(select(CaseAnalysis).where(CaseAnalysis.case_id == cid_chk))).scalars().first()
                    if an_row is not None:
                        assert an_row.face_analysis["match_status"] == "CONSENT_WITHDRAWN"
                        assert an_row.face_analysis["similarity_score"] is None
                        assert an_row.synthetic_media_analysis["azimuthal_variance"] is None
                assert (await audit_service.verify_audit_chain(chk))["valid"] is True
    finally:
        monkeypatch.setattr(screening_module, "_run_document_pipeline", real_pipeline)
        if prev_override is not None:
            fastapi_app.dependency_overrides[get_db] = prev_override
        else:
            fastapi_app.dependency_overrides.pop(get_db, None)
        async with conc_engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
        await conc_engine.dispose()


@pytest.mark.asyncio
async def test_postgresql_row_locking_sql_compilation_and_dialect_validation_path(
    c_client, c_admin_hdr, c_db, monkeypatch
):
    """
    Verify PostgreSQL `FOR UPDATE` row-locking SQL generation (compile check, not live Postgres server)
    and verify the `dialect_name != 'sqlite'` post-pipeline lock branch fails closed on concurrent withdrawal.
    """
    pg_stmt = consent_service.build_case_lock_query("CAS-PG-LOCK-1", "postgresql")
    pg_sql = str(pg_stmt.compile(dialect=postgresql.dialect()))
    assert "FOR UPDATE" in pg_sql.upper()

    sqlite_stmt = consent_service.build_case_lock_query("CAS-PG-LOCK-1", "sqlite")
    assert "FOR UPDATE" not in str(sqlite_stmt).upper()

    inv_hdr = await _create_inv(c_client, c_admin_hdr, "pg_branch")
    _stub_biometric_pipeline(monkeypatch, similarity=85.0, azimuth=2.22)

    cid = (
        await c_client.post(
            "/api/v1/cases",
            json={"title": "Postgres Lock Branch Test", "biometric_consent_granted": True},
            headers=inv_hdr,
        )
    ).json()["case_id"]
    selfie_id = (
        await c_client.post(
            "/api/v1/documents/upload",
            data={"case_id": cid, "doc_type": "LIVE_SELFIE"},
            files={"file": ("pg_s.png", io.BytesIO(_make_selfie_png(19)), "image/png")},
            headers=inv_hdr,
        )
    ).json()["document_id"]

    observed_lock_sql: list[Tuple[str, str]] = []
    orig_build = ConsentService.build_case_lock_query

    @staticmethod
    def _recording_build(target_cid, dialect_name):
        built_stmt = orig_build(target_cid, dialect_name)
        compiled_pg = str(built_stmt.compile(dialect=postgresql.dialect())).upper()
        observed_lock_sql.append((dialect_name, compiled_pg))
        # Return SQLite-executable query on local SQLite test connection while exercising PostgreSQL branch flow
        return select(ScreeningCase).where(ScreeningCase.case_id == target_cid)

    orig_lock = ConsentService.lock_and_validate_screening_consent
    loop = asyncio.get_running_loop()
    real_pipeline = screening_module._run_document_pipeline
    pg_heatmaps: list[str] = []

    def _withdraw_in_pg_flow(*args, **kwargs):
        out = real_pipeline(*args, **kwargs)
        pg_heatmaps.extend(_find_selfie_heatmaps(out, selfie_id))

        async def _w():
            async with AsyncClient(transport=ASGITransport(app=fastapi_app), base_url="http://testserver") as peer:
                return await peer.post(f"/api/v1/cases/{cid}/biometric-consent/withdraw", headers=inv_hdr)

        assert asyncio.run_coroutine_threadsafe(_w(), loop).result(timeout=15).status_code == 200
        return out

    pg_ok_cid = (
        await c_client.post(
            "/api/v1/cases",
            json={"title": "Postgres Lock Success Test", "biometric_consent_granted": True},
            headers=inv_hdr,
        )
    ).json()["case_id"]
    await c_client.post(
        "/api/v1/documents/upload",
        data={"case_id": pg_ok_cid, "doc_type": "LIVE_SELFIE"},
        files={"file": ("pg_ok.png", io.BytesIO(_make_selfie_png(20)), "image/png")},
        headers=inv_hdr,
    )

    async def _pg_dialect_lock(db, *, case_id: str, snapshot, **kwargs):
        bind = db.bind if db.bind is not None else db.get_bind()
        with monkeypatch.context() as mp_inner:
            mp_inner.setattr(bind.dialect, "name", "postgresql")
            return await orig_lock(db, case_id=case_id, snapshot=snapshot, **kwargs)

    with monkeypatch.context() as mp:
        mp.setattr(ConsentService, "build_case_lock_query", _recording_build)
        mp.setattr(consent_service, "lock_and_validate_screening_consent", _pg_dialect_lock)

        ok_res = await c_client.post(f"/api/v1/screening/process/{pg_ok_cid}?require_selfie=true", headers=inv_hdr)
        assert ok_res.status_code == 200
        assert ok_res.json()["status"] == "COMPLETED"
        assert len(observed_lock_sql) == 1
        assert observed_lock_sql[0][0] == "postgresql"
        assert "FOR UPDATE" in observed_lock_sql[0][1]

        # Now exercise concurrent withdrawal during PostgreSQL dialect lock branch -> fails closed 409
        mp.setattr(screening_module, "_run_document_pipeline", _withdraw_in_pg_flow)
        res = await c_client.post(f"/api/v1/screening/process/{cid}?require_selfie=true", headers=inv_hdr)
        assert res.status_code == 409
        assert len(observed_lock_sql) == 2
        assert observed_lock_sql[1][0] == "postgresql"
        assert "FOR UPDATE" in observed_lock_sql[1][1]
        assert len(pg_heatmaps) == 1
        assert not os.path.exists(pg_heatmaps[0])

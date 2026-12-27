"""Phase D.2, D.3, and D.4 tests: PDF parity, listing/analytics, multi-page PDFs, stage telemetry, and ICAO PA seam."""
import hashlib
import io
import os
import sys

import cv2
import numpy as np
import pymupdf
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from pypdf import PdfReader
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from app.core.config import settings  # noqa: E402
from app.core.security import create_access_token, get_password_hash  # noqa: E402
from app.database.base import Base  # noqa: E402
from app.database.session import get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.models.user import User, UserRole  # noqa: E402
from app.services.ai.document_classifier import document_classifier  # noqa: E402
from app.services.ai.document_preprocessor import preprocessor  # noqa: E402
from app.services.ai.ocr_service import ocr_service  # noqa: E402
from app.services.reports.pdf_generator import pdf_generator  # noqa: E402
from app.services.security.icao_trust_loader import (  # noqa: E402
    STATUS_CSCA_NOT_CONFIGURED,
    get_capability_readiness_report,
    load_configured_icao_verifier,
)


def _make_text_pdf(page_texts):
    doc = pymupdf.open()
    for txt in page_texts:
        p = doc.new_page(width=612, height=792)
        if txt:
            p.insert_text((72, 100), txt, fontsize=12)
    out = doc.tobytes()
    doc.close()
    return out


def _make_mixed_pdf():
    doc = pymupdf.open()
    p1 = doc.new_page(width=612, height=792)
    p1.insert_text((72, 100), "INCOME TAX DEPARTMENT\nPERMANENT ACCOUNT NUMBER\nABCDE1234F\nName: AARAV KUMAR", fontsize=12)
    p2 = doc.new_page(width=612, height=792)
    img = np.full((300, 600, 3), 245, dtype=np.uint8)
    cv2.putText(img, "PAGE TWO SCANNED", (60, 150), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (15, 15, 15), 2)
    ok, png_buf = cv2.imencode(".png", img)
    assert ok
    p2.insert_image(pymupdf.Rect(50, 50, 550, 300), stream=png_buf.tobytes())
    out = doc.tobytes()
    doc.close()
    return out


def _make_scanned_pdf():
    doc = pymupdf.open()
    for idx in (1, 2):
        p = doc.new_page(width=612, height=792)
        img = np.full((300, 600, 3), 245, dtype=np.uint8)
        cv2.putText(img, f"SCANNED PAGE {idx}", (60, 150), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (15, 15, 15), 2)
        ok, png_buf = cv2.imencode(".png", img)
        assert ok
        p.insert_image(pymupdf.Rect(50, 50, 550, 300), stream=png_buf.tobytes())
    out = doc.tobytes()
    doc.close()
    return out


def _make_encrypted_pdf():
    doc = pymupdf.open()
    p = doc.new_page()
    p.insert_text((72, 100), "Secret")
    out = doc.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="u123", owner_pw="o456")
    doc.close()
    return out


def _extract_pdf_text(pdf_bytes: bytes) -> str:
    reader = PdfReader(io.BytesIO(pdf_bytes))
    raw = "\n".join(p.extract_text() or "" for p in reader.pages)
    return " ".join(raw.split())


# ---------------------------------------------------------------------------
# D.2 — PDF Report Parity & Consent/Legacy Safeguards
# ---------------------------------------------------------------------------

def test_pdf_includes_phase_b_phase_c_disclaimers_and_legacy_fallback():
    base_case = {"status": "COMPLETED", "title": "D2 Report Test"}
    base_docs = [{"original_filename": "pan.png", "doc_type": "TAX_IDENTITY_PAN", "file_size": 1024, "sha256_hash": "a" * 64}]
    base_analysis = {"trust_score": 30.0, "final_risk_level": "REQUIRES_REVIEW", "risk_breakdown": {}}

    # Legacy case without Phase B or C
    legacy_pdf = pdf_generator.build_report_bytes("CAS-LEGACY", base_case, base_docs, base_analysis, [])
    legacy_txt = _extract_pdf_text(legacy_pdf)
    assert "LEGACY" in legacy_txt
    assert "NO ASSESSMENT AVAILABLE" in legacy_txt

    # Full Phase B (human adjudication) + Phase C (authoritative failure) PDF
    decision = {
        "decision": "FAIL",
        "decision_code": "DEC_HUMAN_ADJUDICATION_FAIL_APPROVED",
        "decision_type": "HUMAN_ADJUDICATION",
        "version_number": 2,
        "policy_version": "sentinel-decision-v1.0",
        "human_generated": True,
        "is_cryptographic_verification": True,  # must be forced FALSE!
        "approval_status": "APPROVED",
        "decided_by_name": "Admin One",
        "decided_by_role": "ADMINISTRATOR",
        "second_reviewer_name": "Admin Two",
        "second_reviewer_role": "ADMINISTRATOR",
        "evidence_refs": ["EXT:seal-check"],
        "decision_reason": "Manual verification found invalid seal for 1234 5678 9012.",
        "decision_timestamp": "2026-12-27T10:00:00+00:00",
    }
    assessment = {
        "version_number": 1,
        "trust_score": 18.0,
        "score_interpretation": "INSUFFICIENT_EVIDENCE",
        "evidence_completeness": 50.0,
        "verification_coverage": 25.0,
        "confidence_indicator": "HIGH",
        "authenticity_verified": False,
        "policy_version": "sentinel-trust-v1.0",
        "engine_version": "evidence-trust-engine-1.0.0",
        "coverage_summary": {"missing_categories": ["EXTERNAL_VERIFICATION"], "authoritative_failure_detected": True},
        "category_scores": {
            "CRYPTOGRAPHIC_VERIFICATION": {
                "label": "Cryptographic Verification",
                "weight": 0.25,
                "provisional_weight": True,
                "status": "FAILED",
                "points_earned": 0.0,
                "max_points": 25.0,
                "what_remains_unverified": "Invalid signature.",
            }
        },
        "limitations": ["No external government API."],
    }
    full_pdf = pdf_generator.build_report_bytes(
        "CAS-D2FULL",
        base_case,
        base_docs,
        base_analysis,
        [],
        phase_b_decision=decision,
        phase_b_history=[decision, {**decision, "version_number": 1, "human_generated": False, "decision_type": "AUTOMATED", "decision": "REVIEW"}],
        phase_c_assessment=assessment,
    )
    txt = _extract_pdf_text(full_pdf)
    assert "sentinel-decision-v1.0" in txt
    assert "sentinel-trust-v1.0" in txt
    assert "HUMAN-GENERATED (NOT CRYPTOGRAPHIC VERIFICATION)" in txt
    assert "is_cryptographic_verification" in txt
    assert "FALSE" in txt
    assert "confidence in authoritative failure finding, NOT document authenticity" in txt
    assert "evidence-support indicator and does not independently guarantee document authenticity or identity" in txt
    assert "Admin Two" in txt
    assert "PROV" in txt


# ---------------------------------------------------------------------------
# D.3 — Multi-page PDFs, limits, corruption, encryption, aspect_ratio hints
# ---------------------------------------------------------------------------

def test_multipage_text_scanned_mixed_truncation_encrypted_and_corrupt():
    orig_pdf = _make_text_pdf(["PAGE ONE TEXT ABCDE1234F", "PAGE TWO TEXT NAME AARAV KUMAR"])
    orig_sha = hashlib.sha256(orig_pdf).hexdigest()
    bundle = preprocessor.inspect_and_load_pdf_pages(orig_pdf, max_pages=5)
    assert bundle["total_pages"] == 2
    assert bundle["processed_pages"] == 2
    assert bundle["truncated"] is False
    ocr_res = ocr_service.extract_pdf_multipage(bundle["pages"], total_pages=2)
    assert "--- PAGE 1 ---" in ocr_res["extracted_text"]
    assert "--- PAGE 2 ---" in ocr_res["extracted_text"]
    assert len(ocr_res["pdf_pages_meta"]["pages"]) == 2
    assert hashlib.sha256(orig_pdf).hexdigest() == orig_sha

    # Truncation enforcement at max_pages=2 on a 4-page PDF
    four_page = _make_text_pdf([f"Page {i} text" for i in range(1, 5)])
    b_trunc = preprocessor.inspect_and_load_pdf_pages(four_page, max_pages=2)
    assert b_trunc["truncated"] is True
    assert b_trunc["total_pages"] == 4
    assert b_trunc["processed_pages"] == 2
    assert "MAX_PDF_PAGES=2" in b_trunc["truncation_warning"]

    # Mixed text + scanned image PDF
    mixed = _make_mixed_pdf()
    b_mix = preprocessor.inspect_and_load_pdf_pages(mixed, max_pages=5)
    assert b_mix["total_pages"] == 2
    assert b_mix["pages"][0]["native_text"]
    assert b_mix["pages"][1]["native_text"] == ""
    assert b_mix["pages"][1]["image_bgr"] is not None

    # Scanned 2-page PDF loads both page images cleanly
    scanned = _make_scanned_pdf()
    b_scan = preprocessor.inspect_and_load_pdf_pages(scanned, max_pages=5)
    assert b_scan["processed_pages"] == 2
    assert all(p["image_bgr"] is not None for p in b_scan["pages"])

    # Decompression / byte-cap PDF bomb rejection
    with pytest.raises(ValueError, match="exceeded|limit"):
        preprocessor.inspect_and_load_pdf_pages(four_page, max_pages=4, max_decompressed_bytes=1024 * 1024)

    # Encrypted PDF rejected fail-closed
    with pytest.raises(ValueError, match="encrypted|password"):
        preprocessor.inspect_and_load_pdf_pages(_make_encrypted_pdf())

    # Corrupt PDF rejected fail-closed
    with pytest.raises(ValueError):
        preprocessor.inspect_and_load_pdf_pages(b"NOT_A_PDF_PAYLOAD")


def test_aspect_ratio_hint_never_overrides_strong_classification_or_unknown():
    # Empty/generic text with ID-1 aspect ratio stays UNKNOWN
    unknown = document_classifier.classify("Hello world random receipt", {}, aspect_ratio=1.586)
    assert unknown["classification_state"] == "UNKNOWN"
    assert unknown["authenticity_verified"] is False

    # Marksheet with ID-1 aspect ratio stays NON_ID_UNSUPPORTED
    marksheet = document_classifier.classify(
        "STATEMENT OF MARKS\nBOARD OF SECONDARY EDUCATION\nCGPA 9.1",
        {},
        aspect_ratio=1.586,
    )
    assert marksheet["classification_state"] == "NON_ID_UNSUPPORTED"

    # PAN with ID-1 ratio records non-decisive layout hint without claiming authenticity
    pan = document_classifier.classify(
        "INCOME TAX DEPARTMENT\nPERMANENT ACCOUNT NUMBER\nABCDE1234F",
        {"document_number": "ABCDE1234F", "document_type_hint": "TAX_IDENTITY_PAN"},
        aspect_ratio=1.586,
    )
    assert pan["document_type"] == "TAX_IDENTITY_PAN"
    assert pan["authenticity_verified"] is False
    assert any("Layout hint" in f for f in pan["features_matched"])


# ---------------------------------------------------------------------------
# D.4 — Fail-closed ICAO trust loader & capability disclosures
# ---------------------------------------------------------------------------

def test_icao_trust_loader_defaults_fail_closed_and_hides_paths(monkeypatch):
    monkeypatch.setattr(settings, "ICAO_CSCA_DIR", None)
    monkeypatch.setattr(settings, "ICAO_MASTER_LIST_PATH", None)
    monkeypatch.setattr(settings, "ICAO_MLSC_ANCHOR_PATH", None)
    verifier, st, _msg = load_configured_icao_verifier()
    assert verifier is None
    assert st == STATUS_CSCA_NOT_CONFIGURED

    cap = get_capability_readiness_report()
    by_id = {c["id"]: c for c in cap["capabilities"]}
    assert by_id["icao_csca_certificates"]["status"] == "NOT_CONFIGURED"
    assert by_id["icao_ef_sod_verification"]["status"] == "NOT_CONFIGURED"
    assert by_id["signed_qr_verification_keys"]["status"] == "NOT_SUPPORTED"
    assert by_id["government_issuer_integrations"]["status"] == "NOT_AVAILABLE"
    assert by_id["liveness_pad_capability"]["status"] == "NOT_AVAILABLE"
    assert "C:\\" not in str(cap)

    # Empty dir stays CSCA_NOT_CONFIGURED
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        monkeypatch.setattr(settings, "ICAO_CSCA_DIR", d)
        v2, st2, _ = load_configured_icao_verifier()
        assert v2 is None
        assert st2 == STATUS_CSCA_NOT_CONFIGURED


# ---------------------------------------------------------------------------
# End-to-End API Integration: D.2 Listing/Analytics/PDF + D.3 Multi-page + Stage Polling + D.4 EF.SOD Upload
# ---------------------------------------------------------------------------

@pytest_asyncio.fixture
async def phase_d_env(tmp_path, monkeypatch):
    for name in ("storage", "derived", "reports"):
        (tmp_path / name).mkdir()
    monkeypatch.setattr(settings, "STORAGE_DIR", str(tmp_path / "storage"))
    monkeypatch.setattr(settings, "DERIVED_DIR", str(tmp_path / "derived"))
    monkeypatch.setattr(settings, "REPORTS_DIR", str(tmp_path / "reports"))
    monkeypatch.setattr(settings, "ICAO_CSCA_DIR", None)
    monkeypatch.setattr(settings, "ICAO_MASTER_LIST_PATH", None)
    monkeypatch.setattr(settings, "ICAO_MLSC_ANCHOR_PATH", None)

    db_file = tmp_path / "phase_d_api.sqlite"
    eng = create_async_engine(f"sqlite+aiosqlite:///{db_file.as_posix()}", future=True)
    sf = async_sessionmaker(eng, class_=AsyncSession, expire_on_commit=False)
    async with eng.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    users = {}
    async with sf() as db:
        for key, email, role, name in (
            ("admin", "adm-d@sentinel-demo.org", UserRole.ADMINISTRATOR.value, "Admin D"),
            ("inv", "inv-d@sentinel-demo.org", UserRole.INVESTIGATOR.value, "Inv D"),
            ("off", "off-d@sentinel-demo.org", UserRole.VERIFICATION_OFFICER.value, "Off D"),
        ):
            u = User(
                name=name,
                email=email,
                password_hash=get_password_hash("StrongPass#D2026!"),
                role=role,
                is_active=True,
                must_change_password=False,
            )
            db.add(u)
            await db.flush()
            users[key] = {"id": u.id, "token": create_access_token(subject=u.id, role=role)}
        await db.commit()

    prev_override = app.dependency_overrides.get(get_db)

    async def _override():
        async with sf() as s:
            yield s

    app.dependency_overrides[get_db] = _override
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            yield client, users
    finally:
        if prev_override is not None:
            app.dependency_overrides[get_db] = prev_override
        else:
            app.dependency_overrides.pop(get_db, None)
        await eng.dispose()


def _hdr(u):
    return {"Authorization": f"Bearer {u['token']}"}


@pytest.mark.asyncio
async def test_phase_d_api_multipage_stage_polling_ef_sod_analytics_and_pdf(phase_d_env):
    client, users = phase_d_env

    # Capability readiness requires auth & never leaks secrets
    assert (await client.get("/api/v1/settings/capabilities")).status_code == 401
    cap_resp = await client.get("/api/v1/settings/capabilities", headers=_hdr(users["inv"]))
    assert cap_resp.status_code == 200
    assert any(c["id"] == "icao_csca_certificates" for c in cap_resp.json()["capabilities"])

    # Create case and upload 2-page PDF + dummy DER EF.SOD (must fail closed to REVIEW/NOT_AVAILABLE without CSCA!)
    case_resp = await client.post("/api/v1/cases", json={"title": "Phase D API Case"}, headers=_hdr(users["inv"]))
    assert case_resp.status_code == 200
    case_id = case_resp.json()["case_id"]

    pdf_bytes = _make_text_pdf(
        ["INCOME TAX DEPARTMENT\nPERMANENT ACCOUNT NUMBER\nABCDE1234F", "Name: AARAV KUMAR\nDOB: 01/01/1995"]
    )
    up_pdf = await client.post(
        "/api/v1/documents/upload",
        files={"file": ("multipage_pan.pdf", io.BytesIO(pdf_bytes), "application/pdf")},
        data={"case_id": case_id, "doc_type": "PRIMARY_IDENTITY"},
        headers=_hdr(users["inv"]),
    )
    assert up_pdf.status_code == 200

    fake_sod = b"\x30\x20" + b"\x00" * 32
    up_sod = await client.post(
        "/api/v1/documents/upload",
        files={"file": ("ef.sod", io.BytesIO(fake_sod), "application/octet-stream")},
        data={"case_id": case_id, "doc_type": "ICAO_EF_SOD"},
        headers=_hdr(users["inv"]),
    )
    assert up_sod.status_code == 200

    # Reject non-DER EF.SOD upload
    bad_sod = await client.post(
        "/api/v1/documents/upload",
        files={"file": ("bad.sod", io.BytesIO(b"NOT_DER_AT_ALL_123456"), "application/octet-stream")},
        data={"case_id": case_id, "doc_type": "ICAO_EF_SOD"},
        headers=_hdr(users["inv"]),
    )
    assert bad_sod.status_code == 400

    # Run screening pipeline -> persists multi-page meta, stage=COMPLETED, Phase B REVIEW, Phase C NOT_AVAILABLE crypto
    scr = await client.post(f"/api/v1/screening/process/{case_id}", headers=_hdr(users["inv"]))
    assert scr.status_code == 200
    scr_body = scr.json()
    assert scr_body["screening_stage"] == "COMPLETED"

    # Polling endpoint enforces RBAC and exposes no PII
    st_ok = await client.get(f"/api/v1/screening/status/{case_id}", headers=_hdr(users["inv"]))
    assert st_ok.status_code == 200
    assert st_ok.json()["screening_stage"] == "COMPLETED"
    assert "ABCDE1234F" not in st_ok.text
    assert (await client.get(f"/api/v1/screening/status/{case_id}", headers=_hdr(users["off"]))).status_code == 403

    # Case listing includes compact latest_decision & latest_trust_assessment + decision filter
    listed = await client.get("/api/v1/cases?decision=REVIEW", headers=_hdr(users["admin"]))
    assert listed.status_code == 200
    item = next(c for c in listed.json() if c["case_id"] == case_id)
    assert item["latest_decision"]["decision"] == "REVIEW"
    assert item["latest_trust_assessment"]["policy_version"] == "sentinel-trust-v1.0"
    assert item["latest_trust_assessment"]["authenticity_verified"] is False
    # Never PASS without verified CSCA trust
    assert item["latest_decision"]["decision"] != "PASS"

    # Analytics summary includes real Phase B & Phase C counts
    an = await client.get("/api/v1/analytics/summary", headers=_hdr(users["admin"]))
    assert an.status_code == 200
    an_body = an.json()
    assert an_body["decision_distribution"]["REVIEW"] >= 1
    assert an_body["phase_c_assessed_cases"] >= 1
    assert "CRYPTOGRAPHIC_VERIFICATION" in an_body["category_availability"]

    # Downloaded PDF includes Phase B & Phase C disclosures + RBAC enforced
    pdf_resp = await client.get(f"/api/v1/reports/{case_id}/download", headers=_hdr(users["admin"]))
    assert pdf_resp.status_code == 200
    pdf_txt = _extract_pdf_text(pdf_resp.content)
    assert "sentinel-decision-v1.0" in pdf_txt
    assert "sentinel-trust-v1.0" in pdf_txt
    assert (await client.get(f"/api/v1/reports/{case_id}/download", headers=_hdr(users["off"]))).status_code == 403

    # Confirm multi-page OCR metadata captured both PDF pages
    pan_doc = next(d for d in scr_body["documents"] if d["doc_type"] != "ICAO_EF_SOD")
    pages_meta = pan_doc["ocr_result"]["processing_metadata"]["pdf_pages_meta"]
    assert pages_meta["total_pages"] == 2
    assert pages_meta["processed_pages"] == 2

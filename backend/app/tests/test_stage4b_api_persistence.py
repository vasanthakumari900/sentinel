import io
import secrets
from datetime import datetime, timezone

import cv2
import numpy as np
import pytest
from reportlab.pdfgen import canvas

from app.api.v1 import reports as reports_module
from app.api.v1 import screening as screening_module
from app.core.config import settings
from app.models.analysis import CaseAnalysis, DocumentForensic, OCRResult
from app.models.case import ScreeningCase
from app.models.document import Document
from app.schemas.analysis import FaceData, OCRData, RiskBreakdown, SyntheticMediaData
from app.schemas.case import CaseResponse
from app.services.ai.risk_engine import risk_engine


from app.tests.auth_test_helpers import login_with_email_otp

def _make_synthetic_pdf_bytes() -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    c.drawString(50, 720, "INCOME TAX DEPARTMENT PAN CARD")
    c.drawString(50, 700, "PAN: SYNP0001A")
    c.drawString(50, 680, "NAME: SYNTHETIC HOLDER")
    c.drawString(50, 660, "DOB: 11/05/1991")
    c.save()
    return buf.getvalue()


def _make_synthetic_png_bytes(w: int = 320, h: int = 240) -> bytes:
    img = np.ones((h, w, 3), dtype=np.uint8) * 235
    ok, buf = cv2.imencode(".png", img)
    assert ok
    return buf.tobytes()


@pytest.fixture(autouse=True)
def _isolate_stage4b1_storage(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "STORAGE_DIR", str(tmp_path / "evidence"))
    monkeypatch.setattr(settings, "DERIVED_DIR", str(tmp_path / "derived"))
    monkeypatch.setattr(settings, "REPORTS_DIR", str(tmp_path / "reports"))


def test_pipeline_unexecuted_analysis_uses_null_not_artificial_confidence():
    png_bytes = _make_synthetic_png_bytes()
    out_doc_only = screening_module._run_document_pipeline(
        [{"document_id": "doc-1", "doc_type": "PRIMARY_IDENTITY", "mime_type": "image/png", "file_bytes": png_bytes}],
        "CAS-4B1-DOC",
        0.60,
        18.0,
        22.0,
        "AUTO_SELECT",
        require_selfie=False,
    )
    synth_doc_only = out_doc_only["synthetic_out"]
    assert synth_doc_only["analysis_state"] == "NOT_APPLICABLE"
    assert synth_doc_only["confidence"] is None
    assert synth_doc_only["azimuthal_variance"] is None
    assert synth_doc_only["high_freq_ratio"] is None
    assert synth_doc_only["calibrated"] is False
    assert synth_doc_only["calibrated_probability"] is False
    assert synth_doc_only["onnx_inference_executed"] is False

    out_selfie_only = screening_module._run_document_pipeline(
        [{"document_id": "selfie-1", "doc_type": "LIVE_SELFIE", "mime_type": "image/png", "file_bytes": png_bytes}],
        "CAS-4B1-SELFIE",
        0.60,
        18.0,
        22.0,
        "AUTO_SELECT",
        require_selfie=True,
        biometric_consent_granted=True,
    )
    selfie_ocr = out_selfie_only["per_doc_results"][0]["ocr_out"]
    assert selfie_ocr["available"] is False
    assert selfie_ocr["engine_used"] == "SKIPPED_SELFIE"
    assert selfie_ocr["analysis_state"] == "NOT_APPLICABLE"
    assert selfie_ocr["ocr_confidence"] is None
    assert selfie_ocr["extraction_confidence"] is None
    assert selfie_ocr["confidence_type"] == "NONE"
    assert selfie_ocr["extraction_scope"] == "NOT_APPLICABLE_SELFIE_CAPTURE"
    assert selfie_ocr["calibrated_probability"] is False
    assert selfie_ocr["pdf_stream_extracted"] is False
    assert out_selfie_only["face_out"]["confidence"] is None

    # No-document fallback for compare_faces in pipeline produces null confidence
    out_empty = screening_module._run_document_pipeline(
        [],
        "CAS-4B1-EMPTY",
        0.60,
        18.0,
        22.0,
        "AUTO_SELECT",
        require_selfie=True,
    )
    assert out_empty["face_out"]["analysis_state"] == "NOT_APPLICABLE"
    assert out_empty["face_out"]["confidence"] is None
    assert out_empty["synthetic_out"]["analysis_state"] == "NOT_PRESENT"
    assert out_empty["synthetic_out"]["confidence"] is None


@pytest.mark.asyncio
async def test_stage4b1_persists_ocr_and_forensic_metadata_and_selfie_null_confidence(client, admin_headers):
    case_res = await client.post(
        "/api/v1/cases",
        json={"title": "Stage 4B1 Persistence Case", "biometric_consent_granted": True},
        headers=admin_headers,
    )
    assert case_res.status_code == 200
    case_id = case_res.json()["case_id"]

    pdf_res = await client.post(
        "/api/v1/documents/upload",
        data={"case_id": case_id, "doc_type": "PRIMARY_IDENTITY"},
        files={"file": ("synthetic_pan.pdf", io.BytesIO(_make_synthetic_pdf_bytes()), "application/pdf")},
        headers=admin_headers,
    )
    assert pdf_res.status_code == 200
    pdf_doc_id = pdf_res.json()["document_id"]

    selfie_res = await client.post(
        "/api/v1/documents/upload",
        data={"case_id": case_id, "doc_type": "LIVE_SELFIE"},
        files={"file": ("synthetic_selfie.png", io.BytesIO(_make_synthetic_png_bytes()), "image/png")},
        headers=admin_headers,
    )
    assert selfie_res.status_code == 200
    selfie_doc_id = selfie_res.json()["document_id"]

    proc = await client.post(f"/api/v1/screening/process/{case_id}?require_selfie=true", headers=admin_headers)
    assert proc.status_code == 200

    fetched = await client.get(f"/api/v1/cases/{case_id}", headers=admin_headers)
    assert fetched.status_code == 200
    payload = fetched.json()
    docs_by_id = {d["document_id"]: d for d in payload["documents"]}

    pdf_ocr = docs_by_id[pdf_doc_id]["ocr_result"]
    pdf_meta = pdf_ocr["processing_metadata"]
    assert pdf_meta["confidence_type"] == "NATIVE_PDF_STREAM_READABILITY"
    assert pdf_meta["extraction_scope"] == "TEXT_EXTRACTION_ONLY_NOT_AUTHENTICITY_PROOF"
    assert pdf_meta["calibrated_probability"] is False
    assert pdf_meta["analysis_state"] == "EXECUTED"
    assert pdf_meta["pdf_stream_extracted"] is True
    assert pdf_meta["status_note"]

    selfie_ocr = docs_by_id[selfie_doc_id]["ocr_result"]
    selfie_meta = selfie_ocr["processing_metadata"]
    assert selfie_ocr["ocr_confidence"] is None
    assert selfie_meta["engine"] == "SKIPPED_SELFIE"
    assert selfie_meta["confidence_type"] == "NONE"
    assert selfie_meta["extraction_scope"] == "NOT_APPLICABLE_SELFIE_CAPTURE"
    assert selfie_meta["calibrated_probability"] is False
    assert selfie_meta["analysis_state"] == "NOT_APPLICABLE"
    assert selfie_meta["pdf_stream_extracted"] is False
    assert selfie_meta["status_note"]

    forensic = docs_by_id[pdf_doc_id]["forensic_result"]
    artifacts = forensic["compression_artifacts"]
    assert artifacts["calibrated_probability"] is False
    assert artifacts["ela_scoring_eligible"] is True
    assert artifacts["noise_scoring_eligible"] is False
    assert artifacts["copy_move_scoring_eligible"] is False
    assert "ela" in artifacts["diagnostic_signals"]
    assert "noise_inconsistency" in artifacts["diagnostic_signals"]
    assert "copy_move_orb" in artifacts["diagnostic_signals"]


@pytest.mark.asyncio
async def test_reports_endpoint_passes_all_encrypted_analysis_sections_to_pdf_generator(
    client, admin_headers, monkeypatch
):
    case_res = await client.post(
        "/api/v1/cases",
        json={"title": "Stage 4B1 Report Payload Test", "biometric_consent_granted": True},
        headers=admin_headers,
    )
    assert case_res.status_code == 200
    case_id = case_res.json()["case_id"]

    up_res = await client.post(
        "/api/v1/documents/upload",
        data={"case_id": case_id, "doc_type": "PRIMARY_IDENTITY"},
        files={"file": ("pan.pdf", io.BytesIO(_make_synthetic_pdf_bytes()), "application/pdf")},
        headers=admin_headers,
    )
    assert up_res.status_code == 200

    proc = await client.post(f"/api/v1/screening/process/{case_id}", headers=admin_headers)
    assert proc.status_code == 200

    captured = {}
    orig_generate = reports_module.pdf_generator.generate_screening_report

    def _spy_generate(*args, **kwargs):
        captured["analysis_data"] = kwargs["analysis_data"] if "analysis_data" in kwargs else args[3]
        return orig_generate(*args, **kwargs)

    monkeypatch.setattr(reports_module.pdf_generator, "generate_screening_report", _spy_generate)

    dl = await client.get(f"/api/v1/reports/{case_id}/download", headers=admin_headers)
    assert dl.status_code == 200
    assert dl.content.startswith(b"%PDF")

    passed = captured["analysis_data"]
    assert "qr_mrz_analysis" in passed and "qr_analysis" in passed["qr_mrz_analysis"]
    assert "mrz_analysis" in passed["qr_mrz_analysis"]
    assert "per_document_qr" in passed["qr_mrz_analysis"]
    assert "face_analysis" in passed and "match_status" in passed["face_analysis"]
    assert "cross_document_analysis" in passed and "cross_check_status" in passed["cross_document_analysis"]
    assert "synthetic_media_analysis" in passed and "analysis_state" in passed["synthetic_media_analysis"]
    assert "risk_breakdown" in passed and "evidence_checks" in passed["risk_breakdown"]


@pytest.mark.asyncio
async def test_analytics_separates_inconclusive_and_pending_cases_accurately(client, admin_headers, db_session):
    inv_email = f"analytics_iso_{secrets.token_hex(4)}@sentinel.gov.in"
    inv_pw = f"Anl!{secrets.token_hex(8)}9A"
    reg = await client.post(
        "/api/v1/auth/register",
        json={"name": "Analytics Tester", "email": inv_email, "password": inv_pw, "role": "INVESTIGATOR"},
        headers=admin_headers,
    )
    assert reg.status_code == 200
    inv_id = reg.json()["id"]

    login = await login_with_email_otp(client, inv_email, inv_pw)
    assert login.status_code == 200
    inv_hdr = {"Authorization": f"Bearer {login.json()['access_token']}"}

    seed_rows = [
        ("CAS-ANL-PEND", "PENDING", "INCONCLUSIVE", None),
        ("CAS-ANL-PROC", "PROCESSING", "INCONCLUSIVE", None),
        ("CAS-ANL-FAIL", "FAILED", "INCONCLUSIVE", None),
        ("CAS-ANL-INC", "COMPLETED", "INCONCLUSIVE", 20.0),
        ("CAS-ANL-REV", "COMPLETED", "REQUIRES_REVIEW", 72.0),
        ("CAS-ANL-LOW", "COMPLETED", "LOW_RISK", 88.0),
        ("CAS-ANL-SUS", "COMPLETED", "SUSPICIOUS", 48.0),
        ("CAS-ANL-HIGH", "COMPLETED", "HIGH_FRAUD_RISK", 25.0),
    ]
    for cid, status_val, risk_val, score_val in seed_rows:
        db_session.add(
            ScreeningCase(
                case_id=cid,
                title=cid,
                created_by=inv_id,
                status=status_val,
                final_risk_level=risk_val,
                trust_score=score_val,
            )
        )
    await db_session.commit()

    res = await client.get("/api/v1/analytics/summary", headers=inv_hdr)
    assert res.status_code == 200
    summary = res.json()

    assert summary["total_cases"] == 8
    assert summary["processed_cases"] == 5
    # Unprocessed PENDING + PROCESSING only; completed INCONCLUSIVE must not appear as PENDING
    assert summary["pending_cases"] == 2
    # Completed INCONCLUSIVE only; PENDING / PROCESSING / FAILED must not appear as INCONCLUSIVE
    assert summary["inconclusive_cases"] == 1

    dist = summary["risk_distribution"]
    assert dist == {
        "LOW_RISK": 1,
        "REQUIRES_REVIEW": 1,
        "SUSPICIOUS": 1,
        "HIGH_FRAUD_RISK": 1,
        "INCONCLUSIVE": 1,
        "PENDING": 2,
    }


@pytest.mark.asyncio
async def test_historical_records_without_stage3_or_stage2_fields_serialize_and_export(
    client, admin_headers, db_session
):
    me = await client.get("/api/v1/auth/me", headers=admin_headers)
    assert me.status_code == 200
    admin_id = me.json()["id"]

    hist_cid = f"CAS-HIST-{secrets.token_hex(4).upper()}"
    hist_did = f"doc-hist-{secrets.token_hex(4)}"
    now = datetime.now(timezone.utc)

    db_session.add(
        ScreeningCase(
            case_id=hist_cid,
            title="Legacy Phase 1 Record",
            created_by=admin_id,
            status="COMPLETED",
            final_risk_level="REQUIRES_REVIEW",
            trust_score=74.0,
            created_at=now,
            updated_at=now,
        )
    )
    db_session.add(
        Document(
            document_id=hist_did,
            case_id=hist_cid,
            original_filename="legacy.png",
            mime_type="image/png",
            file_size=1234,
            sha256_hash="a" * 64,
            doc_type="PRIMARY_IDENTITY",
            processing_status="PROCESSED",
            storage_path="/tmp/legacy.enc",
        )
    )
    db_session.add(
        OCRResult(
            document_id=hist_did,
            extracted_text="LEGACY TEXT",
            structured_fields={"name": "LEGACY USER"},
            ocr_confidence=82.5,
            processing_metadata={"engine": "EASYOCR_DEEP_NEURAL", "boxes": [], "errors": []},
        )
    )
    db_session.add(
        DocumentForensic(
            document_id=hist_did,
            ela_score=4.2,
            ela_anomaly_detected="NORMAL_AUTHENTIC",
            noise_variance=1.5,
            noise_status="UNIFORM",
            copy_move_clones_found=0.0,
            compression_artifacts=None,
            suspicious_regions=None,
            blur_score=110.0,
            image_quality="GOOD",
        )
    )
    db_session.add(
        CaseAnalysis(
            case_id=hist_cid,
            face_analysis={"match_status": "SINGLE_FACE_ISOLATED", "confidence": 85.0},
            qr_mrz_analysis=None,
            cross_document_analysis=None,
            synthetic_media_analysis={"synthetic_risk": "LOW", "confidence": 80.0},
            risk_breakdown={
                "pillars": [
                    {
                        "name": "DOCUMENT_INTEGRITY",
                        "weight": 0.25,
                        "score": 90.0,
                        "status": "NORMAL",
                        "evidence": "Legacy check",
                        "confidence": 85.0,
                    }
                ],
                "final_trust_score": 74.0,
                "risk_level": "REQUIRES_REVIEW",
                "summary": "Historical record summary",
                "contributing_factors": ["Legacy item"],
            },
            trust_score=74.0,
            final_risk_level="REQUIRES_REVIEW",
        )
    )
    await db_session.commit()

    res = await client.get(f"/api/v1/cases/{hist_cid}", headers=admin_headers)
    assert res.status_code == 200
    body = res.json()
    validated = CaseResponse.model_validate(body)
    assert validated.documents[0].forensic_result.ela_anomaly_detected == "NORMAL_AUTHENTIC"
    assert validated.documents[0].forensic_result.compression_artifacts == {}
    assert validated.documents[0].ocr_result.ocr_confidence == 82.5
    assert validated.analysis.qr_mrz_analysis == {}

    rep = await client.get(f"/api/v1/reports/{hist_cid}/download", headers=admin_headers)
    assert rep.status_code == 200
    assert rep.content.startswith(b"%PDF")


def test_analysis_schemas_support_stage3_nullable_confidences_and_legacy_records():
    stage3_risk = risk_engine.calculate_trust_score(
        [{"document_id": "d1", "doc_type": "PAN", "ela_score": 3.0, "ela_anomaly_detected": "NO_ELA_ANOMALY_DETECTED", "noise_variance": 1.0, "copy_move_clones_found": 0}],
        [{"document_id": "d1", "doc_type": "TAX_IDENTITY_PAN", "ocr_confidence": 92.0, "structured_fields": {"name": "SYNTH USER", "document_number": "SYNP0001A"}}],
        {"match_status": "SINGLE_FACE_ISOLATED", "confidence": None},
        {"qr_analysis": {"consistency_status": "NOT_PRESENT"}, "mrz_analysis": {"mrz_detected": False}},
        {"cross_check_status": "SINGLE_DOCUMENT_ONLY", "discrepancies": []},
        {"synthetic_risk": "UNCONFIGURED", "analysis_state": "NOT_APPLICABLE", "confidence": None, "applicable": False},
    )
    parsed = RiskBreakdown(**stage3_risk)
    dumped = parsed.model_dump()
    assert dumped["authenticity_assurance_level"] == stage3_risk["authenticity_assurance_level"]
    assert dumped["calibrated_probability"] is False
    assert len(dumped["evidence_checks"]) == len(stage3_risk["evidence_checks"])
    assert all(p["confidence"] is None for p in dumped["pillars"])

    assert OCRData(extracted_text="", ocr_confidence=None).ocr_confidence is None
    assert FaceData(match_status="INCONCLUSIVE", confidence=None).confidence is None
    assert SyntheticMediaData(synthetic_risk="UNCONFIGURED", confidence=None).confidence is None

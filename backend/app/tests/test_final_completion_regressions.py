"""Regression tests covering confirmed P1/P2 fixes from the final completion audit."""
from datetime import datetime, timedelta, timezone
import io
import uuid

from fastapi import HTTPException
import numpy as np
from PIL import Image
import pytest
from sqlalchemy import select

from app.core.security import create_refresh_token, get_password_hash
from app.models.api_key import ApiKey
from app.models.customer_account import CustomerAccount, CustomerAccountStatus
from app.models.user import User, UserRole
from app.services.ai.cross_document_service import CrossDocumentService
from app.services.ai.evidence_trust_engine import (
    CAT_FORENSICS,
    ST_INCONCLUSIVE,
    ST_NOT_APPLICABLE,
    ST_NOT_AVAILABLE,
    ST_VERIFIED,
    evidence_trust_engine,
)
from app.services.ai.ocr_service import OCRService
from app.services.ai.qr_service import QRBarcodeService
from app.services.ai.risk_engine import risk_engine
from app.services.security.file_validator import FileValidationError, _validate_pdf_container
from app.services.security.trust_assessment_service import _scrub_biometric_if_withdrawn
from app.tests.auth_test_helpers import login_with_email_otp


def _make_png() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (80, 60), color=(40, 80, 120)).save(buf, format="PNG")
    return buf.getvalue()


def test_tesseract_preserves_line_breaks(monkeypatch):
    from app.services.ai import ocr_service as mod

    class FakeTesseract:
        class Output:
            DICT = "dict"

        @staticmethod
        def image_to_data(_img, output_type=None):
            return {
                "text": ["P<INDSMITH<<JOHN", "A1234567<9IND", "LINE", "THREE"],
                "conf": ["95", "92", "90", "88"],
                "block_num": [1, 1, 2, 2],
                "par_num": [1, 1, 1, 1],
                "line_num": [1, 2, 1, 1],
            }

    monkeypatch.setattr(mod, "_HAS_PYTESSERACT", True)
    monkeypatch.setattr(mod, "pytesseract", FakeTesseract)
    confs = []
    out = OCRService._run_tesseract(np.zeros((10, 10, 3), dtype=np.uint8), confs)
    assert out == "P<INDSMITH<<JOHN\nA1234567<9IND\nLINE THREE"
    assert len(confs) == 4


def test_cross_doc_and_qr_dob_strict_iso_dmy_matching():
    assert CrossDocumentService.compare_dobs("1995-08-15", "15/08/1995")["status"] == "MATCH"
    assert CrossDocumentService.compare_dobs("1995-08-15", "15-08-1995")["status"] == "MATCH"
    swapped = CrossDocumentService.compare_dobs("05/08/1995", "08/05/1995")
    assert swapped["status"] == "PARTIAL_MATCH"
    assert CrossDocumentService.compare_dobs("1995-08-15", "1996-08-15")["status"] == "MISMATCH"

    assert QRBarcodeService._compare_dob("1995-08-15", {"fields": {"dob": "15/08/1995"}}) == "MATCH"
    assert QRBarcodeService._compare_dob("05/08/1995", {"fields": {"dob": "08/05/1995"}}) == "INCONCLUSIVE"
    assert QRBarcodeService._compare_dob("1995-08-15", {"fields": {"dob": "15/08/1997"}}) == "MISMATCH"
    assert QRBarcodeService._compare_dob("1995-08-15", {"fields": {"yob": "1995"}}) == "MATCH"


def test_ocr_empty_field_status_reflects_analysis_state():
    svc = OCRService()
    no_text = svc._parse_structured_fields("", analysis_state="EXECUTED_NO_TEXT")
    assert no_text["field_status"]["name"] == "NOT_DETECTED"
    not_cfg = svc._parse_structured_fields("", analysis_state="NOT_CONFIGURED")
    assert not_cfg["field_status"]["dob"] == "NOT_CONFIGURED"
    err = svc._parse_structured_fields("", analysis_state="EXECUTION_ERROR")
    assert err["field_status"]["document_number"] == "OCR_FAILED"


def test_risk_engine_does_not_award_ela_pass_for_unexecuted_or_not_applicable():
    res = risk_engine.calculate_trust_score(
        forensics_results=[
            {
                "document_id": "DOC_SOD",
                "doc_type": "ICAO_EF_SOD",
                "analysis_executed": False,
                "ela_anomaly_detected": "NOT_APPLICABLE",
            }
        ],
        ocr_results=[],
        face_analysis={"status": "CONSENT_WITHDRAWN"},
        qr_mrz_analysis={},
        cross_doc_analysis={},
        synthetic_analysis={},
    )
    ela_checks = [c for c in res["evidence_checks"] if c["check_id"] == "ela_recompression"]
    assert len(ela_checks) == 1
    assert ela_checks[0]["outcome"] == "MISSING"
    assert ela_checks[0]["points_earned"] == 0.0
    assert ela_checks[0]["scoring_eligible"] is False

    face_checks = [c for c in res["evidence_checks"] if c["check_id"] == "face_comparison"]
    assert len(face_checks) == 1
    assert face_checks[0]["availability"] == "NOT_APPLICABLE"
    assert face_checks[0]["points_earned"] == 0.0


def test_trust_engine_ela_never_defaults_unknown_to_verified():
    for raw_status, expected in [
        ("", ST_NOT_AVAILABLE),
        ("CONSENT_REQUIRED", ST_NOT_APPLICABLE),
        ("NOT_APPLICABLE", ST_NOT_APPLICABLE),
        ("UNKNOWN_FUTURE_FLAG", ST_INCONCLUSIVE),
        ("NO_ELA_ANOMALY_DETECTED", ST_VERIFIED),
    ]:
        out = evidence_trust_engine.assess_case(
            documents=[{"document_id": "DOC_1", "doc_type": "AADHAAR"}],
            forensics_results=[
                {"document_id": "DOC_1", "analysis_executed": True, "ela_anomaly_detected": raw_status}
            ],
        )
        ela_items = [i for i in out["evidence_items"] if i["verification_method"] == "ELA_RECOMPRESSION"]
        assert len(ela_items) == 1
        assert ela_items[0]["verification_status"] == expected, f"status={raw_status} got {ela_items[0]}"


def test_scrub_biometric_if_withdrawn_catches_fft_and_selfie_items():
    payload = {
        "evidence_items": [
            {
                "category": CAT_FORENSICS,
                "verification_method": "FFT_SPECTRAL_ANALYSIS",
                "applicable_document_type": "LIVE_SELFIE",
                "evidence_reference": "LIVE_SELFIE",
                "reason": "synthetic_risk=0.72",
            },
            {
                "category": CAT_FORENSICS,
                "verification_method": "ELA_RECOMPRESSION",
                "applicable_document_type": "AADHAAR",
                "evidence_reference": "DOC_1",
                "reason": "No ELA anomaly.",
            },
        ],
        "category_scores": {},
    }
    scrubbed = _scrub_biometric_if_withdrawn(payload, "WITHDRAWN")
    assert "synthetic_risk" not in scrubbed["evidence_items"][0]["reason"]
    assert scrubbed["evidence_items"][0]["evidence_reference"] is None
    assert scrubbed["evidence_items"][1]["reason"] == "No ELA anomaly."


def test_pdf_js_check_uses_delimiter_boundary():
    with pytest.raises(FileValidationError):
        _validate_pdf_container(b"%PDF-1.4\n1 0 obj << /S /JS (alert(1)) >> endobj\n%%EOF")
    # Benign /JSON substring does not trigger /JS false positive (fails cleanly only if invalid PDF structure).
    try:
        _validate_pdf_container(b"%PDF-1.4\n/JSON_DATA\n%%EOF")
    except FileValidationError as exc:
        assert "/JS" not in str(exc.detail)


@pytest.mark.asyncio
async def test_derived_missing_returns_404_and_case_id_filter_and_regen_revoked_rejected(
    client, db_session, admin_headers
):
    case_res = await client.post(
        "/api/v1/cases",
        json={"title": "Final Completion Regression Case"},
        headers=admin_headers,
    )
    assert case_res.status_code == 200, case_res.text
    case_id = case_res.json()["case_id"]

    up_res = await client.post(
        "/api/v1/documents/upload",
        data={"case_id": case_id, "doc_type": "AADHAAR"},
        files={"file": ("doc_no_heatmap.png", _make_png(), "image/png")},
        headers=admin_headers,
    )
    assert up_res.status_code == 200, up_res.text
    doc_id = up_res.json()["document_id"]

    # Missing derived heatmap must return 404, not mislabeled original bytes.
    heat_res = await client.get(f"/api/v1/documents/{doc_id}/file?derived=true", headers=admin_headers)
    assert heat_res.status_code == 404

    # Ledger records endpoint accepts optional case_id query param.
    ledger_res = await client.get(
        f"/api/v1/blockchain/records?case_id={case_id}&limit=10",
        headers=admin_headers,
    )
    assert ledger_res.status_code == 200
    assert all(r["case_reference"] == case_id for r in ledger_res.json())

    # Regenerating a REVOKED or EXPIRED API key must be rejected with HTTP 409.
    key_res = await client.post(
        "/api/v1/api-keys",
        json={"name": "Revoke Before Regen", "scopes": ["analytics:read"], "expires_in_days": 30},
        headers=admin_headers,
    )
    assert key_res.status_code == 201
    key_id = key_res.json()["id"]
    assert (await client.post(f"/api/v1/api-keys/{key_id}/revoke", headers=admin_headers)).status_code == 200
    regen_revoked = await client.post(f"/api/v1/api-keys/{key_id}/regenerate", headers=admin_headers)
    assert regen_revoked.status_code == 409

    exp_key_res = await client.post(
        "/api/v1/api-keys",
        json={"name": "Expire Before Regen", "scopes": ["analytics:read"], "expires_in_days": 30},
        headers=admin_headers,
    )
    assert exp_key_res.status_code == 201
    exp_id = exp_key_res.json()["id"]
    exp_row = (await db_session.execute(select(ApiKey).where(ApiKey.id == exp_id))).scalars().first()
    exp_row.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    await db_session.commit()
    regen_expired = await client.post(f"/api/v1/api-keys/{exp_id}/regenerate", headers=admin_headers)
    assert regen_expired.status_code == 409


@pytest.mark.asyncio
async def test_refresh_rejects_suspended_customer_and_non_admin_assigned_to(client, db_session):
    email = f"susp_{uuid.uuid4().hex[:8]}@sentinel.gov.in"
    pw = f"Str0ng!{uuid.uuid4().hex[:10]}"
    user = User(
        name="Suspended Cust",
        email=email,
        role=UserRole.CUSTOMER.value,
        password_hash=get_password_hash(pw),
        is_active=True,
    )
    db_session.add(user)
    await db_session.flush()
    db_session.add(
        CustomerAccount(
            user_id=user.id,
            full_name="Suspended Cust",
            email=email,
            password_hash=user.password_hash,
            account_status=CustomerAccountStatus.SUSPENDED,
            email_verified=True,
        )
    )
    await db_session.commit()
    refresh_tok = create_refresh_token(subject=user.id, token_version=user.token_version)
    ref_res = await client.post("/api/v1/auth/refresh", headers={"Authorization": f"Bearer {refresh_tok}"})
    assert ref_res.status_code == 401

    # Assigning a newly created case to a non-existent user must be rejected (404).
    inv_email = f"inv_{uuid.uuid4().hex[:8]}@sentinel.gov.in"
    inv_pw = f"Str0ng!{uuid.uuid4().hex[:10]}"
    inv = User(
        name="Investigator One",
        email=inv_email,
        role=UserRole.INVESTIGATOR.value,
        password_hash=get_password_hash(inv_pw),
        is_active=True,
    )
    db_session.add(inv)
    await db_session.commit()
    login_res = await login_with_email_otp(client, inv_email, inv_pw)
    assert login_res.status_code == 200
    inv_headers = {"Authorization": f"Bearer {login_res.json()['access_token']}"}
    bad_case = await client.post(
        "/api/v1/cases",
        json={"title": "Invalid Create Assign", "assigned_to": "non-existent-id"},
        headers=inv_headers,
    )
    assert bad_case.status_code == 404

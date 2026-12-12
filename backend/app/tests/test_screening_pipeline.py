import io
import logging
import cv2
import numpy as np
import pytest
import qrcode
from sqlalchemy import text

from app.api.v1 import screening as screening_module
from app.core.config import settings
from app.services.ai.mrz_service import mrz_service


@pytest.fixture(autouse=True)
def _isolate_pipeline_storage(tmp_path, monkeypatch):
    """Keeps pipeline unit tests from writing derived ELA heatmaps into workspace storage."""
    monkeypatch.setattr(settings, "STORAGE_DIR", str(tmp_path / "evidence"))
    monkeypatch.setattr(settings, "DERIVED_DIR", str(tmp_path / "derived"))
    monkeypatch.setattr(settings, "REPORTS_DIR", str(tmp_path / "reports"))


def _png_bytes(img_bgr: np.ndarray) -> bytes:
    ok, buf = cv2.imencode(".png", img_bgr)
    assert ok
    return buf.tobytes()


def _make_blank_card_bytes(w: int = 420, h: int = 260) -> bytes:
    img = np.ones((h, w, 3), dtype=np.uint8) * 255
    return _png_bytes(img)


def _make_qr_card_bytes(payload: str, box_size: int = 4) -> bytes:
    qr = qrcode.QRCode(border=4, box_size=box_size)
    qr.add_data(payload)
    qr.make(fit=True)
    pil_qr = qr.make_image(fill_color="black", back_color="white").convert("RGB")
    qr_bgr = cv2.cvtColor(np.array(pil_qr), cv2.COLOR_RGB2BGR)
    qh, qw = qr_bgr.shape[:2]
    canvas = np.ones((max(360, qh + 80), max(520, qw + 80), 3), dtype=np.uint8) * 255
    canvas[40 : 40 + qh, 40 : 40 + qw] = qr_bgr
    return _png_bytes(canvas)


def _make_unreadable_qr_card_bytes() -> bytes:
    # Render small QR and degrade payload modules while preserving finder squares
    qr = qrcode.QRCode(border=2, box_size=3, error_correction=qrcode.constants.ERROR_CORRECT_L)
    qr.add_data("<PrintLetterBarcodeData uid='900000000301' name='SYNTH HOLDER'/>")
    qr.make(fit=True)
    pil_qr = qr.make_image(fill_color="black", back_color="white").convert("RGB")
    qr_bgr = cv2.cvtColor(np.array(pil_qr), cv2.COLOR_RGB2BGR)
    h, w = qr_bgr.shape[:2]
    qr_bgr[h // 3 :, w // 3 :] = 128
    canvas = np.ones((max(320, h + 60), max(320, w + 60), 3), dtype=np.uint8) * 255
    canvas[30 : 30 + h, 30 : 30 + w] = qr_bgr
    return _png_bytes(canvas)


def _build_td3_mrz(doc_num: str = "T1234567", dob: str = "910511", surname: str = "SYNTH", given: str = "TRAVELER") -> str:
    doc_padded = doc_num.ljust(9, "<")[:9]
    exp = "320511"
    l1 = f"P<IND{surname}<<{given}".ljust(44, "<")[:44]
    l2 = (
        f"{doc_padded}{mrz_service.compute_check_digit(doc_padded)}"
        f"IND{dob}{mrz_service.compute_check_digit(dob)}"
        f"M{exp}{mrz_service.compute_check_digit(exp)}"
    ).ljust(44, "<")[:44]
    return f"{l1}\n{l2}"


def _mock_ocr_result(doc_id: str, doc_type_hint: str, text_val: str, fields: dict):
    return {
        "available": True,
        "engine_used": "TEST_MOCK_OCR",
        "extracted_text": text_val,
        "ocr_confidence": 94.0,
        "structured_fields": {**fields, "document_type_hint": doc_type_hint},
        "bounding_boxes": [],
        "errors": [],
    }


def test_pipeline_preserves_per_document_qr_and_order_invariance(monkeypatch):
    valid_payload = '<PrintLetterBarcodeData uid="900000000301" name="SYNTH HOLDER" dob="11/05/1991"/>'
    aadhaar_good = _make_qr_card_bytes(valid_payload)
    aadhaar_unreadable = _make_unreadable_qr_card_bytes()

    ocr_good = _mock_ocr_result(
        "doc-good",
        "NATIONAL_ID_AADHAAR",
        "GOVERNMENT OF INDIA AADHAAR 9000 0000 0301 Name: SYNTH HOLDER DOB: 11/05/1991",
        {"document_number": "900000000301", "name": "SYNTH HOLDER", "dob": "11/05/1991"},
    )
    ocr_bad = _mock_ocr_result(
        "doc-unreadable",
        "NATIONAL_ID_AADHAAR",
        "GOVERNMENT OF INDIA AADHAAR 9000 0000 0301 Name: SYNTH HOLDER DOB: 11/05/1991",
        {"document_number": "900000000301", "name": "SYNTH HOLDER", "dob": "11/05/1991"},
    )

    payloads = {
        "doc-good": {
            "document_id": "doc-good",
            "doc_type": "NATIONAL_ID_AADHAAR",
            "mime_type": "image/png",
            "file_bytes": aadhaar_good,
        },
        "doc-unreadable": {
            "document_id": "doc-unreadable",
            "doc_type": "NATIONAL_ID_AADHAAR",
            "mime_type": "image/png",
            "file_bytes": aadhaar_unreadable,
        },
    }
    ocr_by_size = {len(aadhaar_good): ocr_good, len(aadhaar_unreadable): ocr_bad}

    monkeypatch.setattr(
        screening_module.ocr_service,
        "extract_text",
        lambda img, file_bytes=None, **kw: dict(ocr_by_size[len(file_bytes)]),
    )

    out_ab = screening_module._run_document_pipeline(
        [payloads["doc-unreadable"], payloads["doc-good"]],
        "CAS-TEST-ORD-1",
        0.60,
        18.0,
        22.0,
        "AUTO_SELECT",
    )
    out_ba = screening_module._run_document_pipeline(
        [payloads["doc-good"], payloads["doc-unreadable"]],
        "CAS-TEST-ORD-2",
        0.60,
        18.0,
        22.0,
        "AUTO_SELECT",
    )

    for res in (out_ab, out_ba):
        per_qr = res["qr_mrz_combined"]["per_document_qr"]
        assert len(per_qr) == 2
        statuses_by_id = {entry["document_id"]: entry["consistency_status"] for entry in per_qr}
        assert statuses_by_id["doc-good"] == "CONSISTENT"
        assert statuses_by_id["doc-unreadable"] == "CODE_UNREADABLE"
        # Doc-good must NEVER mask unreadable QR on another document regardless of upload order
        assert res["qr_mrz_combined"]["qr_analysis"]["consistency_status"] == "CODE_UNREADABLE"


def test_pipeline_document_specific_qr_mrz_and_per_doc_ocr_reconciliation(monkeypatch):
    pan_bytes = _make_blank_card_bytes(420, 260)
    aadhaar_bytes = _make_qr_card_bytes('<PrintLetterBarcodeData uid="900000000301" name="SYNTH HOLDER" dob="11/05/1991"/>')
    passport_mrz = _build_td3_mrz(doc_num="T1234567", dob="910511", surname="HOLDER", given="SYNTH")
    passport_bytes = _make_blank_card_bytes(440, 280)

    pan_ocr = _mock_ocr_result(
        "doc-pan",
        "TAX_IDENTITY_PAN",
        "INCOME TAX DEPARTMENT PERMANENT ACCOUNT NUMBER SYNP0001A Name: SYNTH HOLDER DOB: 11/05/1991",
        {"document_number": "SYNP0001A", "name": "SYNTH HOLDER", "dob": "11/05/1991"},
    )
    aadhaar_ocr = _mock_ocr_result(
        "doc-aadhaar",
        "NATIONAL_ID_AADHAAR",
        "UIDAI AADHAAR 9000 0000 0301 Name: SYNTH HOLDER DOB: 11/05/1991",
        {"document_number": "900000000301", "name": "SYNTH HOLDER", "dob": "11/05/1991"},
    )
    passport_ocr = _mock_ocr_result(
        "doc-passport",
        "PASSPORT",
        f"REPUBLIC OF INDIA PASSPORT T1234567 Name: SYNTH HOLDER DOB: 11/05/1991\n{passport_mrz}",
        {"document_number": "T1234567", "name": "SYNTH HOLDER", "dob": "11/05/1991"},
    )

    by_len = {
        len(pan_bytes): pan_ocr,
        len(aadhaar_bytes): aadhaar_ocr,
        len(passport_bytes): passport_ocr,
    }
    monkeypatch.setattr(
        screening_module.ocr_service,
        "extract_text",
        lambda img, file_bytes=None, **kw: dict(by_len[len(file_bytes)]),
    )

    # Place PAN first so any legacy bug reconciling MRZ against processed_doc_ocrs[0] would compare Passport vs PAN
    out = screening_module._run_document_pipeline(
        [
            {"document_id": "doc-pan", "doc_type": "UNKNOWN", "mime_type": "image/png", "file_bytes": pan_bytes},
            {"document_id": "doc-aadhaar", "doc_type": "UNKNOWN", "mime_type": "image/png", "file_bytes": aadhaar_bytes},
            {"document_id": "doc-passport", "doc_type": "UNKNOWN", "mime_type": "image/png", "file_bytes": passport_bytes},
        ],
        "CAS-TEST-MULTI",
        0.60,
        18.0,
        22.0,
        "AUTO_SELECT",
    )

    qr_by_id = {q["document_id"]: q for q in out["qr_mrz_combined"]["per_document_qr"]}
    mrz_by_id = {m["document_id"]: m for m in out["qr_mrz_combined"]["per_document_mrz"]}

    assert len(qr_by_id) == 3
    assert len(mrz_by_id) == 3

    # PAN requires neither Aadhaar QR nor Passport MRZ
    assert qr_by_id["doc-pan"]["qr_required"] is False
    assert qr_by_id["doc-pan"]["applicable_for_doc_type"] is False
    assert qr_by_id["doc-pan"]["consistency_status"] == "NOT_PRESENT"
    assert mrz_by_id["doc-pan"]["mrz_required"] is False
    assert mrz_by_id["doc-pan"]["applicable_for_doc_type"] is False
    assert mrz_by_id["doc-pan"]["ocr_consistency_status"] == "NOT_PRESENT"

    # Aadhaar QR is conditional on presence: valid QR is applicable and consistent without mandatory flag; MRZ not required
    assert qr_by_id["doc-aadhaar"]["qr_required"] is False
    assert qr_by_id["doc-aadhaar"]["applicable_for_doc_type"] is True
    assert qr_by_id["doc-aadhaar"]["qr_applicability_policy"] == "CONDITIONAL_ON_PRESENCE"
    assert qr_by_id["doc-aadhaar"]["consistency_status"] == "CONSISTENT"
    assert qr_by_id["doc-aadhaar"]["cryptographic_verification"] != "VERIFIED"
    assert mrz_by_id["doc-aadhaar"]["mrz_required"] is False
    assert mrz_by_id["doc-aadhaar"]["applicable_for_doc_type"] is False

    # Passport requires MRZ (reconciled against PASSPORT's own T1234567, not PAN SYNP0001A) and skips Aadhaar QR
    assert qr_by_id["doc-passport"]["qr_required"] is False
    assert qr_by_id["doc-passport"]["applicable_for_doc_type"] is False
    assert qr_by_id["doc-passport"]["consistency_status"] == "NOT_PRESENT"
    assert mrz_by_id["doc-passport"]["mrz_required"] is True
    assert mrz_by_id["doc-passport"]["mrz_detected"] is True
    assert mrz_by_id["doc-passport"]["checksum_valid"] is True
    assert mrz_by_id["doc-passport"]["ocr_consistency_status"] == "CONSISTENT"
    assert out["qr_mrz_combined"]["mrz_analysis"]["ocr_consistency_status"] == "CONSISTENT"


def test_aadhaar_conditional_qr_applicability_and_multi_doc_outcomes(monkeypatch):
    no_qr_bytes = _make_blank_card_bytes(420, 260)
    valid_qr_bytes = _make_qr_card_bytes('<PrintLetterBarcodeData uid="900000000301" name="SYNTH HOLDER" dob="11/05/1991"/>')
    malformed_xml_qr_bytes = _make_qr_card_bytes("<PrintLetterBarcodeData uid='900000000301' broken_xml")
    inconsistent_qr_bytes = _make_qr_card_bytes('<PrintLetterBarcodeData uid="900099990301" name="SYNTH HOLDER" dob="11/05/1991"/>')

    ocr_base = _mock_ocr_result(
        "aadhaar-base",
        "NATIONAL_ID_AADHAAR",
        "GOVERNMENT OF INDIA UIDAI AADHAAR 9000 0000 0301 Name: SYNTH HOLDER DOB: 11/05/1991",
        {"document_number": "900000000301", "name": "SYNTH HOLDER", "dob": "11/05/1991"},
    )
    monkeypatch.setattr(
        screening_module.ocr_service,
        "extract_text",
        lambda img, file_bytes=None, **kw: dict(ocr_base),
    )

    def _run_aadhaar_docs(items, cid):
        return screening_module._run_document_pipeline(
            items, cid, 0.60, 18.0, 22.0, "AUTO_SELECT"
        )

    # 1. Aadhaar document without QR -> NOT_PRESENT, qr_required=False, applicable=False, not suspicious/fraudulent
    res_no_qr = _run_aadhaar_docs(
        [{"document_id": "a-none", "doc_type": "NATIONAL_ID_AADHAAR", "mime_type": "image/png", "file_bytes": no_qr_bytes}],
        "CAS-AADHAAR-NONE",
    )
    q_none = res_no_qr["qr_mrz_combined"]["per_document_qr"][0]
    assert q_none["consistency_status"] == "NOT_PRESENT"
    assert q_none["detected"] is False
    assert q_none["qr_required"] is False
    assert q_none["applicable_for_doc_type"] is False
    assert res_no_qr["qr_mrz_combined"]["qr_analysis"]["consistency_status"] == "NOT_PRESENT"
    assert res_no_qr["risk_out"]["risk_level"] not in ("SUSPICIOUS", "HIGH_FRAUD_RISK")

    # 2. Aadhaar document with valid plain XML QR -> CONSISTENT, applicable=True, never claims cryptographic signature
    res_valid = _run_aadhaar_docs(
        [{"document_id": "a-valid", "doc_type": "NATIONAL_ID_AADHAAR", "mime_type": "image/png", "file_bytes": valid_qr_bytes}],
        "CAS-AADHAAR-VALID",
    )
    q_valid = res_valid["qr_mrz_combined"]["per_document_qr"][0]
    assert q_valid["consistency_status"] == "CONSISTENT"
    assert q_valid["detected"] is True
    assert q_valid["applicable_for_doc_type"] is True
    assert q_valid["qr_required"] is False
    assert q_valid["cryptographic_verification"] != "VERIFIED"

    # 3. Aadhaar document with malformed XML QR -> CODE_UNREADABLE, applicable=True (review status, not consistent)
    res_malformed = _run_aadhaar_docs(
        [{"document_id": "a-malformed", "doc_type": "NATIONAL_ID_AADHAAR", "mime_type": "image/png", "file_bytes": malformed_xml_qr_bytes}],
        "CAS-AADHAAR-MALFORMED",
    )
    q_mal = res_malformed["qr_mrz_combined"]["per_document_qr"][0]
    assert q_mal["detected"] is True
    assert q_mal["consistency_status"] == "CODE_UNREADABLE"
    assert q_mal["applicable_for_doc_type"] is True
    assert res_malformed["qr_mrz_combined"]["qr_analysis"]["consistency_status"] == "CODE_UNREADABLE"

    # 4. Aadhaar document with same-last-4 altered prefix UID -> INCONSISTENT contradiction
    res_inconsistent = _run_aadhaar_docs(
        [{"document_id": "a-bad", "doc_type": "NATIONAL_ID_AADHAAR", "mime_type": "image/png", "file_bytes": inconsistent_qr_bytes}],
        "CAS-AADHAAR-INCONSISTENT",
    )
    q_bad = res_inconsistent["qr_mrz_combined"]["per_document_qr"][0]
    assert q_bad["detected"] is True
    assert q_bad["consistency_status"] == "INCONSISTENT"
    assert q_bad["applicable_for_doc_type"] is True
    assert res_inconsistent["qr_mrz_combined"]["qr_analysis"]["consistency_status"] == "INCONSISTENT"
    assert res_inconsistent["risk_out"]["final_trust_score"] <= 59.0

    # 5a. Multiple Aadhaar documents (front without QR + back with valid QR) in both orders -> summary CONSISTENT, per-doc preserved
    front_doc = {"document_id": "a-front", "doc_type": "NATIONAL_ID_AADHAAR", "mime_type": "image/png", "file_bytes": no_qr_bytes}
    back_doc = {"document_id": "a-back", "doc_type": "NATIONAL_ID_AADHAAR", "mime_type": "image/png", "file_bytes": valid_qr_bytes}
    res_fb = _run_aadhaar_docs([front_doc, back_doc], "CAS-AADHAAR-FB")
    res_bf = _run_aadhaar_docs([back_doc, front_doc], "CAS-AADHAAR-BF")
    for res in (res_fb, res_bf):
        statuses = {x["document_id"]: x["consistency_status"] for x in res["qr_mrz_combined"]["per_document_qr"]}
        assert statuses == {"a-front": "NOT_PRESENT", "a-back": "CONSISTENT"}
        assert res["qr_mrz_combined"]["qr_analysis"]["consistency_status"] == "CONSISTENT"

    # 5b. Multiple Aadhaar documents (valid QR + inconsistent QR) in both orders -> INCONSISTENT preserved
    bad_doc = {"document_id": "a-forged", "doc_type": "NATIONAL_ID_AADHAAR", "mime_type": "image/png", "file_bytes": inconsistent_qr_bytes}
    res_vb = _run_aadhaar_docs([back_doc, bad_doc], "CAS-AADHAAR-VB")
    res_bv = _run_aadhaar_docs([bad_doc, back_doc], "CAS-AADHAAR-BV")
    for res in (res_vb, res_bv):
        statuses = {x["document_id"]: x["consistency_status"] for x in res["qr_mrz_combined"]["per_document_qr"]}
        assert statuses == {"a-back": "CONSISTENT", "a-forged": "INCONSISTENT"}
        assert res["qr_mrz_combined"]["qr_analysis"]["consistency_status"] == "INCONSISTENT"


def test_pipeline_selfie_required_vs_optional_and_skips_id_card_synthetic_fft(monkeypatch):
    id_bytes = _make_blank_card_bytes(420, 260)
    selfie_bytes = _make_blank_card_bytes(320, 320)

    fft_calls = []
    monkeypatch.setattr(
        screening_module.synthetic_service,
        "analyze_synthetic_artifacts",
        lambda img: (fft_calls.append(img.shape), {"synthetic_risk": "LOW_SYNTHETIC_RISK", "confidence": None, "calibrated": False, "analysis_state": "EXECUTED", "azimuthal_variance": 1.2})[1],
    )
    monkeypatch.setattr(
        screening_module.ocr_service,
        "extract_text",
        lambda img, file_bytes=None, **kw: _mock_ocr_result("doc-id", "TAX_IDENTITY_PAN", "INCOME TAX SYNP0001A", {"document_number": "SYNP0001A"}),
    )

    # 1. Document-only default (require_selfie=False): must NOT call portrait synthetic FFT on flat ID card
    doc_only = screening_module._run_document_pipeline(
        [{"document_id": "doc-id", "doc_type": "PRIMARY_IDENTITY", "mime_type": "image/png", "file_bytes": id_bytes}],
        "CAS-TEST-DOCONLY",
        0.60,
        18.0,
        22.0,
        "AUTO_SELECT",
        require_selfie=False,
    )
    assert len(fft_calls) == 0
    assert doc_only["synthetic_out"]["applicable"] is False
    assert doc_only["synthetic_out"]["status"] == "NOT_APPLICABLE_NO_SELFIE"
    assert doc_only["synthetic_out"]["synthetic_risk"] == "UNCONFIGURED"
    assert doc_only["face_out"]["selfie_required"] is False
    assert doc_only["face_out"]["selfie_uploaded"] is False
    assert doc_only["face_out"]["screening_mode"] == "DOCUMENT_ONLY"

    # 2. Explicit require_selfie=True without uploaded LIVE_SELFIE: still skips ID FFT and marks missing selfie
    req_missing = screening_module._run_document_pipeline(
        [{"document_id": "doc-id", "doc_type": "PRIMARY_IDENTITY", "mime_type": "image/png", "file_bytes": id_bytes}],
        "CAS-TEST-REQSELFIE",
        0.60,
        18.0,
        22.0,
        "AUTO_SELECT",
        require_selfie=True,
    )
    assert len(fft_calls) == 0
    assert req_missing["synthetic_out"]["status"] == "MISSING_REQUIRED_SELFIE"
    assert req_missing["face_out"]["selfie_required"] is True
    assert req_missing["face_out"]["selfie_uploaded"] is False
    assert req_missing["face_out"]["screening_mode"] == "SELFIE_REQUIRED_MISSING"

    # 3. With LIVE_SELFIE uploaded and explicit biometric consent: runs synthetic FFT strictly on the selfie image
    with_selfie = screening_module._run_document_pipeline(
        [
            {"document_id": "doc-id", "doc_type": "PRIMARY_IDENTITY", "mime_type": "image/png", "file_bytes": id_bytes},
            {"document_id": "doc-selfie", "doc_type": "LIVE_SELFIE", "mime_type": "image/png", "file_bytes": selfie_bytes},
        ],
        "CAS-TEST-SELFIE",
        0.60,
        18.0,
        22.0,
        "AUTO_SELECT",
        require_selfie=True,
        biometric_consent_granted=True,
    )
    assert len(fft_calls) == 1
    assert fft_calls[0][:2] == (320, 320)
    assert with_selfie["synthetic_out"]["applicable"] is True
    assert with_selfie["face_out"]["selfie_uploaded"] is True
    assert with_selfie["face_out"]["screening_mode"] == "SELFIE_VERIFICATION"


def test_pipeline_no_pii_in_mrz_discrepancies_or_logs(monkeypatch, caplog):
    mrz_txt = _build_td3_mrz(doc_num="T8888777", dob="880415", surname="MRZSUR", given="MRZGIVEN")
    secret_ocr_doc = "T9999000"
    secret_ocr_name = "SENSITIVE CLAIMANT"
    secret_ocr_dob = "20/10/1995"
    passport_bytes = _make_blank_card_bytes(440, 280)

    monkeypatch.setattr(
        screening_module.ocr_service,
        "extract_text",
        lambda img, file_bytes=None, **kw: _mock_ocr_result(
            "doc-priv",
            "PASSPORT",
            f"PASSPORT {secret_ocr_doc} Name: {secret_ocr_name} DOB: {secret_ocr_dob}\n{mrz_txt}",
            {"document_number": secret_ocr_doc, "name": secret_ocr_name, "dob": secret_ocr_dob},
        ),
    )

    with caplog.at_level(logging.INFO, logger="sentinel.screening"):
        out = screening_module._run_document_pipeline(
            [{"document_id": "doc-priv", "doc_type": "PASSPORT", "mime_type": "image/png", "file_bytes": passport_bytes}],
            "CAS-PRIV-1",
            0.60,
            18.0,
            22.0,
            "AUTO_SELECT",
        )

    mrz_res = out["qr_mrz_combined"]["mrz_analysis"]
    assert mrz_res["ocr_consistency_status"] == "MISMATCH"
    discrepancy_blob = " ".join(mrz_res["discrepancies_with_ocr"]) + " " + (mrz_res.get("notes") or "") + " " + caplog.text
    for pii_val in ("T8888777", secret_ocr_doc, "MRZSUR", secret_ocr_name, secret_ocr_dob, "880415"):
        assert pii_val not in discrepancy_blob


@pytest.mark.asyncio
async def test_screening_process_api_backward_compatibility(client, admin_headers, db_session, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "STORAGE_DIR", str(tmp_path / "evidence"))
    monkeypatch.setattr(settings, "DERIVED_DIR", str(tmp_path / "derived"))
    monkeypatch.setattr(settings, "REPORTS_DIR", str(tmp_path / "reports"))

    create_res = await client.post(
        "/api/v1/cases",
        json={"title": "Stage 1 Compatibility Case"},
        headers=admin_headers,
    )
    assert create_res.status_code == 200
    case_id = create_res.json()["case_id"]

    up_res = await client.post(
        "/api/v1/documents/upload",
        data={"case_id": case_id, "doc_type": "PRIMARY_IDENTITY"},
        files={"file": ("stage1.png", io.BytesIO(_make_blank_card_bytes()), "image/png")},
        headers=admin_headers,
    )
    assert up_res.status_code == 200

    # Default process call (backward-compatible signature without query parameters)
    proc_default = await client.post(f"/api/v1/screening/process/{case_id}", headers=admin_headers)
    assert proc_default.status_code == 200
    body_default = proc_default.json()
    analysis_default = body_default["analysis"]
    assert "qr_analysis" in analysis_default["qr_mrz_analysis"]
    assert "mrz_analysis" in analysis_default["qr_mrz_analysis"]
    assert len(analysis_default["qr_mrz_analysis"]["per_document_qr"]) == 1
    assert len(analysis_default["qr_mrz_analysis"]["per_document_mrz"]) == 1
    assert analysis_default["face_analysis"]["selfie_required"] is False
    assert analysis_default["synthetic_media_analysis"]["applicable"] is False

    # Optional query parameter require_selfie=true preserves API schema cleanly
    proc_req = await client.post(
        f"/api/v1/screening/process/{case_id}?require_selfie=true",
        headers=admin_headers,
    )
    assert proc_req.status_code == 200
    body_req = proc_req.json()
    assert body_req["analysis"]["face_analysis"]["selfie_required"] is True
    assert body_req["analysis"]["synthetic_media_analysis"]["status"] == "MISSING_REQUIRED_SELFIE"

    # EncryptedJSON storage at rest remains intact (Phase 2C)
    raw = (
        await db_session.execute(
            text("SELECT qr_mrz_analysis FROM case_analyses WHERE case_id = :cid"),
            {"cid": case_id},
        )
    ).first()
    assert raw is not None and str(raw[0]).startswith("enc:v2:")

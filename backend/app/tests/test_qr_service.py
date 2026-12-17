import io
import logging
import time
import zlib
import cv2
import numpy as np
import pytest
import qrcode
from PIL import Image, ImageDraw
import app.services.ai.qr_service as qr_module
from app.services.ai.qr_service import (
    MAX_DECODE_BUDGET_SEC,
    MAX_TOTAL_ATTEMPTS,
    QRBarcodeService,
    qr_service,
)


def _render_qr_card(
    payload: str,
    scale: float = 1.0,
    jpeg_quality: int = 0,
    rotate_code: int = -1,
    noise_sigma: float = 0.0,
    qr_box_size: int = 4,
) -> np.ndarray:
    canvas = Image.new("RGB", (720, 420), (255, 255, 255))
    draw = ImageDraw.Draw(canvas)
    draw.text((32, 42), "SYNTHETIC TEST CARD", fill=(15, 15, 15))
    draw.text((32, 84), "DO NOT USE REAL IDS", fill=(15, 15, 15))

    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=qr_box_size,
        border=4,
    )
    qr.add_data(payload)
    qr.make(fit=True)
    # Deterministic rendering: keep the native QR size. The module grid is an
    # exact integer scale (box_size), so no non-integer resize is introduced.
    qr_img = qr.make_image(fill_color="black", back_color="white").convert("RGB")
    canvas.paste(qr_img, (460, 100))

    if scale != 1.0:
        canvas = canvas.resize(
            (max(32, int(720 * scale)), max(32, int(420 * scale))),
            Image.Resampling.BILINEAR,
        )

    if jpeg_quality > 0:
        buf = io.BytesIO()
        canvas.save(buf, format="JPEG", quality=jpeg_quality)
        buf.seek(0)
        canvas = Image.open(buf).convert("RGB")

    img_bgr = cv2.cvtColor(np.array(canvas), cv2.COLOR_RGB2BGR)
    if noise_sigma > 0.0:
        rng = np.random.default_rng(42)
        noisy = img_bgr.astype(np.float32) + rng.normal(0.0, noise_sigma, img_bgr.shape)
        img_bgr = np.clip(noisy, 0, 255).astype(np.uint8)

    if rotate_code >= 0:
        img_bgr = cv2.rotate(img_bgr, rotate_code)

    return img_bgr


def test_qr_consistent_aadhaar_xml():
    uid = "900000000301"
    payload = f'<PrintLetterBarcodeData uid="{uid}" name="SYNTHETIC HOLDER" dob="11/05/1991" gender="MALE"/>'
    img = _render_qr_card(payload)
    out = qr_service.decode_and_validate(
        img,
        {
            "document_number": "9000 0000 0301",
            "document_type_hint": "NATIONAL_ID_AADHAAR",
            "name": "SYNTHETIC HOLDER",
            "dob": "11/05/1991",
            "gender": "MALE",
        },
    )
    assert out["detected"] is True
    assert out["payload_decoded"] is True
    assert out["payload_format"] == "AADHAAR_XML_PLAIN"
    assert out["structure_valid"] is True
    assert out["cryptographic_verification"] == "NOT_SUPPORTED_PLAIN_PAYLOAD"
    assert out["consistency_status"] == "CONSISTENT"
    assert out["verification_details"]["uid_status"] == "EXACT_MATCH"


def test_qr_completely_different_uid_rejected():
    payload = '<PrintLetterBarcodeData uid="911122223333" name="SYNTHETIC HOLDER" dob="11/05/1991" gender="MALE"/>'
    img = _render_qr_card(payload)
    out = qr_service.decode_and_validate(
        img,
        {
            "document_number": "900000000301",
            "document_type_hint": "NATIONAL_ID_AADHAAR",
            "name": "SYNTHETIC HOLDER",
            "dob": "11/05/1991",
        },
    )
    assert out["consistency_status"] == "INCONSISTENT"
    assert out["verification_details"]["uid_status"] == "MISMATCH"


def test_qr_same_last_four_different_prefix_uid_rejected():
    # Regression guard: suffix match 0301 must NEVER accept forged prefix 99990000 vs 90000000
    payload = '<PrintLetterBarcodeData uid="999900000301" name="SYNTHETIC HOLDER" dob="11/05/1991" gender="MALE"/>'
    img = _render_qr_card(payload)
    out = qr_service.decode_and_validate(
        img,
        {
            "document_number": "9000 0000 0301",
            "document_type_hint": "NATIONAL_ID_AADHAAR",
            "name": "SYNTHETIC HOLDER",
            "dob": "11/05/1991",
        },
    )
    assert out["consistency_status"] == "INCONSISTENT"
    assert out["verification_details"]["uid_status"] == "MISMATCH"
    assert out["mismatched_fields"]


def test_qr_masked_vs_unmasked_uid_behavior():
    # Same last-4 with masked OCR UID -> MASKED_PARTIAL_MATCH and INCONCLUSIVE (never CONSISTENT)
    xml_full = '<PrintLetterBarcodeData uid="900000000301" name="SYNTHETIC HOLDER" dob="11/05/1991"/>'
    img = _render_qr_card(xml_full)

    same_last4 = qr_service.decode_and_validate(
        img,
        {
            "document_number": "XXXX XXXX 0301",
            "document_type_hint": "NATIONAL_ID_AADHAAR",
            "name": "SYNTHETIC HOLDER",
            "dob": "11/05/1991",
        },
    )
    assert same_last4["verification_details"]["uid_status"] == "MASKED_PARTIAL_MATCH"
    assert same_last4["consistency_status"] == "INCONCLUSIVE"

    # Both masked sharing last-4 -> still INCONCLUSIVE
    xml_masked = '<PrintLetterBarcodeData uid="********0301" name="SYNTHETIC HOLDER" dob="11/05/1991"/>'
    img_masked = _render_qr_card(xml_masked)
    both_masked = qr_service.decode_and_validate(
        img_masked,
        {
            "document_number": "XXXX-XXXX-0301",
            "document_type_hint": "NATIONAL_ID_AADHAAR",
            "name": "SYNTHETIC HOLDER",
            "dob": "11/05/1991",
        },
    )
    assert both_masked["verification_details"]["uid_status"] == "MASKED_PARTIAL_MATCH"
    assert both_masked["consistency_status"] == "INCONCLUSIVE"

    # Masked UID with contradicting trailing 4 digits -> INCONSISTENT
    diff_last4 = qr_service.decode_and_validate(
        img,
        {
            "document_number": "XXXX XXXX 9999",
            "document_type_hint": "NATIONAL_ID_AADHAAR",
            "name": "SYNTHETIC HOLDER",
            "dob": "11/05/1991",
        },
    )
    assert diff_last4["verification_details"]["uid_status"] == "MISMATCH"
    assert diff_last4["consistency_status"] == "INCONSISTENT"


def test_qr_document_type_compatibility_pan_passport_generic():
    # PAN card QR using KEY_VALUE_STRUCTURED (must not require 12-digit Aadhaar UID)
    pan_qr = _render_qr_card("NAME:SYNTH PAN HOLDER;ID:SYNPT0001A;DOB:11/05/1991")
    pan_ok = qr_service.decode_and_validate(
        pan_qr,
        {
            "document_number": "SYNPT0001A",
            "document_type_hint": "TAX_IDENTITY_PAN",
            "name": "SYNTH PAN HOLDER",
            "dob": "11/05/1991",
        },
    )
    assert pan_ok["payload_format"] == "KEY_VALUE_STRUCTURED"
    assert pan_ok["consistency_status"] == "CONSISTENT"
    assert pan_ok["verification_details"]["uid_status"] == "EXACT_MATCH"

    # PAN tampering must fail even if last 4 chars look similar
    pan_bad = qr_service.decode_and_validate(
        pan_qr,
        {
            "document_number": "FORGD0001A",
            "document_type_hint": "TAX_IDENTITY_PAN",
            "name": "SYNTH PAN HOLDER",
            "dob": "11/05/1991",
        },
    )
    assert pan_bad["consistency_status"] == "INCONSISTENT"

    # Passport QR validation
    pass_qr = _render_qr_card("PASSPORT:T1000001;NAME:SAMPLE TRAVELER;DOB:01/11/1991")
    pass_ok = qr_service.decode_and_validate(
        pass_qr,
        {
            "document_number": "T1000001",
            "document_type_hint": "PASSPORT",
            "name": "SAMPLE TRAVELER",
            "dob": "01/11/1991",
        },
    )
    assert pass_ok["consistency_status"] == "CONSISTENT"
    assert pass_ok["verification_details"]["uid_status"] == "EXACT_MATCH"

    # Generic alphanumeric ID
    gen_qr = _render_qr_card("DOC:DL9000123456;NAME:DRIVER ONE;DOB:05/05/1990")
    gen_ok = qr_service.decode_and_validate(
        gen_qr,
        {
            "document_number": "DL9000123456",
            "document_type_hint": "DRIVING_LICENCE",
            "name": "DRIVER ONE",
            "dob": "05/05/1990",
        },
    )
    assert gen_ok["consistency_status"] == "CONSISTENT"


def test_qr_missing_and_malformed_identifiers():
    # Valid XML missing uid attribute
    no_uid_img = _render_qr_card('<PrintLetterBarcodeData name="SYNTH USER" dob="11/05/1991"/>')
    res_missing = qr_service.decode_and_validate(
        no_uid_img,
        {"document_number": "900000000301", "name": "SYNTH USER", "dob": "11/05/1991"},
    )
    assert res_missing["payload_format"] == "AADHAAR_XML_PLAIN"
    assert res_missing["verification_details"]["uid_status"] == "MISSING_IDENTIFIER"
    assert res_missing["consistency_status"] == "INCONCLUSIVE"

    # Partial/malformed UID must not reconstruct missing digits
    full_xml_img = _render_qr_card('<PrintLetterBarcodeData uid="900000000301" name="SYNTH USER" dob="11/05/1991"/>')
    res_malformed = qr_service.decode_and_validate(
        full_xml_img,
        {
            "document_number": "90000301",
            "document_type_hint": "NATIONAL_ID_AADHAAR",
            "name": "SYNTH USER",
        },
    )
    assert res_malformed["verification_details"]["uid_status"] in ("MALFORMED_IDENTIFIER", "MISMATCH")
    assert res_malformed["consistency_status"] != "CONSISTENT"


def test_qr_malformed_xml_and_tampered_fields():
    # Broken / unclosed XML tag
    broken_xml = _render_qr_card('<PrintLetterBarcodeData uid="900000000301" name="SYNTH USER"')
    out_broken = qr_service.decode_and_validate(
        broken_xml,
        {"document_number": "900000000301", "name": "SYNTH USER"},
    )
    assert out_broken["payload_decoded"] is True
    assert out_broken["payload_format"] == "AADHAAR_XML_MALFORMED"
    assert out_broken["structure_valid"] is False
    assert out_broken["consistency_status"] == "CODE_UNREADABLE"

    # DTD declaration must be rejected safely
    dtd_xml = _render_qr_card('<!DOCTYPE x><PrintLetterBarcodeData uid="900000000301"/>')
    out_dtd = qr_service.decode_and_validate(dtd_xml, {"document_number": "900000000301"})
    assert out_dtd["payload_format"] == "AADHAAR_XML_MALFORMED"
    assert out_dtd["structure_valid"] is False

    # Tampered name
    xml_ok = _render_qr_card('<PrintLetterBarcodeData uid="900000000301" name="ALTERED HOLDER" dob="11/05/1991"/>')
    out_name = qr_service.decode_and_validate(
        xml_ok,
        {"document_number": "900000000301", "name": "ORIGINAL HOLDER", "dob": "11/05/1991"},
    )
    assert out_name["consistency_status"] == "INCONSISTENT"

    # Tampered DOB in key-value payload
    kv_dob = _render_qr_card("NAME:SYNTH HOLDER;ID:SYNPT0001A;DOB:01/01/1970")
    out_dob = qr_service.decode_and_validate(
        kv_dob,
        {"document_number": "SYNPT0001A", "name": "SYNTH HOLDER", "dob": "11/05/1991"},
    )
    assert out_dob["consistency_status"] == "INCONSISTENT"


def test_qr_decoding_scaled_compressed_rotated_and_noisy():
    payload = '<PrintLetterBarcodeData uid="900000000411" name="ROBUST QR TEST" dob="12/06/1992" gender="FEMALE"/>'
    ocr = {
        "document_number": "900000000411",
        "document_type_hint": "NATIONAL_ID_AADHAAR",
        "name": "ROBUST QR TEST",
        "dob": "12/06/1992",
        "gender": "FEMALE",
    }

    for kwargs in (
        {"scale": 0.55},
        {"scale": 0.65, "jpeg_quality": 70},
        {"jpeg_quality": 60},
        {"noise_sigma": 10.0},
        {"rotate_code": cv2.ROTATE_90_CLOCKWISE},
    ):
        img = _render_qr_card(payload, **kwargs)
        out = qr_service.decode_and_validate(img, ocr)
        assert out["detected"] is True, f"Failed detect on {kwargs}"
        assert out["payload_decoded"] is True, f"Failed decode on {kwargs}"
        assert out["consistency_status"] == "CONSISTENT", f"Failed status on {kwargs}: {out}"


def test_qr_unreadable_corrupted_and_absent_cards():
    # No QR card with text lines
    no_qr = np.ones((240, 400, 3), dtype=np.uint8) * 245
    cv2.putText(no_qr, "IDENTITY CARD NO QR", (25, 80), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (20, 20, 20), 2)
    out_none = qr_service.decode_and_validate(no_qr, {"document_number": "900000000301"})
    assert out_none["detected"] is False
    assert out_none["consistency_status"] == "NOT_PRESENT"

    # Heavily blurred QR code should never crash or misclassify as CONSISTENT
    qr_img = _render_qr_card('<PrintLetterBarcodeData uid="900000000301" name="BLUR TEST"/>')
    destroyed = cv2.GaussianBlur(qr_img, (45, 45), 18)
    out_blur = qr_service.decode_and_validate(destroyed, {"document_number": "900000000301"})
    assert out_blur["consistency_status"] in ("NOT_PRESENT", "CODE_UNREADABLE")


def test_qr_secure_container_vs_unsupported_numeric():
    # Synthetic compressed container (MUST be classified unverified offline)
    raw_container = b"V2\xff9000\xffSYNTH CONTAINER\xff01-01-1990\xffM\xff" + b"0" * 64
    compressed = zlib.compress(raw_container)
    big_num_valid = str(int.from_bytes(compressed, byteorder="big"))
    valid_container_img = _render_qr_card(big_num_valid, qr_box_size=3)
    out_sec = qr_service.decode_and_validate(valid_container_img, {"document_number": "900000000301"})
    assert out_sec["payload_decoded"] is True
    assert out_sec["payload_format"] == "SECURE_QR_UNVERIFIED_CONTAINER"
    assert out_sec["structure_valid"] is True
    assert out_sec["cryptographic_verification"] == "NOT_SUPPORTED_UNVERIFIED_SIGNATURE"
    assert out_sec["consistency_status"] == "INCONCLUSIVE"

    # Arbitrary 120-digit string is NOT a Secure QR container
    arbitrary_digits = "9876543210" * 12
    arbitrary_img = _render_qr_card(arbitrary_digits, qr_box_size=3)
    out_arb = qr_service.decode_and_validate(arbitrary_img, {"document_number": "900000000301"})
    assert out_arb["payload_decoded"] is True
    assert out_arb["payload_format"] == "UNSUPPORTED_NUMERIC_PAYLOAD"
    assert out_arb["structure_valid"] is False
    assert out_arb["cryptographic_verification"] == "NOT_APPLICABLE"
    assert out_arb["consistency_status"] == "INCONCLUSIVE"


def test_qr_pii_redaction_in_logs_and_responses(caplog):
    secret_uid = "901234567890"
    forged_uid = "998877667890"
    secret_name = "CONFIDENTIAL SYNTHETIC SUBJECT"
    secret_dob = "19/08/1988"

    img = _render_qr_card(
        f'<PrintLetterBarcodeData uid="{forged_uid}" name="{secret_name}" dob="{secret_dob}" gender="MALE"/>'
    )
    with caplog.at_level(logging.DEBUG, logger="sentinel.qr"):
        out = qr_service.decode_and_validate(
            img,
            {
                "document_number": secret_uid,
                "document_type_hint": "NATIONAL_ID_AADHAAR",
                "name": secret_name,
                "dob": secret_dob,
            },
        )

    assert out["consistency_status"] == "INCONSISTENT"
    assert out["payload_preview_redacted"] is True
    serialized = str(out)
    log_text = caplog.text

    for sensitive in (secret_uid, forged_uid, secret_name, secret_dob):
        assert sensitive not in serialized, f"Sensitive field leaked in response: {sensitive}"
        assert sensitive not in log_text, f"Sensitive field leaked in logs: {sensitive}"


def test_qr_resource_limits_and_malformed_images():
    for bad in (None, np.array([]), np.zeros((8, 8, 3), dtype=np.uint8), "not_an_image"):
        res = qr_service.decode_and_validate(bad, {})
        assert res["detected"] is False
        assert res["consistency_status"] == "NOT_PRESENT"

    # Large non-QR noise image must abort within bounded attempts and reasonable latency
    oversized = np.random.default_rng(7).integers(0, 255, (3200, 3200, 4), dtype=np.uint8)
    t0 = time.perf_counter()
    res_big = qr_service.decode_and_validate(oversized, {})
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    assert res_big["consistency_status"] == "NOT_PRESENT"
    assert res_big["verification_details"]["attempts"] <= MAX_TOTAL_ATTEMPTS
    assert elapsed_ms < 4000.0


def _aadhaar_ocr() -> dict:
    return {
        "document_number": "9000 0000 0301",
        "document_type_hint": "NATIONAL_ID_AADHAAR",
        "name": "SYNTHETIC HOLDER",
        "dob": "11/05/1991",
        "gender": "MALE",
    }


_AADHAAR_QR_PAYLOAD = (
    '<PrintLetterBarcodeData uid="900000000301" name="SYNTHETIC HOLDER" '
    'dob="11/05/1991" gender="MALE"/>'
)


def test_qr_upright_render_is_deterministic():
    """The upright fixture decodes at the first stage on repeated runs."""
    img = _render_qr_card(_AADHAAR_QR_PAYLOAD)
    for _ in range(5):
        out = qr_service.decode_and_validate(img, _aadhaar_ocr())
        assert out["detected"] is True
        assert out["payload_decoded"] is True
        assert out["consistency_status"] == "CONSISTENT"


def test_qr_rotation_fallback_stage(monkeypatch):
    """The dedicated rotation stage recovers a QR that every earlier stage misses."""
    img = _render_qr_card(_AADHAAR_QR_PAYLOAD)

    def fake_decode(candidate, track_geometry=True):
        # Only the 90-degree rotated full image has shape (720, 420).
        if candidate.shape[0] == 720 and candidate.shape[1] == 420:
            return "NAME:SYNTH HOLDER;ID:SYNPT0001A;DOB:11/05/1991", True
        return "", False

    monkeypatch.setattr(qr_service, "_decode_single_candidate", fake_decode)
    out = qr_service.decode_and_validate(
        img,
        {
            "document_number": "SYNPT0001A",
            "document_type_hint": "TAX_IDENTITY_PAN",
            "name": "SYNTH HOLDER",
            "dob": "11/05/1991",
        },
    )
    assert out["payload_decoded"] is True
    assert out["consistency_status"] == "CONSISTENT"
    assert out["verification_details"]["decode_stage"] == "rotated"


def test_qr_budget_expiry_stops_without_decoding(monkeypatch):
    """A mocked clock proves the decode budget stops before any attempt runs."""

    class _ExpiredClock:
        def __init__(self):
            self.calls = 0

        def perf_counter(self):
            self.calls += 1
            return 0.0 if self.calls == 1 else 10.0

    img = _render_qr_card(_AADHAAR_QR_PAYLOAD)
    monkeypatch.setattr(qr_module, "time", _ExpiredClock())
    monkeypatch.setattr(qr_service, "barcode_detector", None)

    assert MAX_DECODE_BUDGET_SEC == 1.5  # production budget must not be raised
    out = qr_service.decode_and_validate(img, _aadhaar_ocr())
    assert out["detected"] is False
    assert out["payload_decoded"] is False
    assert out["consistency_status"] == "NOT_PRESENT"
    assert out["verification_details"]["attempts"] == 0
    assert out["verification_details"]["decode_stage"] == "exhausted"

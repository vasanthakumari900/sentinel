import numpy as np
from app.services.ai.mrz_service import mrz_service
from app.services.ai.ocr_service import ocr_service
from app.services.ai.qr_service import qr_service


def _build_valid_td1(doc_num: str = "D23145890", dob: str = "740812", exp: str = "300415") -> str:
    doc_padded = doc_num.ljust(9, "<")[:9]
    doc_chk = mrz_service.compute_check_digit(doc_padded)
    dob_chk = mrz_service.compute_check_digit(dob)
    exp_chk = mrz_service.compute_check_digit(exp)
    l1 = f"IDUTO{doc_padded}{doc_chk}" + "<" * 15
    l2 = f"{dob}{dob_chk}M{exp}{exp_chk}UTO" + "<" * 11
    l3 = "SYNTH<<APPLICANT" + "<" * 14
    return f"{l1}\n{l2}\n{l3}"


def test_icao_mrz_checksum_calculation():
    doc_str = "L898902C3"
    check_digit = mrz_service.compute_check_digit(doc_str)
    assert check_digit == 6


def test_icao_td1_mrz_parsing_and_exact_ocr_match():
    doc_num = "D23145890"
    mrz_text = _build_valid_td1(doc_num=doc_num)
    res = mrz_service.find_and_parse_mrz(mrz_text, {"document_number": doc_num})
    assert res["mrz_detected"] is True
    assert res["structure_valid"] is True
    assert res["mrz_format"] == "ICAO_9303_TD1_ID"
    assert res["checksum_valid"] is True
    assert res["ocr_consistency_status"] == "CONSISTENT"
    assert res["discrepancies_with_ocr"] == []
    assert res["document_authenticity_verified"] is False
    assert res["verification_scope"] == "CHECK_DIGIT_SYNTAX_ONLY_NON_CRYPTOGRAPHIC"
    assert res["parsed_fields"]["name"] == "APPLICANT SYNTH"
    assert "cryptographically" not in str(res).lower()
    assert "non-cryptographic" in res["notes"].lower()


def test_mrz_ocr_contradiction_and_no_substring_bypass():
    # Prefix / substring doc_num must NEVER match via substring containment
    mrz_text = _build_valid_td1(doc_num="UT123456")
    res_sub = mrz_service.find_and_parse_mrz(mrz_text, {"document_number": "UT1234567"})
    assert res_sub["checksum_valid"] is True
    assert res_sub["ocr_consistency_status"] == "MISMATCH"
    assert len(res_sub["discrepancies_with_ocr"]) == 1

    # Missing OCR document_number -> INCONCLUSIVE (not fraud)
    res_missing_ocr = mrz_service.find_and_parse_mrz(mrz_text, {})
    assert res_missing_ocr["checksum_valid"] is True
    assert res_missing_ocr["ocr_consistency_status"] == "INCONCLUSIVE"
    assert res_missing_ocr["discrepancies_with_ocr"] == []


def test_mrz_invalid_checksum_rejected():
    bad_mrz = _build_valid_td1(doc_num="UT1234567")
    lines = bad_mrz.split("\n")
    # Flip document number char without recomputing check digit
    lines[0] = lines[0][:5] + "X" + lines[0][6:]
    res = mrz_service.find_and_parse_mrz("\n".join(lines), {"document_number": "UT1234567"})
    assert res["mrz_detected"] is True
    assert res["checksum_valid"] is False
    assert res["document_authenticity_verified"] is False


def test_structured_field_parsing():
    sample_text = """
    GOVERNMENT OF INDIA
    INCOME TAX DEPARTMENT
    PERMANENT ACCOUNT NUMBER
    ABCDE1234F
    Name: THARUN B S
    DOB: 15/08/1995
    Gender: MALE
    """
    fields = ocr_service._parse_structured_fields(sample_text)
    assert fields["document_number"] == "ABCDE1234F"
    assert fields["document_type_hint"] == "TAX_IDENTITY_PAN"
    assert fields["gender"] == "MALE"
    assert "15/08/1995" in fields["dob"]


def test_qr_service_handles_blank_image_gracefully():
    blank = np.ones((120, 120, 3), dtype=np.uint8) * 255
    out = qr_service.decode_and_validate(blank, {})
    assert out["detected"] is False
    assert out["consistency_status"] == "NOT_PRESENT"

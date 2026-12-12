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


def test_mrz_name_reconciliation_order_initials_and_truncation():
    doc_num = "D23145890"
    mrz_text = _build_valid_td1(doc_num=doc_num, dob="740812")  # MRZ name: APPLICANT SYNTH

    # 1. Reordered full tokens (SURNAME GIVEN vs GIVEN SURNAME) -> CONSISTENT
    reordered = mrz_service.find_and_parse_mrz(
        mrz_text, {"document_number": doc_num, "name": "SYNTH APPLICANT", "dob": "12/08/1974"}
    )
    assert reordered["ocr_consistency_status"] == "CONSISTENT"
    assert reordered["field_comparisons"]["name"] == "MATCH"
    assert reordered["field_comparisons"]["dob"] == "MATCH"

    # 2. Middle initial alignment with >= 2 aligned full tokens -> CONSISTENT
    l1 = "P<UTOSYNTH<<JOHN<MICHAEL" + "<" * 20
    dob = "910511"
    exp = "320511"
    doc_padded = "T1234567<"
    l2 = (
        f"{doc_padded}{mrz_service.compute_check_digit(doc_padded)}"
        f"UTO{dob}{mrz_service.compute_check_digit(dob)}"
        f"M{exp}{mrz_service.compute_check_digit(exp)}"
    ).ljust(44, "<")
    td3_mid = f"{l1}\n{l2}"
    with_initial = mrz_service.find_and_parse_mrz(
        td3_mid, {"document_number": "T1234567", "name": "JOHN M SYNTH", "dob": "1991-05-11"}
    )
    assert with_initial["ocr_consistency_status"] == "CONSISTENT"
    assert with_initial["field_comparisons"]["name"] == "MATCH"

    # 3. MRZ width-truncated trailing token -> MATCH (>= 2 aligned substantial tokens)
    l1_trunc = "IDUTO" + "D23145890" + str(mrz_service.compute_check_digit("D23145890")) + "<" * 15
    l2_trunc = f"740812{mrz_service.compute_check_digit('740812')}M300415{mrz_service.compute_check_digit('300415')}UTO" + "<" * 11
    l3_trunc = "MONTGOMERY<<CHRISTOPH<ALEXAND" + "<"  # 30 chars, truncated ALEXANDER
    td1_trunc = f"{l1_trunc}\n{l2_trunc}\n{l3_trunc}"
    trunc_res = mrz_service.find_and_parse_mrz(
        td1_trunc,
        {"document_number": "D23145890", "name": "CHRISTOPH ALEXANDER MONTGOMERY", "dob": "12/08/1974"},
    )
    assert trunc_res["ocr_consistency_status"] == "CONSISTENT"
    assert trunc_res["field_comparisons"]["name"] == "MATCH"

    # 4. Single overlapping token must NEVER match (returns INCONCLUSIVE)
    for single_overlap in ("SYNTH", "APPLICANT", "A SYNTH"):
        res_single = mrz_service.find_and_parse_mrz(
            mrz_text, {"document_number": doc_num, "name": single_overlap}
        )
        assert res_single["field_comparisons"]["name"] == "INCONCLUSIVE"
        assert res_single["ocr_consistency_status"] == "INCONCLUSIVE"

    # 5. Ambiguous 1-char OCR typo -> INCONCLUSIVE (not false MISMATCH)
    ambig = mrz_service.find_and_parse_mrz(
        mrz_text, {"document_number": doc_num, "name": "APPLICANT SYNTX"}
    )
    assert ambig["field_comparisons"]["name"] == "INCONCLUSIVE"
    assert ambig["ocr_consistency_status"] == "INCONCLUSIVE"

    # 5b. Missing surname (given names only) must NOT verify as MATCH
    missing_surname = mrz_service.find_and_parse_mrz(
        td3_mid, {"document_number": "T1234567", "name": "JOHN MICHAEL"}
    )
    assert missing_surname["field_comparisons"]["name"] == "INCONCLUSIVE"
    assert missing_surname["ocr_consistency_status"] == "INCONCLUSIVE"

    # 6. Confirmed name contradictions -> MISMATCH
    contradiction_cases = [
        (mrz_text, doc_num, "ROHIT PATEL"),
        (mrz_text, doc_num, "JOHN SYNTH"),
        (mrz_text, doc_num, "R SYNTH"),
        (td3_mid, "T1234567", "JOHN R SYNTH"),
        (td3_mid, "T1234567", "JOHN MICHAEL DOE"),
    ]
    for mrz_val, dnum, bad_name in contradiction_cases:
        res_bad = mrz_service.find_and_parse_mrz(
            mrz_val,
            {"document_number": dnum, "name": bad_name},
        )
        assert res_bad["field_comparisons"]["name"] == "MISMATCH"
        assert res_bad["ocr_consistency_status"] == "MISMATCH"
        assert len(res_bad["discrepancies_with_ocr"]) >= 1


def test_mrz_dob_reconciliation_strict_validation_and_ambiguity():
    doc_num = "D23145890"
    mrz_text = _build_valid_td1(doc_num=doc_num, dob="910511")  # 11 May 1991

    # Valid unambiguous ISO YYYY-MM-DD and Indian DD/MM/YYYY formats
    for ok_dob in ("11/05/1991", "11-05-1991", "1991-05-11", "1991/05/11"):
        res = mrz_service.find_and_parse_mrz(mrz_text, {"document_number": doc_num, "dob": ok_dob})
        assert res["field_comparisons"]["dob"] == "MATCH"
        assert res["ocr_consistency_status"] == "CONSISTENT"

    # Ambiguous DD/MM vs MM/DD slash date matching swapped ordering -> INCONCLUSIVE
    swapped = mrz_service.find_and_parse_mrz(mrz_text, {"document_number": doc_num, "dob": "05/11/1991"})
    assert swapped["field_comparisons"]["dob"] == "INCONCLUSIVE"
    assert swapped["ocr_consistency_status"] == "INCONCLUSIVE"

    # Partial, delimiterless, unsupported MM/DD (>12), or invalid calendar dates -> INCONCLUSIVE (never guess)
    for bad_fmt in ("1991", "05/1991", "11/05", "910511", "11051991", "31/02/1991", "05/25/1991", "NOT_A_DATE"):
        res_inv = mrz_service.find_and_parse_mrz(mrz_text, {"document_number": doc_num, "dob": bad_fmt})
        assert res_inv["field_comparisons"]["dob"] == "INCONCLUSIVE"
        assert res_inv["ocr_consistency_status"] == "INCONCLUSIVE"
        assert res_inv["discrepancies_with_ocr"] == []

    # Missing OCR DOB stays MISSING/INCONCLUSIVE without fabricating fraud
    res_missing = mrz_service.find_and_parse_mrz(_build_valid_td1(doc_num=doc_num, dob="910511"), {})
    assert res_missing["field_comparisons"]["dob"] == "MISSING"
    assert res_missing["ocr_consistency_status"] == "INCONCLUSIVE"

    # Confirmed DOB contradiction -> MISMATCH
    res_mismatch = mrz_service.find_and_parse_mrz(
        mrz_text, {"document_number": doc_num, "dob": "20/09/1984"}
    )
    assert res_mismatch["field_comparisons"]["dob"] == "MISMATCH"
    assert res_mismatch["ocr_consistency_status"] == "MISMATCH"
    assert len(res_mismatch["discrepancies_with_ocr"]) == 1


def test_mrz_reconciliation_privacy_redaction():
    mrz_text = _build_valid_td1(doc_num="X9876543", dob="890721")
    secret_doc = "A1122334"
    secret_name = "CONFIDENTIAL HOLDER"
    secret_dob = "15/03/1972"

    res = mrz_service.find_and_parse_mrz(
        mrz_text,
        {"document_number": secret_doc, "name": secret_name, "dob": secret_dob},
    )
    assert res["ocr_consistency_status"] == "MISMATCH"
    assert len(res["discrepancies_with_ocr"]) == 3

    exposed_text = " ".join(res["discrepancies_with_ocr"]) + " " + (res.get("notes") or "")
    for sensitive in ("X9876543", secret_doc, secret_name, "APPLICANT SYNTH", secret_dob, "890721"):
        assert sensitive not in exposed_text

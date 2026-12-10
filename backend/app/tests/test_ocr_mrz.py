import numpy as np
from app.services.ai.mrz_service import mrz_service
from app.services.ai.ocr_service import ocr_service
from app.services.ai.qr_service import qr_service


def test_icao_mrz_checksum_calculation():
    doc_str = "L898902C3"
    check_digit = mrz_service.compute_check_digit(doc_str)
    assert check_digit == 6


def test_icao_td1_mrz_parsing():
    # Construct valid TD1 3x30 MRZ
    doc_num = "D23145890"
    doc_chk = mrz_service.compute_check_digit(doc_num)
    dob = "740812"
    dob_chk = mrz_service.compute_check_digit(dob)
    exp = "300415"
    exp_chk = mrz_service.compute_check_digit(exp)
    l1 = f"IDIND{doc_num}{doc_chk}" + "<" * 15
    l2 = f"{dob}{dob_chk}M{exp}{exp_chk}IND" + "<" * 11
    l3 = "RAO<<VIKRAM" + "<" * 19
    res = mrz_service.find_and_parse_mrz(f"{l1}\n{l2}\n{l3}", {"document_number": doc_num})
    assert res["mrz_detected"] is True
    assert res["mrz_format"] == "ICAO_9303_TD1_ID"
    assert res["checksum_valid"] is True
    assert res["parsed_fields"]["name"] == "VIKRAM RAO"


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

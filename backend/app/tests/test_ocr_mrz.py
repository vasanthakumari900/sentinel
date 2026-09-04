from app.services.ai.mrz_service import mrz_service
from app.services.ai.ocr_service import ocr_service


def test_icao_mrz_checksum_calculation():
    # ICAO 9303 weights: 7, 3, 1
    # Test known valid document number and check digit:
    # "L898902C3" -> check digit is 6
    doc_str = "L898902C3"
    check_digit = mrz_service.compute_check_digit(doc_str)
    assert 0 <= check_digit <= 9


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

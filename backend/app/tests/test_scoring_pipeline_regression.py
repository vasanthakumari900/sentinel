"""Targeted regression tests for SENTINEL ID trust-scoring pipeline & document-type extraction."""
import os
import sys

os.environ["ENVIRONMENT"] = "test"
BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from app.services.ai.document_classifier import document_classifier  # noqa: E402
from app.services.ai.evidence_trust_engine import (  # noqa: E402
    CAT_FORENSICS,
    CAT_INTEGRITY,
    CAT_STRUCTURE,
    evidence_trust_engine,
)
from app.services.ai.ocr_service import ocr_service  # noqa: E402
from app.services.ai.risk_engine import risk_engine  # noqa: E402
from app.services.security.trust_assessment_service import _fallback_failed_assessment  # noqa: E402

FIXED_TS = "2026-12-29T07:30:00+00:00"


def _run_pipeline(
    text: str,
    *,
    ela: str = "NO_ELA_ANOMALY_DETECTED",
    forensic_executed: bool = True,
    ocr_state: str = "EXECUTED",
    qr_item=None,
    mrz_item=None,
    integrity_ok=True,
    aspect_ratio: float = 1.58,
    quality_meta=None,
):
    fields = ocr_service._parse_structured_fields(text)
    cls = document_classifier.classify(text, fields, aspect_ratio=aspect_ratio)
    doc_type = cls["document_type"]
    ocr_out = {
        "document_id": "DOC-1",
        "doc_type": doc_type,
        "analysis_state": ocr_state,
        "ocr_confidence": 88.0 if ocr_state == "EXECUTED" else 0.0,
        "structured_fields": fields,
        "classification": cls,
        "quality_meta": quality_meta,
    }
    forensic_out = {
        "document_id": "DOC-1",
        "doc_type": doc_type,
        "ela_anomaly_detected": ela,
        "ela_score": 4.2 if ela == "NO_ELA_ANOMALY_DETECTED" else 28.5,
        "noise_status": "UNIFORM_NOISE_FLOOR",
        "noise_variance": 5.0,
        "copy_move_clones_found": 0,
        "analysis_executed": forensic_executed,
        "quality_meta": quality_meta,
    }
    qr_list = [qr_item] if qr_item else [
        {"document_id": "DOC-1", "doc_type": doc_type, "detected": False, "consistency_status": "NOT_PRESENT"}
    ]
    mrz_list = [mrz_item] if mrz_item else [
        {"document_id": "DOC-1", "doc_type": doc_type, "mrz_detected": False, "mrz_required": doc_type == "PASSPORT"}
    ]
    qr_mrz = {"per_document_qr": qr_list, "per_document_mrz": mrz_list}

    legacy = risk_engine.calculate_trust_score(
        forensics_results=[forensic_out] if forensic_executed else [],
        ocr_results=[ocr_out] if ocr_state != "OMITTED" else [],
        face_analysis={},
        qr_mrz_analysis=qr_mrz,
        cross_doc_analysis={"cross_check_status": "SINGLE_DOCUMENT_ONLY"},
        synthetic_analysis={},
    )
    phase_c = evidence_trust_engine.assess_case(
        documents=[{"document_id": "DOC-1", "doc_type": doc_type, "classification": cls, "ocr_out": ocr_out}],
        ocr_results=[ocr_out] if ocr_state != "OMITTED" else [],
        forensics_results=[forensic_out],
        qr_mrz_analysis=qr_mrz,
        cross_doc_analysis={"cross_check_status": "SINGLE_DOCUMENT_ONLY"},
        integrity_checks={"original_integrity_verified": integrity_ok},
        assessment_timestamp=FIXED_TS,
    )
    return fields, cls, legacy, phase_c


def test_01_valid_synthetic_pan_with_verified_qr_outscores_single_doc():
    pan_text = (
        "INCOME TAX DEPARTMENT\nGOVT. OF INDIA\nPERMANENT ACCOUNT NUMBER\n"
        "Name: PRIYA NAIR\nFather's Name: SURESH NAIR\nDOB: 10/02/1995\nABCDE1234F"
    )
    _, _, leg_plain, pc_plain = _run_pipeline(pan_text)
    _, _, leg_qr, pc_qr = _run_pipeline(
        pan_text,
        qr_item={
            "document_id": "DOC-1",
            "doc_type": "TAX_IDENTITY_PAN",
            "detected": True,
            "structure_valid": True,
            "consistency_status": "CONSISTENT",
            "cryptographic_verification": "VERIFIED",
            "signing_key_verified": True,
        },
    )
    assert leg_qr["identity_trust_score"] > leg_plain["identity_trust_score"]
    assert pc_qr["trust_score"] > pc_plain["trust_score"]
    assert pc_qr["authenticity_verified"] is True
    assert pc_plain["authenticity_verified"] is False


def test_02_incomplete_ocr_reduces_structure_score_transparently():
    fields, cls, leg, pc = _run_pipeline("UNREADABLE TEXT")
    assert cls["classification_state"] == "UNKNOWN"
    assert fields["name"] is None
    assert fields["document_number"] is None
    assert leg["identity_trust_score"] == 16.0
    assert pc["category_scores"][CAT_STRUCTURE]["points_earned"] == 0.0
    assert pc["trust_score"] < 20.0


def test_03_blurred_poor_quality_document_never_claims_verified_identity():
    _, cls, leg, pc = _run_pipeline(
        "BLURRED DOCUMENT",
        quality_meta={"laplacian_blur_score": 12.4, "quality_status": "BLURRY", "is_blurry": True},
    )
    assert cls["classification_state"] == "UNKNOWN"
    assert leg["risk_level"] == "REQUIRES_REVIEW"
    assert leg["image_quality_telemetry"][0]["is_blurry"] is True
    assert pc["authenticity_verified"] is False


def test_04_structural_inconsistency_blocks_positive_consistency_points():
    pan_text = (
        "INCOME TAX DEPARTMENT\nGOVT. OF INDIA\nPERMANENT ACCOUNT NUMBER\n"
        "Name: PRIYA NAIR\nDOB: 10/02/1995\nINVALIDPAN"
    )
    _, _, leg, pc = _run_pipeline(pan_text)
    struct_ec = [e for e in leg["evidence_checks"] if e["check_id"] == "doc_structure_format"][0]
    assert struct_ec["points_earned"] == 0.0
    assert leg["identity_trust_score"] < 26.0
    assert pc["category_scores"][CAT_STRUCTURE]["status"] == "INCONCLUSIVE"


def test_05_suspicious_forensic_ela_drops_score_without_proving_fraud():
    pan_text = (
        "INCOME TAX DEPARTMENT\nGOVT. OF INDIA\nPERMANENT ACCOUNT NUMBER\n"
        "Name: PRIYA NAIR\nDOB: 10/02/1995\nABCDE1234F"
    )
    _, _, leg_clean, pc_clean = _run_pipeline(pan_text)
    _, _, leg_ela, pc_ela = _run_pipeline(pan_text, ela="ANOMALOUS_TAMPERING_INDICATOR")
    assert leg_ela["identity_trust_score"] < leg_clean["identity_trust_score"]
    assert pc_ela["trust_score"] < pc_clean["trust_score"]
    assert pc_ela["category_scores"][CAT_FORENSICS]["failed_count"] == 0


def test_06_marksheet_with_passport_like_regno_is_never_mislabeled_or_given_26():
    ms_text = (
        "ANNA UNIVERSITY\nSTATEMENT OF MARKS\nSEMESTER EXAMINATION\n"
        "Name: KAVYA RAMESH\nRegister Number: U24123456\n"
        "Subject Code: CS3401 Marks Obtained: 88 Total Marks: 100\n"
        "CGPA: 8.6 RESULT: PASS"
    )
    fields, cls, leg, pc = _run_pipeline(ms_text)
    assert cls["classification_state"] == "NON_ID_UNSUPPORTED"
    assert cls["document_type"] == "UNKNOWN / REQUIRES REVIEW"
    assert fields["document_type_hint"] is None
    assert fields["document_number"] is None
    assert fields["academic_metadata"]["register_number"] == "U24123456"
    assert fields["academic_metadata"]["institution_detected"] is True
    assert fields["academic_metadata"]["semester_detected"] is True
    assert fields["academic_metadata"]["marks_detected"] is True
    # Must NOT be relabeled as PASSPORT or earn identity structure points (26.0 bug fixed!)
    assert all(e["document_type"] != "PASSPORT" for e in leg["evidence_checks"])
    assert leg["identity_trust_score"] == 16.0
    assert pc["trust_score"] == 16.3
    assert pc["authenticity_verified"] is False


def test_06b_marksheet_student_name_label_strips_prefix():
    ms_text = (
        "ANNA UNIVERSITY\nMARKSHEET\nSEMESTER IV EXAMINATION\n"
        "Student Name: KAVYA RAMESH\nRegister Number: 2024103055\n"
        "Subject Code: CS3402 Maximum Marks: 100 Marks Obtained: 91"
    )
    fields, cls, leg, _ = _run_pipeline(ms_text)
    assert cls["classification_state"] == "NON_ID_UNSUPPORTED"
    assert fields["name"] == "KAVYA RAMESH"
    assert fields["document_number"] is None
    assert leg["identity_trust_score"] == 16.0


def test_06c_driving_licence_extracts_number_and_scores_consistently():
    dl_text = (
        "TRANSPORT DEPARTMENT\nUNION OF INDIA\nDRIVING LICENCE\n"
        "DL No: TN0120200012345\nName: MEERA IYER\nDOB: 22/08/1997\nAUTHORISATION TO DRIVE"
    )
    fields, cls, leg, pc = _run_pipeline(dl_text)
    assert cls["classification_state"] == "DRIVING_LICENSE"
    assert fields["document_type_hint"] == "DRIVING_LICENCE"
    assert fields["document_number"] == "TN0120200012345"
    assert leg["identity_trust_score"] == 26.0
    assert pc["trust_score"] == 23.8


def test_07_missing_evidence_reports_explicit_unavailable_state():
    _, _, leg, pc = _run_pipeline(
        "",
        forensic_executed=False,
        ocr_state="NOT_CONFIGURED",
        integrity_ok=None,
    )
    assert leg["risk_level"] == "INCONCLUSIVE"
    assert leg["insufficient_evidence"] is True
    assert leg["identity_trust_score"] == 0.0
    assert pc["trust_score"] == 0.0
    assert pc["category_scores"][CAT_INTEGRITY]["status"] == "NOT_AVAILABLE"
    assert pc["category_scores"][CAT_FORENSICS]["status"] == "NOT_AVAILABLE"


def test_08_scoring_engine_exception_withholds_score_instead_of_26():
    fb = _fallback_failed_assessment(FIXED_TS, "RuntimeError")
    assert fb["trust_score"] is None
    assert fb["trust_score"] != 26.0
    assert fb["score_interpretation"] == "INSUFFICIENT_EVIDENCE"
    assert fb["authenticity_verified"] is False
    assert fb["coverage_summary"]["engine_error"] == "RuntimeError"


def test_09_and_10_equivalent_profiles_match_and_different_profiles_differ():
    aadhaar_text = (
        "GOVERNMENT OF INDIA\nUNIQUE IDENTIFICATION AUTHORITY OF INDIA\n"
        "AADHAAR\nName: AARAV SHARMA\nDOB: 15/06/1998\nMALE\n2345 6789 0123"
    )
    pan_text = (
        "INCOME TAX DEPARTMENT\nGOVT. OF INDIA\nPERMANENT ACCOUNT NUMBER\n"
        "Name: PRIYA NAIR\nFather's Name: SURESH NAIR\nDOB: 10/02/1995\nABCDE1234F"
    )
    ms_text = (
        "ANNA UNIVERSITY\nSTATEMENT OF MARKS\nSEMESTER EXAMINATION\n"
        "Name: KAVYA RAMESH\nRegister Number: U24123456\nCGPA: 8.6"
    )
    _, _, leg_a, pc_a = _run_pipeline(aadhaar_text)
    _, _, leg_p, pc_p = _run_pipeline(pan_text)
    _, _, leg_m, pc_m = _run_pipeline(ms_text)
    # Equivalent offline single-doc evidence profiles legitimately produce equal scores
    assert leg_a["identity_trust_score"] == leg_p["identity_trust_score"] == 26.0
    assert pc_a["trust_score"] == pc_p["trust_score"] == 23.8
    # Unsupported marksheet with strictly less identity evidence scores lower honestly
    assert leg_m["identity_trust_score"] < leg_a["identity_trust_score"]
    assert pc_m["trust_score"] < pc_a["trust_score"]


def test_11_voter_id_epic_extracts_cleanly_without_passport_collision():
    epic_text = (
        "ELECTION COMMISSION OF INDIA\nELECTOR'S PHOTO IDENTITY CARD\n"
        "VOTER ID EPIC\nName: ROHAN DAS\nDOB: 12/04/1994\nXYZ1234567"
    )
    fields, cls, leg, pc = _run_pipeline(epic_text)
    assert cls["classification_state"] == "OTHER_SUPPORTED_ID"
    assert cls["document_type"] == "OTHER_SUPPORTED_ID"
    assert fields["document_type_hint"] == "OTHER_SUPPORTED_ID"
    assert fields["document_number"] == "XYZ1234567"
    assert fields["name"] == "ROHAN DAS"
    assert fields["dob"] == "12/04/1994"
    assert all(e["document_type"] != "PASSPORT" for e in leg["evidence_checks"])
    assert leg["identity_trust_score"] == 26.0
    assert pc["trust_score"] == 23.8


def test_12_invoice_has_no_academic_metadata_and_is_not_classified_as_id():
    inv_text = (
        "ACME SUPPLIES PVT LTD\nTAX INVOICE\n"
        "BILL TO: SAMPLE OFFICE\nSUBTOTAL: 1500\nTOTAL: 1770"
    )
    fields, cls, leg, pc = _run_pipeline(inv_text)
    assert cls["classification_state"] == "NON_ID_UNSUPPORTED"
    assert cls["document_type"] == "UNKNOWN / REQUIRES REVIEW"
    assert "academic_metadata" not in fields
    assert fields["document_number"] is None
    assert leg["identity_trust_score"] == 16.0
    assert pc["trust_score"] == 16.3


def test_13_classification_confusion_pairs_and_insufficient_evidence():
    cases = [
        (
            "ANNA UNIVERSITY\nSTATEMENT OF MARKS\nSEMESTER EXAMINATION\nRegister Number: U24123456\nCGPA: 8.6",
            "NON_ID_UNSUPPORTED",
            "UNKNOWN / REQUIRES REVIEW",
        ),
        (
            "INCOME TAX DEPARTMENT\nGOVT. OF INDIA\nPERMANENT ACCOUNT NUMBER\nName: PRIYA NAIR\nABCDE1234F",
            "NATIONAL_ID",
            "TAX_IDENTITY_PAN",
        ),
        (
            "GOVERNMENT OF INDIA\nUNIQUE IDENTIFICATION AUTHORITY OF INDIA\nAADHAAR\nName: AARAV SHARMA\n2345 6789 0123",
            "NATIONAL_ID",
            "NATIONAL_ID_AADHAAR",
        ),
        (
            "TRANSPORT DEPARTMENT\nUNION OF INDIA\nDRIVING LICENCE\nDL No: TN0120200012345\nName: MEERA IYER",
            "DRIVING_LICENSE",
            "DRIVING_LICENCE",
        ),
        (
            "ELECTION COMMISSION OF INDIA\nELECTOR'S PHOTO IDENTITY CARD\nVOTER ID EPIC\nXYZ1234567",
            "OTHER_SUPPORTED_ID",
            "OTHER_SUPPORTED_ID",
        ),
        (
            "REPUBLIC OF INDIA\nPASSPORT\nNationality: INDIAN\nPlace of Issue: CHENNAI\nA1234567",
            "PASSPORT",
            "PASSPORT",
        ),
        (
            "BLURRED FRAGMENT",
            "UNKNOWN",
            "UNKNOWN / REQUIRES REVIEW",
        ),
    ]
    for text, exp_state, exp_type in cases:
        fields = ocr_service._parse_structured_fields(text)
        cls = document_classifier.classify(text, fields, aspect_ratio=1.58)
        assert cls["classification_state"] == exp_state
        assert cls["document_type"] == exp_type


def test_14_duplicate_evidence_items_cannot_inflate_phase_c_score():
    doc = {"document_id": "DOC-1", "doc_type": "TAX_IDENTITY_PAN", "classification": {"classification_state": "NATIONAL_ID"}}
    ocr = {"document_id": "DOC-1", "analysis_state": "EXECUTED", "structured_fields": {"name": "PRIYA NAIR", "document_number": "ABCDE1234F"}}
    forensic = {"document_id": "DOC-1", "ela_anomaly_detected": "NO_ELA_ANOMALY_DETECTED", "analysis_executed": True}
    single = evidence_trust_engine.assess_case(
        documents=[doc],
        ocr_results=[ocr],
        forensics_results=[forensic],
        integrity_checks={"original_integrity_verified": True},
        assessment_timestamp=FIXED_TS,
    )
    duplicated = evidence_trust_engine.assess_case(
        documents=[doc, doc],
        ocr_results=[ocr, ocr],
        forensics_results=[forensic, forensic],
        integrity_checks={"original_integrity_verified": True},
        assessment_timestamp=FIXED_TS,
    )
    assert duplicated["trust_score"] == single["trust_score"]
    assert duplicated["verification_coverage"] == single["verification_coverage"]


def test_15_marksheet_14_field_extraction_and_arithmetic_match():
    ms_text = (
        "ANNA UNIVERSITY\n"
        "MADRAS INSTITUTE OF TECHNOLOGY\n"
        "STATEMENT OF MARKS\n"
        "Degree: B.E. Computer Science\n"
        "SEMESTER IV EXAMINATION\n"
        "APR/MAY 2025\n"
        "Student Name: KAVYA RAMESH\n"
        "Register Number: U24123456\n"
        "CS3401 Database Systems 88 100 PASS\n"
        "CS3402 Operating Systems 92 100 PASS\n"
        "CS3403 Computer Networks 80 100 PASS\n"
        "Total Marks: 260/300\n"
        "CGPA: 8.67\n"
        "Grade: A+\n"
        "Result: PASS"
    )
    fields, cls, leg, pc = _run_pipeline(ms_text)
    assert cls["classification_state"] == "NON_ID_UNSUPPORTED"
    assert cls["document_type"] == "UNKNOWN / REQUIRES REVIEW"
    assert fields["name"] == "KAVYA RAMESH"
    assert fields["document_number"] is None
    acad = fields["academic_metadata"]
    assert acad["register_number"] == "U24123456"
    assert acad["university_name"] == "ANNA UNIVERSITY"
    assert "INSTITUTE OF TECHNOLOGY" in acad["college_name"].upper()
    assert "B.E." in acad["degree_course"].upper()
    assert acad["semester"] == "IV"
    assert acad["exam_month_year"] == "APR/MAY 2025"
    assert len(acad["subjects"]) == 3
    assert acad["total_marks_obtained"] == 260
    assert acad["total_max_marks"] == 300
    assert acad["computed_subject_sum"] == 260
    assert acad["total_arithmetic_check"] == "MATCH"
    assert acad["result_status"] == "PASS"
    assert acad["cgpa"] == 8.67
    assert acad["grade"] == "A+"
    assert acad["authenticity_verified"] is False
    assert leg["identity_trust_score"] == 16.0
    assert pc["trust_score"] == 16.3


def test_16_marksheet_arithmetic_mismatch_and_missing_total_honesty():
    mismatch_text = (
        "ANNA UNIVERSITY\nSTATEMENT OF MARKS\nSEMESTER III\n"
        "Student Name: ARUN KUMAR\nRegister Number: U24987654\n"
        "CS3301 Algorithms 70 100 PASS\n"
        "CS3302 Discrete Math 75 100 PASS\n"
        "Total Marks: 160/200"
    )
    f_mis = ocr_service._parse_structured_fields(mismatch_text)
    assert f_mis["academic_metadata"]["computed_subject_sum"] == 145
    assert f_mis["academic_metadata"]["total_marks_obtained"] == 160
    assert f_mis["academic_metadata"]["total_arithmetic_check"] == "MISMATCH"

    partial_text = (
        "ANNA UNIVERSITY\nMARKSHEET\nSEMESTER I\n"
        "Student Name: PRIYA S\nRegister Number: U24112233\n"
        "MA3151 Engineering Maths"
    )
    f_part = ocr_service._parse_structured_fields(partial_text)
    acad_part = f_part["academic_metadata"]
    assert "total_marks_obtained" not in acad_part
    assert "subjects" not in acad_part
    assert acad_part["total_arithmetic_check"] == "NOT_AVAILABLE"


def test_17_marksheet_duplicate_subject_code_detection():
    dup_text = (
        "ANNA UNIVERSITY\nSTATEMENT OF MARKS\nSEMESTER IV\n"
        "Student Name: PRIYA S\nRegister Number: U24112233\n"
        "CS3401 Database Systems 80 100 PASS\n"
        "CS3401 Database Systems 80 100 PASS\n"
        "Total Marks: 160/200"
    )
    fields = ocr_service._parse_structured_fields(dup_text)
    acad = fields["academic_metadata"]
    assert acad["duplicate_subject_codes"] == ["CS3401"]
    assert acad["authenticity_verified"] is False

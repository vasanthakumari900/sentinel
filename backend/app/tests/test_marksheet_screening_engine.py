"""Stage 10 automated tests for the improved document screening engine (10 scenarios)."""
from __future__ import annotations

import io
import cv2
import numpy as np
from PIL import Image

from app.services.ai.document_classifier import document_classifier
from app.services.ai.evidence_trust_engine import (
    CAT_CONSISTENCY,
    CAT_EXTERNAL,
    CAT_FORENSICS,
    CAT_INTEGRITY,
    evidence_trust_engine,
)
from app.services.ai.image_forensics import ImageForensicEngine
from app.services.ai.ocr_service import ocr_service

FIXED_TS = "2026-12-29T12:00:00+00:00"

TWELFTH_MARKSHEET_TEXT = (
    "BOARD OF HIGHER SECONDARY EXAMINATION\n"
    "STATEMENT OF MARKS\n"
    "ST. MARY'S HIGHER SECONDARY SCHOOL\n"
    "Student Name: SAMPLE STUDENT A\n"
    "Register Number: 2456789\n"
    "Examination No: HS202499\n"
    "MAR 2024\n"
    "PHY101 Physics 90 100 PASS\n"
    "CHE102 Chemistry 88 100 PASS\n"
    "MAT103 Mathematics 92 100 PASS\n"
    "Total Marks: 270/300\n"
    "Result: PASS\n"
    "Date of Issue: 15/05/2024\n"
)


def _doc_entry(text: str, doc_id: str = "DOC-MS-1"):
    fields = ocr_service._parse_structured_fields(text)
    cls_out = document_classifier.classify(text, fields)
    doc = {"document_id": doc_id, "doc_type": cls_out["document_type"], "classification": cls_out}
    ocr = {
        "document_id": doc_id,
        "analysis_state": "EXECUTED" if text.strip() else "NOT_AVAILABLE",
        "extracted_text": text,
        "structured_fields": fields,
    }
    return doc, ocr, fields, cls_out


def _clean_forensic(doc_id: str = "DOC-MS-1", ela: str = "NO_ELA_ANOMALY_DETECTED", meta_status: str = "METADATA_ABSENT_NOT_FRAUD", meta_cls: str = "INFORMATIONAL", executed: bool = True):
    return {
        "document_id": doc_id,
        "analysis_executed": executed,
        "ela_anomaly_detected": ela,
        "copy_move_clones_found": 0,
        "metadata_analysis": {"status": meta_status, "classification": meta_cls, "absence_is_fraud": False},
        "resampling_analysis": {"status": "NO_STRONG_RESAMPLING_CUE", "scoring_eligible": False, "recommended_weight": 0.0},
        "copy_move_geometry": {"geometric_consistency_status": "NO_CLONE_CLUSTER_DETECTED"},
        "quality_meta": {"quality_status": "GOOD", "laplacian_blur_score": 210.0},
        "preprocessing_meta": (
            {
                "original_bytes_modified": False,
                "perspective_correction_status": "NOT_NEEDED_FULL_FRAME",
                "deskew_applied": False,
                "boundary": {"boundary_detected": True, "notes": "Quad detected."},
            }
            if executed
            else {}
        ),
    }


def test_01_original_looking_12th_marksheet_clean_internal_checks():
    doc, ocr, fields, cls_out = _doc_entry(TWELFTH_MARKSHEET_TEXT)
    assert cls_out["detected_category"] == "EDUCATIONAL_MARKSHEET"
    assert cls_out["authenticity_verified"] is False
    acad = fields["academic_metadata"]
    assert acad["register_number"] == "2456789"
    assert acad["examination_number"] == "HS202499"
    assert acad["board_name"] == "BOARD OF HIGHER SECONDARY EXAMINATION"
    assert acad["school_name"] == "ST. MARY'S HIGHER SECONDARY SCHOOL"
    assert acad["exam_year"] == "2024"
    assert acad["date_of_issue"] == "15/05/2024"
    assert acad["total_arithmetic_check"] == "MATCH"
    assert fields["normalized_fields"]["school_name"] == "ST. MARY'S HIGHER SECONDARY SCHOOL"
    assert fields["field_status"]["register_number"] == "EXTRACTED"

    res = evidence_trust_engine.assess_case(
        documents=[doc],
        ocr_results=[ocr],
        forensics_results=[_clean_forensic()],
        integrity_checks={"original_integrity_verified": True},
        assessment_timestamp=FIXED_TS,
    )
    assert res["authenticity_verified"] is False
    assert res["category_scores"][CAT_INTEGRITY]["integrity_breakdown"]
    assert len(res["category_scores"][CAT_INTEGRITY]["integrity_breakdown"]) == 6
    ms_con = res["category_scores"][CAT_CONSISTENCY]["marksheet_consistency"]
    assert ms_con["outcome"] == "MATCH"
    assert ms_con["trusted_comparison_status"] == "NOT_APPLICABLE"
    # No trusted external reference means zero identity-verification points are awarded.
    assert res["category_scores"][CAT_CONSISTENCY]["points_earned"] == 0.0
    ext_cat = res["category_scores"][CAT_EXTERNAL]
    assert ext_cat["display_status"] == "UNVERIFIED"
    assert "authorized verification source was unavailable" in ext_cat["explanation"]
    summary = res["coverage_summary"]["final_assessment_summary"]
    assert summary["detected_document_type"] == "EDUCATIONAL_MARKSHEET"
    assert summary["external_verification_status"] == "UNVERIFIED"
    assert summary["internal_checks_prove_authenticity"] is False


def test_02_marksheet_insufficient_ocr_quality():
    doc, ocr, fields, _ = _doc_entry("")
    assert fields["field_status"]["name"] == "OCR_FAILED"
    assert fields["field_confidence"]["name"] == 0.0
    res = evidence_trust_engine.assess_case(
        documents=[doc],
        ocr_results=[ocr],
        forensics_results=[_clean_forensic(executed=False)],
        integrity_checks={"original_integrity_verified": None},
        assessment_timestamp=FIXED_TS,
    )
    assert res["coverage_summary"]["final_assessment_summary"]["outcome"] == "REVIEW_REQUIRED"
    assert res["trust_score"] == 0.0


def test_03_missing_identity_fields_not_treated_as_mismatch():
    sparse = "BOARD OF HIGHER SECONDARY EXAMINATION\nSTATEMENT OF MARKS\nResult: PASS\n"
    doc, ocr, fields, _ = _doc_entry(sparse)
    assert fields["field_status"]["name"] == "MISSING_NOT_FOUND"
    res = evidence_trust_engine.assess_case(
        documents=[doc],
        ocr_results=[ocr],
        forensics_results=[_clean_forensic()],
        integrity_checks={"original_integrity_verified": True},
        assessment_timestamp=FIXED_TS,
    )
    ms_con = res["category_scores"][CAT_CONSISTENCY]["marksheet_consistency"]
    assert ms_con["outcome"] in ("INSUFFICIENT_EVIDENCE", "NOT_APPLICABLE")
    assert res["coverage_summary"]["failed_count"] == 0


def test_04_inconsistent_extracted_fields_mismatch():
    bad_total = TWELFTH_MARKSHEET_TEXT.replace("Total Marks: 270/300", "Total Marks: 299/300")
    doc, ocr, fields, _ = _doc_entry(bad_total)
    assert fields["academic_metadata"]["total_arithmetic_check"] == "MISMATCH"
    res = evidence_trust_engine.assess_case(
        documents=[doc],
        ocr_results=[ocr],
        forensics_results=[_clean_forensic()],
        integrity_checks={"original_integrity_verified": True},
        assessment_timestamp=FIXED_TS,
    )
    assert res["category_scores"][CAT_CONSISTENCY]["marksheet_consistency"]["outcome"] == "MISMATCH"
    assert res["coverage_summary"]["final_assessment_summary"]["outcome"] == "POTENTIAL_MANIPULATION_DETECTED"


def test_05_modified_image_regions_flagged_without_claiming_forgery():
    doc, ocr, _, _ = _doc_entry(TWELFTH_MARKSHEET_TEXT)
    res = evidence_trust_engine.assess_case(
        documents=[doc],
        ocr_results=[ocr],
        forensics_results=[_clean_forensic(ela="ANOMALOUS_TAMPERING_INDICATOR")],
        integrity_checks={"original_integrity_verified": True},
        assessment_timestamp=FIXED_TS,
    )
    assert res["category_scores"][CAT_FORENSICS]["forensic_interpretation"] == "Potential manipulation indicators detected."
    assert res["category_scores"][CAT_FORENSICS]["failed_count"] == 0
    assert res["coverage_summary"]["final_assessment_summary"]["outcome"] == "POTENTIAL_MANIPULATION_DETECTED"


def test_06_recompressed_image_stays_inconclusive():
    doc, ocr, _, _ = _doc_entry(TWELFTH_MARKSHEET_TEXT)
    res = evidence_trust_engine.assess_case(
        documents=[doc],
        ocr_results=[ocr],
        forensics_results=[_clean_forensic(ela="SUSPICIOUS_RECOMPRESSION")],
        integrity_checks={"original_integrity_verified": True},
        assessment_timestamp=FIXED_TS,
    )
    assert res["category_scores"][CAT_FORENSICS]["forensic_interpretation"] == "Insufficient evidence for a conclusion."
    assert res["category_scores"][CAT_FORENSICS]["failed_count"] == 0


def test_07_missing_metadata_never_fraud():
    buf = io.BytesIO()
    Image.new("RGB", (320, 220), (245, 245, 245)).save(buf, format="JPEG")
    meta = ImageForensicEngine.analyze_metadata(buf.getvalue())
    assert meta["status"] == "METADATA_ABSENT_NOT_FRAUD"
    assert meta["classification"] == "INFORMATIONAL"
    assert meta["absence_is_fraud"] is False


def test_08_unavailable_external_verification_scores_zero_not_fraud():
    doc, ocr, _, _ = _doc_entry(TWELFTH_MARKSHEET_TEXT)
    res = evidence_trust_engine.assess_case(
        documents=[doc],
        ocr_results=[ocr],
        forensics_results=[_clean_forensic()],
        integrity_checks={"original_integrity_verified": True},
        external_verification_results=[],
        assessment_timestamp=FIXED_TS,
    )
    assert res["category_scores"][CAT_EXTERNAL]["points_earned"] == 0.0
    assert res["category_scores"][CAT_EXTERNAL]["failed_count"] == 0
    assert res["category_scores"][CAT_EXTERNAL]["display_status"] == "UNVERIFIED"


def test_09_insufficient_evidence_and_determinism():
    doc, ocr, _, _ = _doc_entry("Random blurry words only")
    a = evidence_trust_engine.assess_case(
        documents=[doc],
        ocr_results=[ocr],
        forensics_results=[_clean_forensic(executed=False)],
        integrity_checks={"original_integrity_verified": None},
        assessment_timestamp=FIXED_TS,
    )
    b = evidence_trust_engine.assess_case(
        documents=[doc],
        ocr_results=[ocr],
        forensics_results=[_clean_forensic(executed=False)],
        integrity_checks={"original_integrity_verified": None},
        assessment_timestamp=FIXED_TS,
    )
    assert a == b
    assert a["verification_coverage"] == 0.0
    assert a["coverage_summary"]["final_assessment_summary"]["outcome"] == "REVIEW_REQUIRED"


def test_10_conflicting_forensic_indicators_stay_diagnostic_only():
    doc, ocr, _, _ = _doc_entry(TWELFTH_MARKSHEET_TEXT)
    f_conflict = _clean_forensic(ela="NO_ELA_ANOMALY_DETECTED", meta_status="EDITING_SOFTWARE_TAG_PRESENT", meta_cls="SUSPICIOUS")
    res = evidence_trust_engine.assess_case(
        documents=[doc],
        ocr_results=[ocr],
        forensics_results=[f_conflict],
        integrity_checks={"original_integrity_verified": True},
        assessment_timestamp=FIXED_TS,
    )
    assert res["category_scores"][CAT_FORENSICS]["failed_count"] == 0
    assert res["category_scores"][CAT_FORENSICS]["method_summaries"]["resampling_fft"]["limitation"]
    assert res["coverage_summary"]["final_assessment_summary"]["outcome"] == "POTENTIAL_MANIPULATION_DETECTED"


def test_11_pii_redactor_preserves_identity_consistency_prose_and_redacts_real_ids():
    from app.services.security.pii_redactor import redact_pii

    assert "Identity Consistency" in redact_pii("1 inconclusive item(s) in Identity Consistency")
    assert "REDACTED" in redact_pii("passport A1234567")
    assert "REDACTED" in redact_pii("identity 98765432")

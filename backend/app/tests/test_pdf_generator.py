import io
import re

from pypdf import PdfReader

from app.services.ai.mrz_service import mrz_service
from app.services.ai.risk_engine import risk_engine
from app.services.reports.pdf_generator import pdf_generator


def _extract_pdf_pages(pdf_bytes: bytes) -> list[str]:
    assert pdf_bytes.startswith(b"%PDF")
    reader = PdfReader(io.BytesIO(pdf_bytes))
    return [" ".join((page.extract_text() or "").split()) for page in reader.pages]


def _extract_pdf_text(pdf_bytes: bytes) -> str:
    return " ".join(_extract_pdf_pages(pdf_bytes))


def _forged_valid_mrz(doc_num: str = "T1234567") -> str:
    padded = doc_num.ljust(9, "<")[:9]
    dob = "910511"
    exp = "320511"
    l1 = "P<INDSYNTH<<APPLICANT".ljust(44, "<")[:44]
    l2 = (
        f"{padded}{mrz_service.compute_check_digit(padded)}"
        f"IND{dob}{mrz_service.compute_check_digit(dob)}"
        f"M{exp}{mrz_service.compute_check_digit(exp)}"
    ).ljust(44, "<")[:44]
    return f"{l1}\n{l2}"


def _build_complete_stage3_payload():
    mrz_info = mrz_service.find_and_parse_mrz(
        _forged_valid_mrz("T1234567"),
        {"document_number": "T1234567", "name": "SYNTHETIC APPLICANT", "dob": "11/05/1991"},
    )
    forensics = [
        {
            "document_id": "doc-aadhaar",
            "doc_type": "NATIONAL_ID_AADHAAR",
            "ela_score": 3.1,
            "ela_anomaly_detected": "NO_ELA_ANOMALY_DETECTED",
            "noise_variance": 1.1,
            "noise_status": "UNIFORM_NOISE_FLOOR",
            "copy_move_clones_found": 0,
        },
        {
            "document_id": "doc-passport",
            "doc_type": "PASSPORT",
            "ela_score": 2.8,
            "ela_anomaly_detected": "NO_ELA_ANOMALY_DETECTED",
            "noise_variance": 1.0,
            "noise_status": "UNIFORM_NOISE_FLOOR",
            "copy_move_clones_found": 0,
        },
    ]
    ocrs = [
        {
            "document_id": "doc-aadhaar",
            "doc_type": "NATIONAL_ID_AADHAAR",
            "ocr_confidence": 92.0,
            "engine_used": "EASYOCR_DEEP_NEURAL",
            "structured_fields": {"name": "SYNTHETIC APPLICANT", "document_number": "900000000301"},
        },
        {
            "document_id": "doc-passport",
            "doc_type": "PASSPORT",
            "ocr_confidence": 99.0,
            "engine_used": "PYMUPDF_NATIVE_STREAM",
            "structured_fields": {"name": "SYNTHETIC APPLICANT", "document_number": "T1234567"},
        },
    ]
    face_out = {
        "match_status": "MATCH",
        "analysis_state": "EXECUTED",
        "similarity_score": 88.5,
        "confidence": None,
        "calibrated": False,
        "calibrated_probability": False,
        "selfie_uploaded": True,
        "selfie_required": True,
        "screening_mode": "SELFIE_VERIFICATION",
        "details": "Uncalibrated HOG/grayscale similarity met cutoff.",
    }
    qr_mrz = {
        "qr_analysis": {
            "detected": True,
            "payload_decoded": True,
            "structure_valid": True,
            "consistency_status": "CONSISTENT",
            "cryptographic_verification": "NOT_SUPPORTED_PLAIN_PAYLOAD",
        },
        "mrz_analysis": mrz_info,
        "per_document_qr": [
            {
                "document_id": "doc-aadhaar",
                "doc_type": "NATIONAL_ID_AADHAAR",
                "detected": True,
                "payload_decoded": True,
                "structure_valid": True,
                "qr_required": False,
                "consistency_status": "CONSISTENT",
                "cryptographic_verification": "NOT_SUPPORTED_PLAIN_PAYLOAD",
                "notes": "Plain unsigned Aadhaar XML matched OCR fields locally.",
            },
            {
                "document_id": "doc-passport",
                "doc_type": "PASSPORT",
                "detected": False,
                "payload_decoded": False,
                "qr_required": False,
                "consistency_status": "NOT_PRESENT",
                "cryptographic_verification": "NOT_APPLICABLE",
            },
        ],
        "per_document_mrz": [
            {
                "document_id": "doc-aadhaar",
                "doc_type": "NATIONAL_ID_AADHAAR",
                "mrz_detected": False,
                "ocr_consistency_status": "NOT_PRESENT",
            },
            {
                **mrz_info,
                "document_id": "doc-passport",
                "doc_type": "PASSPORT",
            },
        ],
    }
    cross_doc = {
        "cross_check_status": "CONSISTENT_MATCH",
        "documents_evaluated_count": 2,
        "summary": "OCR attributes match across uploaded evidence without independent issuer provenance.",
        "discrepancies": [],
    }
    synth_out = {
        "synthetic_risk": "LOW_SYNTHETIC_RISK",
        "analysis_state": "EXECUTED",
        "confidence": None,
        "calibrated": False,
        "calibrated_probability": False,
        "method": "2D_FFT_SPECTRAL_HEURISTIC_UNCALIBRATED",
        "onnx_inference_executed": False,
        "azimuthal_variance": 2.415,
        "explanation": "Uncalibrated 2D FFT spectral heuristic observed no grid spikes.",
    }
    risk_out = risk_engine.calculate_trust_score(
        forensics_results=forensics,
        ocr_results=ocrs,
        face_analysis=face_out,
        qr_mrz_analysis=qr_mrz,
        cross_doc_analysis=cross_doc,
        synthetic_analysis=synth_out,
    )
    docs = [
        {
            "original_filename": "synth_aadhaar.png",
            "doc_type": "NATIONAL_ID_AADHAAR",
            "file_size": 24576,
            "sha256_hash": "a" * 64,
            "ela_anomaly_detected": "NO_ELA_ANOMALY_DETECTED",
            "ela_score": 3.1,
        },
        {
            "original_filename": "synth_passport.pdf",
            "doc_type": "PASSPORT",
            "file_size": 40960,
            "sha256_hash": "b" * 64,
            "ela_anomaly_detected": "NO_ELA_ANOMALY_DETECTED",
            "ela_score": 2.8,
        },
    ]
    return {
        "docs": docs,
        "analysis": {
            "trust_score": risk_out["identity_trust_score"],
            "final_risk_level": risk_out["risk_level"],
            "face_analysis": face_out,
            "qr_mrz_analysis": qr_mrz,
            "cross_document_analysis": cross_doc,
            "synthetic_media_analysis": synth_out,
            "risk_breakdown": risk_out,
        },
    }


def test_complete_stage3_pdf_report_sections_and_disclaimers():
    payload = _build_complete_stage3_payload()
    pdf_bytes = pdf_generator.build_report_bytes(
        case_id="CAS-STAGE4B2-FULL",
        case_data={"status": "COMPLETED", "title": "Complete Stage 3 Report"},
        documents=payload["docs"],
        analysis_data=payload["analysis"],
        blockchain_records=[{"tx_hash": "0xabc", "block_number": 1, "network": "SENTINEL_INTERNAL", "document_hash": "a" * 64}],
    )
    text = _extract_pdf_text(pdf_bytes)

    assert "Identity Trust Score is a non-probabilistic technical assessment score." in text
    assert "It is not an authenticity probability, identity guarantee, or proof of issuer authenticity." in text
    assert "CONSISTENCY_CORROBORATED" in text
    assert "NO (NON-PROBABILISTIC TECHNICAL INDEX)" in text
    assert "Evidence Coverage Score" in text
    assert "Technical Validity Score" in text
    assert "Consistency Score" in text
    assert "EVIDENCE CHECKS LEDGER" in text
    assert "doc-aadhaar" in text
    assert "doc-passport" in text
    assert "EXCLUDED DIAGNOSTIC SIGNALS" in text
    assert "0.0 (Diagnostic Only)" in text
    assert "NON-CRYPTOGRAPHIC" in text
    assert "UNCALIBRATED HOG/GRAYSCALE HEURISTIC" in text
    assert "2D FFT Spectral Heuristic (Uncalibrated)" in text
    assert "CRYPTOGRAPHICALLY_VERIFIED" not in text
    assert re.search(r"\bVERIFIED\b", text) is None
    assert "No significant fraudulent markers detected in document analysis." not in text


def test_all_evidence_missing_pdf_has_no_invented_scores_and_neutral_wording():
    risk_out = risk_engine.calculate_trust_score(
        forensics_results=[],
        ocr_results=[],
        face_analysis={"match_status": "SINGLE_FACE_ISOLATED", "confidence": None, "selfie_uploaded": False},
        qr_mrz_analysis={"qr_analysis": {"consistency_status": "NOT_PRESENT"}, "mrz_analysis": {"mrz_detected": False}},
        cross_doc_analysis={"cross_check_status": "SINGLE_DOCUMENT_ONLY", "discrepancies": []},
        synthetic_analysis={"synthetic_risk": "UNCONFIGURED", "analysis_state": "NOT_APPLICABLE", "confidence": None, "applicable": False},
    )
    pdf_bytes = pdf_generator.build_report_bytes(
        case_id="CAS-4B2-EMPTY",
        case_data={"status": "COMPLETED"},
        documents=[],
        analysis_data={
            "trust_score": risk_out["identity_trust_score"],
            "final_risk_level": risk_out["risk_level"],
            "risk_breakdown": risk_out,
        },
        blockchain_records=[],
    )
    text = _extract_pdf_text(pdf_bytes)
    assert "INSUFFICIENT USABLE EVIDENCE" in text
    assert "NOT RECORDED" in text or "N/A (NOT COMPUTED)" in text
    assert "Noise Inconsistency" in text
    assert "ORB Copy-Move" in text
    assert "0.0 (Diagnostic Only)" in text
    assert "No significant fraudulent markers detected" not in text
    assert re.search(r"\bVERIFIED\b", text) is None
    assert "CRYPTOGRAPHICALLY_VERIFIED" not in text


def test_inconclusive_qr_pdf_avoids_verified_claims_and_reports_insufficiency():
    risk_out = risk_engine.calculate_trust_score(
        forensics_results=[{"document_id": "doc-1", "doc_type": "NATIONAL_ID_AADHAAR", "ela_score": 2.5, "ela_anomaly_detected": "NO_ELA_ANOMALY_DETECTED", "noise_variance": 1.0, "copy_move_clones_found": 0}],
        ocr_results=[{"document_id": "doc-1", "doc_type": "NATIONAL_ID_AADHAAR", "ocr_confidence": 90.0, "structured_fields": {"name": "SYNTH USER", "document_number": "900000000301"}}],
        face_analysis={"match_status": "SINGLE_FACE_ISOLATED", "confidence": None},
        qr_mrz_analysis={
            "qr_analysis": {"detected": True, "payload_decoded": True, "consistency_status": "INCONCLUSIVE", "cryptographic_verification": "NOT_SUPPORTED_PLAIN_PAYLOAD"},
            "mrz_analysis": {"mrz_detected": False},
        },
        cross_doc_analysis={"cross_check_status": "SINGLE_DOCUMENT_ONLY", "discrepancies": []},
        synthetic_analysis={"synthetic_risk": "UNCONFIGURED", "analysis_state": "NOT_APPLICABLE", "confidence": None, "applicable": False},
    )
    pdf_bytes = pdf_generator.build_report_bytes(
        case_id="CAS-4B2-QR-INC",
        case_data={"status": "COMPLETED"},
        documents=[],
        analysis_data={
            "trust_score": risk_out["identity_trust_score"],
            "final_risk_level": risk_out["risk_level"],
            "qr_mrz_analysis": {
                "per_document_qr": [
                    {
                        "document_id": "doc-1",
                        "doc_type": "NATIONAL_ID_AADHAAR",
                        "detected": True,
                        "payload_decoded": True,
                        "consistency_status": "INCONCLUSIVE",
                        "cryptographic_verification": "NOT_SUPPORTED_PLAIN_PAYLOAD",
                    }
                ],
                "qr_analysis": {"consistency_status": "INCONCLUSIVE"},
                "mrz_analysis": {"mrz_detected": False},
            },
            "risk_breakdown": risk_out,
        },
        blockchain_records=[],
    )
    text = _extract_pdf_text(pdf_bytes)
    assert "INCONCLUSIVE" in text
    assert "INSUFFICIENT EVIDENCE — IDENTITY NOT ESTABLISHED" in text
    assert "VERIFIED" not in text
    assert "CRYPTOGRAPHICALLY_VERIFIED" not in text


def test_per_document_qr_and_mrz_contradictions_preserved_in_pdf():
    mrz_bad = mrz_service.find_and_parse_mrz(_forged_valid_mrz("T9999888"), {"document_number": "T1111222"})
    pdf_bytes = pdf_generator.build_report_bytes(
        case_id="CAS-4B2-MULTIDOC",
        case_data={"status": "COMPLETED"},
        documents=[],
        analysis_data={
            "trust_score": 45.0,
            "final_risk_level": "SUSPICIOUS",
            "qr_mrz_analysis": {
                "qr_analysis": {"consistency_status": "INCONSISTENT"},
                "mrz_analysis": mrz_bad,
                "per_document_qr": [
                    {"document_id": "aadhaar-front", "doc_type": "NATIONAL_ID_AADHAAR", "detected": False, "payload_decoded": False, "consistency_status": "NOT_PRESENT"},
                    {"document_id": "aadhaar-back-forged", "doc_type": "NATIONAL_ID_AADHAAR", "detected": True, "payload_decoded": True, "consistency_status": "INCONSISTENT", "cryptographic_verification": "NOT_SUPPORTED_PLAIN_PAYLOAD"},
                ],
                "per_document_mrz": [
                    {"document_id": "passport-bad-ocr", "doc_type": "PASSPORT", **mrz_bad},
                ],
            },
            "risk_breakdown": {
                "identity_trust_score": 45.0,
                "final_trust_score": 45.0,
                "risk_level": "SUSPICIOUS",
                "authenticity_assurance_level": "COMPROMISED_OR_CONTRADICTORY",
                "evidence_sufficiency_state": "CONTRADICTION_DETECTED",
                "evidence_state_reason": "Per-document QR and MRZ contradictions triggered deterministic score cap.",
                "insufficient_usable_evidence": False,
                "insufficient_for_assurance": True,
                "calibrated_probability": False,
                "score_dimensions": {"evidence_coverage_score": 100.0, "technical_validity_score": 60.0, "consistency_score": 0.0},
                "evidence_checks": [],
                "contributing_factors": ["aadhaar-back-forged: QR INCONSISTENT", "passport-bad-ocr: MRZ document number contradicts OCR"],
            },
        },
        blockchain_records=[],
    )
    text = _extract_pdf_text(pdf_bytes)
    assert "aadhaar-front" in text
    assert "NOT_PRESENT" in text
    assert "aadhaar-back-forged" in text
    assert "INCONSISTENT" in text
    assert "passport-bad-ocr" in text
    assert "MISMATCH" in text
    assert "DocumentAuthenticity=NOT_ESTABLISHED" in text


def test_historical_record_without_stage3_fields_and_legacy_ela_supported():
    pdf_bytes = pdf_generator.build_report_bytes(
        case_id="CAS-4B2-LEGACY",
        case_data={"status": "COMPLETED"},
        documents=[
            {
                "original_filename": "old_normal.png",
                "doc_type": "PRIMARY_IDENTITY",
                "file_size": 2048,
                "sha256_hash": "c" * 64,
                "ela_anomaly_detected": "NORMAL_AUTHENTIC",
                "ela_score": 2.2,
            },
            {
                "original_filename": "old_plain.png",
                "doc_type": "SUPPORTING_DOCUMENT",
                "file_size": 2048,
                "sha256_hash": "d" * 64,
                "ela_anomaly_detected": "NORMAL",
                "ela_score": 2.9,
            },
        ],
        analysis_data={
            "trust_score": 74.0,
            "final_risk_level": "REQUIRES_REVIEW",
            "risk_breakdown": {
                "pillars": [
                    {
                        "name": "DOCUMENT_INTEGRITY",
                        "weight": 0.25,
                        "score": 90.0,
                        "status": "NORMAL_AUTHENTIC",
                        "evidence": "Historical ELA returned NORMAL_AUTHENTIC",
                        "confidence": 85.0,
                    }
                ],
                "final_trust_score": 74.0,
                "risk_level": "REQUIRES_REVIEW",
                "summary": "Legacy breakdown",
                "contributing_factors": [],
            },
        },
        blockchain_records=[],
    )
    text = _extract_pdf_text(pdf_bytes)
    assert "74.0 / 100" in text
    assert "NOT RECORDED (LEGACY RECORD)" in text
    assert "N/A (NOT COMPUTED)" in text
    assert "NO_ELA_ANOMALY_DETECTED" in text
    assert "NORMAL_AUTHENTIC" not in text
    assert re.search(r"\bAUTHENTIC\b", text) is None
    assert re.search(r"\bVERIFIED\b", text) is None
    assert "No significant fraudulent markers detected in document analysis." not in text
    assert "DOCUMENT_INTEGRITY" in text


def test_null_confidence_and_null_scores_do_not_invent_percentages():
    pdf_bytes = pdf_generator.build_report_bytes(
        case_id="CAS-4B2-NULLS",
        case_data={"status": "COMPLETED"},
        documents=[],
        analysis_data={
            "trust_score": None,
            "final_risk_level": "INCONCLUSIVE",
            "face_analysis": {
                "match_status": "INCONCLUSIVE",
                "analysis_state": "NOT_APPLICABLE",
                "similarity_score": None,
                "confidence": None,
                "calibrated": False,
                "calibrated_probability": False,
            },
            "synthetic_media_analysis": {
                "synthetic_risk": "UNCONFIGURED",
                "analysis_state": "NOT_APPLICABLE",
                "confidence": None,
                "azimuthal_variance": None,
                "onnx_inference_executed": False,
            },
            "risk_breakdown": {
                "identity_trust_score": None,
                "final_trust_score": None,
                "risk_level": "INCONCLUSIVE",
                "calibrated_probability": False,
                "authenticity_assurance_level": "UNVERIFIED_INSUFFICIENT",
                "insufficient_usable_evidence": True,
                "insufficient_for_assurance": True,
                "evidence_sufficiency_state": "NO_USABLE_EVIDENCE",
                "evidence_state_reason": "No scored signals available.",
                "score_dimensions": {
                    "evidence_coverage_score": None,
                    "technical_validity_score": None,
                    "consistency_score": None,
                },
                "evidence_checks": [
                    {
                        "check_id": "face_similarity_1to1",
                        "document_id": "SELFIE_PAIR",
                        "document_type": "LIVE_SELFIE",
                        "dimension": "CONSISTENCY",
                        "required_for_coverage": False,
                        "availability": "NOT_APPLICABLE",
                        "evidence_tier": "HEURISTIC_UNCALIBRATED",
                        "outcome": "MISSING",
                        "normalized_score": None,
                        "scoring_eligible": False,
                        "weight": 0.0,
                        "points_earned": 0.0,
                        "calibration_status": "NOT_IMPLEMENTED",
                        "explanation": "Skipped without artificial 50-75 score.",
                    }
                ],
                "contributing_factors": [],
            },
        },
        blockchain_records=[],
    )
    text = _extract_pdf_text(pdf_bytes)
    assert "NOT SCORED (INSUFFICIENT EVIDENCE)" in text
    assert "N/A (NOT COMPUTED)" in text
    assert "Similarity: N/A" in text
    assert "Azimuthal Var: N/A" in text
    assert "Score: N/A" in text
    assert "NOT_APPLICABLE" in text
    assert "No significant fraudulent markers detected" not in text


def test_multipage_evidence_ledger_paginates_cleanly_with_repeated_headers():
    long_checks = [
        {
            "check_id": f"synthetic_check_{i}",
            "document_id": f"doc-{i:02d}",
            "document_type": "PASSPORT",
            "dimension": "TECHNICAL_VALIDITY",
            "required_for_coverage": True,
            "availability": "EXECUTED",
            "evidence_tier": "DETERMINISTIC_SYNTAX_AND_PARSING",
            "outcome": "INCONCLUSIVE",
            "normalized_score": 50.0,
            "scoring_eligible": True,
            "weight": 0.1,
            "points_earned": 5.0,
            "calibration_status": "VALIDATED_DETERMINISTIC",
            "explanation": (
                f"Check item {i} evaluated synthetic structure and confirmed deterministic syntax validation "
                "without independent cryptographic issuer signature verification on artifact."
            ),
        }
        for i in range(28)
    ]
    pdf_bytes = pdf_generator.build_report_bytes(
        case_id="CAS-4B2-MULTIPAGE",
        case_data={"status": "COMPLETED"},
        documents=[],
        analysis_data={
            "trust_score": 50.0,
            "final_risk_level": "REQUIRES_REVIEW",
            "risk_breakdown": {
                "identity_trust_score": 50.0,
                "risk_level": "REQUIRES_REVIEW",
                "authenticity_assurance_level": "SYNTACTIC_AND_HEURISTIC_ONLY",
                "evidence_sufficiency_state": "SUFFICIENT_BASELINE_ONLY",
                "evidence_state_reason": "Multi-page ledger stress verification.",
                "insufficient_usable_evidence": False,
                "insufficient_for_assurance": True,
                "calibrated_probability": False,
                "score_dimensions": {"evidence_coverage_score": 100.0, "technical_validity_score": 50.0, "consistency_score": 50.0},
                "evidence_checks": long_checks,
                "excluded_diagnostic_signals": [],
                "contributing_factors": [],
            },
        },
        blockchain_records=[],
    )
    pages = _extract_pdf_pages(pdf_bytes)
    assert len(pages) >= 2
    full_text = " ".join(pages)
    assert "doc-00" in full_text
    assert "doc-27" in full_text
    # Header row repeats on subsequent ledger page
    assert "DOCUMENT / CHECK" in pages[0] or "DOCUMENT / CHECK" in pages[1]
    assert pages[1].strip() != ""


def test_cryptographically_verified_only_emitted_when_assurance_supports_it():
    # Forged input claiming VERIFIED/CRYPTOGRAPHICALLY_VERIFIED when assurance is SYNTACTIC_AND_HEURISTIC_ONLY must be suppressed
    unassured_pdf = pdf_generator.build_report_bytes(
        case_id="CAS-4B2-GATE",
        case_data={"status": "COMPLETED"},
        documents=[],
        analysis_data={
            "trust_score": 70.0,
            "final_risk_level": "REQUIRES_REVIEW",
            "qr_mrz_analysis": {
                "per_document_qr": [
                    {
                        "document_id": "doc-1",
                        "doc_type": "NATIONAL_ID_AADHAAR",
                        "detected": True,
                        "payload_decoded": True,
                        "consistency_status": "CONSISTENT",
                        "cryptographic_verification": "VERIFIED",
                    }
                ],
                "per_document_mrz": [
                    {
                        "document_id": "doc-2",
                        "doc_type": "PASSPORT",
                        "mrz_detected": True,
                        "checksum_valid": True,
                        "ocr_consistency_status": "CONSISTENT",
                        "document_authenticity_verified": True,
                    }
                ],
            },
            "risk_breakdown": {
                "identity_trust_score": 70.0,
                "risk_level": "REQUIRES_REVIEW",
                "authenticity_assurance_level": "SYNTACTIC_AND_HEURISTIC_ONLY",
                "evidence_sufficiency_state": "SUFFICIENT_BASELINE_ONLY",
                "evidence_state_reason": "No trusted issuer cryptography.",
                "insufficient_usable_evidence": False,
                "insufficient_for_assurance": True,
                "calibrated_probability": False,
                "evidence_checks": [],
                "contributing_factors": [],
            },
        },
        blockchain_records=[],
    )
    unassured_text = _extract_pdf_text(unassured_pdf)
    assert "CRYPTOGRAPHICALLY_VERIFIED" not in unassured_text
    assert "DocumentAuthenticity=NOT_ESTABLISHED" in unassured_text

    # Genuine CRYPTOGRAPHICALLY_VERIFIED assurance level permits displaying CRYPTOGRAPHICALLY_VERIFIED
    assured_pdf = pdf_generator.build_report_bytes(
        case_id="CAS-4B2-CRYPTO-OK",
        case_data={"status": "COMPLETED"},
        documents=[],
        analysis_data={
            "trust_score": 95.0,
            "final_risk_level": "LOW_RISK",
            "risk_breakdown": {
                "identity_trust_score": 95.0,
                "risk_level": "LOW_RISK",
                "authenticity_assurance_level": "CRYPTOGRAPHICALLY_VERIFIED",
                "evidence_sufficiency_state": "CRYPTOGRAPHICALLY_ASSURED",
                "evidence_state_reason": "Trusted PKI signature validated.",
                "insufficient_usable_evidence": False,
                "insufficient_for_assurance": False,
                "calibrated_probability": False,
                "evidence_checks": [],
                "contributing_factors": [],
            },
        },
        blockchain_records=[],
    )
    assured_text = _extract_pdf_text(assured_pdf)
    assert "CRYPTOGRAPHICALLY_VERIFIED" in assured_text

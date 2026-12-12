import io
from pypdf import PdfReader
from reportlab.lib import colors
from app.services.ai.mrz_service import mrz_service
from app.services.ai.risk_engine import risk_engine
from app.services.reports.pdf_generator import pdf_generator, resolve_risk_color


def _clean_forensics():
    return [
        {
            "ela_score": 5.2,
            "ela_anomaly_detected": "NORMAL_AUTHENTIC",
            "noise_variance": 2.1,
            "noise_status": "UNIFORM_NOISE_FLOOR",
            "copy_move_clones_found": 0,
        }
    ]


def _clean_ocr():
    return [
        {
            "ocr_confidence": 94.0,
            "engine_used": "PYPDF_NATIVE_STREAM",
            "structured_fields": {"name": "SYNTHETIC APPLICANT", "document_number": "SYNP0001A"},
        }
    ]


def _pillar(result, name):
    return next(p for p in result["pillars"] if p["name"] == name)


def _forged_valid_td3_mrz(doc_num: str = "UTO998877"):
    dob = "910511"
    exp = "320511"
    l1 = "P<UTOSYNTH<<FORGED" + "<" * 26
    doc_padded = doc_num.ljust(9, "<")[:9]
    l2 = (
        f"{doc_padded}{mrz_service.compute_check_digit(doc_padded)}"
        f"UTO{dob}{mrz_service.compute_check_digit(dob)}"
        f"M{exp}{mrz_service.compute_check_digit(exp)}"
    ).ljust(44, "<")
    return f"{l1}\n{l2}"


def test_clean_authentic_document_high_score():
    # Offline uncalibrated + non-crypto signals must remain REQUIRES_REVIEW (never LOW_RISK or VERIFIED)
    face_uncal = {"match_status": "MATCH", "similarity_score": 88.5, "confidence": None, "calibrated": False}
    qr = {
        "qr_analysis": {"consistency_status": "CONSISTENT", "cryptographic_verification": "NOT_SUPPORTED_PLAIN_PAYLOAD"},
        "mrz_analysis": {"checksum_valid": True, "mrz_detected": True, "ocr_consistency_status": "CONSISTENT"},
    }
    cross_doc = {"cross_check_status": "SINGLE_DOCUMENT_ONLY", "discrepancies": []}
    synth = {"synthetic_risk": "LOW_SYNTHETIC_RISK", "confidence": None}

    res_offline = risk_engine.calculate_trust_score(_clean_forensics(), _clean_ocr(), face_uncal, qr, cross_doc, synth)
    assert res_offline["final_trust_score"] <= 78.0
    assert res_offline["risk_level"] == "REQUIRES_REVIEW"
    assert res_offline["authenticity_assurance_level"] == "CONSISTENCY_CORROBORATED"
    assert all(p["status"] != "VERIFIED" for p in res_offline["pillars"])
    assert len(res_offline["pillars"]) == 6
    assert "cryptographically" not in str(res_offline).lower()

    # Independently validated evidence (calibrated biometric benchmark) with clean layers -> LOW_RISK permitted
    face_cal = {"match_status": "MATCH", "similarity_score": 88.5, "confidence": None, "calibrated": True}
    res_validated = risk_engine.calculate_trust_score(_clean_forensics(), _clean_ocr(), face_cal, qr, cross_doc, synth)
    assert 80.0 <= res_validated["final_trust_score"] <= 100.0
    assert res_validated["risk_level"] == "LOW_RISK"
    assert res_validated["authenticity_assurance_level"] == "CONSISTENCY_CORROBORATED"
    assert len(res_validated["pillars"]) == 6
    assert "cryptographically" not in str(res_validated).lower()


def test_severely_tampered_document_low_score():
    forensics = [
        {
            "ela_score": 45.0,
            "ela_anomaly_detected": "ANOMALOUS_TAMPERING_INDICATOR",
            "noise_variance": 12.5,
            "noise_status": "HIGH_NOISE_INCONSISTENCY",
            "copy_move_clones_found": 3,
        }
    ]
    ocrs = [{"ocr_confidence": 35.0, "engine_used": "EASYOCR_DEEP_NEURAL", "structured_fields": {}}]
    face = {"match_status": "NO_MATCH", "similarity_score": 22.0, "confidence": 85.0}
    qr = {"qr_analysis": {"consistency_status": "INCONSISTENT"}, "mrz_analysis": {"checksum_valid": False, "mrz_detected": True}}
    cross_doc = {"cross_check_status": "MISMATCH_DETECTED", "discrepancies": ["Name mismatch"]}
    synth = {"synthetic_risk": "HIGH_SYNTHETIC_RISK", "confidence": 75.0}

    result = risk_engine.calculate_trust_score(forensics, ocrs, face, qr, cross_doc, synth)
    assert result["final_trust_score"] < 45.0
    assert result["risk_level"] in ["HIGH_FRAUD_RISK", "SUSPICIOUS"]
    assert len(result["contributing_factors"]) > 0


def test_inconclusive_qr_cannot_become_verified_or_low_risk():
    for status in ("INCONCLUSIVE", "INCONCLUSIVE_FORMAT"):
        result = risk_engine.calculate_trust_score(
            _clean_forensics(),
            _clean_ocr(),
            {"match_status": "MATCH", "similarity_score": 92.0, "confidence": 92.0},
            {"qr_analysis": {"consistency_status": status}, "mrz_analysis": {"mrz_detected": False}},
            {"cross_check_status": "CONSISTENT_MATCH", "discrepancies": []},
            {"synthetic_risk": "LOW_SYNTHETIC_RISK", "confidence": 85.0},
        )
        qr_pillar = _pillar(result, "QR_MRZ_CONSISTENCY")
        assert qr_pillar["status"] == "INCONCLUSIVE"
        assert qr_pillar["status"] != "VERIFIED"
        assert qr_pillar["score"] == 0.0
        assert result["final_trust_score"] <= 74.0
        assert result["risk_level"] == "REQUIRES_REVIEW"
        assert any("inconclusive" in f.lower() for f in result["contributing_factors"])


def test_code_unreadable_qr_produces_review_and_blocks_low_risk():
    result = risk_engine.calculate_trust_score(
        _clean_forensics(),
        _clean_ocr(),
        {"match_status": "MATCH", "similarity_score": 93.0, "confidence": 90.0},
        {"qr_analysis": {"consistency_status": "CODE_UNREADABLE"}, "mrz_analysis": {"mrz_detected": False}},
        {"cross_check_status": "CONSISTENT_MATCH", "discrepancies": []},
        {"synthetic_risk": "LOW_SYNTHETIC_RISK", "confidence": 85.0},
    )
    qr_pillar = _pillar(result, "QR_MRZ_CONSISTENCY")
    assert qr_pillar["status"] == "REVIEW"
    assert "CODE_UNREADABLE" in qr_pillar["evidence"]
    assert result["final_trust_score"] <= 74.0
    assert result["risk_level"] == "REQUIRES_REVIEW"


def test_critical_contradictions_capped_against_clean_pillars():
    # 1. INCONSISTENT QR
    res_qr = risk_engine.calculate_trust_score(
        _clean_forensics(),
        _clean_ocr(),
        {"match_status": "MATCH", "similarity_score": 95.0, "confidence": 95.0},
        {"qr_analysis": {"consistency_status": "INCONSISTENT"}, "mrz_analysis": {"mrz_detected": False}},
        {"cross_check_status": "CONSISTENT_MATCH", "discrepancies": []},
        {"synthetic_risk": "LOW_SYNTHETIC_RISK", "confidence": 85.0},
    )
    assert res_qr["final_trust_score"] <= 49.0
    assert res_qr["risk_level"] in ("SUSPICIOUS", "HIGH_FRAUD_RISK")
    assert _pillar(res_qr, "QR_MRZ_CONSISTENCY")["status"] == "SUSPICIOUS"

    # 2. Invalid MRZ checksum
    res_mrz = risk_engine.calculate_trust_score(
        _clean_forensics(),
        _clean_ocr(),
        {"match_status": "MATCH", "similarity_score": 95.0, "confidence": 95.0},
        {"qr_analysis": {"consistency_status": "NOT_PRESENT"}, "mrz_analysis": {"mrz_detected": True, "checksum_valid": False}},
        {"cross_check_status": "CONSISTENT_MATCH", "discrepancies": []},
        {"synthetic_risk": "LOW_SYNTHETIC_RISK", "confidence": 85.0},
    )
    assert res_mrz["final_trust_score"] <= 49.0
    assert res_mrz["risk_level"] in ("SUSPICIOUS", "HIGH_FRAUD_RISK")

    # 3. MRZ document number contradicting OCR EVEN when check digits pass
    mrz_mismatch = mrz_service.find_and_parse_mrz(_forged_valid_td3_mrz("UTO998877"), {"document_number": "SYNP0001A"})
    assert mrz_mismatch["checksum_valid"] is True
    assert mrz_mismatch["ocr_consistency_status"] == "MISMATCH"
    res_mrz_ocr = risk_engine.calculate_trust_score(
        _clean_forensics(),
        _clean_ocr(),
        {"match_status": "MATCH", "similarity_score": 95.0, "confidence": 95.0},
        {"qr_analysis": {"consistency_status": "NOT_PRESENT"}, "mrz_analysis": mrz_mismatch},
        {"cross_check_status": "CONSISTENT_MATCH", "discrepancies": []},
        {"synthetic_risk": "LOW_SYNTHETIC_RISK", "confidence": 85.0},
    )
    assert _pillar(res_mrz_ocr, "QR_MRZ_CONSISTENCY")["status"] == "SUSPICIOUS"
    assert res_mrz_ocr["final_trust_score"] <= 49.0
    assert res_mrz_ocr["risk_level"] in ("SUSPICIOUS", "HIGH_FRAUD_RISK")

    # 4. Face NO_MATCH
    res_face = risk_engine.calculate_trust_score(
        _clean_forensics(),
        _clean_ocr(),
        {"match_status": "NO_MATCH", "similarity_score": 18.0, "confidence": 85.0},
        {"qr_analysis": {"consistency_status": "CONSISTENT"}, "mrz_analysis": {"mrz_detected": True, "checksum_valid": True}},
        {"cross_check_status": "CONSISTENT_MATCH", "discrepancies": []},
        {"synthetic_risk": "LOW_SYNTHETIC_RISK", "confidence": 85.0},
    )
    assert res_face["final_trust_score"] <= 49.0
    assert res_face["risk_level"] in ("SUSPICIOUS", "HIGH_FRAUD_RISK")

    # 5. Cross-document MISMATCH_DETECTED
    res_cross = risk_engine.calculate_trust_score(
        _clean_forensics(),
        _clean_ocr(),
        {"match_status": "MATCH", "similarity_score": 95.0, "confidence": 95.0},
        {"qr_analysis": {"consistency_status": "CONSISTENT"}, "mrz_analysis": {"mrz_detected": True, "checksum_valid": True}},
        {"cross_check_status": "MISMATCH_DETECTED", "discrepancies": ["DOB mismatch"]},
        {"synthetic_risk": "LOW_SYNTHETIC_RISK", "confidence": 85.0},
    )
    assert res_cross["final_trust_score"] <= 49.0
    assert res_cross["risk_level"] in ("SUSPICIOUS", "HIGH_FRAUD_RISK")


def test_valid_and_forged_mrz_check_digits_cannot_alone_verify_or_clear():
    # Valid MRZ matching OCR text (including forged passport with valid 7-3-1 digits)
    mrz_forged_valid = mrz_service.find_and_parse_mrz(
        _forged_valid_td3_mrz("UTO998877"),
        {"document_number": "UTO998877"},
    )
    assert mrz_forged_valid["checksum_valid"] is True
    assert mrz_forged_valid["document_authenticity_verified"] is False
    assert "non-cryptographic" in mrz_forged_valid["notes"].lower()

    res = risk_engine.calculate_trust_score(
        _clean_forensics(),
        [{"ocr_confidence": 96.0, "engine_used": "PYPDF_NATIVE_STREAM", "structured_fields": {"name": "FORGED SYNTH", "document_number": "UTO998877"}}],
        {"match_status": "SINGLE_FACE_ISOLATED", "confidence": 85.0},
        {"qr_analysis": {"consistency_status": "NOT_PRESENT"}, "mrz_analysis": mrz_forged_valid},
        {"cross_check_status": "SINGLE_DOCUMENT_ONLY", "discrepancies": []},
        {"synthetic_risk": "LOW_SYNTHETIC_RISK", "confidence": 85.0},
    )
    qr_pillar = _pillar(res, "QR_MRZ_CONSISTENCY")
    assert qr_pillar["status"] != "VERIFIED"
    assert qr_pillar["status"] == "REVIEW"
    assert res["verification_policy"]["mrz_status_details"]["document_authenticity_verified"] is False
    assert res["verification_policy"]["independent_identity_sufficient"] is False
    assert res["final_trust_score"] <= 78.0
    assert res["risk_level"] == "REQUIRES_REVIEW"
    assert "cryptographically" not in str(res).lower()

    # Missing OCR document_number with valid MRZ -> INCONCLUSIVE (not fraud)
    mrz_no_ocr = mrz_service.find_and_parse_mrz(_forged_valid_td3_mrz("UTO998877"), {})
    res_no_ocr = risk_engine.calculate_trust_score(
        _clean_forensics(),
        [{"ocr_confidence": 90.0, "engine_used": "NONE", "structured_fields": {}}],
        {"match_status": "SINGLE_FACE_ISOLATED", "confidence": 85.0},
        {"qr_analysis": {"consistency_status": "NOT_PRESENT"}, "mrz_analysis": mrz_no_ocr},
        {"cross_check_status": "SINGLE_DOCUMENT_ONLY", "discrepancies": []},
        {"synthetic_risk": "LOW_SYNTHETIC_RISK", "confidence": 85.0},
    )
    assert _pillar(res_no_ocr, "QR_MRZ_CONSISTENCY")["status"] == "INCONCLUSIVE"
    assert res_no_ocr["risk_level"] == "REQUIRES_REVIEW"


def test_uncalibrated_face_and_unverified_cross_doc_cannot_establish_identity_alone():
    # Uncalibrated HOG Face MATCH without QR / calibrated proof -> REQUIRES_REVIEW
    res_face_only = risk_engine.calculate_trust_score(
        _clean_forensics(),
        _clean_ocr(),
        {"match_status": "MATCH", "similarity_score": 91.0, "confidence": 90.0},
        {"qr_analysis": {"consistency_status": "NOT_PRESENT"}, "mrz_analysis": {"mrz_detected": False}},
        {"cross_check_status": "SINGLE_DOCUMENT_ONLY", "discrepancies": []},
        {"synthetic_risk": "LOW_SYNTHETIC_RISK", "confidence": 85.0},
    )
    assert _pillar(res_face_only, "FACE_CONSISTENCY")["status"] == "REVIEW"
    assert res_face_only["verification_policy"]["independent_identity_sufficient"] is False
    assert res_face_only["final_trust_score"] <= 78.0
    assert res_face_only["risk_level"] == "REQUIRES_REVIEW"

    # Unverified OCR Name/DOB cross-document match without provenance/QR -> REQUIRES_REVIEW
    res_xdoc_only = risk_engine.calculate_trust_score(
        _clean_forensics(),
        _clean_ocr(),
        {"match_status": "SINGLE_FACE_ISOLATED", "confidence": 85.0},
        {"qr_analysis": {"consistency_status": "NOT_PRESENT"}, "mrz_analysis": {"mrz_detected": False}},
        {"cross_check_status": "CONSISTENT_MATCH", "discrepancies": []},
        {"synthetic_risk": "LOW_SYNTHETIC_RISK", "confidence": 85.0},
    )
    assert _pillar(res_xdoc_only, "CROSS_DOCUMENT_CONSISTENCY")["status"] == "REVIEW"
    assert res_xdoc_only["verification_policy"]["independent_identity_sufficient"] is False
    assert res_xdoc_only["final_trust_score"] <= 78.0
    assert res_xdoc_only["risk_level"] == "REQUIRES_REVIEW"

    # Both together still lack calibrated/provenance verification -> stays REQUIRES_REVIEW
    res_both_uncalibrated = risk_engine.calculate_trust_score(
        _clean_forensics(),
        _clean_ocr(),
        {"match_status": "MATCH", "similarity_score": 91.0, "confidence": 90.0},
        {"qr_analysis": {"consistency_status": "NOT_PRESENT"}, "mrz_analysis": {"mrz_detected": False}},
        {"cross_check_status": "CONSISTENT_MATCH", "discrepancies": []},
        {"synthetic_risk": "LOW_SYNTHETIC_RISK", "confidence": 85.0},
    )
    assert res_both_uncalibrated["verification_policy"]["independent_identity_sufficient"] is False
    assert res_both_uncalibrated["risk_level"] == "REQUIRES_REVIEW"

    # Future calibrated biometric benchmark -> LOW_RISK permitted
    res_calibrated = risk_engine.calculate_trust_score(
        _clean_forensics(),
        _clean_ocr(),
        {"match_status": "MATCH", "similarity_score": 91.0, "confidence": 90.0, "calibrated": True},
        {"qr_analysis": {"consistency_status": "NOT_PRESENT"}, "mrz_analysis": {"mrz_detected": False}},
        {"cross_check_status": "SINGLE_DOCUMENT_ONLY", "discrepancies": []},
        {"synthetic_risk": "LOW_SYNTHETIC_RISK", "confidence": 85.0},
    )
    assert res_calibrated["verification_policy"]["independent_identity_sufficient"] is True
    assert res_calibrated["risk_level"] == "LOW_RISK"


def test_isolated_forensic_and_synthetic_anomalies_escalate_to_review():
    # Isolated ELA tampering indicator with clean other pillars -> REQUIRES_REVIEW (not LOW_RISK, not confirmed fraud)
    ela_anomaly_only = [
        {
            "ela_score": 32.0,
            "ela_anomaly_detected": "ANOMALOUS_TAMPERING_INDICATOR",
            "noise_variance": 2.0,
            "noise_status": "UNIFORM_NOISE_FLOOR",
            "copy_move_clones_found": 0,
        }
    ]
    res_ela = risk_engine.calculate_trust_score(
        ela_anomaly_only,
        _clean_ocr(),
        {"match_status": "MATCH", "similarity_score": 92.0, "calibrated": True},
        {"qr_analysis": {"consistency_status": "CONSISTENT"}, "mrz_analysis": {"mrz_detected": False}},
        {"cross_check_status": "SINGLE_DOCUMENT_ONLY", "discrepancies": []},
        {"synthetic_risk": "LOW_SYNTHETIC_RISK", "confidence": 85.0},
    )
    assert res_ela["verification_policy"]["heuristic_anomaly_review"] is True
    assert res_ela["verification_policy"]["critical_contradiction"] is False
    assert 60.0 <= res_ela["final_trust_score"] <= 74.0
    assert res_ela["risk_level"] == "REQUIRES_REVIEW"

    # Isolated HIGH_SYNTHETIC_RISK FFT heuristic with clean other pillars -> REQUIRES_REVIEW
    res_synth = risk_engine.calculate_trust_score(
        _clean_forensics(),
        _clean_ocr(),
        {"match_status": "MATCH", "similarity_score": 92.0, "calibrated": True},
        {"qr_analysis": {"consistency_status": "CONSISTENT"}, "mrz_analysis": {"mrz_detected": False}},
        {"cross_check_status": "SINGLE_DOCUMENT_ONLY", "discrepancies": []},
        {"synthetic_risk": "HIGH_SYNTHETIC_RISK", "confidence": 78.0},
    )
    assert _pillar(res_synth, "SYNTHETIC_MEDIA_INDICATORS")["status"] == "REVIEW"
    assert res_synth["verification_policy"]["heuristic_anomaly_review"] is True
    assert res_synth["verification_policy"]["critical_contradiction"] is False
    assert 60.0 <= res_synth["final_trust_score"] <= 74.0
    assert res_synth["risk_level"] == "REQUIRES_REVIEW"


def test_missing_or_unconfigured_signals_never_labeled_verified():
    res = risk_engine.calculate_trust_score(
        [],
        [],
        {"match_status": "SINGLE_FACE_ISOLATED", "confidence": 85.0},
        {"qr_analysis": {"consistency_status": "NOT_PRESENT"}, "mrz_analysis": {"mrz_detected": False}},
        {"cross_check_status": "SINGLE_DOCUMENT_ONLY", "discrepancies": []},
        {"synthetic_risk": "UNCONFIGURED", "confidence": 0.0},
    )
    assert _pillar(res, "DOCUMENT_INTEGRITY")["status"] == "NOT_CONFIGURED"
    assert _pillar(res, "OCR_CONFIDENCE")["status"] == "NOT_CONFIGURED"
    assert _pillar(res, "FACE_CONSISTENCY")["status"] == "INCONCLUSIVE"
    assert _pillar(res, "QR_MRZ_CONSISTENCY")["status"] == "NOT_PRESENT"
    assert _pillar(res, "CROSS_DOCUMENT_CONSISTENCY")["status"] == "INCONCLUSIVE"
    assert _pillar(res, "SYNTHETIC_MEDIA_INDICATORS")["status"] == "NOT_CONFIGURED"
    assert res["insufficient_evidence"] is True
    assert res["identity_trust_score"] == 0.0
    assert res["authenticity_assurance_level"] == "UNVERIFIED_INSUFFICIENT"
    assert res["risk_level"] == "INCONCLUSIVE"


def test_pdf_report_accurately_reflects_qr_mrz_and_unknown_risk_statuses():
    for qr_state, expected_token in (
        ("INCONCLUSIVE", "INCONCLUSIVE"),
        ("CODE_UNREADABLE", "CODE_UNREADABLE"),
        ("NOT_PRESENT", "NOT_PRESENT"),
    ):
        risk_out = risk_engine.calculate_trust_score(
            _clean_forensics(),
            _clean_ocr(),
            {"match_status": "MATCH", "similarity_score": 90.0, "confidence": 90.0},
            {"qr_analysis": {"consistency_status": qr_state}, "mrz_analysis": {"mrz_detected": False}},
            {"cross_check_status": "SINGLE_DOCUMENT_ONLY", "discrepancies": []},
            {"synthetic_risk": "LOW_SYNTHETIC_RISK", "confidence": 85.0},
        )
        pdf_bytes = pdf_generator.build_report_bytes(
            case_id="TEST_CASE_PDF_QR",
            case_data={"status": "COMPLETED", "title": "Synthetic PDF Test"},
            documents=[],
            analysis_data={
                "trust_score": risk_out["final_trust_score"],
                "final_risk_level": risk_out["risk_level"],
                "risk_breakdown": risk_out,
                "qr_mrz_analysis": {
                    "qr_analysis": {
                        "consistency_status": qr_state,
                        "payload_decoded": qr_state == "INCONCLUSIVE",
                        "structure_valid": False,
                        "cryptographic_verification": "NOT_SUPPORTED_PLAIN_PAYLOAD",
                    },
                    "mrz_analysis": {"mrz_detected": False},
                },
            },
            blockchain_records=[],
        )
        raw_text = "\n".join(page.extract_text() or "" for page in PdfReader(io.BytesIO(pdf_bytes)).pages)
        normalized = " ".join(raw_text.split())
        assert expected_token in normalized
        assert "QR Payload Telemetry" in normalized
        assert "QR & MRZ Integrity & Consistency" in normalized
        assert "cryptographically valid" not in normalized.lower()
        if qr_state == "INCONCLUSIVE":
            assert "15% 0.0/100 INCONCLUSIVE" in normalized
            assert "15% 0.0/100 VERIFIED" not in normalized
            assert "VERIFIED" not in normalized
        elif qr_state == "CODE_UNREADABLE":
            assert "15% 0.0/100 REVIEW" in normalized
        elif qr_state == "NOT_PRESENT":
            assert "15% 0.0/100 NOT_PRESENT" in normalized
            assert "SUSPICIOUS" not in normalized

    # Valid MRZ check digits in PDF must state NON-CRYPTOGRAPHIC & NOT_ESTABLISHED
    mrz_valid_info = mrz_service.find_and_parse_mrz(_forged_valid_td3_mrz("SYNP0001A"), {"document_number": "SYNP0001A"})
    risk_mrz = risk_engine.calculate_trust_score(
        _clean_forensics(),
        _clean_ocr(),
        {"match_status": "SINGLE_FACE_ISOLATED", "confidence": 85.0},
        {"qr_analysis": {"consistency_status": "NOT_PRESENT"}, "mrz_analysis": mrz_valid_info},
        {"cross_check_status": "SINGLE_DOCUMENT_ONLY", "discrepancies": []},
        {"synthetic_risk": "LOW_SYNTHETIC_RISK", "confidence": 85.0},
    )
    pdf_mrz = pdf_generator.build_report_bytes(
        case_id="TEST_CASE_PDF_MRZ",
        case_data={"status": "COMPLETED", "title": "Synthetic MRZ PDF Test"},
        documents=[],
        analysis_data={
            "trust_score": risk_mrz["final_trust_score"],
            "final_risk_level": risk_mrz["risk_level"],
            "risk_breakdown": risk_mrz,
            "qr_mrz_analysis": {"mrz_analysis": mrz_valid_info},
        },
        blockchain_records=[],
    )
    norm_mrz = " ".join(("\n".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(pdf_mrz)).pages)).split())
    assert "NON-CRYPTOGRAPHIC" in norm_mrz
    assert "DocumentAuthenticity=NOT_ESTABLISHED" in norm_mrz
    assert "cryptographically valid" not in norm_mrz.lower()

    assert resolve_risk_color("UNKNOWN_CUSTOM_STATE") == colors.HexColor("#6C757D")
    assert resolve_risk_color("INCONCLUSIVE") == colors.HexColor("#F59E0B")
    assert resolve_risk_color("HIGH_FRAUD_RISK") == colors.HexColor("#EF4444")


# ---------------------------------------------------------------------
# STAGE 3 EVIDENCE-BASED NON-INFLATION & LEDGER REGRESSION SUITE
# ---------------------------------------------------------------------

def _full_clean_case():
    return dict(
        forensics_results=[
            {
                "document_id": "doc-aadhaar",
                "doc_type": "NATIONAL_ID_AADHAAR",
                "ela_score": 3.2,
                "ela_anomaly_detected": "NO_ELA_ANOMALY_DETECTED",
                "noise_variance": 1.1,
                "noise_status": "UNIFORM_NOISE_FLOOR",
                "copy_move_clones_found": 0,
            },
            {
                "document_id": "doc-passport",
                "doc_type": "PASSPORT",
                "ela_score": 2.9,
                "ela_anomaly_detected": "NO_ELA_ANOMALY_DETECTED",
                "noise_variance": 1.0,
                "noise_status": "UNIFORM_NOISE_FLOOR",
                "copy_move_clones_found": 0,
            },
        ],
        ocr_results=[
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
        ],
        face_analysis={"match_status": "MATCH", "similarity_score": 88.0, "confidence": None, "calibrated": False, "selfie_uploaded": True},
        qr_mrz_analysis={
            "per_document_qr": [
                {
                    "document_id": "doc-aadhaar",
                    "doc_type": "NATIONAL_ID_AADHAAR",
                    "detected": True,
                    "structure_valid": True,
                    "consistency_status": "CONSISTENT",
                    "cryptographic_verification": "NOT_SUPPORTED_PLAIN_PAYLOAD",
                    "applicable_for_doc_type": True,
                },
                {
                    "document_id": "doc-passport",
                    "doc_type": "PASSPORT",
                    "detected": False,
                    "consistency_status": "NOT_PRESENT",
                    "applicable_for_doc_type": False,
                },
            ],
            "per_document_mrz": [
                {
                    "document_id": "doc-aadhaar",
                    "doc_type": "NATIONAL_ID_AADHAAR",
                    "mrz_detected": False,
                    "ocr_consistency_status": "NOT_PRESENT",
                    "applicable_for_doc_type": False,
                },
                {
                    "document_id": "doc-passport",
                    "doc_type": "PASSPORT",
                    "mrz_detected": True,
                    "mrz_format": "ICAO_9303_TD3_PASSPORT",
                    "structure_valid": True,
                    "checksum_valid": True,
                    "ocr_consistency_status": "CONSISTENT",
                    "document_authenticity_verified": False,
                    "applicable_for_doc_type": True,
                },
            ],
        },
        cross_doc_analysis={"cross_check_status": "CONSISTENT_MATCH", "discrepancies": []},
        synthetic_analysis={"synthetic_risk": "LOW_SYNTHETIC_RISK", "analysis_state": "EXECUTED", "confidence": None, "applicable": True},
    )


def _rank(res):
    ranks = {
        "COMPROMISED_OR_CONTRADICTORY": 0,
        "UNVERIFIED_INSUFFICIENT": 1,
        "SYNTACTIC_AND_HEURISTIC_ONLY": 2,
        "CONSISTENCY_CORROBORATED": 3,
        "CRYPTOGRAPHICALLY_VERIFIED": 4,
    }
    return ranks[res["authenticity_assurance_level"]]


def test_non_inflation_monotonicity_across_missing_unreadable_unconfigured():
    full_case = _full_clean_case()
    baseline = risk_engine.calculate_trust_score(**full_case)
    assert baseline["identity_trust_score"] <= 78.0
    assert baseline["risk_level"] == "REQUIRES_REVIEW"
    assert baseline["calibrated_probability"] is False
    assert baseline["authenticity_assurance_level"] == "CONSISTENCY_CORROBORATED"

    # Also test calibrated baseline so LOW_RISK drop under removal is verified
    cal_case = _full_clean_case()
    cal_case["face_analysis"]["calibrated"] = True
    cal_baseline = risk_engine.calculate_trust_score(**cal_case)
    assert cal_baseline["identity_trust_score"] >= 80.0
    assert cal_baseline["risk_level"] == "LOW_RISK"

    variants = []

    # 1. Missing ELA forensics
    c_no_for = _full_clean_case()
    c_no_for["forensics_results"] = []
    variants.append(("missing_forensics", risk_engine.calculate_trust_score(**c_no_for)))

    # 2. Missing OCR extraction
    c_no_ocr = _full_clean_case()
    c_no_ocr["ocr_results"] = []
    variants.append(("missing_ocr", risk_engine.calculate_trust_score(**c_no_ocr)))

    # 3. QR missing (NOT_PRESENT) & QR unreadable (CODE_UNREADABLE)
    c_qr_miss = _full_clean_case()
    c_qr_miss["qr_mrz_analysis"]["per_document_qr"][0]["consistency_status"] = "NOT_PRESENT"
    c_qr_miss["qr_mrz_analysis"]["per_document_qr"][0]["detected"] = False
    variants.append(("missing_qr", risk_engine.calculate_trust_score(**c_qr_miss)))

    c_qr_unr = _full_clean_case()
    c_qr_unr["qr_mrz_analysis"]["per_document_qr"][0]["consistency_status"] = "CODE_UNREADABLE"
    c_qr_unr["qr_mrz_analysis"]["per_document_qr"][0]["structure_valid"] = False
    variants.append(("unreadable_qr", risk_engine.calculate_trust_score(**c_qr_unr)))

    # 4. MRZ missing (NOT_PRESENT)
    c_mrz_miss = _full_clean_case()
    c_mrz_miss["qr_mrz_analysis"]["per_document_mrz"][1]["mrz_detected"] = False
    c_mrz_miss["qr_mrz_analysis"]["per_document_mrz"][1]["ocr_consistency_status"] = "NOT_PRESENT"
    variants.append(("missing_mrz", risk_engine.calculate_trust_score(**c_mrz_miss)))

    # 5. Face missing (SINGLE_FACE_ISOLATED) & Face unreadable (FACE_NOT_DETECTED)
    c_face_miss = _full_clean_case()
    c_face_miss["face_analysis"] = {"match_status": "SINGLE_FACE_ISOLATED", "confidence": None, "selfie_uploaded": False}
    variants.append(("missing_face", risk_engine.calculate_trust_score(**c_face_miss)))

    c_face_unr = _full_clean_case()
    c_face_unr["face_analysis"] = {"match_status": "FACE_NOT_DETECTED", "confidence": None, "selfie_uploaded": True}
    variants.append(("unreadable_face", risk_engine.calculate_trust_score(**c_face_unr)))

    # 6. Cross-doc missing (SINGLE_DOCUMENT_ONLY)
    c_xdoc = _full_clean_case()
    c_xdoc["cross_doc_analysis"] = {"cross_check_status": "SINGLE_DOCUMENT_ONLY"}
    variants.append(("missing_cross_doc", risk_engine.calculate_trust_score(**c_xdoc)))

    # 7. Synthetic detector unconfigured (UNCONFIGURED) & non-applicable
    c_synth_unconf = _full_clean_case()
    c_synth_unconf["synthetic_analysis"] = {"synthetic_risk": "UNCONFIGURED", "analysis_state": "NOT_CONFIGURED", "confidence": None}
    variants.append(("unconfigured_synth", risk_engine.calculate_trust_score(**c_synth_unconf)))

    c_synth_na = _full_clean_case()
    c_synth_na["synthetic_analysis"] = {"synthetic_risk": "UNCONFIGURED", "analysis_state": "NOT_APPLICABLE", "applicable": False}
    variants.append(("not_applicable_synth", risk_engine.calculate_trust_score(**c_synth_na)))

    for label, var_res in variants:
        assert var_res["identity_trust_score"] <= baseline["identity_trust_score"], f"Inflation violated for {label}"
        assert _rank(var_res) <= _rank(baseline), f"Assurance inflation violated for {label}"
        assert var_res["identity_trust_score"] <= cal_baseline["identity_trust_score"]
        assert var_res["risk_level"] != "LOW_RISK"
        assert _rank(var_res) <= _rank(cal_baseline)

    # Also test removing calibrated Face directly from calibrated LOW_RISK baseline
    cal_missing_face = _full_clean_case()
    cal_missing_face["face_analysis"] = {"match_status": "SINGLE_FACE_ISOLATED", "confidence": None}
    res_cal_missing_face = risk_engine.calculate_trust_score(**cal_missing_face)
    assert res_cal_missing_face["identity_trust_score"] < cal_baseline["identity_trust_score"]
    assert res_cal_missing_face["risk_level"] == "REQUIRES_REVIEW"

    # Verify missing/unreadable/unconfigured checks strictly earn 0.0 points in evidence_checks
    unconf_checks = [c for c in variants[-2][1]["evidence_checks"] if c["availability"] in ("NOT_PRESENT", "NOT_CONFIGURED", "NOT_APPLICABLE", "UNREADABLE")]
    assert len(unconf_checks) > 0
    for c in unconf_checks:
        assert c["points_earned"] == 0.0
        assert c["normalized_score"] is None
        assert c["scoring_eligible"] is False


def test_noise_and_orb_zero_weight_and_no_ocr_double_counting():
    clean = _full_clean_case()
    clean_res = risk_engine.calculate_trust_score(**clean)

    # Inject noisy tiles & 250 text-glyph ORB copy-move matches -> MUST NOT change score or status at all
    noisy_case = _full_clean_case()
    noisy_case["forensics_results"][0]["noise_status"] = "HIGH_NOISE_INCONSISTENCY"
    noisy_case["forensics_results"][0]["noise_variance"] = 48.0
    noisy_case["forensics_results"][0]["copy_move_clones_found"] = 250
    noisy_res = risk_engine.calculate_trust_score(**noisy_case)

    assert noisy_res["identity_trust_score"] == clean_res["identity_trust_score"]
    assert noisy_res["score_dimensions"] == clean_res["score_dimensions"]
    assert noisy_res["risk_level"] == clean_res["risk_level"]
    assert noisy_res["authenticity_assurance_level"] == clean_res["authenticity_assurance_level"]

    diag_checks = [c for c in noisy_res["evidence_checks"] if c["check_id"] in ("noise_inconsistency", "orb_copy_move")]
    assert len(diag_checks) >= 2
    assert all(c["weight"] == 0.0 and c["points_earned"] == 0.0 and c["scoring_eligible"] is False and c["normalized_score"] is None for c in diag_checks)
    assert noisy_res["verification_policy"]["noise_and_orb_excluded"] is True

    # OCR confidence independence: PyPDF 100.0 vs EasyOCR 62.0 with identical extracted structured fields
    ocr_100 = _full_clean_case()
    ocr_100["ocr_results"][0]["ocr_confidence"] = 100.0
    ocr_100["ocr_results"][0]["engine_used"] = "PYPDF_NATIVE_STREAM"
    ocr_62 = _full_clean_case()
    ocr_62["ocr_results"][0]["ocr_confidence"] = 62.0
    ocr_62["ocr_results"][0]["engine_used"] = "EASYOCR_DEEP_NEURAL"

    r_100 = risk_engine.calculate_trust_score(**ocr_100)
    r_62 = risk_engine.calculate_trust_score(**ocr_62)
    assert r_100["identity_trust_score"] == r_62["identity_trust_score"]
    assert r_100["score_dimensions"]["technical_validity_score"] == r_62["score_dimensions"]["technical_validity_score"]


def test_assurance_levels_and_cryptographically_verified_unreachable_offline():
    # Unsigned QR XML + MRZ syntax + uncalibrated HOG face -> CONSISTENCY_CORROBORATED, never CRYPTOGRAPHICALLY_VERIFIED
    corroborated = risk_engine.calculate_trust_score(**_full_clean_case())
    assert corroborated["authenticity_assurance_level"] == "CONSISTENCY_CORROBORATED"
    assert corroborated["authenticity_assurance_level"] != "CRYPTOGRAPHICALLY_VERIFIED"

    # Unsigned plain XML QR on an isolated single document (no selfie, no MRZ, no cross-doc) -> never CRYPTOGRAPHICALLY_VERIFIED or LOW_RISK
    qr_only = risk_engine.calculate_trust_score(
        _clean_forensics(),
        _clean_ocr(),
        {"match_status": "SINGLE_FACE_ISOLATED", "confidence": None},
        {"qr_analysis": {"consistency_status": "CONSISTENT", "cryptographic_verification": "NOT_SUPPORTED_PLAIN_PAYLOAD"}, "mrz_analysis": {"mrz_detected": False}},
        {"cross_check_status": "SINGLE_DOCUMENT_ONLY"},
        {"synthetic_risk": "UNCONFIGURED", "applicable": False},
    )
    assert qr_only["authenticity_assurance_level"] == "SYNTACTIC_AND_HEURISTIC_ONLY"
    assert qr_only["risk_level"] == "REQUIRES_REVIEW"
    assert qr_only["final_trust_score"] <= 78.0

    # Valid MRZ checksum alone -> SYNTACTIC_AND_HEURISTIC_ONLY
    mrz_only = risk_engine.calculate_trust_score(
        _clean_forensics(),
        _clean_ocr(),
        {"match_status": "SINGLE_FACE_ISOLATED"},
        {"qr_analysis": {"consistency_status": "NOT_PRESENT"}, "mrz_analysis": mrz_service.find_and_parse_mrz(_forged_valid_td3_mrz("SYNP0001A"), {"document_number": "SYNP0001A"})},
        {"cross_check_status": "SINGLE_DOCUMENT_ONLY"},
        {"synthetic_risk": "UNCONFIGURED", "applicable": False},
    )
    assert mrz_only["authenticity_assurance_level"] == "SYNTACTIC_AND_HEURISTIC_ONLY"
    assert mrz_only["risk_level"] == "REQUIRES_REVIEW"

    # Confirmed contradiction -> COMPROMISED_OR_CONTRADICTORY and capped <= 49.0
    contra = _full_clean_case()
    contra["qr_mrz_analysis"]["per_document_qr"][0]["consistency_status"] = "INCONSISTENT"
    contra_res = risk_engine.calculate_trust_score(**contra)
    assert contra_res["authenticity_assurance_level"] == "COMPROMISED_OR_CONTRADICTORY"
    assert contra_res["identity_trust_score"] <= 49.0
    assert contra_res["risk_level"] in ("SUSPICIOUS", "HIGH_FRAUD_RISK")


def test_selfie_policy_aadhaar_absent_qr_and_multi_doc_order_invariance():
    # 1. Document-only PAN/Aadhaar with NO QR and optional selfie omitted:
    # Coverage must NOT penalize absent optional selfie or absent conditional QR, and NEVER classify as fraud
    doc_only_aadhaar = risk_engine.calculate_trust_score(
        [{"document_id": "a-1", "doc_type": "NATIONAL_ID_AADHAAR", "ela_score": 3.0, "ela_anomaly_detected": "NO_ELA_ANOMALY_DETECTED"}],
        [{"document_id": "a-1", "doc_type": "NATIONAL_ID_AADHAAR", "ocr_confidence": 90.0, "structured_fields": {"name": "SYNTH USER", "document_number": "900000000301"}}],
        {"match_status": "SINGLE_FACE_ISOLATED", "selfie_uploaded": False, "selfie_required": False},
        {"per_document_qr": [{"document_id": "a-1", "doc_type": "NATIONAL_ID_AADHAAR", "detected": False, "consistency_status": "NOT_PRESENT", "applicable_for_doc_type": False}], "per_document_mrz": []},
        {"cross_check_status": "SINGLE_DOCUMENT_ONLY"},
        {"synthetic_risk": "UNCONFIGURED", "applicable": False, "selfie_required": False},
        workflow_config={"require_selfie": False},
    )
    assert doc_only_aadhaar["score_dimensions"]["evidence_coverage_score"] == 100.0
    assert doc_only_aadhaar["risk_level"] == "REQUIRES_REVIEW"
    assert doc_only_aadhaar["risk_level"] not in ("SUSPICIOUS", "HIGH_FRAUD_RISK")

    # 2. Same document when selfie IS required -> coverage drops & UNVERIFIED_INSUFFICIENT
    req_selfie_missing = risk_engine.calculate_trust_score(
        [{"document_id": "a-1", "doc_type": "NATIONAL_ID_AADHAAR", "ela_score": 3.0, "ela_anomaly_detected": "NO_ELA_ANOMALY_DETECTED"}],
        [{"document_id": "a-1", "doc_type": "NATIONAL_ID_AADHAAR", "ocr_confidence": 90.0, "structured_fields": {"name": "SYNTH USER", "document_number": "900000000301"}}],
        {"match_status": "SINGLE_FACE_ISOLATED", "selfie_uploaded": False, "selfie_required": True},
        {"per_document_qr": [{"document_id": "a-1", "doc_type": "NATIONAL_ID_AADHAAR", "detected": False, "consistency_status": "NOT_PRESENT", "applicable_for_doc_type": False}], "per_document_mrz": []},
        {"cross_check_status": "SINGLE_DOCUMENT_ONLY"},
        {"synthetic_risk": "UNCONFIGURED", "applicable": False, "selfie_required": True},
        workflow_config={"require_selfie": True},
    )
    assert req_selfie_missing["score_dimensions"]["evidence_coverage_score"] < 100.0
    assert req_selfie_missing["authenticity_assurance_level"] == "UNVERIFIED_INSUFFICIENT"
    assert req_selfie_missing["identity_trust_score"] <= doc_only_aadhaar["identity_trust_score"]

    # 3. Multi-document order invariance: swapping [doc-aadhaar, doc-passport] <-> [doc-passport, doc-aadhaar]
    ab = _full_clean_case()
    ba = _full_clean_case()
    ba["forensics_results"] = list(reversed(ba["forensics_results"]))
    ba["ocr_results"] = list(reversed(ba["ocr_results"]))
    ba["qr_mrz_analysis"]["per_document_qr"] = list(reversed(ba["qr_mrz_analysis"]["per_document_qr"]))
    ba["qr_mrz_analysis"]["per_document_mrz"] = list(reversed(ba["qr_mrz_analysis"]["per_document_mrz"]))

    res_ab = risk_engine.calculate_trust_score(**ab)
    res_ba = risk_engine.calculate_trust_score(**ba)
    assert res_ab["identity_trust_score"] == res_ba["identity_trust_score"]
    assert res_ab["score_dimensions"] == res_ba["score_dimensions"]
    assert res_ab["risk_level"] == res_ba["risk_level"]
    assert res_ab["authenticity_assurance_level"] == res_ba["authenticity_assurance_level"]

    # Legacy pillars[] preserved with calibrated confidences removed (None) and valid explainability
    assert len(res_ab["pillars"]) == 6
    assert all(p["confidence"] is None for p in res_ab["pillars"])
    for chk in res_ab["evidence_checks"]:
        assert chk["document_id"]
        assert chk["explanation"]
        assert chk["calibrated_probability"] is False


def test_conservative_policy_blocks_low_risk_and_verified_without_independent_proof():
    def _assert_not_low_risk_or_verified(res, expected_assurance=None):
        assert res["risk_level"] != "LOW_RISK"
        assert res["final_trust_score"] <= 78.0
        assert res["verification_policy"]["independent_identity_sufficient"] is False
        assert res["authenticity_assurance_level"] != "CRYPTOGRAPHICALLY_VERIFIED"
        assert all(p["status"] != "VERIFIED" for p in res["pillars"])
        if expected_assurance is not None:
            assert res["authenticity_assurance_level"] == expected_assurance

    # 1. High OCR agreement + unsigned QR XML + valid MRZ check digits (no face/provenance)
    res_ocr_qr_mrz = risk_engine.calculate_trust_score(
        [{"document_id": "d1", "doc_type": "NATIONAL_ID_AADHAAR", "ela_score": 2.0, "ela_anomaly_detected": "NO_ELA_ANOMALY_DETECTED"}],
        [{"document_id": "d1", "doc_type": "NATIONAL_ID_AADHAAR", "ocr_confidence": 100.0, "engine_used": "PYPDF_NATIVE_STREAM", "structured_fields": {"name": "SYNTHETIC HOLDER", "document_number": "900000000301"}}],
        {"match_status": "SINGLE_FACE_ISOLATED", "confidence": None},
        {
            "per_document_qr": [{"document_id": "d1", "doc_type": "NATIONAL_ID_AADHAAR", "detected": True, "structure_valid": True, "consistency_status": "CONSISTENT", "cryptographic_verification": "NOT_SUPPORTED_PLAIN_PAYLOAD", "applicable_for_doc_type": True}],
            "per_document_mrz": [{"document_id": "d1", "doc_type": "PASSPORT", "mrz_detected": True, "structure_valid": True, "checksum_valid": True, "ocr_consistency_status": "CONSISTENT", "document_authenticity_verified": False}],
        },
        {"cross_check_status": "SINGLE_DOCUMENT_ONLY"},
        {"synthetic_risk": "UNCONFIGURED", "applicable": False},
    )
    _assert_not_low_risk_or_verified(res_ocr_qr_mrz, "CONSISTENCY_CORROBORATED")
    assert res_ocr_qr_mrz["risk_level"] == "REQUIRES_REVIEW"

    # 2. High HOG face similarity (98%, uncalibrated) + cross-document OCR agreement without provenance
    res_hog_xdoc = risk_engine.calculate_trust_score(
        _clean_forensics(),
        _clean_ocr(),
        {"match_status": "MATCH", "similarity_score": 98.0, "confidence": None, "calibrated": False, "selfie_uploaded": True},
        {"qr_analysis": {"consistency_status": "NOT_PRESENT"}, "mrz_analysis": {"mrz_detected": False}},
        {"cross_check_status": "CONSISTENT_MATCH", "provenance_verified": False},
        {"synthetic_risk": "LOW_SYNTHETIC_RISK", "confidence": None},
    )
    _assert_not_low_risk_or_verified(res_hog_xdoc, "CONSISTENCY_CORROBORATED")
    assert res_hog_xdoc["risk_level"] == "REQUIRES_REVIEW"

    # 3. Clean ELA + clean FFT only without independently validated evidence
    res_ela_fft = risk_engine.calculate_trust_score(
        _clean_forensics(),
        _clean_ocr(),
        {"match_status": "SINGLE_FACE_ISOLATED", "confidence": None},
        {"qr_analysis": {"consistency_status": "NOT_PRESENT"}, "mrz_analysis": {"mrz_detected": False}},
        {"cross_check_status": "SINGLE_DOCUMENT_ONLY"},
        {"synthetic_risk": "LOW_SYNTHETIC_RISK", "confidence": None, "applicable": True},
    )
    _assert_not_low_risk_or_verified(res_ela_fft, "SYNTACTIC_AND_HEURISTIC_ONLY")
    assert res_ela_fft["risk_level"] == "REQUIRES_REVIEW"

    # 4. ALL heuristic & offline consistency signals agreeing without provenance or calibration
    res_all_offline = risk_engine.calculate_trust_score(**_full_clean_case())
    _assert_not_low_risk_or_verified(res_all_offline, "CONSISTENCY_CORROBORATED")
    assert res_all_offline["risk_level"] == "REQUIRES_REVIEW"
    assert "not verified" in res_all_offline["summary"].lower()

    # 5. Genuine contradiction despite high technical scores AND even calibrated face match -> <= 49.0 SUSPICIOUS/HIGH_FRAUD_RISK
    contra_high_tech = _full_clean_case()
    contra_high_tech["face_analysis"]["calibrated"] = True
    contra_high_tech["qr_mrz_analysis"]["per_document_mrz"][1]["ocr_consistency_status"] = "MISMATCH"
    contra_high_tech["qr_mrz_analysis"]["per_document_mrz"][1]["discrepancies_with_ocr"] = [
        "Holder name contradiction between MRZ field and extracted OCR record."
    ]
    res_contra = risk_engine.calculate_trust_score(**contra_high_tech)
    assert res_contra["identity_trust_score"] <= 49.0
    assert res_contra["risk_level"] in ("SUSPICIOUS", "HIGH_FRAUD_RISK")
    assert res_contra["authenticity_assurance_level"] == "COMPROMISED_OR_CONTRADICTORY"


def test_insufficient_evidence_semantics_unambiguous_across_states():
    # 1. All evidence missing -> complete absence of usable baseline telemetry
    res_missing = risk_engine.calculate_trust_score(
        [],
        [],
        {"match_status": "SINGLE_FACE_ISOLATED"},
        {"qr_analysis": {"consistency_status": "NOT_PRESENT"}, "mrz_analysis": {"mrz_detected": False}},
        {"cross_check_status": "SINGLE_DOCUMENT_ONLY"},
        {"synthetic_risk": "UNCONFIGURED"},
    )
    assert res_missing["insufficient_evidence"] is True
    assert res_missing["insufficient_usable_evidence"] is True
    assert res_missing["insufficient_for_assurance"] is True
    assert res_missing["evidence_sufficiency_state"] == "INSUFFICIENT_USABLE_EVIDENCE"
    assert res_missing["authenticity_assurance_level"] == "UNVERIFIED_INSUFFICIENT"
    assert res_missing["identity_trust_score"] == 0.0
    assert res_missing["risk_level"] == "INCONCLUSIVE"
    assert res_missing["verification_policy"]["evidence_sufficiency_state"] == "INSUFFICIENT_USABLE_EVIDENCE"

    # 2. Inconclusive QR with otherwise usable offline evidence -> usable baseline exists, assurance blocked cleanly
    inc_qr_case = _full_clean_case()
    inc_qr_case["qr_mrz_analysis"]["per_document_qr"][0]["consistency_status"] = "INCONCLUSIVE"
    res_inc_qr = risk_engine.calculate_trust_score(**inc_qr_case)
    assert res_inc_qr["insufficient_evidence"] is False
    assert res_inc_qr["insufficient_usable_evidence"] is False
    assert res_inc_qr["insufficient_for_assurance"] is True
    assert res_inc_qr["evidence_sufficiency_state"] == "INCOMPLETE_VERIFICATION_SIGNAL"
    assert res_inc_qr["authenticity_assurance_level"] == "UNVERIFIED_INSUFFICIENT"
    assert res_inc_qr["identity_trust_score"] > 0.0
    assert res_inc_qr["risk_level"] == "REQUIRES_REVIEW"
    assert "usable" in res_inc_qr["evidence_state_reason"].lower()

    # 3. Available heuristic evidence without independently validated identity proof -> non-zero review, assurance false
    res_heur_only = risk_engine.calculate_trust_score(**_full_clean_case())
    assert res_heur_only["insufficient_evidence"] is False
    assert res_heur_only["insufficient_usable_evidence"] is False
    assert res_heur_only["insufficient_for_assurance"] is True
    assert res_heur_only["evidence_sufficiency_state"] == "HEURISTIC_ONLY_NO_INDEPENDENT_PROOF"
    assert res_heur_only["authenticity_assurance_level"] == "CONSISTENCY_CORROBORATED"
    assert res_heur_only["risk_level"] == "REQUIRES_REVIEW"

    # 4. Independently validated proof (calibrated face benchmark) -> sufficient for assurance
    cal_ok = _full_clean_case()
    cal_ok["face_analysis"]["calibrated"] = True
    res_cal = risk_engine.calculate_trust_score(**cal_ok)
    assert res_cal["insufficient_evidence"] is False
    assert res_cal["insufficient_for_assurance"] is False
    assert res_cal["evidence_sufficiency_state"] == "SUFFICIENT_INDEPENDENT_VALIDATION"
    assert res_cal["risk_level"] == "LOW_RISK"

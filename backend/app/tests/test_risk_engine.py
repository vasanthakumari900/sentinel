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
    face = {"match_status": "MATCH", "similarity_score": 88.5, "confidence": 90.0}
    qr = {
        "qr_analysis": {"consistency_status": "CONSISTENT"},
        "mrz_analysis": {"checksum_valid": True, "mrz_detected": True, "ocr_consistency_status": "CONSISTENT"},
    }
    cross_doc = {"cross_check_status": "SINGLE_DOCUMENT_ONLY", "discrepancies": []}
    synth = {"synthetic_risk": "LOW_SYNTHETIC_RISK", "confidence": 85.0}

    result = risk_engine.calculate_trust_score(_clean_forensics(), _clean_ocr(), face, qr, cross_doc, synth)
    assert 80.0 <= result["final_trust_score"] <= 100.0
    assert result["risk_level"] == "LOW_RISK"
    assert len(result["pillars"]) == 6
    assert "cryptographically" not in str(result).lower()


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
        assert 50.0 <= qr_pillar["score"] < 80.0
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
    assert res_qr["final_trust_score"] <= 59.0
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
    assert res_mrz["final_trust_score"] <= 59.0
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
    assert res_mrz_ocr["final_trust_score"] <= 59.0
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
    assert res_face["final_trust_score"] <= 59.0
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
    assert res_cross["final_trust_score"] <= 59.0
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
    assert res["risk_level"] == "REQUIRES_REVIEW"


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
            assert "15% 55.0/100 INCONCLUSIVE" in normalized
            assert "15% 55.0/100 VERIFIED" not in normalized
        elif qr_state == "CODE_UNREADABLE":
            assert "15% 50.0/100 REVIEW" in normalized
        elif qr_state == "NOT_PRESENT":
            assert "15% 65.0/100 NOT_PRESENT" in normalized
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

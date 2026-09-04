from app.services.ai.risk_engine import risk_engine


def test_clean_authentic_document_high_score():
    forensics = [{
        "ela_score": 5.2,
        "ela_anomaly_detected": "NORMAL_AUTHENTIC",
        "noise_variance": 2.1,
        "noise_status": "UNIFORM_NOISE_FLOOR",
        "copy_move_clones_found": 0
    }]
    ocrs = [{
        "ocr_confidence": 92.0,
        "engine_used": "PYPDF_NATIVE_STREAM",
        "structured_fields": {"name": "VIKRAM RAO", "document_number": "ABCDE1234F"}
    }]
    face = {"match_status": "MATCH", "similarity_score": 88.5, "confidence": 90.0}
    qr = {"qr_analysis": {"consistency_status": "CONSISTENT"}, "mrz_analysis": {"checksum_valid": True, "mrz_detected": True}}
    cross_doc = {"cross_check_status": "SINGLE_DOCUMENT_ONLY", "discrepancies": []}
    synth = {"synthetic_risk": "LOW_SYNTHETIC_RISK", "confidence": 85.0}

    result = risk_engine.calculate_trust_score(forensics, ocrs, face, qr, cross_doc, synth)
    assert 80.0 <= result["final_trust_score"] <= 100.0
    assert result["risk_level"] == "LOW_RISK"
    assert len(result["pillars"]) == 6


def test_severely_tampered_document_low_score():
    forensics = [{
        "ela_score": 45.0,
        "ela_anomaly_detected": "ANOMALOUS_TAMPERING_INDICATOR",
        "noise_variance": 12.5,
        "noise_status": "HIGH_NOISE_INCONSISTENCY",
        "copy_move_clones_found": 3
    }]
    ocrs = [{
        "ocr_confidence": 35.0,
        "engine_used": "EASYOCR_DEEP_NEURAL",
        "structured_fields": {}
    }]
    face = {"match_status": "NO_MATCH", "similarity_score": 22.0, "confidence": 85.0}
    qr = {"qr_analysis": {"consistency_status": "INCONSISTENT"}, "mrz_analysis": {"checksum_valid": False, "mrz_detected": True}}
    cross_doc = {"cross_check_status": "MISMATCH_DETECTED", "discrepancies": ["Name mismatch"]}
    synth = {"synthetic_risk": "HIGH_SYNTHETIC_RISK", "confidence": 75.0}

    result = risk_engine.calculate_trust_score(forensics, ocrs, face, qr, cross_doc, synth)
    assert result["final_trust_score"] < 45.0
    assert result["risk_level"] in ["HIGH_FRAUD_RISK", "SUSPICIOUS"]
    assert len(result["contributing_factors"]) > 0

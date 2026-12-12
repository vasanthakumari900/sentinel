import io
import numpy as np
import cv2
from reportlab.pdfgen import canvas
from app.core.config import settings
from app.services.ai.document_preprocessor import preprocessor
from app.services.ai.face_service import FaceService
from app.services.ai.image_forensics import (
    ELA_NO_ANOMALY_STATUS,
    forensic_engine,
    normalize_ela_status,
)
from app.services.ai.ocr_service import ocr_service
from app.services.ai.risk_engine import risk_engine
from app.services.ai.synthetic_media_service import SyntheticMediaService
from app.services.storage.storage_service import storage_service


def test_blur_and_quality_assessment():
    # Create sharp synthetic image with high contrast text
    sharp_img = np.ones((200, 400, 3), dtype=np.uint8) * 255
    cv2.putText(sharp_img, "OFFICIAL IDENTITY", (20, 100), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (0, 0, 0), 3)

    metrics = preprocessor.analyze_quality(sharp_img)
    assert "laplacian_blur_score" in metrics
    assert "is_blurry" in metrics
    assert metrics["laplacian_blur_score"] > 50.0  # Sharp image should have significant variance


def test_ela_execution_and_heatmap_generation():
    # Create image with artificial spliced rectangle
    img = np.ones((256, 256, 3), dtype=np.uint8) * 120
    # Add high frequency spliced block
    img[50:120, 50:120] = np.random.randint(0, 255, (70, 70, 3), dtype=np.uint8)

    ela_score, status, heatmap_path = forensic_engine.run_ela(img, case_id="TEST_CASE")
    try:
        assert isinstance(ela_score, float)
        assert ela_score >= 0.0
        assert status != "NORMAL_AUTHENTIC"
        assert heatmap_path.endswith(".png")
    finally:
        storage_service.delete_managed_file(heatmap_path)


def test_forensics_terminology_backward_compat_and_uncalibrated_diagnostics(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "DERIVED_DIR", str(tmp_path / "derived"))

    clean_img = np.ones((220, 340, 3), dtype=np.uint8) * 200
    cv2.putText(clean_img, "SYNTHETIC HEADER", (20, 80), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (40, 40, 40), 2)

    out = forensic_engine.analyze_document(clean_img, case_id="STAGE2_FORENSICS")
    assert out["ela_anomaly_detected"] == ELA_NO_ANOMALY_STATUS
    assert out["ela_anomaly_detected"] != "NORMAL_AUTHENTIC"
    assert out["authenticity_verified"] is False
    assert out["calibrated_probability"] is False
    assert out["ela_calibrated"] is False

    # Noise and ORB Copy-Move explicitly marked as uncalibrated diagnostic signals only
    assert out["noise_calibrated"] is False
    assert out["noise_scoring_eligible"] is False
    assert out["copy_move_calibrated"] is False
    assert out["copy_move_scoring_eligible"] is False
    assert out["diagnostic_signals"]["noise_inconsistency"]["recommended_weight"] == 0.0
    assert out["diagnostic_signals"]["noise_inconsistency"]["diagnostic_only"] is True
    assert out["diagnostic_signals"]["copy_move_orb"]["recommended_weight"] == 0.0
    assert out["diagnostic_signals"]["copy_move_orb"]["diagnostic_only"] is True
    assert out["diagnostic_signals"]["ela"]["proves_authenticity"] is False

    # Historical NORMAL_AUTHENTIC / NORMAL records normalize cleanly for backward compatibility
    assert normalize_ela_status("NORMAL_AUTHENTIC") == "NO_ELA_ANOMALY_DETECTED"
    assert normalize_ela_status("NORMAL") == "NO_ELA_ANOMALY_DETECTED"
    assert normalize_ela_status("ANOMALOUS_TAMPERING_INDICATOR") == "ANOMALOUS_TAMPERING_INDICATOR"

    # Untouched Stage 2 Risk Engine continues accepting both legacy NORMAL_AUTHENTIC and new NO_ELA_ANOMALY_DETECTED
    base_kwargs = dict(
        ocr_results=[{"ocr_confidence": 90.0, "engine_used": "TEST", "structured_fields": {"name": "A B", "document_number": "D1234567"}}],
        face_analysis={"match_status": "SINGLE_FACE_ISOLATED", "confidence": None},
        qr_mrz_analysis={"qr_analysis": {"consistency_status": "CONSISTENT"}, "mrz_analysis": {"mrz_detected": False}},
        cross_doc_analysis={"cross_check_status": "SINGLE_DOCUMENT_ONLY"},
        synthetic_analysis={"synthetic_risk": "UNCONFIGURED", "confidence": None},
    )
    res_new = risk_engine.calculate_trust_score([{"ela_anomaly_detected": ELA_NO_ANOMALY_STATUS, "noise_status": "UNIFORM_NOISE_FLOOR", "copy_move_clones_found": 0}], **base_kwargs)
    res_legacy = risk_engine.calculate_trust_score([{"ela_anomaly_detected": "NORMAL_AUTHENTIC", "noise_status": "UNIFORM_NOISE_FLOOR", "copy_move_clones_found": 0}], **base_kwargs)
    assert res_new["final_trust_score"] == res_legacy["final_trust_score"]


def test_synthetic_media_uncalibrated_states_and_no_fake_confidence():
    svc = SyntheticMediaService()

    # NOT_APPLICABLE on None / invalid input
    missing = svc.analyze_synthetic_artifacts(None)
    assert missing["analysis_state"] == "NOT_APPLICABLE"
    assert missing["synthetic_risk"] == "UNCONFIGURED"
    assert missing["confidence"] is None
    assert missing["calibrated_probability"] is False
    assert missing["onnx_inference_executed"] is False

    # Explicit NOT_CONFIGURED helper
    unconf = svc.build_status_result("NOT_CONFIGURED")
    assert unconf["analysis_state"] == "NOT_CONFIGURED"
    assert unconf["confidence"] is None
    assert unconf["onnx_inference_executed"] is False

    # Valid portrait runs uncalibrated FFT heuristic (confidence removed; never claims ONNX execution)
    portrait = np.ones((128, 128, 3), dtype=np.uint8) * 140
    executed = svc.analyze_synthetic_artifacts(portrait)
    assert executed["analysis_state"] == "EXECUTED"
    assert executed["confidence"] is None
    assert executed["calibrated"] is False
    assert executed["calibrated_probability"] is False
    assert executed["method"] == "2D_FFT_SPECTRAL_HEURISTIC_UNCALIBRATED"
    assert executed["onnx_inference_executed"] is False
    assert "uncalibrated" in executed["status_text"].lower()

    # Even if deepfake_detector.onnx flag is true, ONNX inference is NOT executed or claimed
    svc.has_onnx_model = True
    executed_with_file = svc.analyze_synthetic_artifacts(portrait)
    assert executed_with_file["onnx_inference_executed"] is False
    assert executed_with_file["onnx_model_status"] == "NOT_EXECUTED_INFERENCE_UNIMPLEMENTED"
    assert "not executed" in executed_with_file["model_info"].lower()


def test_face_service_uncalibrated_similarity_and_states(monkeypatch):
    svc = FaceService()

    # NOT_APPLICABLE on None input
    none_res = svc.compare_faces(None, None)
    assert none_res["analysis_state"] == "NOT_APPLICABLE"
    assert none_res["match_status"] == "INCONCLUSIVE"
    assert none_res["confidence"] is None
    assert none_res["calibrated"] is False
    assert none_res["calibrated_probability"] is False
    assert none_res["biometric_identity_verified"] is False

    # Blank card -> no face detected
    blank = np.ones((120, 120, 3), dtype=np.uint8) * 240
    no_face = svc.compare_faces(blank, None)
    assert no_face["match_status"] == "FACE_NOT_DETECTED"
    assert no_face["analysis_state"] == "EXECUTED_NO_FACE_DETECTED"
    assert no_face["confidence"] is None
    assert no_face["biometric_identity_verified"] is False

    # Isolate single face -> confidence must be None (arbitrary 85.0 removed)
    portrait = np.random.RandomState(42).randint(40, 220, (160, 160, 3), dtype=np.uint8)
    monkeypatch.setattr(svc, "detect_faces", lambda img: [{"x": 20, "y": 20, "w": 80, "h": 80}])
    single_res = svc.compare_faces(portrait, None)
    assert single_res["match_status"] == "SINGLE_FACE_ISOLATED"
    assert single_res["analysis_state"] == "PARTIAL_SINGLE_FACE"
    assert single_res["confidence"] is None
    assert single_res["calibrated"] is False
    assert single_res["biometric_identity_verified"] is False

    # Paired match -> raw similarity score reported without fake calibrated probability or verification proof
    pair_res = svc.compare_faces(portrait, portrait.copy())
    assert pair_res["analysis_state"] == "EXECUTED"
    assert pair_res["match_status"] == "MATCH"
    assert isinstance(pair_res["similarity_score"], float)
    assert pair_res["confidence"] is None
    assert pair_res["calibrated"] is False
    assert pair_res["calibrated_probability"] is False
    assert pair_res["biometric_identity_verified"] is False
    assert pair_res["method"] == "OPENCV_HAAR_HOG_GRAYSCALE_UNCALIBRATED"
    assert "does not constitute calibrated biometric verification" in pair_res["details"].lower()


def test_ocr_service_distinguishes_extraction_confidence_from_authenticity(monkeypatch):
    # Create clean synthetic PDF with native text stream
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    c.drawString(50, 720, "IDENTITY RECORD Name: SYNTHETIC PDF DOB: 15/08/1995 SYNP0001A")
    c.save()
    pdf_bytes = buf.getvalue()

    dummy_img = np.ones((120, 200, 3), dtype=np.uint8) * 255
    pdf_out = ocr_service.extract_text(dummy_img, file_bytes=pdf_bytes, is_pdf=True)

    assert pdf_out["engine_used"] in ("PYPDF_NATIVE_STREAM", "PYMUPDF_NATIVE_STREAM")
    assert pdf_out["ocr_confidence"] >= 99.0
    assert pdf_out["extraction_confidence"] == pdf_out["ocr_confidence"]
    assert pdf_out["confidence_type"] == "NATIVE_PDF_STREAM_READABILITY"
    assert pdf_out["pdf_stream_extracted"] is True
    assert pdf_out["calibrated_probability"] is False
    assert pdf_out["authenticity_verified"] is False
    assert pdf_out["analysis_state"] == "EXECUTED"
    assert "does not prove identity or document authenticity" in pdf_out["status_note"].lower()

    # Blank image without text or missing OCR runtime keeps flags honest
    blank_out = ocr_service.extract_text(dummy_img, file_bytes=None, is_pdf=False)
    assert blank_out["calibrated_probability"] is False
    assert blank_out["authenticity_verified"] is False
    assert blank_out["pdf_stream_extracted"] is False
    assert blank_out["confidence_type"] == "NONE"
    assert blank_out["analysis_state"] in ("EXECUTED_NO_TEXT", "NOT_CONFIGURED", "EXECUTION_ERROR")

    # Executed image OCR token confidence is also marked uncalibrated (not probability/authenticity proof)
    monkeypatch.setattr(
        ocr_service,
        "_run_easyocr",
        lambda img, boxes, confs: (confs.append(88.5), "SYNTHETIC IMAGE OCR TEXT SYNP0001A")[1],
    )
    monkeypatch.setattr("app.services.ai.ocr_service._HAS_EASYOCR", True)
    img_out = ocr_service.extract_text(dummy_img, file_bytes=None, is_pdf=False)
    assert img_out["engine_used"] == "EASYOCR_DEEP_NEURAL"
    assert img_out["ocr_confidence"] == 88.5
    assert img_out["extraction_confidence"] == 88.5
    assert img_out["confidence_type"] == "OCR_ENGINE_TOKEN_SCORE_UNCALIBRATED"
    assert img_out["calibrated_probability"] is False
    assert img_out["authenticity_verified"] is False
    assert img_out["pdf_stream_extracted"] is False

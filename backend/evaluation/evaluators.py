import os
import statistics
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List
import cv2
import numpy as np
from app.core.config import settings
from app.services.ai.cross_document_service import cross_doc_service
from app.services.ai.document_preprocessor import preprocessor
from app.services.ai.face_service import face_service
from app.services.ai.image_forensics import ImageForensicEngine
from app.services.ai.mrz_service import mrz_service
from app.services.ai.ocr_service import ocr_service
from app.services.ai.qr_service import qr_service
from app.services.ai.risk_engine import risk_engine
from app.services.ai.synthetic_media_service import synthetic_service
from app.services.storage.storage_service import storage_service
from evaluation.dataset_generator import REPO_ROOT, to_repo_relative_posix
from evaluation.metrics import (
    compute_binary_metrics,
    compute_cer,
    compute_timing_stats,
    compute_wer,
    normalize_whitespace,
)


def resolve_repo_path(path_str: str) -> str:
    """Resolves a repository-relative POSIX path (or existing absolute path) for runtime I/O."""
    p = Path(path_str)
    if p.is_absolute():
        return str(p)
    return str((REPO_ROOT / p).resolve())


def evaluate_ocr_pdf(dataset: Dict[str, Any]) -> Dict[str, Any]:
    text_stream_records = [r for r in dataset["records"] if r["has_text_stream"]]
    raster_records = [r for r in dataset["records"] if not r["has_text_stream"]]

    cers: List[float] = []
    wers: List[float] = []
    latencies_ms: List[float] = []
    y_true_valid_id: List[bool] = []
    y_pred_valid_id: List[bool] = []
    engine_counts: Dict[str, int] = {}

    field_matches = {"document_number": 0, "document_type_hint": 0, "name": 0, "dob": 0, "gender": 0}
    valid_field_total = 0
    stream_failures = 0

    placeholder_img = np.ones((64, 64, 3), dtype=np.uint8) * 255

    for rec in text_stream_records:
        with open(resolve_repo_path(rec["file_path"]), "rb") as f:
            pdf_bytes = f.read()

        t0 = time.perf_counter()
        out = ocr_service.extract_text(
            placeholder_img,
            file_bytes=pdf_bytes,
            is_pdf=True,
            preferred_engine="AUTO_SELECT",
        )
        latencies_ms.append((time.perf_counter() - t0) * 1000.0)

        eng = out.get("engine_used", "NONE")
        engine_counts[eng] = engine_counts.get(eng, 0) + 1
        if out.get("errors") or not out.get("extracted_text"):
            stream_failures += 1

        cers.append(compute_cer(rec["expected_transcript"], out.get("extracted_text", "")))
        wers.append(compute_wer(rec["expected_transcript"], out.get("extracted_text", "")))

        fields = out.get("structured_fields", {})
        y_true_valid_id.append(bool(rec["has_valid_id"]))
        y_pred_valid_id.append(bool(fields.get("document_number")))

        if rec["has_valid_id"]:
            valid_field_total += 1
            for k in field_matches:
                exp_val = normalize_whitespace(rec.get(f"expected_{k}")).upper()
                got_val = normalize_whitespace(fields.get(k)).upper()
                if exp_val and got_val == exp_val:
                    field_matches[k] += 1

    # Evaluate raster-only PDFs cleanly to document missing raster OCR weights/binary impact
    raster_failures = 0
    raster_latencies: List[float] = []
    raster_errors: List[str] = []
    for rec in raster_records:
        with open(resolve_repo_path(rec["file_path"]), "rb") as f:
            pdf_bytes = f.read()
        t0 = time.perf_counter()
        img_bgr, _ = preprocessor.load_image_from_bytes_or_path(pdf_bytes, "application/pdf")
        out = ocr_service.extract_text(img_bgr, file_bytes=pdf_bytes, is_pdf=True)
        raster_latencies.append((time.perf_counter() - t0) * 1000.0)
        if not out.get("extracted_text"):
            raster_failures += 1
        for err in out.get("errors", []):
            if err not in raster_errors:
                raster_errors.append(err)

    field_accuracy_pct = {
        k: round((v / valid_field_total) * 100.0, 2) if valid_field_total else None
        for k, v in field_matches.items()
    }

    return {
        "module": "OCR Native PDF Extraction & Structured Field Parsing",
        "status": "EVALUATED",
        "dataset_size": dataset["total"],
        "subsets": {
            "native_text_stream_pdfs": len(text_stream_records),
            "raster_only_pdfs_without_text_layer": len(raster_records),
        },
        "native_pdf_metrics": {
            "mean_cer": round(statistics.mean(cers), 6) if cers else None,
            "max_cer": round(max(cers), 6) if cers else None,
            "mean_wer": round(statistics.mean(wers), 6) if wers else None,
            "max_wer": round(max(wers), 6) if wers else None,
            "stream_failure_count": stream_failures,
            "stream_failure_rate_pct": round((stream_failures / len(text_stream_records)) * 100.0, 2),
            "engine_counts": engine_counts,
            "valid_id_pattern_detection": compute_binary_metrics(y_true_valid_id, y_pred_valid_id),
            "valid_doc_field_exact_accuracy_pct": field_accuracy_pct,
            "timing": compute_timing_stats(latencies_ms),
        },
        "raster_pdf_fallback_check": {
            "sample_count": len(raster_records),
            "extracted_text_failures": raster_failures,
            "failure_rate_pct": round((raster_failures / len(raster_records)) * 100.0, 2) if raster_records else None,
            "observed_engine_errors": raster_errors,
            "timing": compute_timing_stats(raster_latencies),
        },
    }


def evaluate_qr_verification(dataset: Dict[str, Any]) -> Dict[str, Any]:
    y_true_has_qr: List[bool] = []
    y_pred_has_qr: List[bool] = []
    y_true_tampered: List[bool] = []
    y_pred_tampered: List[bool] = []
    status_counts: Dict[str, int] = {}
    latencies_ms: List[float] = []
    exact_status_matches = 0
    missed_qr_samples: List[str] = []

    for rec in dataset["records"]:
        img = cv2.imread(resolve_repo_path(rec["file_path"]))
        t0 = time.perf_counter()
        out = qr_service.decode_and_validate(img, rec["ocr_fields"])
        latencies_ms.append((time.perf_counter() - t0) * 1000.0)

        detected = bool(out.get("detected"))
        status = out.get("consistency_status", "UNKNOWN")
        status_counts[status] = status_counts.get(status, 0) + 1
        if status == rec["expected_consistency_status"]:
            exact_status_matches += 1
        else:
            missed_qr_samples.append(f"{rec['sample_id']}:{status} (expected {rec['expected_consistency_status']})")

        y_true_has_qr.append(bool(rec["has_qr"]))
        y_pred_has_qr.append(detected)
        y_true_tampered.append(bool(rec["is_tampered"]))
        y_pred_tampered.append(detected and status == "INCONSISTENT")

    return {
        "module": "QR Decoding & Consistency Verification",
        "status": "EVALUATED",
        "dataset_size": dataset["total"],
        "qr_detection_metrics": compute_binary_metrics(y_true_has_qr, y_pred_has_qr),
        "tamper_mismatch_detection_metrics": compute_binary_metrics(y_true_tampered, y_pred_tampered),
        "exact_consistency_status_accuracy_pct": round((exact_status_matches / dataset["total"]) * 100.0, 2),
        "predicted_status_distribution": status_counts,
        "misclassified_samples": missed_qr_samples,
        "timing": compute_timing_stats(latencies_ms),
    }


def evaluate_mrz_validation(dataset: Dict[str, Any]) -> Dict[str, Any]:
    y_true_tampered: List[bool] = []
    y_pred_tampered: List[bool] = []
    per_format_true: Dict[str, List[bool]] = {"TD1": [], "TD2": [], "TD3": []}
    per_format_pred: Dict[str, List[bool]] = {"TD1": [], "TD2": [], "TD3": []}

    format_matches = 0
    name_matches = 0
    docnum_matches = 0
    latencies_ms: List[float] = []

    for rec in dataset["records"]:
        t0 = time.perf_counter()
        out = mrz_service.find_and_parse_mrz(rec["mrz_text"], rec["ocr_fields"])
        latencies_ms.append((time.perf_counter() - t0) * 1000.0)

        detected = bool(out.get("mrz_detected"))
        chk_valid = out.get("checksum_valid")
        pred_tampered = (not detected) or (chk_valid is False)

        fmt = rec["format"]
        y_true_tampered.append(bool(rec["is_tampered"]))
        y_pred_tampered.append(pred_tampered)
        per_format_true[fmt].append(bool(rec["is_tampered"]))
        per_format_pred[fmt].append(pred_tampered)

        if out.get("mrz_format") == rec["expected_format"]:
            format_matches += 1
        parsed = out.get("parsed_fields", {})
        if normalize_whitespace(parsed.get("name")).upper() == rec["expected_name"]:
            name_matches += 1
        got_doc = parsed.get("document_number") or parsed.get("passport_number") or ""
        if got_doc == rec["expected_document_number"]:
            docnum_matches += 1

    return {
        "module": "ICAO MRZ (TD1 / TD2 / TD3) Parsing & Checksum Validation",
        "status": "EVALUATED",
        "dataset_size": dataset["total"],
        "overall_tamper_detection_metrics": compute_binary_metrics(y_true_tampered, y_pred_tampered),
        "per_format_tamper_metrics": {
            fmt: compute_binary_metrics(per_format_true[fmt], per_format_pred[fmt])
            for fmt in ("TD1", "TD2", "TD3")
        },
        "format_classification_accuracy_pct": round((format_matches / dataset["total"]) * 100.0, 2),
        "parsed_name_accuracy_pct": round((name_matches / dataset["total"]) * 100.0, 2),
        "parsed_doc_number_accuracy_pct": round((docnum_matches / dataset["total"]) * 100.0, 2),
        "timing": compute_timing_stats(latencies_ms),
    }


def evaluate_ela(dataset: Dict[str, Any]) -> Dict[str, Any]:
    y_true: List[bool] = []
    y_pred_any_anomaly: List[bool] = []
    y_pred_strict_tamper: List[bool] = []
    status_counts: Dict[str, int] = {}
    auth_scores: List[float] = []
    tampered_scores: List[float] = []
    latencies_ms: List[float] = []

    orig_derived = settings.DERIVED_DIR
    with tempfile.TemporaryDirectory(prefix="sentinel_eval_ela_") as tmp_dir:
        settings.DERIVED_DIR = tmp_dir
        try:
            for rec in dataset["records"]:
                img = cv2.imread(resolve_repo_path(rec["file_path"]))
                t0 = time.perf_counter()
                ela_score, ela_status, heatmap_path, _ = ImageForensicEngine.run_ela(img, case_id="EVAL_ELA")
                latencies_ms.append((time.perf_counter() - t0) * 1000.0)
                storage_service.delete_managed_file(heatmap_path)

                status_counts[ela_status] = status_counts.get(ela_status, 0) + 1
                is_man = bool(rec["is_manipulated"])
                y_true.append(is_man)
                y_pred_any_anomaly.append(ela_status != "NORMAL_AUTHENTIC")
                y_pred_strict_tamper.append(ela_status == "ANOMALOUS_TAMPERING_INDICATOR")
                (tampered_scores if is_man else auth_scores).append(ela_score)
        finally:
            settings.DERIVED_DIR = orig_derived

    return {
        "module": "ELA Image Manipulation Detection",
        "status": "EVALUATED",
        "dataset_size": dataset["total"],
        "metrics_any_anomaly_flag": compute_binary_metrics(y_true, y_pred_any_anomaly),
        "metrics_strict_anomalous_only": compute_binary_metrics(y_true, y_pred_strict_tamper),
        "status_distribution": status_counts,
        "mean_ela_score_authentic": round(statistics.mean(auth_scores), 3) if auth_scores else None,
        "mean_ela_score_manipulated": round(statistics.mean(tampered_scores), 3) if tampered_scores else None,
        "timing": compute_timing_stats(latencies_ms),
    }


def evaluate_noise_inconsistency(dataset: Dict[str, Any]) -> Dict[str, Any]:
    y_true: List[bool] = []
    y_pred_any: List[bool] = []
    y_pred_high_only: List[bool] = []
    status_counts: Dict[str, int] = {}
    auth_vars: List[float] = []
    tampered_vars: List[float] = []
    latencies_ms: List[float] = []

    for rec in dataset["records"]:
        img = cv2.imread(resolve_repo_path(rec["file_path"]))
        t0 = time.perf_counter()
        noise_var, noise_status = ImageForensicEngine.run_noise_inconsistency(img)
        latencies_ms.append((time.perf_counter() - t0) * 1000.0)

        status_counts[noise_status] = status_counts.get(noise_status, 0) + 1
        is_man = bool(rec["is_manipulated"])
        y_true.append(is_man)
        y_pred_any.append(noise_status != "UNIFORM_NOISE_FLOOR")
        y_pred_high_only.append(noise_status == "HIGH_NOISE_INCONSISTENCY")
        (tampered_vars if is_man else auth_vars).append(noise_var)

    return {
        "module": "Noise Inconsistency Detection",
        "status": "EVALUATED",
        "dataset_size": dataset["total"],
        "metrics_moderate_or_high_flag": compute_binary_metrics(y_true, y_pred_any),
        "metrics_high_inconsistency_only": compute_binary_metrics(y_true, y_pred_high_only),
        "status_distribution": status_counts,
        "mean_noise_variance_authentic": round(statistics.mean(auth_vars), 3) if auth_vars else None,
        "mean_noise_variance_manipulated": round(statistics.mean(tampered_vars), 3) if tampered_vars else None,
        "timing": compute_timing_stats(latencies_ms),
    }


def evaluate_copy_move(dataset: Dict[str, Any]) -> Dict[str, Any]:
    y_true: List[bool] = []
    y_pred: List[bool] = []
    auth_clones: List[int] = []
    tampered_clones: List[int] = []
    errors = 0
    latencies_ms: List[float] = []

    for rec in dataset["records"]:
        img = cv2.imread(resolve_repo_path(rec["file_path"]))
        t0 = time.perf_counter()
        clone_count, _, err = ImageForensicEngine.run_copy_move_detection(img)
        latencies_ms.append((time.perf_counter() - t0) * 1000.0)

        if err:
            errors += 1
        is_cloned = bool(rec["is_cloned"])
        y_true.append(is_cloned)
        y_pred.append(clone_count > 0)
        (tampered_clones if is_cloned else auth_clones).append(int(clone_count))

    return {
        "module": "ORB Copy-Move Forgery Detection",
        "status": "EVALUATED",
        "dataset_size": dataset["total"],
        "detection_metrics": compute_binary_metrics(y_true, y_pred),
        "error_count": errors,
        "mean_clones_authentic": round(statistics.mean(auth_clones), 2) if auth_clones else None,
        "mean_clones_cloned": round(statistics.mean(tampered_clones), 2) if tampered_clones else None,
        "timing": compute_timing_stats(latencies_ms),
    }


def evaluate_cross_document(dataset: Dict[str, Any]) -> Dict[str, Any]:
    y_true_mismatch: List[bool] = []
    y_pred_mismatch: List[bool] = []
    status_counts: Dict[str, int] = {}
    false_positives: List[str] = []
    latencies_ms: List[float] = []

    for rec in dataset["records"]:
        t0 = time.perf_counter()
        out = cross_doc_service.reconcile_documents(rec["docs"])
        latencies_ms.append((time.perf_counter() - t0) * 1000.0)

        status = out.get("cross_check_status", "UNKNOWN")
        status_counts[status] = status_counts.get(status, 0) + 1
        y_true_mismatch.append(bool(rec["is_mismatch"]))
        pred_mismatch = status == "MISMATCH_DETECTED"
        y_pred_mismatch.append(pred_mismatch)
        if not rec["is_mismatch"] and pred_mismatch:
            false_positives.append(rec["sample_id"])

    return {
        "module": "Cross-Document Identity Reconciliation",
        "status": "EVALUATED",
        "dataset_size": dataset["total"],
        "contradiction_detection_metrics": compute_binary_metrics(y_true_mismatch, y_pred_mismatch),
        "predicted_status_distribution": status_counts,
        "false_positive_samples": false_positives,
        "timing": compute_timing_stats(latencies_ms),
    }


def evaluate_risk_engine(dataset: Dict[str, Any]) -> Dict[str, Any]:
    y_true_fraud: List[bool] = []
    y_pred_suspicious_or_high: List[bool] = []
    y_pred_any_non_low: List[bool] = []

    level_counts: Dict[str, int] = {}
    clean_scores: List[float] = []
    multi_fraud_scores: List[float] = []
    single_stress_scores: List[float] = []
    single_stress_levels: Dict[str, str] = {}
    latencies_ms: List[float] = []

    for rec in dataset["records"]:
        t0 = time.perf_counter()
        out = risk_engine.calculate_trust_score(
            forensics_results=rec["forensics_results"],
            ocr_results=rec["ocr_results"],
            face_analysis=rec["face_analysis"],
            qr_mrz_analysis=rec["qr_mrz_analysis"],
            cross_doc_analysis=rec["cross_doc_analysis"],
            synthetic_analysis=rec["synthetic_analysis"],
        )
        latencies_ms.append((time.perf_counter() - t0) * 1000.0)

        score = float(out["final_trust_score"])
        level = out["risk_level"]
        level_counts[level] = level_counts.get(level, 0) + 1

        y_true_fraud.append(bool(rec["is_fraudulent"]))
        y_pred_suspicious_or_high.append(level in ("SUSPICIOUS", "HIGH_FRAUD_RISK"))
        y_pred_any_non_low.append(level != "LOW_RISK")

        if not rec["is_fraudulent"]:
            clean_scores.append(score)
        elif rec["category"] == "multi_pillar_fraud":
            multi_fraud_scores.append(score)
        else:
            single_stress_scores.append(score)
            single_stress_levels[rec["sample_id"]] = f"{score} ({level})"

    return {
        "module": "Identity Trust Score / Risk Aggregation Engine",
        "status": "EVALUATED",
        "dataset_size": dataset["total"],
        "metrics_suspicious_or_high_cutoff_lt60": compute_binary_metrics(y_true_fraud, y_pred_suspicious_or_high),
        "metrics_any_review_alert_lt80": compute_binary_metrics(y_true_fraud, y_pred_any_non_low),
        "risk_level_distribution": level_counts,
        "score_summary": {
            "clean_mean": round(statistics.mean(clean_scores), 2),
            "clean_min": min(clean_scores),
            "multi_pillar_fraud_mean": round(statistics.mean(multi_fraud_scores), 2),
            "multi_pillar_fraud_max": max(multi_fraud_scores),
            "single_pillar_stress_mean": round(statistics.mean(single_stress_scores), 2),
            "single_pillar_stress_range": [min(single_stress_scores), max(single_stress_scores)],
            "single_pillar_stress_examples": dict(list(single_stress_levels.items())[:5]),
        },
        "timing": compute_timing_stats(latencies_ms),
    }


def inspect_blocked_modules() -> List[Dict[str, Any]]:
    onnx_path = to_repo_relative_posix(os.path.join(settings.MODELS_DIR, "deepfake_detector.onnx"))
    return [
        {
            "module": "Face Detection & Comparison",
            "status": "BLOCKED",
            "runtime_components": {
                "opencv_haar_cascades_available": len(face_service.cascades) > 0,
                "cascade_count": len(face_service.cascades),
            },
            "reason": (
                "No properly licensed synthetic or open-benchmark paired portrait dataset "
                "(genuine same-identity document+selfie pairs vs impostor pairs) is present in the repository. "
                "Per Phase 3 rules, synthetic geometric shapes cannot substitute for biometric face evaluation."
            ),
            "required_for_future_evaluation": [
                "Licensed genuine + impostor face portrait pair dataset (e.g., LFW-compliant research split or licensed synthetic identity pairs with pose/illumination variations).",
                "No-face negative document card subset to measure Haar detection false-positive / false-negative rates.",
                "Labeled pair manifest supporting FAR, FRR, EER, TAR@FAR, Precision, Recall, and F1.",
            ],
        },
        {
            "module": "Synthetic Media / Deepfake Analysis",
            "status": "BLOCKED",
            "runtime_components": {
                "fft_analyzer_active": True,
                "onnx_model_path": onnx_path,
                "has_onnx_model": bool(synthetic_service.has_onnx_model),
            },
            "reason": (
                "No properly licensed dataset of real camera/document faces vs GAN/diffusion-generated synthetic faces "
                "is present in the repository, and optional ONNX weights (deepfake_detector.onnx) are absent and not wired into inference."
            ),
            "required_for_future_evaluation": [
                "Licensed balanced dataset of real portraits and synthetic portraits across multiple GAN and diffusion generators plus JPEG recompression.",
                "Optional ONNX deepfake classifier weights if neural evaluation beyond heuristic 2D FFT is intended.",
            ],
        },
    ]

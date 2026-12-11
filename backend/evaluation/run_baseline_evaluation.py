import json
import os
import sys
from datetime import datetime, timezone
from typing import Any, Dict

# Allow direct execution from repository root or backend/ without modifying backend/app
BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

os.environ.setdefault("ENVIRONMENT", "test")

from evaluation.dataset_generator import DATASETS_DIR, generate_all_datasets, to_repo_relative_posix
from evaluation.evaluators import (
    evaluate_copy_move,
    evaluate_cross_document,
    evaluate_ela,
    evaluate_mrz_validation,
    evaluate_noise_inconsistency,
    evaluate_ocr_pdf,
    evaluate_qr_verification,
    evaluate_risk_engine,
    inspect_blocked_modules,
)

RESULTS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results")


def _format_binary_row(name: str, m: Dict[str, Any], mean_ms: float) -> str:
    return (
        f"| {name} | {m['total']} ({m['positives']}+ / {m['negatives']}-) | "
        f"{m['tp']} | {m['tn']} | {m['fp']} | {m['fn']} | "
        f"{m['accuracy_pct']}% | {m['precision_pct']}% | {m['recall_pct']}% | "
        f"{m['f1_score_pct']}% | {m['false_positive_rate_pct']}% | {m['false_negative_rate_pct']}% | "
        f"{mean_ms} ms |"
    )


def build_markdown_summary(report: Dict[str, Any]) -> str:
    lines = [
        "# SENTINEL ID — Phase 3 Controlled Baseline Evaluation Report",
        "",
        f"- **Generated (UTC):** `{report['executed_at']}`",
        f"- **Generator Seed:** `{report['generator_seed']}`",
        f"- **Manifest Path:** `{report['manifest_path']}`",
        f"- **Generated Binary Files Committed:** `{report['artifact_policy']['binary_files_committed']}`",
        "",
        "## 1. Classification & Detection Summary",
        "",
        "| Module / Metric Target | Samples (+ / -) | TP | TN | FP | FN | Accuracy | Precision | Recall | F1 | FPR | FNR | Mean Time |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]

    r = report["modules"]
    lines.append(_format_binary_row("OCR Valid ID Pattern (Text PDFs)", r["ocr_pdf"]["native_pdf_metrics"]["valid_id_pattern_detection"], r["ocr_pdf"]["native_pdf_metrics"]["timing"]["mean_ms"]))
    lines.append(_format_binary_row("QR Presence Detection", r["qr_verification"]["qr_detection_metrics"], r["qr_verification"]["timing"]["mean_ms"]))
    lines.append(_format_binary_row("QR Tamper / Mismatch Detection", r["qr_verification"]["tamper_mismatch_detection_metrics"], r["qr_verification"]["timing"]["mean_ms"]))
    lines.append(_format_binary_row("MRZ Checksum Tamper (TD1+TD2+TD3)", r["mrz_validation"]["overall_tamper_detection_metrics"], r["mrz_validation"]["timing"]["mean_ms"]))
    lines.append(_format_binary_row("ELA Tampering (Any Anomaly)", r["ela_forensics"]["metrics_any_anomaly_flag"], r["ela_forensics"]["timing"]["mean_ms"]))
    lines.append(_format_binary_row("ELA Tampering (Strict Indicator)", r["ela_forensics"]["metrics_strict_anomalous_only"], r["ela_forensics"]["timing"]["mean_ms"]))
    lines.append(_format_binary_row("Noise Inconsistency (Mod/High)", r["noise_forensics"]["metrics_moderate_or_high_flag"], r["noise_forensics"]["timing"]["mean_ms"]))
    lines.append(_format_binary_row("Noise Inconsistency (High Only)", r["noise_forensics"]["metrics_high_inconsistency_only"], r["noise_forensics"]["timing"]["mean_ms"]))
    lines.append(_format_binary_row("ORB Copy-Move Forgery", r["copy_move_forensics"]["detection_metrics"], r["copy_move_forensics"]["timing"]["mean_ms"]))
    lines.append(_format_binary_row("Cross-Document Contradiction", r["cross_document"]["contradiction_detection_metrics"], r["cross_document"]["timing"]["mean_ms"]))
    lines.append(_format_binary_row("Risk Engine (Suspicious < 60)", r["risk_engine"]["metrics_suspicious_or_high_cutoff_lt60"], r["risk_engine"]["timing"]["mean_ms"]))
    lines.append(_format_binary_row("Risk Engine (Any Non-Clean < 80)", r["risk_engine"]["metrics_any_review_alert_lt80"], r["risk_engine"]["timing"]["mean_ms"]))

    lines.extend(
        [
            "",
            "## 2. OCR Native PDF Metrics",
            f"- **Mean CER:** `{r['ocr_pdf']['native_pdf_metrics']['mean_cer']}` (max `{r['ocr_pdf']['native_pdf_metrics']['max_cer']}`)",
            f"- **Mean WER:** `{r['ocr_pdf']['native_pdf_metrics']['mean_wer']}` (max `{r['ocr_pdf']['native_pdf_metrics']['max_wer']}`)",
            f"- **Valid Doc Field Exact Accuracy (%):** `{json.dumps(r['ocr_pdf']['native_pdf_metrics']['valid_doc_field_exact_accuracy_pct'])}`",
            f"- **Raster-Only PDF Failure Rate (%):** `{r['ocr_pdf']['raster_pdf_fallback_check']['failure_rate_pct']}%` (`{r['ocr_pdf']['raster_pdf_fallback_check']['observed_engine_errors']}`)",
            "",
            "## 3. Blocked Modules",
        ]
    )
    for b in report["blocked_modules"]:
        lines.append(f"- **{b['module']}:** `BLOCKED` — {b['reason']}")

    return "\n".join(lines) + "\n"


def run() -> Dict[str, Any]:
    bundle = generate_all_datasets(DATASETS_DIR)
    ds = bundle["datasets"]

    module_results = {
        "ocr_pdf": evaluate_ocr_pdf(ds["ocr_pdf"]),
        "qr_verification": evaluate_qr_verification(ds["qr_verification"]),
        "mrz_validation": evaluate_mrz_validation(ds["mrz_validation"]),
        "ela_forensics": evaluate_ela(ds["ela_forensics"]),
        "noise_forensics": evaluate_noise_inconsistency(ds["noise_forensics"]),
        "copy_move_forensics": evaluate_copy_move(ds["copy_move_forensics"]),
        "cross_document": evaluate_cross_document(ds["cross_document"]),
        "risk_engine": evaluate_risk_engine(ds["risk_engine"]),
    }

    report = {
        "phase": "PHASE_3_CONTROLLED_BASELINE_EVALUATION",
        "executed_at": datetime.now(timezone.utc).isoformat(),
        "generator_seed": bundle["generator_seed"],
        "manifest_path": to_repo_relative_posix(os.path.join(DATASETS_DIR, "manifest.json")),
        "artifact_policy": bundle["artifact_policy"],
        "datasets_summary": {k: {"total": v["total"]} for k, v in ds.items()},
        "modules": module_results,
        "blocked_modules": inspect_blocked_modules(),
    }

    os.makedirs(RESULTS_DIR, exist_ok=True)
    json_path = os.path.join(RESULTS_DIR, "baseline_results.json")
    md_path = os.path.join(RESULTS_DIR, "baseline_report.md")
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(build_markdown_summary(report))

    return report


if __name__ == "__main__":
    output = run()
    print(json.dumps(output, indent=2))

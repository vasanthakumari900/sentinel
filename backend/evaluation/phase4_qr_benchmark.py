import json
import os
import sys
from datetime import datetime, timezone
from typing import Any, Dict

BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

os.environ.setdefault("ENVIRONMENT", "test")

from evaluation.dataset_generator import DATASETS_DIR, generate_qr_dataset, to_repo_relative_posix
from evaluation.evaluators import evaluate_qr_verification, resolve_repo_path

RESULTS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results")


def _extract_qr_summary(qr_metrics: Dict[str, Any]) -> Dict[str, Any]:
    det = qr_metrics["qr_detection_metrics"]
    tamper = qr_metrics["tamper_mismatch_detection_metrics"]
    return {
        "successfully_decoded_qr_codes": det["tp"],
        "total_qr_present_samples": det["positives"],
        "missed_qr_codes": det["fn"],
        "false_qr_detections": det["fp"],
        "missed_forged_or_tampered_samples": tamper["fn"],
        "total_tampered_samples": tamper["positives"],
        "qr_detection_metrics": det,
        "tamper_mismatch_detection_metrics": tamper,
        "exact_consistency_status_accuracy_pct": qr_metrics["exact_consistency_status_accuracy_pct"],
        "predicted_status_distribution": qr_metrics["predicted_status_distribution"],
        "misclassified_samples": qr_metrics["misclassified_samples"],
        "timing": qr_metrics["timing"],
    }


def run_comparison() -> Dict[str, Any]:
    manifest_path = os.path.join(DATASETS_DIR, "manifest.json")
    baseline_path = os.path.join(RESULTS_DIR, "baseline_results.json")

    with open(manifest_path, "r", encoding="utf-8") as f:
        manifest = json.load(f)
    with open(baseline_path, "r", encoding="utf-8") as f:
        baseline = json.load(f)

    qr_dataset = manifest["datasets"]["qr_verification"]
    missing_files = [
        rec for rec in qr_dataset["records"] if not os.path.exists(resolve_repo_path(rec["file_path"]))
    ]
    if missing_files:
        # Regenerate deterministic binary files on disk if absent without mutating Phase 3 manifest.json
        qr_dataset = generate_qr_dataset(DATASETS_DIR)

    before_metrics = baseline["modules"]["qr_verification"]
    after_metrics = evaluate_qr_verification(qr_dataset)

    comparison = {
        "phase": "PHASE_4_QR_VERIFICATION_BENCHMARK",
        "executed_at": datetime.now(timezone.utc).isoformat(),
        "dataset_source": to_repo_relative_posix(manifest_path),
        "baseline_source": to_repo_relative_posix(baseline_path),
        "dataset_size": qr_dataset["total"],
        "phase3_before": _extract_qr_summary(before_metrics),
        "phase4_after": _extract_qr_summary(after_metrics),
    }

    os.makedirs(RESULTS_DIR, exist_ok=True)
    out_path = os.path.join(RESULTS_DIR, "phase4_qr_comparison.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(comparison, f, indent=2)

    return comparison


if __name__ == "__main__":
    result = run_comparison()
    print(json.dumps(result, indent=2))

"""Privacy-preserving evaluation framework for owner-consented genuine documents.

Design rules:
- Refuses to evaluate any genuine sample unless `consent_confirmed=True`.
- Never searches personal folders or existing databases.
- Never writes or prints raw PII values (only field-presence booleans, match flags,
  CER floats computed locally, SHA-256 integrity digests, aggregate metrics, and latency stats).
- Strictly separates `synthetic` and `genuine` evaluation scopes.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import hashlib
from typing import Any, Dict, List, Optional

from backend.evaluation.metrics import compute_binary_metrics, compute_cer, compute_timing_stats

GENUINE_BLOCKED_STATUS = "BLOCKED_NO_CONSENTED_SAMPLES"
GENUINE_EVALUATED_STATUS = "GENUINE_EVALUATED_LOCAL_ONLY"

SUPPORTED_CATEGORIES = (
    "MARKSHEET",
    "AADHAAR",
    "PAN",
    "PASSPORT",
    "DRIVING_LICENCE",
    "EPIC",
)


@dataclass(frozen=True)
class EvaluationSampleRecord:
    """Metadata-only registration record for a single evaluation sample."""

    sample_ref: str
    category: str
    source_scope: str  # "synthetic" or "genuine"
    sha256: str
    consent_confirmed: bool
    consent_ref: Optional[str] = None
    retention_days: int = 30
    expected_fields_present: Dict[str, bool] = field(default_factory=dict)
    redacted_ground_truth_flags: Dict[str, Any] = field(default_factory=dict)

    def validate(self) -> None:
        if not self.sample_ref or not self.sample_ref.strip():
            raise ValueError("sample_ref must be a non-empty non-PII identifier.")
        cat = self.category.strip().upper()
        if cat not in SUPPORTED_CATEGORIES and cat != "UNSUPPORTED":
            raise ValueError(f"Unsupported evaluation category: {self.category}")
        if self.source_scope not in ("synthetic", "genuine"):
            raise ValueError("source_scope must be 'synthetic' or 'genuine'.")
        if len(self.sha256) != 64 or not all(c in "0123456789abcdefABCDEF" for c in self.sha256):
            raise ValueError("sha256 must be a valid 64-character hexadecimal digest.")
        if self.retention_days < 1 or self.retention_days > 365:
            raise ValueError("retention_days must be between 1 and 365.")
        if self.source_scope == "genuine" and not self.consent_confirmed:
            raise PermissionError(
                f"Refusing to register genuine sample '{self.sample_ref}' without explicit owner consent."
            )
        if self.source_scope == "genuine" and (not self.consent_ref or not self.consent_ref.strip()):
            raise ValueError(
                f"Genuine sample '{self.sample_ref}' requires a non-identifying consent_ref."
            )

    def purge_due_at(self, registered_at: Optional[datetime] = None) -> str:
        base = registered_at or datetime.now(timezone.utc)
        if base.tzinfo is None:
            base = base.replace(tzinfo=timezone.utc)
        return (base + timedelta(days=self.retention_days)).isoformat()


def compute_bytes_sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def evaluate_field_comparison_redacted(
    expected_values: Dict[str, Optional[str]],
    extracted_values: Dict[str, Optional[str]],
    *,
    include_cer: bool = True,
) -> Dict[str, Any]:
    """Compares expected vs extracted field values locally without returning raw PII."""
    field_results: Dict[str, Dict[str, Any]] = {}
    matched = 0
    total = 0
    cer_values: List[float] = []
    presence_true: List[bool] = []
    presence_pred: List[bool] = []

    all_keys = sorted(set(expected_values.keys()) | set(extracted_values.keys()))
    for key in all_keys:
        exp = expected_values.get(key)
        ext = extracted_values.get(key)
        exp_present = bool(exp is not None and str(exp).strip())
        ext_present = bool(ext is not None and str(ext).strip())
        if exp_present or ext_present:
            presence_true.append(exp_present)
            presence_pred.append(ext_present)
        if not exp_present:
            if ext_present:
                field_results[key] = {
                    "expected_present": False,
                    "extracted_present": True,
                    "exact_match": False,
                }
            continue
        total += 1
        exp_norm = " ".join(str(exp).strip().upper().split())
        ext_norm = " ".join(str(ext).strip().upper().split()) if ext_present else ""
        is_match = bool(ext_norm) and exp_norm == ext_norm
        if is_match:
            matched += 1
        entry: Dict[str, Any] = {
            "expected_present": True,
            "extracted_present": ext_present,
            "exact_match": is_match,
        }
        if include_cer:
            cer_val = compute_cer(exp_norm, ext_norm)
            cer_values.append(cer_val)
            entry["cer"] = cer_val
        field_results[key] = entry

    presence_metrics = compute_binary_metrics(presence_true, presence_pred) if presence_true else None
    mean_cer = round(sum(cer_values) / len(cer_values), 6) if cer_values else None
    return {
        "fields_evaluated": total,
        "fields_matched": matched,
        "field_accuracy_pct": round((matched / total) * 100.0, 2) if total > 0 else None,
        "field_presence_precision_pct": presence_metrics["precision_pct"] if presence_metrics else None,
        "field_presence_recall_pct": presence_metrics["recall_pct"] if presence_metrics else None,
        "mean_cer": mean_cer,
        "per_field_flags": field_results,
    }


def build_redacted_evaluation_report(
    sample_outcomes: List[Dict[str, Any]],
    *,
    scope: str,
) -> Dict[str, Any]:
    """Aggregates redacted per-sample outcomes separately for `synthetic` vs `genuine` scopes."""
    if scope not in ("synthetic", "genuine"):
        raise ValueError("scope must be 'synthetic' or 'genuine'.")

    scoped = [s for s in sample_outcomes if s.get("source_scope") == scope]
    if scope == "genuine":
        for s in scoped:
            if not s.get("consent_confirmed"):
                raise PermissionError(
                    f"Genuine sample '{s.get('sample_ref', 'unknown')}' lacks explicit consent confirmation."
                )

    if not scoped:
        return {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "evaluation_scope": scope,
            "status": GENUINE_BLOCKED_STATUS if scope == "genuine" else "NO_SYNTHETIC_SAMPLES",
            "sample_count": 0,
            "raw_pii_included": False,
            "classification_metrics": None,
            "ocr_field_metrics": None,
            "quality_detection_metrics": None,
            "duplicate_detection_metrics": None,
            "per_category_metrics": {},
            "timing_stats": compute_timing_stats([]),
            "category_counts": {},
            "note": (
                "No owner-consented genuine samples provided. Synthetic metrics must NEVER be substituted."
                if scope == "genuine"
                else "No synthetic samples supplied to report builder."
            ),
        }

    cls_true: List[bool] = []
    cls_pred: List[bool] = []
    qual_true: List[bool] = []
    qual_pred: List[bool] = []
    dup_true: List[bool] = []
    dup_pred: List[bool] = []
    latencies: List[float] = []
    cer_scores: List[float] = []
    total_fields = 0
    matched_fields = 0
    category_buckets: Dict[str, Dict[str, Any]] = {}

    for item in scoped:
        cat = str(item.get("category") or "UNKNOWN").upper()
        bucket = category_buckets.setdefault(
            cat,
            {
                "sample_count": 0,
                "cls_correct": 0,
                "cls_total": 0,
                "fields_evaluated": 0,
                "fields_matched": 0,
                "latencies_ms": [],
                "cer_values": [],
            },
        )
        bucket["sample_count"] += 1

        if "classification_correct" in item:
            is_correct = bool(item["classification_correct"])
            cls_true.append(bool(item.get("classification_expected_supported", True)))
            cls_pred.append(is_correct)
            bucket["cls_total"] += 1
            if is_correct:
                bucket["cls_correct"] += 1
        if "quality_flag_expected" in item and "quality_flag_detected" in item:
            qual_true.append(bool(item["quality_flag_expected"]))
            qual_pred.append(bool(item["quality_flag_detected"]))
        if "duplicate_expected" in item and "duplicate_detected" in item:
            dup_true.append(bool(item["duplicate_expected"]))
            dup_pred.append(bool(item["duplicate_detected"]))
        fe = int(item.get("fields_evaluated") or 0)
        fm = int(item.get("fields_matched") or 0)
        total_fields += fe
        matched_fields += fm
        bucket["fields_evaluated"] += fe
        bucket["fields_matched"] += fm
        if item.get("latency_ms") is not None:
            lat = float(item["latency_ms"])
            latencies.append(lat)
            bucket["latencies_ms"].append(lat)
        if item.get("mean_cer") is not None:
            cer_v = float(item["mean_cer"])
            cer_scores.append(cer_v)
            bucket["cer_values"].append(cer_v)

    per_category_metrics: Dict[str, Dict[str, Any]] = {}
    category_counts: Dict[str, int] = {}
    for cat in sorted(category_buckets.keys()):
        b = category_buckets[cat]
        category_counts[cat] = b["sample_count"]
        per_category_metrics[cat] = {
            "sample_count": b["sample_count"],
            "classification_accuracy_pct": (
                round((b["cls_correct"] / b["cls_total"]) * 100.0, 2) if b["cls_total"] else None
            ),
            "field_accuracy_pct": (
                round((b["fields_matched"] / b["fields_evaluated"]) * 100.0, 2)
                if b["fields_evaluated"]
                else None
            ),
            "mean_cer": (
                round(sum(b["cer_values"]) / len(b["cer_values"]), 6) if b["cer_values"] else None
            ),
            "timing_stats": compute_timing_stats(b["latencies_ms"]),
        }

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "evaluation_scope": scope,
        "status": GENUINE_EVALUATED_STATUS if scope == "genuine" else "SYNTHETIC_EVALUATED",
        "sample_count": len(scoped),
        "raw_pii_included": False,
        "category_counts": category_counts,
        "classification_metrics": compute_binary_metrics(cls_true, cls_pred) if cls_true else None,
        "ocr_field_metrics": {
            "fields_evaluated": total_fields,
            "fields_matched": matched_fields,
            "field_accuracy_pct": round((matched_fields / total_fields) * 100.0, 2) if total_fields else None,
            "mean_cer": round(sum(cer_scores) / len(cer_scores), 6) if cer_scores else None,
        },
        "quality_detection_metrics": compute_binary_metrics(qual_true, qual_pred) if qual_true else None,
        "duplicate_detection_metrics": compute_binary_metrics(dup_true, dup_pred) if dup_true else None,
        "per_category_metrics": per_category_metrics,
        "timing_stats": compute_timing_stats(latencies),
        "samples": [
            {
                "sample_ref": item.get("sample_ref"),
                "category": str(item.get("category") or "UNKNOWN").upper(),
                "sha256_prefix": str(item.get("sha256") or "")[:12],
                "consent_confirmed": bool(item.get("consent_confirmed")),
                "classification_correct": item.get("classification_correct"),
                "fields_evaluated": int(item.get("fields_evaluated") or 0),
                "fields_matched": int(item.get("fields_matched") or 0),
                "mean_cer": item.get("mean_cer"),
                "latency_ms": item.get("latency_ms"),
            }
            for item in scoped
        ],
    }

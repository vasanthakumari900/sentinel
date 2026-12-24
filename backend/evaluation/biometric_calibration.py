"""Offline biometric threshold evaluation and slice-analysis framework.

This module computes empirical FAR, FRR, TAR, EER, ROC/DET curves, Wilson
confidence intervals, and optional slice breakdowns strictly from
caller-supplied authorized evaluation records.

Strict guarantees:
- Does NOT fabricate biometric evaluation data or scores.
- Does NOT claim demographic fairness (even when authorized slice metadata exists).
- Does NOT accept, persist, or echo raw biometric embeddings or portrait bytes.
- Always marks outputs as evaluation-only (`calibrated_production_model=False`,
  `liveness_evaluated=False`, `pad_status="NOT_IMPLEMENTED"`).
"""
import math
from statistics import NormalDist
from typing import Any, Dict, List, Optional, Sequence, Tuple

from evaluation.metrics import (
    compute_bootstrap_ci,
    compute_roc_auc,
    sweep_thresholds,
)

_FORBIDDEN_BIOMETRIC_KEYS = frozenset(
    {"embedding", "embeddings", "doc_embedding", "selfie_embedding", "image_bytes", "face_crop", "portrait"}
)


def _normalize_records(records: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    if not records:
        raise ValueError("records must contain at least one labeled pair.")
    normalized: List[Dict[str, Any]] = []
    for idx, rec in enumerate(records):
        if not isinstance(rec, dict):
            raise ValueError(f"Record at index {idx} must be a mapping.")
        forbidden_present = sorted(_FORBIDDEN_BIOMETRIC_KEYS.intersection(rec.keys()))
        if forbidden_present:
            raise ValueError(
                f"Record at index {idx} contains disallowed raw biometric fields {forbidden_present}; "
                "supply scalar similarity scores and labels only."
            )
        if "score" not in rec or "is_genuine" not in rec:
            raise ValueError(f"Record at index {idx} must contain 'score' and 'is_genuine'.")
        raw_score = rec["score"]
        raw_genuine = rec["is_genuine"]
        if isinstance(raw_score, bool) or not isinstance(raw_score, (int, float)):
            raise ValueError(f"Invalid score at index {idx}: expected finite real number.")
        score = float(raw_score)
        if not math.isfinite(score):
            raise ValueError(f"Non-finite score at index {idx}: NaN and Infinity are not permitted.")
        if not isinstance(raw_genuine, bool):
            raise ValueError(f"Invalid is_genuine at index {idx}: expected strict bool.")
        slices = rec.get("slices")
        if slices is not None and not isinstance(slices, dict):
            raise ValueError(f"Invalid slices at index {idx}: expected dict or None.")
        normalized.append({"score": score, "is_genuine": raw_genuine, "slices": dict(slices or {})})
    return normalized


def compute_wilson_interval(
    successes: int,
    total: int,
    confidence: float = 0.95,
) -> Dict[str, Optional[float]]:
    """Computes Wilson score confidence interval for a binomial proportion."""
    if isinstance(confidence, bool) or not isinstance(confidence, (int, float)) or not (0.0 < float(confidence) < 1.0):
        raise ValueError("confidence must lie strictly in (0.0, 1.0).")
    if total <= 0:
        return {"estimate": None, "lower": None, "upper": None, "total": 0}
    if successes < 0 or successes > total:
        raise ValueError(f"successes ({successes}) must be in [0, total ({total})].")

    p_hat = successes / total
    z = NormalDist().inv_cdf((1.0 + float(confidence)) / 2.0)
    z2 = z * z
    denom = 1.0 + z2 / total
    center = (p_hat + z2 / (2.0 * total)) / denom
    half = (z * math.sqrt((p_hat * (1.0 - p_hat) + z2 / (4.0 * total)) / total)) / denom
    return {
        "estimate": round(p_hat, 6),
        "lower": round(max(0.0, center - half), 6),
        "upper": round(min(1.0, center + half), 6),
        "total": total,
    }


def estimate_eer(curve_rows: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Estimates Equal Error Rate (EER) from threshold-sweep rows via linear interpolation
    where (FAR - FRR) crosses zero, falling back to minimum |FAR - FRR| grid point.
    """
    valid = [
        r for r in curve_rows if r.get("far") is not None and r.get("frr") is not None
    ]
    if not valid:
        return {"eer": None, "threshold": None, "interpolated": False}

    ordered = sorted(valid, key=lambda r: float(r["threshold"]))
    for row in ordered:
        diff = float(row["far"]) - float(row["frr"])
        if diff == 0.0:
            return {
                "eer": round(float(row["far"]), 6),
                "threshold": round(float(row["threshold"]), 6),
                "interpolated": False,
            }

    for left, right in zip(ordered, ordered[1:]):
        d1 = float(left["far"]) - float(left["frr"])
        d2 = float(right["far"]) - float(right["frr"])
        if (d1 > 0.0 > d2) or (d1 < 0.0 < d2):
            frac = d1 / (d1 - d2)
            t1, t2 = float(left["threshold"]), float(right["threshold"])
            f1, f2 = float(left["far"]), float(right["far"])
            return {
                "eer": round(f1 + frac * (f2 - f1), 6),
                "threshold": round(t1 + frac * (t2 - t1), 6),
                "interpolated": True,
            }

    closest = min(ordered, key=lambda r: abs(float(r["far"]) - float(r["frr"])))
    eer_avg = (float(closest["far"]) + float(closest["frr"])) / 2.0
    return {
        "eer": round(eer_avg, 6),
        "threshold": round(float(closest["threshold"]), 6),
        "interpolated": False,
    }


def evaluate_biometric_scores(
    records: Sequence[Dict[str, Any]],
    *,
    thresholds: Optional[Sequence[float]] = None,
    target_fars: Sequence[float] = (0.01, 0.001),
    confidence: float = 0.95,
    n_bootstrap: int = 1000,
    seed: int = 42,
) -> Dict[str, Any]:
    """
    Evaluates caller-supplied genuine/impostor similarity scores.

    Returns FAR/FRR/TAR curves with Wilson CIs, interpolated EER estimate,
    ROC-AUC with stratified bootstrap CI, DET-ready coordinates, and TAR@FAR.
    """
    clean = _normalize_records(records)
    labels = [1 if r["is_genuine"] else 0 for r in clean]
    scores = [r["score"] for r in clean]
    n_genuine = sum(labels)
    n_impostor = len(labels) - n_genuine
    if n_genuine == 0 or n_impostor == 0:
        raise ValueError("Both genuine (True) and impostor (False) pairs are required.")

    for target in target_fars:
        if isinstance(target, bool) or not isinstance(target, (int, float)) or not (0.0 <= float(target) <= 1.0):
            raise ValueError(f"target_far values must lie in [0.0, 1.0] (got {target}).")

    sweep_rows = sweep_thresholds(labels, scores, thresholds=thresholds)
    roc_points: List[Dict[str, float]] = []
    det_points: List[Dict[str, float]] = []
    enriched_curve: List[Dict[str, Any]] = []

    for row in sweep_rows:
        far_ci = compute_wilson_interval(row["fp"], row["fp"] + row["tn"], confidence=confidence)
        frr_ci = compute_wilson_interval(row["fn"], row["fn"] + row["tp"], confidence=confidence)
        enriched = {
            "threshold": row["threshold"],
            "tp": row["tp"],
            "tn": row["tn"],
            "fp": row["fp"],
            "fn": row["fn"],
            "far": row["far"],
            "frr": row["frr"],
            "tar": row["tar"],
            "far_ci": far_ci,
            "frr_ci": frr_ci,
        }
        enriched_curve.append(enriched)
        if row["far"] is not None and row["tar"] is not None:
            roc_points.append({"threshold": row["threshold"], "fpr": row["far"], "tpr": row["tar"]})
        if row["far"] is not None and row["frr"] is not None:
            det_points.append({"threshold": row["threshold"], "far": row["far"], "frr": row["frr"]})

    roc_auc_ci = compute_bootstrap_ci(
        labels,
        scores,
        compute_roc_auc,
        n_bootstrap=n_bootstrap,
        confidence=confidence,
        seed=seed,
        stratified=True,
    )
    eer_info = estimate_eer(enriched_curve)

    tar_at_far: Dict[str, Dict[str, Any]] = {}
    for target in target_fars:
        t_val = float(target)
        eligible = [r for r in enriched_curve if r["far"] is not None and float(r["far"]) <= t_val]
        if not eligible:
            tar_at_far[f"{t_val:g}"] = {
                "feasible": False,
                "target_far": t_val,
                "threshold": None,
                "tar": None,
                "observed_far": None,
                "reason": "No evaluated threshold achieved observed FAR <= target_far.",
            }
            continue
        best = max(eligible, key=lambda r: (float(r["tar"] or 0.0), -float(r["far"] or 0.0), -float(r["threshold"])))
        tar_at_far[f"{t_val:g}"] = {
            "feasible": True,
            "target_far": t_val,
            "threshold": best["threshold"],
            "tar": best["tar"],
            "observed_far": best["far"],
            "frr": best["frr"],
            "far_ci": best["far_ci"],
            "frr_ci": best["frr_ci"],
        }

    return {
        "evaluation_status": "EVALUATION_REPORT_ONLY",
        "calibrated_production_model": False,
        "is_evaluation_report_only": True,
        "liveness_evaluated": False,
        "pad_status": "NOT_IMPLEMENTED",
        "privacy_notice": "No biometric images or raw embeddings are accepted, stored, or emitted in this report.",
        "genuine_count": n_genuine,
        "impostor_count": n_impostor,
        "roc_auc": roc_auc_ci["point_estimate"],
        "roc_auc_ci": roc_auc_ci,
        "eer_estimate": eer_info,
        "tar_at_target_far": tar_at_far,
        "roc_curve": sorted(roc_points, key=lambda p: (p["fpr"], p["tpr"])),
        "det_curve": sorted(det_points, key=lambda p: (p["far"], p["frr"])),
        "threshold_curve": enriched_curve,
    }


def evaluate_demographic_slices(
    records: Sequence[Dict[str, Any]],
    slice_key: str,
    *,
    operating_threshold: Optional[float] = None,
    thresholds: Optional[Sequence[float]] = None,
    min_genuine: int = 10,
    min_impostor: int = 10,
    confidence: float = 0.95,
) -> Dict[str, Any]:
    """
    Computes empirical FAR/FRR/TAR/EER slices strictly from caller-supplied authorized
    metadata under `record["slices"][slice_key]`.

    Never fabricates demographic labels or certifies fairness.
    """
    if not slice_key or not str(slice_key).strip():
        raise ValueError("slice_key must be a non-empty string.")
    if min_genuine < 1 or min_impostor < 1:
        raise ValueError("min_genuine and min_impostor must be >= 1.")
    if operating_threshold is not None and (
        isinstance(operating_threshold, bool)
        or not isinstance(operating_threshold, (int, float))
        or not math.isfinite(float(operating_threshold))
    ):
        raise ValueError("operating_threshold must be a finite number or None.")

    clean = _normalize_records(records)
    grouped: Dict[str, List[Dict[str, Any]]] = {}
    for rec in clean:
        raw_val = rec["slices"].get(slice_key)
        if raw_val is None or str(raw_val).strip() == "":
            continue
        group_name = str(raw_val).strip()
        grouped.setdefault(group_name, []).append(rec)

    if not grouped:
        return {
            "slice_key": slice_key,
            "status": "NOT_AVAILABLE_NO_AUTHORIZED_METADATA",
            "fairness_claim_permitted": False,
            "calibrated_production_model": False,
            "slices": {},
            "disparity_summary": None,
            "note": (
                f"No authorized '{slice_key}' metadata was provided; "
                "demographic or capture-condition bias cannot be evaluated."
            ),
        }

    slice_reports: Dict[str, Dict[str, Any]] = {}
    comparable_fars: List[float] = []
    comparable_frrs: List[float] = []
    comparable_tars: List[float] = []

    for group_name, items in sorted(grouped.items()):
        labels = [1 if r["is_genuine"] else 0 for r in items]
        scores = [r["score"] for r in items]
        n_gen = sum(labels)
        n_imp = len(labels) - n_gen
        if n_gen < min_genuine or n_imp < min_impostor:
            slice_reports[group_name] = {
                "status": "INSUFFICIENT_SAMPLE_SIZE",
                "genuine_count": n_gen,
                "impostor_count": n_imp,
                "roc_auc": None,
                "eer_estimate": None,
                "operating_point": None,
            }
            continue

        grid = list(thresholds) if thresholds is not None else sorted(set(scores), reverse=True)
        curve = sweep_thresholds(labels, scores, thresholds=grid)
        eer_info = estimate_eer(curve)
        roc_auc = compute_roc_auc(labels, scores)

        op_report: Optional[Dict[str, Any]] = None
        if operating_threshold is not None:
            op_row = sweep_thresholds(labels, scores, thresholds=[float(operating_threshold)])[0]
            op_report = {
                "threshold": op_row["threshold"],
                "far": op_row["far"],
                "frr": op_row["frr"],
                "tar": op_row["tar"],
                "far_ci": compute_wilson_interval(op_row["fp"], op_row["fp"] + op_row["tn"], confidence=confidence),
                "frr_ci": compute_wilson_interval(op_row["fn"], op_row["fn"] + op_row["tp"], confidence=confidence),
            }
            if op_row["far"] is not None:
                comparable_fars.append(float(op_row["far"]))
            if op_row["frr"] is not None:
                comparable_frrs.append(float(op_row["frr"]))
            if op_row["tar"] is not None:
                comparable_tars.append(float(op_row["tar"]))

        slice_reports[group_name] = {
            "status": "EVALUATED",
            "genuine_count": n_gen,
            "impostor_count": n_imp,
            "roc_auc": roc_auc,
            "eer_estimate": eer_info,
            "operating_point": op_report,
        }

    disparity: Optional[Dict[str, Any]] = None
    if len(comparable_fars) >= 2 and len(comparable_frrs) >= 2:
        disparity = {
            "operating_threshold": round(float(operating_threshold), 6) if operating_threshold is not None else None,
            "comparable_slice_count": len(comparable_fars),
            "far_disparity_max_gap": round(max(comparable_fars) - min(comparable_fars), 6),
            "frr_disparity_max_gap": round(max(comparable_frrs) - min(comparable_frrs), 6),
            "tar_disparity_max_gap": round(max(comparable_tars) - min(comparable_tars), 6) if len(comparable_tars) >= 2 else None,
        }

    return {
        "slice_key": slice_key,
        "status": "EVALUATED_WITH_SLICE_GAPS" if disparity else "PARTIAL_OR_SINGLE_SLICE",
        "fairness_claim_permitted": False,
        "calibrated_production_model": False,
        "slices": slice_reports,
        "disparity_summary": disparity,
        "note": (
            "Empirical slice measurements do not constitute a fairness certification; "
            "statistical power, representation, and governance review are required."
        ),
    }


def evaluate_score_pairs(
    labeled_scores: Sequence[Tuple[float, bool]],
    **kwargs: Any,
) -> Dict[str, Any]:
    """Convenience adapter accepting (score, is_genuine) tuples."""
    return evaluate_biometric_scores(
        [{"score": s, "is_genuine": g} for s, g in labeled_scores],
        **kwargs,
    )

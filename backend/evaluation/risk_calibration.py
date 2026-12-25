"""Leakage-aware forensic risk calibration and manifest validation framework.

Design guarantees:
- Enforces disjoint group splits (identity_id / source_document_id / case_id) across
  train, calibration, and held-out test partitions to prevent data leakage.
- Selects operating thresholds strictly respecting caller-configured FPR caps.
- Pins dataset SHA-256, optional model SHA-256, split policy, and canonical
  manifest SHA-256.
- A synthetic dataset can NEVER qualify as `VALIDATED_ON_LABELED_DATASET` or
  produce `calibrated_probability=True`.
"""
from datetime import datetime, timezone
import hashlib
import hmac
import json
import math
import os
import random
import re
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from app.services.security.path_safety import UnsafePathError, open_regular_file_no_follow
from evaluation.metrics import sweep_thresholds

CALIBRATION_STATUS_VALIDATED = "VALIDATED_ON_LABELED_DATASET"
CALIBRATION_STATUS_SYNTHETIC = "SYNTHETIC_EVALUATED_NON_PROBABILITY"
CALIBRATION_STATUS_UNCALIBRATED = "UNCALIBRATED_DIAGNOSTIC_ONLY"
CALIBRATION_STATUS_NOT_CONFIGURED = "NOT_CONFIGURED"

VALID_CALIBRATION_STATUSES = frozenset(
    {
        CALIBRATION_STATUS_VALIDATED,
        CALIBRATION_STATUS_SYNTHETIC,
        CALIBRATION_STATUS_UNCALIBRATED,
        CALIBRATION_STATUS_NOT_CONFIGURED,
    }
)

VALID_DATASET_PROVENANCES = frozenset(
    {"AUTHORIZED_REAL_LABELED", "SYNTHETIC", "INTERNAL_UNLABELED"}
)

DEFAULT_GROUP_KEYS: Tuple[str, ...] = ("identity_id", "source_document_id", "case_id")
_HEX_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
MANIFEST_SCHEMA_VERSION = "1.0.0"


def _canonical_json_bytes(payload: Dict[str, Any]) -> bytes:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def compute_file_sha256(filepath: str) -> str:
    """Computes streaming SHA-256 hex digest without following symlinks or TOCTOU races."""
    if not filepath or not isinstance(filepath, str) or not filepath.strip():
        raise FileNotFoundError(f"File not found for SHA-256 hashing: {filepath}")
    try:
        fh, _ = open_regular_file_no_follow(filepath, mode="rb")
    except UnsafePathError as exc:
        if isinstance(exc.__cause__, FileNotFoundError):
            raise FileNotFoundError(f"File not found for SHA-256 hashing: {filepath}") from exc
        raise
    digest = hashlib.sha256()
    with fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _validate_hex_sha256(value: Any, field_name: str) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{field_name} must be a 64-character lowercase hexadecimal SHA-256 string.")
    norm = value.strip().lower()
    if not _HEX_SHA256_RE.fullmatch(norm):
        raise ValueError(f"Invalid SHA-256 digest for {field_name}: expected 64 hex chars.")
    return norm


def _collect_group_tokens(
    records: Sequence[Dict[str, Any]],
    group_keys: Sequence[str],
) -> Dict[str, Set[str]]:
    tokens: Dict[str, Set[str]] = {k: set() for k in group_keys}
    for rec in records:
        for key in group_keys:
            val = rec.get(key)
            if val is not None and str(val).strip() != "":
                tokens[key].add(str(val).strip())
    return tokens


def assert_no_group_leakage(
    train_records: Sequence[Dict[str, Any]],
    calibration_records: Sequence[Dict[str, Any]],
    test_records: Sequence[Dict[str, Any]],
    *,
    group_keys: Sequence[str] = DEFAULT_GROUP_KEYS,
) -> None:
    """
    Verifies zero sample_id or group-identifier overlap across train/calibration/test splits.
    Raises ValueError on any detected leakage.
    """
    splits = {
        "train": train_records,
        "calibration": calibration_records,
        "test": test_records,
    }
    split_names = list(splits.keys())

    sample_ids = {
        name: {str(r["sample_id"]).strip() for r in recs if r.get("sample_id") is not None and str(r["sample_id"]).strip()}
        for name, recs in splits.items()
    }
    for i, a in enumerate(split_names):
        for b in split_names[i + 1:]:
            overlap_ids = sorted(sample_ids[a].intersection(sample_ids[b]))
            if overlap_ids:
                raise ValueError(f"Sample ID leakage detected between '{a}' and '{b}': {overlap_ids[:5]}")

    group_maps = {name: _collect_group_tokens(recs, group_keys) for name, recs in splits.items()}
    for i, a in enumerate(split_names):
        for b in split_names[i + 1:]:
            for key in group_keys:
                overlap = sorted(group_maps[a][key].intersection(group_maps[b][key]))
                if overlap:
                    raise ValueError(
                        f"Group leakage detected on '{key}' between '{a}' and '{b}': {overlap[:5]}"
                    )


def _validate_records_for_split(records: Sequence[Dict[str, Any]]) -> None:
    if len(records) < 3:
        raise ValueError("At least 3 labeled records are required to construct train/calibration/test splits.")
    for idx, rec in enumerate(records):
        if not isinstance(rec, dict):
            raise ValueError(f"Record at index {idx} must be a dict.")
        if "label" not in rec:
            raise ValueError(f"Record at index {idx} is missing required 'label' field.")
        lbl = rec["label"]
        if not (isinstance(lbl, bool) or (isinstance(lbl, int) and lbl in (0, 1))):
            raise ValueError(f"Invalid binary label at index {idx}: expected bool or 0/1.")


def validate_and_split_records(
    records: Sequence[Dict[str, Any]],
    *,
    train_ratio: float = 0.60,
    cal_ratio: float = 0.20,
    test_ratio: float = 0.20,
    group_keys: Sequence[str] = DEFAULT_GROUP_KEYS,
    require_group_id: bool = False,
    seed: int = 42,
) -> Dict[str, List[Dict[str, Any]]]:
    """
    Deterministically assigns records into disjoint train, calibration, and test splits,
    keeping connected components sharing any group key inside the same split.
    """
    _validate_records_for_split(records)
    for r_name, r_val in (("train_ratio", train_ratio), ("cal_ratio", cal_ratio), ("test_ratio", test_ratio)):
        if isinstance(r_val, bool) or not isinstance(r_val, (int, float)) or float(r_val) <= 0.0:
            raise ValueError(f"{r_name} must be strictly positive.")
    if abs((float(train_ratio) + float(cal_ratio) + float(test_ratio)) - 1.0) > 1e-6:
        raise ValueError("train_ratio + cal_ratio + test_ratio must sum to 1.0.")

    n = len(records)
    parent = list(range(n))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    seen_by_key: Dict[Tuple[str, str], int] = {}
    for idx, rec in enumerate(records):
        found_any = False
        for key in group_keys:
            val = rec.get(key)
            if val is not None and str(val).strip() != "":
                found_any = True
                token = (key, str(val).strip())
                if token in seen_by_key:
                    union(idx, seen_by_key[token])
                else:
                    seen_by_key[token] = idx
        if require_group_id and not found_any:
            raise ValueError(
                f"Record at index {idx} lacks a required grouping identifier from {list(group_keys)}."
            )

    components_map: Dict[int, List[Dict[str, Any]]] = {}
    for idx, rec in enumerate(records):
        components_map.setdefault(find(idx), []).append(rec)

    components = list(components_map.values())
    if len(components) < 3:
        raise ValueError(
            f"Need at least 3 disjoint groups to populate train/calibration/test splits (found {len(components)})."
        )

    rng = random.Random(seed)
    rng.shuffle(components)

    # Guarantee each split receives at least 1 component while tracking target record counts.
    targets = {
        "train": float(train_ratio) * n,
        "calibration": float(cal_ratio) * n,
        "test": float(test_ratio) * n,
    }
    buckets: Dict[str, List[Dict[str, Any]]] = {"train": [], "calibration": [], "test": []}
    ordered_names = ["train", "calibration", "test"]
    for name, comp in zip(ordered_names, components[:3]):
        buckets[name].extend(comp)
    for comp in components[3:]:
        deficits = {name: targets[name] - len(buckets[name]) for name in ordered_names}
        chosen = max(ordered_names, key=lambda name: (deficits[name], name == "train"))
        buckets[chosen].extend(comp)

    assert_no_group_leakage(
        buckets["train"],
        buckets["calibration"],
        buckets["test"],
        group_keys=group_keys,
    )
    return buckets


def select_threshold_with_fpr_constraint(
    y_true: Sequence[Any],
    y_score: Sequence[Any],
    *,
    max_fpr: float = 0.05,
    thresholds: Optional[Sequence[float]] = None,
) -> Dict[str, Any]:
    """
    Selects the operating threshold maximizing recall (then F1, then lower FPR, then
    higher threshold) strictly among thresholds achieving observed FPR <= max_fpr.

    Returns `feasible=False` and `selected_threshold=None` if no candidate satisfies
    the false-positive constraint.
    """
    if isinstance(max_fpr, bool) or not isinstance(max_fpr, (int, float)) or not (0.0 <= float(max_fpr) <= 1.0):
        raise ValueError("max_fpr must lie in [0.0, 1.0].")
    rows = sweep_thresholds(y_true, y_score, thresholds=thresholds)
    eligible = [r for r in rows if r["fpr"] is not None and float(r["fpr"]) <= float(max_fpr)]
    if not eligible:
        return {
            "feasible": False,
            "max_fpr": round(float(max_fpr), 6),
            "selected_threshold": None,
            "metrics": None,
            "reason": f"No evaluated threshold satisfies observed FPR <= {max_fpr}.",
        }

    best = max(
        eligible,
        key=lambda r: (
            float(r["recall"] if r["recall"] is not None else -1.0),
            float(r["f1"] if r["f1"] is not None else -1.0),
            -float(r["fpr"] if r["fpr"] is not None else 1.0),
            float(r["threshold"]),
        ),
    )
    return {
        "feasible": True,
        "max_fpr": round(float(max_fpr), 6),
        "selected_threshold": best["threshold"],
        "metrics": best,
        "reason": "Selected highest-recall threshold satisfying the configured FPR constraint.",
    }


def _compute_manifest_digest(manifest: Dict[str, Any]) -> str:
    body = {k: v for k, v in manifest.items() if k != "manifest_sha256"}
    return hashlib.sha256(_canonical_json_bytes(body)).hexdigest()


def build_calibration_manifest(
    *,
    capability: str,
    calibration_status: str,
    dataset_id: str,
    dataset_sha256: str,
    dataset_provenance: str,
    is_synthetic: bool,
    legal_clearance_confirmed: bool,
    sample_counts: Dict[str, int],
    split_policy: Dict[str, Any],
    selected_thresholds: Dict[str, Any],
    held_out_test_metrics: Dict[str, Any],
    model_sha256: Optional[str] = None,
    group_leakage_checked: bool = False,
    calibrated_probability: bool = False,
    manifest_version: str = MANIFEST_SCHEMA_VERSION,
) -> Dict[str, Any]:
    """
    Creates an integrity-hashed, versioned calibration manifest.

    Enforces strict anti-forgery policy:
    - Synthetic, un-cleared, or non-authorized datasets can NEVER receive
      `VALIDATED_ON_LABELED_DATASET` or `calibrated_probability=True`.
    """
    if not capability or not str(capability).strip():
        raise ValueError("capability must be a non-empty string.")
    if calibration_status not in VALID_CALIBRATION_STATUSES:
        raise ValueError(f"Unsupported calibration_status '{calibration_status}'.")
    if dataset_provenance not in VALID_DATASET_PROVENANCES:
        raise ValueError(f"Unsupported dataset_provenance '{dataset_provenance}'.")
    if not dataset_id or not str(dataset_id).strip():
        raise ValueError("dataset_id must be a non-empty string.")
    norm_dataset_sha = _validate_hex_sha256(dataset_sha256, "dataset_sha256")
    norm_model_sha = _validate_hex_sha256(model_sha256, "model_sha256") if model_sha256 is not None else None

    if calibration_status == CALIBRATION_STATUS_VALIDATED:
        if is_synthetic:
            raise ValueError("Synthetic datasets can never qualify as VALIDATED_ON_LABELED_DATASET.")
        if dataset_provenance != "AUTHORIZED_REAL_LABELED":
            raise ValueError("VALIDATED_ON_LABELED_DATASET requires dataset_provenance='AUTHORIZED_REAL_LABELED'.")
        if not legal_clearance_confirmed:
            raise ValueError("VALIDATED_ON_LABELED_DATASET requires legal_clearance_confirmed=True.")
        if not group_leakage_checked:
            raise ValueError("VALIDATED_ON_LABELED_DATASET requires group_leakage_checked=True.")
        if not held_out_test_metrics:
            raise ValueError("VALIDATED_ON_LABELED_DATASET requires non-empty held_out_test_metrics.")

    if calibrated_probability and calibration_status != CALIBRATION_STATUS_VALIDATED:
        raise ValueError("calibrated_probability=True is prohibited unless status is VALIDATED_ON_LABELED_DATASET.")

    if not isinstance(sample_counts, dict) or not sample_counts:
        raise ValueError("sample_counts must be a non-empty mapping.")
    for k, v in sample_counts.items():
        if isinstance(v, bool) or not isinstance(v, int) or v < 0:
            raise ValueError(f"sample_counts['{k}'] must be a non-negative integer.")

    manifest: Dict[str, Any] = {
        "schema_version": manifest_version,
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "capability": str(capability).strip(),
        "calibration_status": calibration_status,
        "calibrated_probability": bool(calibrated_probability),
        "dataset_id": str(dataset_id).strip(),
        "dataset_sha256": norm_dataset_sha,
        "dataset_provenance": dataset_provenance,
        "is_synthetic": bool(is_synthetic),
        "legal_clearance_confirmed": bool(legal_clearance_confirmed),
        "model_sha256": norm_model_sha,
        "group_leakage_checked": bool(group_leakage_checked),
        "sample_counts": dict(sample_counts),
        "split_policy": dict(split_policy or {}),
        "selected_thresholds": dict(selected_thresholds or {}),
        "held_out_test_metrics": dict(held_out_test_metrics or {}),
        "disclaimer": (
            "Synthetic evaluation manifest only — NOT valid for real-world calibration or probabilities."
            if is_synthetic or calibration_status != CALIBRATION_STATUS_VALIDATED
            else "Empirical evaluation manifest on authorized labeled data; does not establish legal authenticity."
        ),
    }
    manifest["manifest_sha256"] = _compute_manifest_digest(manifest)
    return manifest


def validate_calibration_manifest(
    manifest: Any,
    *,
    expected_dataset_sha256: Optional[str] = None,
    expected_model_sha256: Optional[str] = None,
    expected_manifest_sha256: Optional[str] = None,
    require_real_world: bool = False,
) -> Dict[str, Any]:
    """
    Strictly validates a calibration manifest structure, canonical SHA-256 integrity,
    optional dataset/model SHA-256 pins, and real-world qualification rules.
    """
    reasons: List[str] = []
    if not isinstance(manifest, dict):
        return {
            "valid": False,
            "status": CALIBRATION_STATUS_NOT_CONFIGURED,
            "calibrated_for_production": False,
            "reasons": ["Manifest must be a JSON object."],
        }

    required_keys = (
        "schema_version",
        "capability",
        "calibration_status",
        "dataset_id",
        "dataset_sha256",
        "dataset_provenance",
        "is_synthetic",
        "legal_clearance_confirmed",
        "group_leakage_checked",
        "manifest_sha256",
    )
    missing = [k for k in required_keys if k not in manifest]
    if missing:
        reasons.append(f"Missing required manifest fields: {missing}")

    status = str(manifest.get("calibration_status") or CALIBRATION_STATUS_NOT_CONFIGURED)
    if status not in VALID_CALIBRATION_STATUSES:
        reasons.append(f"Unsupported calibration_status: {status}")

    try:
        recorded_digest = _validate_hex_sha256(manifest.get("manifest_sha256"), "manifest_sha256")
        computed_digest = _compute_manifest_digest(manifest)
        if not hmac.compare_digest(recorded_digest, computed_digest):
            reasons.append("Manifest integrity hash mismatch (manifest contents were modified).")
    except ValueError as exc:
        reasons.append(str(exc))

    if expected_manifest_sha256 is not None:
        try:
            exp_m = _validate_hex_sha256(expected_manifest_sha256, "expected_manifest_sha256")
            if not hmac.compare_digest(str(manifest.get("manifest_sha256") or "").lower(), exp_m):
                reasons.append("Manifest SHA-256 does not match pinned expected_manifest_sha256.")
        except ValueError as exc:
            reasons.append(str(exc))

    try:
        ds_sha = _validate_hex_sha256(manifest.get("dataset_sha256"), "dataset_sha256")
        if expected_dataset_sha256 is not None:
            exp_ds = _validate_hex_sha256(expected_dataset_sha256, "expected_dataset_sha256")
            if not hmac.compare_digest(ds_sha, exp_ds):
                reasons.append("Dataset SHA-256 mismatch against expected_dataset_sha256.")
    except ValueError as exc:
        reasons.append(str(exc))

    if expected_model_sha256 is not None:
        try:
            exp_model = _validate_hex_sha256(expected_model_sha256, "expected_model_sha256")
            mod_sha = manifest.get("model_sha256")
            if mod_sha is None:
                reasons.append("Manifest lacks model_sha256 required for pinned model validation.")
            else:
                norm_mod = _validate_hex_sha256(mod_sha, "model_sha256")
                if not hmac.compare_digest(norm_mod, exp_model):
                    reasons.append("Model SHA-256 mismatch against expected_model_sha256.")
        except ValueError as exc:
            reasons.append(str(exc))

    is_synthetic = bool(manifest.get("is_synthetic", True))
    provenance = str(manifest.get("dataset_provenance") or "")
    legal_ok = bool(manifest.get("legal_clearance_confirmed", False))
    leakage_ok = bool(manifest.get("group_leakage_checked", False))
    cal_prob = bool(manifest.get("calibrated_probability", False))

    if status == CALIBRATION_STATUS_VALIDATED:
        if is_synthetic or provenance != "AUTHORIZED_REAL_LABELED" or not legal_ok or not leakage_ok:
            reasons.append(
                "Manifest claims VALIDATED_ON_LABELED_DATASET without non-synthetic authorized, legally cleared, leakage-checked data."
            )
    if cal_prob and status != CALIBRATION_STATUS_VALIDATED:
        reasons.append("calibrated_probability=True is invalid for non-validated calibration status.")

    if require_real_world:
        if status != CALIBRATION_STATUS_VALIDATED or is_synthetic or provenance != "AUTHORIZED_REAL_LABELED" or not legal_ok or not leakage_ok:
            reasons.append("Manifest does not qualify as a real-world validated calibration manifest.")

    valid = len(reasons) == 0
    calibrated_prod = bool(
        valid
        and status == CALIBRATION_STATUS_VALIDATED
        and not is_synthetic
        and provenance == "AUTHORIZED_REAL_LABELED"
        and legal_ok
        and leakage_ok
    )
    return {
        "valid": valid,
        "status": status if valid else (CALIBRATION_STATUS_UNCALIBRATED if status != CALIBRATION_STATUS_NOT_CONFIGURED else status),
        "calibrated_for_production": calibrated_prod,
        "calibrated_probability": bool(calibrated_prod and cal_prob),
        "selected_thresholds": dict(manifest.get("selected_thresholds") or {}) if valid else {},
        "reasons": reasons,
    }


def load_and_validate_calibration_manifest(
    manifest_path: Optional[str],
    *,
    expected_dataset_sha256: Optional[str] = None,
    expected_model_sha256: Optional[str] = None,
    expected_manifest_sha256: Optional[str] = None,
    require_real_world: bool = False,
) -> Dict[str, Any]:
    """Loads a JSON calibration manifest from disk and validates it fail-closed."""
    if not manifest_path or not str(manifest_path).strip():
        return {
            "valid": False,
            "status": CALIBRATION_STATUS_NOT_CONFIGURED,
            "calibrated_for_production": False,
            "calibrated_probability": False,
            "selected_thresholds": {},
            "reasons": ["No calibration manifest path is configured."],
        }
    try:
        fh, _ = open_regular_file_no_follow(str(manifest_path), mode="r", encoding="utf-8")
        with fh:
            raw = json.load(fh)
    except UnsafePathError as exc:
        return {
            "valid": False,
            "status": CALIBRATION_STATUS_NOT_CONFIGURED,
            "calibrated_for_production": False,
            "calibrated_probability": False,
            "selected_thresholds": {},
            "reasons": [f"Configured calibration manifest path rejected: {exc}"],
        }
    except Exception as exc:
        return {
            "valid": False,
            "status": CALIBRATION_STATUS_UNCALIBRATED,
            "calibrated_for_production": False,
            "calibrated_probability": False,
            "selected_thresholds": {},
            "reasons": [f"Failed to parse calibration manifest JSON: {type(exc).__name__}"],
        }
    return validate_calibration_manifest(
        raw,
        expected_dataset_sha256=expected_dataset_sha256,
        expected_model_sha256=expected_model_sha256,
        expected_manifest_sha256=expected_manifest_sha256,
        require_real_world=require_real_world,
    )

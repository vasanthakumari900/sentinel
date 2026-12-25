"""Focused Stage 4A tests for calibration metrics, frameworks, config, and ONNX provider contracts.

IMPORTANT: All ONNX tests use temporary placeholder files and injected fake/mock sessions
to validate provider contracts and fail-closed security controls. They are NOT genuine
model-inference or real-world accuracy tests.
"""
import hashlib
import io
import json
import math
import os
import secrets
import sys
from typing import Any, Dict, List

import numpy as np
from PIL import Image
import pytest

os.environ["ENVIRONMENT"] = "test"
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from app.core.config import Settings  # noqa: E402
from app.services.security.path_safety import UnsafePathError  # noqa: E402
from app.services.ai.onnx_providers import (  # noqa: E402
    ONNXBiometricProvider,
    PinnedViTSyntheticMediaProvider,
)
from evaluation.biometric_calibration import (  # noqa: E402
    compute_wilson_interval,
    estimate_eer,
    evaluate_biometric_scores,
    evaluate_demographic_slices,
)
from evaluation.metrics import (  # noqa: E402
    compute_bootstrap_ci,
    compute_brier_score,
    compute_ece,
    compute_pr_auc,
    compute_roc_auc,
    sweep_thresholds,
)
from evaluation.risk_calibration import (  # noqa: E402
    CALIBRATION_STATUS_NOT_CONFIGURED,
    CALIBRATION_STATUS_SYNTHETIC,
    CALIBRATION_STATUS_UNCALIBRATED,
    CALIBRATION_STATUS_VALIDATED,
    assert_no_group_leakage,
    build_calibration_manifest,
    compute_file_sha256,
    load_and_validate_calibration_manifest,
    select_threshold_with_fpr_constraint,
    validate_and_split_records,
    validate_calibration_manifest,
)


def _make_png_bytes(width: int = 32, height: int = 32, color=(120, 130, 140)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (width, height), color).save(buf, format="PNG")
    return buf.getvalue()


def _write_placeholder_model(tmp_path, name: str = "placeholder.onnx", data: bytes = b"stage4a-contract-placeholder"):
    path = tmp_path / name
    path.write_bytes(data)
    return str(path), hashlib.sha256(data).hexdigest()


def _write_vit_config(tmp_path, id2label: Dict[str, str]):
    cfg_path = tmp_path / "config.json"
    cfg_path.write_text(json.dumps({"id2label": id2label}), encoding="utf-8")
    return str(cfg_path)


class _FakeTensorMeta:
    def __init__(self, name: str, shape: List[Any]):
        self.name = name
        self.shape = shape


class _FakeOrtSession:
    def __init__(
        self,
        *,
        in_shape: List[Any],
        out_shape: List[Any],
        outputs: Any = None,
        run_error: Exception = None,
        extra_inputs: int = 0,
    ):
        self._inputs = [_FakeTensorMeta("pixel_values", in_shape)] + [
            _FakeTensorMeta(f"extra_{i}", in_shape) for i in range(extra_inputs)
        ]
        self._outputs = [_FakeTensorMeta("logits", out_shape)]
        self._outputs_val = outputs
        self._run_error = run_error
        self.call_count = 0

    def get_inputs(self):
        return self._inputs

    def get_outputs(self):
        return self._outputs

    def run(self, output_names, feed_dict):
        self.call_count += 1
        if self._run_error is not None:
            raise self._run_error
        if callable(self._outputs_val):
            return self._outputs_val(feed_dict)
        return self._outputs_val


# ---------------------------------------------------------------------------
# 1. Calibration Metrics
# ---------------------------------------------------------------------------

def test_roc_auc_exact_ties_and_single_class_none():
    assert compute_roc_auc([0, 0, 1, 1], [0.1, 0.4, 0.35, 0.8]) == 0.75
    assert compute_roc_auc([0, 0, 1, 1], [0.1, 0.2, 0.8, 0.9]) == 1.0
    assert compute_roc_auc([0, 0, 1, 1], [0.9, 0.8, 0.2, 0.1]) == 0.0
    # Tie handling: all equal scores -> exact 0.5
    assert compute_roc_auc([0, 1, 0, 1], [0.5, 0.5, 0.5, 0.5]) == 0.5
    # Single-class undefined -> None (never fake 0.5 or 1.0)
    assert compute_roc_auc([1, 1, 1], [0.2, 0.5, 0.9]) is None
    assert compute_roc_auc([0, 0], [0.1, 0.9]) is None


def test_pr_auc_exact_ties_and_no_positives_none():
    # Descending scores: (0.8,1)->P=1,R=0.5; (0.4,0)->skip; (0.35,1)->P=2/3,R=1.0
    # AP = 0.5*1.0 + 0.5*(2/3) = 0.833333
    assert compute_pr_auc([0, 0, 1, 1], [0.1, 0.4, 0.35, 0.8]) == round(5.0 / 6.0, 6)
    # Perfect separation -> 1.0
    assert compute_pr_auc([0, 0, 1, 1], [0.1, 0.2, 0.7, 0.9]) == 1.0
    # Tied block: all scores 0.5 with 2 positives, 2 negatives -> AP = 1.0 * 0.5 = 0.5
    assert compute_pr_auc([0, 1, 0, 1], [0.5, 0.5, 0.5, 0.5]) == 0.5
    # Zero positives undefined -> None
    assert compute_pr_auc([0, 0, 0], [0.1, 0.5, 0.9]) is None


def test_brier_score_and_ece_known_values():
    assert compute_brier_score([0, 1], [0.0, 1.0]) == 0.0
    # (0.2^2 + 0.2^2) / 2 = 0.04
    assert compute_brier_score([0, 1], [0.2, 0.8]) == 0.04

    # 2 bins: [0,0.5) has (0, 0.1), (1, 0.3) -> conf=0.2, acc=0.5, gap=0.3
    #         [0.5,1.0] has (1, 0.9), (1, 1.0) -> conf=0.95, acc=1.0, gap=0.05
    # ECE = 0.5*0.3 + 0.5*0.05 = 0.175, MCE = 0.3
    res = compute_ece([0, 1, 1, 1], [0.1, 0.3, 0.9, 1.0], n_bins=2)
    assert res["ece"] == 0.175
    assert res["mce"] == 0.3
    assert res["bins"][1]["count"] == 2  # p=1.0 included in final bin


def test_sweep_thresholds_and_bootstrap_ci_determinism():
    y_true = [0, 0, 0, 1, 1, 1]
    y_score = [0.1, 0.2, 0.6, 0.5, 0.8, 0.9]
    rows = sweep_thresholds(y_true, y_score, thresholds=[0.95, 0.7, 0.4])
    assert rows[0]["precision"] is None  # tp+fp == 0
    assert rows[0]["recall"] == 0.0
    assert rows[1]["tp"] == 2 and rows[1]["fp"] == 0
    assert rows[1]["f1"] == 0.8
    assert rows[2]["tp"] == 3 and rows[2]["fp"] == 1

    ci1 = compute_bootstrap_ci(y_true, y_score, compute_roc_auc, n_bootstrap=200, seed=123)
    ci2 = compute_bootstrap_ci(y_true, y_score, compute_roc_auc, n_bootstrap=200, seed=123)
    assert ci1 == ci2
    assert ci1["valid_replicates"] == 200
    assert ci1["lower"] <= ci1["point_estimate"] <= ci1["upper"]

    undef = compute_bootstrap_ci([1, 1, 1], [0.1, 0.5, 0.9], compute_roc_auc, n_bootstrap=100, seed=1)
    assert undef["point_estimate"] is None
    assert undef["lower"] is None and undef["upper"] is None


@pytest.mark.parametrize(
    "fn,args,kwargs",
    [
        (compute_roc_auc, ([], []), {}),
        (compute_roc_auc, ([0, 1], [0.5]), {}),
        (compute_roc_auc, ([0, 2], [0.1, 0.9]), {}),
        (compute_roc_auc, ([0, 1], [0.1, math.nan]), {}),
        (compute_roc_auc, ([0, 1], [0.1, math.inf]), {}),
        (compute_roc_auc, ([0, 1], [True, 0.9]), {}),
        (compute_pr_auc, ([0, 1], [-math.inf, 0.5]), {}),
        (compute_brier_score, ([0, 1], [-0.01, 0.5]), {}),
        (compute_brier_score, ([0, 1], [0.5, 1.01]), {}),
        (compute_ece, ([0, 1], [0.2, 0.8]), {"n_bins": 0}),
        (sweep_thresholds, ([0, 1], [0.2, 0.8]), {"thresholds": []}),
        (sweep_thresholds, ([0, 1], [0.2, 0.8]), {"thresholds": [math.nan]}),
        (compute_bootstrap_ci, ([0, 1], [0.2, 0.8], compute_roc_auc), {"n_bootstrap": 10}),
        (compute_bootstrap_ci, ([0, 1], [0.2, 0.8], compute_roc_auc), {"confidence": 1.0}),
    ],
)
def test_metric_invalid_inputs_rejected(fn, args, kwargs):
    with pytest.raises(ValueError):
        fn(*args, **kwargs)


# ---------------------------------------------------------------------------
# 2. Biometric Calibration Framework
# ---------------------------------------------------------------------------

def test_biometric_wilson_eer_and_evaluation_report():
    w = compute_wilson_interval(0, 100, confidence=0.95)
    assert w["estimate"] == 0.0 and w["lower"] == 0.0 and 0.03 < w["upper"] < 0.05

    eer_interp = estimate_eer(
        [
            {"threshold": 0.4, "far": 0.2, "frr": 0.0},
            {"threshold": 0.6, "far": 0.0, "frr": 0.2},
        ]
    )
    assert eer_interp == {"eer": 0.1, "threshold": 0.5, "interpolated": True}

    records = [
        {"score": 0.10, "is_genuine": False},
        {"score": 0.20, "is_genuine": False},
        {"score": 0.45, "is_genuine": False},
        {"score": 0.40, "is_genuine": True},
        {"score": 0.75, "is_genuine": True},
        {"score": 0.90, "is_genuine": True},
    ]
    report = evaluate_biometric_scores(
        records,
        thresholds=[0.95, 0.7, 0.42, 0.3],
        target_fars=(0.0, 0.5),
        n_bootstrap=200,
        seed=7,
    )
    assert report["calibrated_production_model"] is False
    assert report["is_evaluation_report_only"] is True
    assert report["liveness_evaluated"] is False
    assert report["pad_status"] == "NOT_IMPLEMENTED"
    assert report["tar_at_target_far"]["0"]["feasible"] is True
    assert report["tar_at_target_far"]["0"]["threshold"] == 0.7
    assert report["tar_at_target_far"]["0"]["tar"] == round(2.0 / 3.0, 6)
    assert report["eer_estimate"]["eer"] is not None

    # Disallowed raw embeddings must be rejected
    with pytest.raises(ValueError, match="disallowed raw biometric fields"):
        evaluate_biometric_scores([{"score": 0.8, "is_genuine": True, "embedding": [0.1, 0.2]}])


def test_biometric_demographic_slices_never_certify_fairness():
    no_meta = evaluate_demographic_slices(
        [{"score": 0.8, "is_genuine": True}, {"score": 0.2, "is_genuine": False}],
        "lighting",
    )
    assert no_meta["status"] == "NOT_AVAILABLE_NO_AUTHORIZED_METADATA"
    assert no_meta["fairness_claim_permitted"] is False

    recs = [
        {"score": 0.8, "is_genuine": True, "slices": {"lighting": "good"}},
        {"score": 0.7, "is_genuine": True, "slices": {"lighting": "good"}},
        {"score": 0.2, "is_genuine": False, "slices": {"lighting": "good"}},
        {"score": 0.1, "is_genuine": False, "slices": {"lighting": "good"}},
        {"score": 0.5, "is_genuine": True, "slices": {"lighting": "dim"}},
        {"score": 0.3, "is_genuine": True, "slices": {"lighting": "dim"}},
        {"score": 0.4, "is_genuine": False, "slices": {"lighting": "dim"}},
        {"score": 0.2, "is_genuine": False, "slices": {"lighting": "dim"}},
        # Under-sampled slice must report INSUFFICIENT_SAMPLE_SIZE
        {"score": 0.9, "is_genuine": True, "slices": {"lighting": "glare"}},
    ]
    sliced = evaluate_demographic_slices(
        recs, "lighting", operating_threshold=0.45, min_genuine=2, min_impostor=2
    )
    assert sliced["status"] == "EVALUATED_WITH_SLICE_GAPS"
    assert sliced["fairness_claim_permitted"] is False
    assert sliced["slices"]["glare"]["status"] == "INSUFFICIENT_SAMPLE_SIZE"
    assert sliced["disparity_summary"]["frr_disparity_max_gap"] == 0.5


# ---------------------------------------------------------------------------
# 3. Forensic Risk Calibration Framework & Manifest Integrity
# ---------------------------------------------------------------------------

def test_leakage_aware_split_and_overlap_rejection():
    records = [
        {"sample_id": f"s{i}", "identity_id": f"id_{i // 2}", "label": i % 2}
        for i in range(12)
    ]
    splits = validate_and_split_records(records, require_group_id=True, seed=11)
    assert sum(len(v) for v in splits.values()) == 12
    assert_no_group_leakage(splits["train"], splits["calibration"], splits["test"])

    # Deliberate identity overlap must fail closed
    bad_cal = list(splits["calibration"]) + [dict(splits["train"][0], sample_id="s_dup")]
    with pytest.raises(ValueError, match="Group leakage"):
        assert_no_group_leakage(splits["train"], bad_cal, splits["test"])

    # Missing required group ID rejected
    with pytest.raises(ValueError, match="grouping identifier"):
        validate_and_split_records(
            [{"label": 0}, {"label": 1}, {"label": 0}],
            require_group_id=True,
        )


def test_threshold_selection_fpr_constraint():
    y_true = [0, 0, 0, 0, 1, 1]
    y_score = [0.1, 0.2, 0.3, 0.6, 0.55, 0.9]
    res = select_threshold_with_fpr_constraint(y_true, y_score, max_fpr=0.25)
    assert res["feasible"] is True
    assert res["selected_threshold"] == 0.55
    assert res["metrics"]["fpr"] <= 0.25

    infeasible = select_threshold_with_fpr_constraint(
        [0, 1], [0.8, 0.2], max_fpr=0.0, thresholds=[0.5]
    )
    assert infeasible["feasible"] is False
    assert infeasible["selected_threshold"] is None


def test_calibration_manifest_integrity_and_synthetic_guard(tmp_path):
    ds_sha = "a" * 64
    model_sha = "b" * 64

    # Synthetic dataset MUST NOT qualify as VALIDATED_ON_LABELED_DATASET
    with pytest.raises(ValueError, match="Synthetic datasets"):
        build_calibration_manifest(
            capability="forensics_ela",
            calibration_status=CALIBRATION_STATUS_VALIDATED,
            dataset_id="synth-v1",
            dataset_sha256=ds_sha,
            dataset_provenance="SYNTHETIC",
            is_synthetic=True,
            legal_clearance_confirmed=True,
            sample_counts={"train": 20, "calibration": 10, "test": 10},
            split_policy={"group_keys": ["identity_id"]},
            selected_thresholds={"ela_threshold": 18.0},
            held_out_test_metrics={"roc_auc": 0.95},
            group_leakage_checked=True,
        )

    # Synthetic manifest builds cleanly under SYNTHETIC_EVALUATED_NON_PROBABILITY
    synth_manifest = build_calibration_manifest(
        capability="forensics_ela",
        calibration_status=CALIBRATION_STATUS_SYNTHETIC,
        dataset_id="synth-v1",
        dataset_sha256=ds_sha,
        dataset_provenance="SYNTHETIC",
        is_synthetic=True,
        legal_clearance_confirmed=False,
        sample_counts={"train": 20, "calibration": 10, "test": 10},
        split_policy={"group_keys": ["identity_id"]},
        selected_thresholds={"ela_threshold": 18.0},
        held_out_test_metrics={"roc_auc": 0.95},
        model_sha256=model_sha,
        group_leakage_checked=True,
    )
    assert validate_calibration_manifest(synth_manifest, require_real_world=False)["valid"] is True
    rw_reject = validate_calibration_manifest(synth_manifest, require_real_world=True)
    assert rw_reject["valid"] is False
    assert rw_reject["calibrated_for_production"] is False

    # Dataset hash mismatch caught
    ds_mismatch = validate_calibration_manifest(synth_manifest, expected_dataset_sha256="c" * 64)
    assert ds_mismatch["valid"] is False

    # Model hash mismatch caught
    mod_mismatch = validate_calibration_manifest(synth_manifest, expected_model_sha256="d" * 64)
    assert mod_mismatch["valid"] is False

    # Tampered manifest body caught by manifest_sha256
    tampered = dict(synth_manifest, dataset_id="tampered-id")
    assert validate_calibration_manifest(tampered)["valid"] is False

    # Missing file -> NOT_CONFIGURED
    missing = load_and_validate_calibration_manifest(str(tmp_path / "missing_manifest.json"))
    assert missing["status"] == CALIBRATION_STATUS_NOT_CONFIGURED
    assert missing["valid"] is False

    # File hashing helper works cleanly and rejects missing/unsafe paths
    sample_file = tmp_path / "dataset.csv"
    sample_file.write_bytes(b"id,label\n1,0\n")
    assert compute_file_sha256(str(sample_file)) == hashlib.sha256(b"id,label\n1,0\n").hexdigest()
    with pytest.raises(FileNotFoundError):
        compute_file_sha256(str(tmp_path / "does_not_exist.csv"))
    with pytest.raises(UnsafePathError):
        compute_file_sha256(str(tmp_path) + "/../dataset.csv")


def test_compute_file_sha256_rejects_symlink(tmp_path):
    target = tmp_path / "real_dataset.csv"
    target.write_bytes(b"id,label\n1,1\n")
    link = tmp_path / "linked_dataset.csv"
    try:
        os.symlink(str(target), str(link))
    except (OSError, NotImplementedError):
        pytest.skip("OS does not permit creating symlinks in this environment.")
    with pytest.raises(UnsafePathError):
        compute_file_sha256(str(link))


# ---------------------------------------------------------------------------
# 4. ONNX Provider Foundations (Mock-Session Contract Tests ONLY)
# ---------------------------------------------------------------------------

def test_vit_provider_fail_closed_states(tmp_path, monkeypatch):
    img = _make_png_bytes()
    cfg = _write_vit_config(tmp_path, {"0": "Realism", "1": "Deepfake"})

    assert PinnedViTSyntheticMediaProvider().infer(img)["status"] == "NOT_CONFIGURED"
    assert PinnedViTSyntheticMediaProvider(str(tmp_path / "nope.onnx")).infer(img)["status"] == "MODEL_MISSING"

    empty_path = tmp_path / "empty.onnx"
    empty_path.write_bytes(b"")
    assert PinnedViTSyntheticMediaProvider(str(empty_path), "a" * 64, cfg).infer(img)["status"] == "MODEL_CORRUPT"

    model_path, good_sha = _write_placeholder_model(tmp_path)
    assert (
        PinnedViTSyntheticMediaProvider(model_path, good_sha, cfg, max_model_bytes=4).infer(img)["status"]
        == "MODEL_SIZE_LIMIT_EXCEEDED"
    )
    assert PinnedViTSyntheticMediaProvider(model_path, None, cfg).infer(img)["status"] == "HASH_PIN_REQUIRED"
    assert PinnedViTSyntheticMediaProvider(model_path, "not-a-hash", cfg).infer(img)["status"] == "INVALID_HASH_PIN"
    assert PinnedViTSyntheticMediaProvider(model_path, "0" * 64, cfg).infer(img)["status"] == "HASH_MISMATCH"
    assert PinnedViTSyntheticMediaProvider(model_path, good_sha, None).infer(img)["status"] == "CONFIG_INVALID"

    # Runtime unavailable when onnxruntime spec missing
    monkeypatch.setattr("importlib.util.find_spec", lambda name: None)
    assert PinnedViTSyntheticMediaProvider(model_path, good_sha, cfg).infer(img)["status"] == "RUNTIME_UNAVAILABLE"

    # Session load error (corrupt weights)
    def _boom_factory(path, threads):
        raise RuntimeError("corrupt onnx protobuf")

    err_load = PinnedViTSyntheticMediaProvider(model_path, good_sha, cfg, session_factory=_boom_factory).infer(img)
    assert err_load["status"] == "MODEL_LOAD_ERROR"
    assert err_load["onnx_inference_executed"] is False

    # Invalid I/O contract (wrong channels)
    bad_io = _FakeOrtSession(in_shape=[1, 1, 224, 224], out_shape=[1, 2], outputs=[np.zeros((1, 2))])
    res_bad_io = PinnedViTSyntheticMediaProvider(model_path, good_sha, cfg, session_factory=lambda p, t: bad_io).infer(img)
    assert res_bad_io["status"] == "INVALID_IO_CONTRACT"
    assert res_bad_io["onnx_inference_executed"] is False

    # Non-finite logits rejected
    nan_sess = _FakeOrtSession(in_shape=[1, 3, 224, 224], out_shape=[1, 2], outputs=[np.array([[math.nan, 1.0]])])
    res_nan = PinnedViTSyntheticMediaProvider(model_path, good_sha, cfg, session_factory=lambda p, t: nan_sess).infer(img)
    assert res_nan["status"] == "NON_FINITE_OUTPUT"
    assert res_nan["onnx_inference_executed"] is False

    # Runtime inference exception handled fail-closed
    exc_sess = _FakeOrtSession(in_shape=[1, 3, 224, 224], out_shape=[1, 2], run_error=RuntimeError("boom"))
    res_exc = PinnedViTSyntheticMediaProvider(model_path, good_sha, cfg, session_factory=lambda p, t: exc_sess).infer(img)
    assert res_exc["status"] == "INFERENCE_ERROR"
    assert res_exc["onnx_inference_executed"] is False


def test_vit_provider_mock_session_contract_and_calibration_gating(tmp_path):
    img = _make_png_bytes()
    model_path, good_sha = _write_placeholder_model(tmp_path)
    cfg = _write_vit_config(tmp_path, {"0": "Realism", "1": "Deepfake"})

    # Clear margin mock output -> DEEPFAKE_INDICATOR, still UNCALIBRATED without manifest
    sess = _FakeOrtSession(in_shape=["batch", 3, 224, 224], out_shape=["batch", 2], outputs=[np.array([[0.0, 4.0]])])
    provider = PinnedViTSyntheticMediaProvider(
        model_path, good_sha, cfg, session_factory=lambda p, t: sess
    )
    out = provider.infer(img)
    assert out["status"] == "EXECUTED"
    assert out["onnx_inference_executed"] is True
    assert out["prediction"] == "DEEPFAKE_INDICATOR"
    assert out["calibrated"] is False
    assert out["calibrated_probability"] is False
    assert out["score_type"] == "UNSCALED_SOFTMAX_SCORE"
    assert out["model_sha256"] == good_sha

    # Near-tie logits -> uncertain INCONCLUSIVE
    tie_sess = _FakeOrtSession(in_shape=[1, 3, 224, 224], out_shape=[1, 2], outputs=[np.array([[0.0, 0.05]])])
    tie_out = PinnedViTSyntheticMediaProvider(
        model_path, good_sha, cfg, uncertainty_margin=0.15, session_factory=lambda p, t: tie_sess
    ).infer(img)
    assert tie_out["uncertain"] is True
    assert tie_out["prediction"] == "INCONCLUSIVE"

    # Synthetic manifest must NOT unlock calibrated=True
    synth_path = tmp_path / "synth_manifest.json"
    synth_path.write_text(
        json.dumps(
            build_calibration_manifest(
                capability="deepfake_vit",
                calibration_status=CALIBRATION_STATUS_SYNTHETIC,
                dataset_id="synth-df",
                dataset_sha256="1" * 64,
                dataset_provenance="SYNTHETIC",
                is_synthetic=True,
                legal_clearance_confirmed=False,
                sample_counts={"train": 10, "calibration": 5, "test": 5},
                split_policy={},
                selected_thresholds={"fake_threshold": 0.5},
                held_out_test_metrics={"roc_auc": 0.9},
                model_sha256=good_sha,
                group_leakage_checked=True,
            )
        ),
        encoding="utf-8",
    )
    synth_out = PinnedViTSyntheticMediaProvider(
        model_path, good_sha, cfg, calibration_manifest_path=str(synth_path), session_factory=lambda p, t: sess
    ).infer(img)
    assert synth_out["calibrated"] is False
    assert synth_out["calibrated_probability"] is False
    assert synth_out["calibration_status"] == CALIBRATION_STATUS_UNCALIBRATED

    # Corrupt image bytes fail cleanly
    bad_img = provider.infer(b"not-an-image")
    assert bad_img["status"] == "INVALID_INPUT_IMAGE"
    assert bad_img["onnx_inference_executed"] is False


def test_biometric_provider_contract_zeroes_embeddings_and_discloses_no_liveness(tmp_path):
    img_a = _make_png_bytes(64, 64, (200, 180, 160))
    img_b = _make_png_bytes(64, 64, (195, 175, 155))
    model_path, good_sha = _write_placeholder_model(tmp_path, name="bio.onnx", data=b"bio-placeholder")

    assert ONNXBiometricProvider().compare(img_a, img_b)["status"] == "NOT_CONFIGURED"
    assert ONNXBiometricProvider(model_path, None).compare(img_a, img_b)["status"] == "HASH_PIN_REQUIRED"
    assert ONNXBiometricProvider(model_path, "f" * 64).compare(img_a, img_b)["status"] == "HASH_MISMATCH"

    # Invalid embedding dim rejected
    bad_dim = _FakeOrtSession(in_shape=[1, 3, 112, 112], out_shape=[1, 512], outputs=[np.ones((1, 512))])
    res_dim = ONNXBiometricProvider(model_path, good_sha, session_factory=lambda p, t: bad_dim).compare(img_a, img_b)
    assert res_dim["status"] == "INVALID_IO_CONTRACT"
    assert res_dim["liveness_checked"] is False
    assert res_dim["pad_status"] == "NOT_IMPLEMENTED"

    # Valid mock embeddings -> uncalibrated raw cosine similarity, no liveness claim, no leaked embeddings
    vec = np.zeros((1, 128), dtype=np.float32)
    vec[0, 0] = 3.0
    vec[0, 1] = 4.0
    good_sess = _FakeOrtSession(
        in_shape=["batch", 3, 112, 112],
        out_shape=["batch", 128],
        outputs=[vec],
    )
    out = ONNXBiometricProvider(model_path, good_sha, session_factory=lambda p, t: good_sess).compare(img_a, img_b)
    assert out["status"] == "EXECUTED"
    assert out["onnx_inference_executed"] is True
    assert out["similarity_score"] == 1.0
    assert out["match_status"] == "INCONCLUSIVE"
    assert out["calibrated"] is False
    assert out["biometric_identity_verified"] is False
    assert out["liveness_checked"] is False
    assert out["pad_status"] == "NOT_IMPLEMENTED"
    assert out["embeddings_persisted"] is False
    assert "embedding" not in json.dumps(out).lower().replace("embeddings_persisted", "")


def test_stage4a_config_defaults_and_sha256_validation():
    base = {
        "ENVIRONMENT": "test",
        "SECRET_KEY": secrets.token_hex(32),
        "DATA_ENCRYPTION_KEY": secrets.token_hex(32),
        "AUDIT_HMAC_KEY": secrets.token_hex(32),
    }
    s = Settings(**base)
    assert s.ONNX_DEEPFAKE_MODEL_PATH is None
    assert s.ONNX_DEEPFAKE_EXPECTED_SHA256 is None
    assert s.ONNX_DEEPFAKE_CONFIG_PATH is None
    assert s.BIOMETRIC_ONNX_MODEL_PATH is None
    assert s.BIOMETRIC_ONNX_EXPECTED_SHA256 is None
    assert s.CALIBRATION_MANIFEST_PATH is None

    s2 = Settings(
        **base,
        ONNX_DEEPFAKE_MODEL_PATH="  ",
        ONNX_DEEPFAKE_EXPECTED_SHA256=("A" * 64),
    )
    assert s2.ONNX_DEEPFAKE_MODEL_PATH is None
    assert s2.ONNX_DEEPFAKE_EXPECTED_SHA256 == "a" * 64

    with pytest.raises(ValueError, match="64-character"):
        Settings(**base, BIOMETRIC_ONNX_EXPECTED_SHA256="bad-pin")

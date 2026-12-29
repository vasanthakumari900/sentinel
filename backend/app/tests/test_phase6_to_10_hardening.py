"""Regression and hardening verification tests for Phases 6, 7, 8, and 10."""
from __future__ import annotations

import io
from pathlib import Path
import sys

import cv2
import numpy as np
from PIL import Image
import pytest

ROOT_DIR = Path(__file__).resolve().parents[3]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app.services.ai.document_classifier import document_classifier
from app.services.ai.image_forensics import FORENSICS_ALGORITHM_VERSION, ImageForensicEngine
from app.services.ai.integration_interfaces import (
    ONNXSyntheticMediaAdapter,
    get_postponed_capabilities_report,
)
from backend.evaluation.genuine_evaluation import (
    GENUINE_BLOCKED_STATUS,
    EvaluationSampleRecord,
    build_redacted_evaluation_report,
    compute_bytes_sha256,
    evaluate_field_comparison_redacted,
)


# ---------------------------------------------------------------------------
# Phase 6: Ambiguous classification & privacy-preserving evaluation framework
# ---------------------------------------------------------------------------
def test_phase6_ambiguous_classification_triggers_manual_review():
    mixed_text = (
        "INCOME TAX DEPARTMENT PERMANENT ACCOUNT NUMBER "
        "DRIVING LICENCE TRANSPORT DEPARTMENT DL NO "
        "ABCDE1234F"
    )
    out = document_classifier.classify(mixed_text, {"document_type_hint": "TAX_IDENTITY_PAN"})
    assert out["requires_review"] is True
    assert out["authenticity_verified"] is False
    assert out["classification_state"] == "AMBIGUOUS"
    assert out["document_type"] == "UNKNOWN / REQUIRES REVIEW"
    assert len(out["ambiguous_candidates"]) >= 2


def test_phase6_genuine_evaluation_blocks_without_consent():
    rec = EvaluationSampleRecord(
        sample_ref="GEN-001",
        category="PAN",
        source_scope="genuine",
        sha256="a" * 64,
        consent_confirmed=False,
    )
    with pytest.raises(PermissionError):
        rec.validate()


def test_phase6_genuine_evaluation_reports_blocked_when_empty():
    report = build_redacted_evaluation_report([], scope="genuine")
    assert report["status"] == GENUINE_BLOCKED_STATUS
    assert report["sample_count"] == 0
    assert report["raw_pii_included"] is False
    assert report["classification_metrics"] is None


def test_phase6_redacted_field_comparison_and_metrics_emit_no_pii():
    secret_name = "SYNTHETIC PERSON ALPHA"
    secret_doc = "ABCDE1234F"
    cmp_out = evaluate_field_comparison_redacted(
        expected_values={"name": secret_name, "document_number": secret_doc},
        extracted_values={"name": secret_name, "document_number": "WRONG0000Z"},
    )
    assert cmp_out["fields_evaluated"] == 2
    assert cmp_out["fields_matched"] == 1
    assert cmp_out["field_accuracy_pct"] == 50.0
    serialized = str(cmp_out)
    assert secret_name not in serialized
    assert secret_doc not in serialized
    assert "WRONG0000Z" not in serialized

    sha = compute_bytes_sha256(b"synthetic-test-payload")
    report = build_redacted_evaluation_report(
        [
            {
                "sample_ref": "SYN-01",
                "category": "PAN",
                "source_scope": "synthetic",
                "sha256": sha,
                "consent_confirmed": True,
                "classification_expected_supported": True,
                "classification_correct": True,
                "quality_flag_expected": True,
                "quality_flag_detected": True,
                "duplicate_expected": False,
                "duplicate_detected": False,
                "fields_evaluated": 2,
                "fields_matched": 1,
                "latency_ms": 120.5,
            }
        ],
        scope="synthetic",
    )
    assert report["status"] == "SYNTHETIC_EVALUATED"
    assert report["raw_pii_included"] is False
    assert report["ocr_field_metrics"]["field_accuracy_pct"] == 50.0
    assert report["classification_metrics"]["accuracy_pct"] == 100.0
    assert report["timing_stats"]["mean_ms"] == 120.5


# ---------------------------------------------------------------------------
# Phase 7: Metadata analysis, geometric copy-move, evidence correlation
# ---------------------------------------------------------------------------
def _make_jpeg_bytes(software: str | None = None, dt: str | None = None, dt_orig: str | None = None) -> bytes:
    img = Image.new("RGB", (320, 200), color=(240, 240, 240))
    exif = Image.Exif()
    if software:
        exif[305] = software  # Software tag
    if dt:
        exif[306] = dt  # DateTime
    if dt_orig:
        exif[36867] = dt_orig  # DateTimeOriginal
    buf = io.BytesIO()
    if len(exif) > 0:
        img.save(buf, format="JPEG", exif=exif.tobytes())
    else:
        img.save(buf, format="JPEG")
    return buf.getvalue()


def test_phase7_metadata_absent_is_informational_not_fraud():
    meta = ImageForensicEngine.analyze_metadata(_make_jpeg_bytes())
    assert meta["analysis_executed"] is True
    assert meta["status"] == "METADATA_ABSENT_NOT_FRAUD"
    assert meta["classification"] == "INFORMATIONAL"
    assert meta["absence_is_fraud"] is False


def test_phase7_metadata_flags_editing_software_and_timestamp_conflict():
    meta = ImageForensicEngine.analyze_metadata(
        _make_jpeg_bytes(
            software="Adobe Photoshop 25.0",
            dt="2026:12:29 10:00:00",
            dt_orig="2025:01:01 08:00:00",
        )
    )
    assert meta["editing_software_detected"] is True
    assert meta["timestamp_mismatch"] is True
    assert meta["status"] == "EDITING_SOFTWARE_AND_TIMESTAMP_MISMATCH"
    assert meta["classification"] == "SUSPICIOUS"


def test_phase7_metadata_handles_pdf_container_conservatively():
    meta = ImageForensicEngine.analyze_metadata(b"%PDF-1.4\n%test")
    assert meta["analysis_executed"] is True
    assert meta["status"] == "PDF_CONTAINER_METADATA_LIMITED"
    assert meta["classification"] == "INFORMATIONAL"


def test_phase7_copy_move_geometric_clustering_and_correlation():
    canvas = np.full((300, 500, 3), 255, dtype=np.uint8)
    for i in range(6):
        cv2.putText(canvas, f"SAMPLE LINE {i}", (20, 40 + i * 35), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (20, 20, 20), 2)
    geo = ImageForensicEngine.analyze_copy_move_geometric(canvas)
    assert geo["error"] is None
    assert "false_positive_reduction_pct" in geo
    assert "geometric_consistency_status" in geo

    out = ImageForensicEngine.analyze_document(
        canvas,
        case_id="TEST_P7_CASE",
        source_bytes=_make_jpeg_bytes(software="Canva"),
    )
    assert out["algorithm_version"] == FORENSICS_ALGORITHM_VERSION
    assert out["source_sha256"] is not None
    assert isinstance(out["derived_heatmap_sha256"], str) and len(out["derived_heatmap_sha256"]) == 64
    assert out["copy_move_scoring_eligible"] is False
    assert out["evidence_correlation"]["proves_authenticity"] is False
    assert out["evidence_correlation"]["overall_forensic_level"] == "REQUIRES_MANUAL_REVIEW"


# ---------------------------------------------------------------------------
# Phase 8 & 10: CI workflow, container hardening, fail-closed integrations
# ---------------------------------------------------------------------------
def test_phase8_security_ci_workflow_covers_active_branch_and_cpu_torch():
    ci_text = (ROOT_DIR / ".github" / "workflows" / "security-ci.yml").read_text(encoding="utf-8")
    assert "phase-5-evidence-based-trust-score" in ci_text
    assert "https://download.pytorch.org/whl/cpu" in ci_text
    assert "backend/storage/" in ci_text
    assert "gitleaks" in ci_text
    assert "pip-audit" in ci_text
    assert "bandit" in ci_text
    assert "npm audit" in ci_text


def test_phase10_docker_and_integrations_fail_closed():
    be_df = (ROOT_DIR / "backend" / "Dockerfile").read_text(encoding="utf-8")
    fe_df = (ROOT_DIR / "frontend" / "Dockerfile").read_text(encoding="utf-8")
    compose = (ROOT_DIR / "docker-compose.yml").read_text(encoding="utf-8")

    assert "USER sentinel" in be_df and "HEALTHCHECK" in be_df
    assert "USER nextjs" in fe_df and "HEALTHCHECK" in fe_df
    assert "cap_drop:" in compose and "no-new-privileges:true" in compose
    assert "redis_password" in compose and "read_only: true" in compose

    caps = get_postponed_capabilities_report()
    assert len(caps) >= 4
    assert all(c["implemented"] is False for c in caps)

    adapter = ONNXSyntheticMediaAdapter(model_path=None, expected_sha256=None)
    res = adapter.infer(b"not-an-image")
    assert res["onnx_inference_executed"] is False
    assert res["calibrated_probability"] is False
    assert res["score"] is None

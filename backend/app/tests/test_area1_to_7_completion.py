"""Comprehensive unit & integration tests covering Areas 1, 2, 4, 5, and 7."""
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

from app.services.ai.image_forensics import FORENSICS_ALGORITHM_VERSION, ImageForensicEngine
from app.services.ai.official_provider_adapters import (
    ProviderAdapterRegistry,
    ProviderRequest,
    ProviderResponse,
    ProviderVerificationStatus,
    build_default_provider_registry,
    make_payload_sha256,
)
from app.services.ai.pad_interface import (
    PAD_TEST_SCENARIO_MATRIX,
    build_biometric_audit_metadata,
    default_pad_adapter,
    evaluate_biometric_and_pad_rates,
)
from backend.evaluation.genuine_evaluation import (
    GENUINE_BLOCKED_STATUS,
    EvaluationSampleRecord,
    build_redacted_evaluation_report,
    evaluate_field_comparison_redacted,
)


# ---------------------------------------------------------------------------
# Area 1 — Genuine evaluation CER, precision/recall, per-category & consent_ref
# ---------------------------------------------------------------------------
def test_area1_genuine_requires_consent_ref_and_computes_purge_date():
    rec_missing_ref = EvaluationSampleRecord(
        sample_ref="GEN-101",
        category="MARKSHEET",
        source_scope="genuine",
        sha256="b" * 64,
        consent_confirmed=True,
        consent_ref="",
    )
    with pytest.raises(ValueError):
        rec_missing_ref.validate()

    rec_ok = EvaluationSampleRecord(
        sample_ref="GEN-102",
        category="MARKSHEET",
        source_scope="genuine",
        sha256="b" * 64,
        consent_confirmed=True,
        consent_ref="CONSENT-LOG-102",
        retention_days=14,
    )
    rec_ok.validate()
    assert rec_ok.purge_due_at().endswith("+00:00")


def test_area1_cer_precision_recall_and_per_category_metrics_zero_pii():
    cmp_out = evaluate_field_comparison_redacted(
        expected_values={"name": "SYNTHETIC ALICE", "register_number": "U24001122"},
        extracted_values={"name": "SYNTHETIC ALlCE", "register_number": "U24001122", "extra_field": "VAL"},
    )
    assert cmp_out["fields_evaluated"] == 2
    assert cmp_out["fields_matched"] == 1
    assert cmp_out["mean_cer"] is not None and cmp_out["mean_cer"] > 0.0
    assert cmp_out["field_presence_recall_pct"] == 100.0
    assert cmp_out["field_presence_precision_pct"] is not None
    assert "SYNTHETIC ALICE" not in str(cmp_out)
    assert "U24001122" not in str(cmp_out)

    empty_genuine = build_redacted_evaluation_report([], scope="genuine")
    assert empty_genuine["status"] == GENUINE_BLOCKED_STATUS

    syn_report = build_redacted_evaluation_report(
        [
            {
                "sample_ref": "SYN-MS-1",
                "category": "MARKSHEET",
                "source_scope": "synthetic",
                "sha256": "c" * 64,
                "consent_confirmed": True,
                "classification_expected_supported": False,
                "classification_correct": True,
                "fields_evaluated": 2,
                "fields_matched": 1,
                "mean_cer": cmp_out["mean_cer"],
                "latency_ms": 88.2,
            }
        ],
        scope="synthetic",
    )
    assert "MARKSHEET" in syn_report["per_category_metrics"]
    assert syn_report["ocr_field_metrics"]["mean_cer"] == cmp_out["mean_cer"]


# ---------------------------------------------------------------------------
# Area 2 — Resampling FFT, non-double-counting & 7-condition synthetic matrix
# ---------------------------------------------------------------------------
def _make_clean_synthetic_doc() -> np.ndarray:
    canvas = np.full((360, 560, 3), 248, dtype=np.uint8)
    cv2.rectangle(canvas, (15, 15), (545, 345), (40, 40, 40), 2)
    for idx, line in enumerate(
        (
            "TEST / NOT VALID",
            "SYNTHETIC IDENTITY CARD",
            "NAME: SAMPLE PERSON",
            "ID: ABCDE1234F",
            "DOB: 01/01/2000",
        )
    ):
        cv2.putText(canvas, line, (35, 75 + idx * 55), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (25, 25, 25), 2)
    return canvas


def _encode_jpeg(img_bgr: np.ndarray, quality: int = 92) -> bytes:
    ok, buf = cv2.imencode(".jpg", img_bgr, [int(cv2.IMWRITE_JPEG_QUALITY), quality])
    assert ok
    return buf.tobytes()


def test_area2_seven_condition_forensics_matrix_and_no_double_counting():
    clean = _make_clean_synthetic_doc()
    recomp_bytes = _encode_jpeg(clean, quality=70)
    recomp = cv2.imdecode(np.frombuffer(recomp_bytes, np.uint8), cv2.IMREAD_COLOR)

    rot_mat = cv2.getRotationMatrix2D((280, 180), 5.0, 1.0)
    rotated = cv2.warpAffine(clean, rot_mat, (560, 360), borderMode=cv2.BORDER_REPLICATE)
    cropped = clean[30:330, 30:520]
    blurred = cv2.GaussianBlur(clean, (11, 11), 3.0)

    altered = clean.copy()
    altered[160:220, 200:340] = np.random.default_rng(7).integers(0, 255, (60, 140, 3), dtype=np.uint8)

    pil_clean = Image.fromarray(cv2.cvtColor(clean, cv2.COLOR_BGR2RGB))
    no_exif_buf = io.BytesIO()
    pil_clean.save(no_exif_buf, format="JPEG")
    no_exif_bytes = no_exif_buf.getvalue()

    conditions = [
        ("clean", clean, _encode_jpeg(clean, 95)),
        ("recompressed_q70", recomp, recomp_bytes),
        ("rotated_5deg", rotated, _encode_jpeg(rotated)),
        ("cropped", cropped, _encode_jpeg(cropped)),
        ("blurred", blurred, _encode_jpeg(blurred)),
        ("altered_region", altered, _encode_jpeg(altered, 95)),
        ("missing_exif", clean, no_exif_bytes),
    ]

    for label, img, raw in conditions:
        out = ImageForensicEngine.analyze_document(img, f"TEST_A2_{label}", source_bytes=raw)
        assert out["algorithm_version"] == FORENSICS_ALGORITHM_VERSION
        assert out["resampling_analysis"]["scoring_eligible"] is False
        assert out["resampling_analysis"]["recommended_weight"] == 0.0
        assert out["copy_move_scoring_eligible"] is False
        assert out["noise_scoring_eligible"] is False
        corr = out["evidence_correlation"]
        assert corr["double_counting_prevented"] is True
        assert corr["proves_authenticity"] is False
        assert corr["proves_forgery"] is False
        assert isinstance(out["derived_heatmap_sha256"], str) and len(out["derived_heatmap_sha256"]) == 64
        if label == "missing_exif":
            assert out["metadata_analysis"]["status"] == "METADATA_ABSENT_NOT_FRAUD"
            assert out["metadata_analysis"]["absence_is_fraud"] is False


def test_area2_resampling_handles_small_and_empty_inputs():
    assert ImageForensicEngine.analyze_resampling_indicators(np.zeros((20, 20, 3), dtype=np.uint8))[
        "status"
    ] == "RESOLUTION_TOO_LOW"
    assert ImageForensicEngine.analyze_resampling_indicators(np.array([], dtype=np.uint8))[
        "status"
    ] == "NOT_AVAILABLE"


# ---------------------------------------------------------------------------
# Area 4 — Official identity provider adapter registry (fail-closed + mocks)
# ---------------------------------------------------------------------------
def test_area4_default_registry_has_7_fail_closed_adapters():
    reg = build_default_provider_registry()
    avail = reg.list_availability()
    expected_ids = {
        "uidai_aadhaar",
        "pan_authorized",
        "passport_authority",
        "parivahan_dl",
        "eci_voter_epic",
        "digilocker_university",
        "icao_csca_passive_auth",
    }
    assert {item["provider_id"] for item in avail} == expected_ids
    assert all(item["enabled"] is False for item in avail)

    req = ProviderRequest(
        provider_id="uidai_aadhaar",
        case_ref="CASE-SYN-01",
        document_category="AADHAAR",
        payload_sha256=make_payload_sha256(b"synthetic"),
        consent_confirmed=True,
    )
    resp = reg.verify(req)
    assert resp.authoritative_verification is False
    assert resp.status in (
        ProviderVerificationStatus.NOT_IMPLEMENTED,
        ProviderVerificationStatus.PROVIDER_REQUIRES_AUTHORIZATION,
    )

    no_consent = reg.verify(
        ProviderRequest(
            provider_id="pan_authorized",
            case_ref="CASE-SYN-02",
            document_category="PAN",
            payload_sha256=make_payload_sha256(b"synthetic"),
            consent_confirmed=False,
        )
    )
    assert no_consent.status == ProviderVerificationStatus.MANUAL_REVIEW_REQUIRED
    assert no_consent.authoritative_verification is False


def test_area4_mock_provider_timeout_retry_and_success():
    class _FlakyMockProvider:
        provider_id = "mock_pan"
        display_name = "Mock PAN Provider"
        supported_categories = ("PAN",)
        required_env_vars = ()

        def __init__(self, fail_times: int) -> None:
            self.calls = 0
            self.fail_times = fail_times

        def availability(self):
            return {"provider_id": self.provider_id, "enabled": True}

        def verify(self, request: ProviderRequest) -> ProviderResponse:
            self.calls += 1
            if self.calls <= self.fail_times:
                raise TimeoutError("simulated timeout")
            return ProviderResponse(
                provider_id=self.provider_id,
                status=ProviderVerificationStatus.VERIFIED_BY_AUTHORIZED_PROVIDER,
                reference_id="mock-ref-1",
                checked_at="2026-12-29T00:00:00+00:00",
                authoritative_verification=True,
                retryable=False,
                reason="Mock test response only.",
            )

    reg = ProviderAdapterRegistry()
    flaky = _FlakyMockProvider(fail_times=1)
    reg.register(flaky)
    req = ProviderRequest(
        provider_id="mock_pan",
        case_ref="CASE-MOCK-1",
        document_category="PAN",
        payload_sha256=make_payload_sha256(b"mock"),
        max_retries=1,
        consent_confirmed=True,
    )
    ok = reg.verify(req)
    assert ok.status == ProviderVerificationStatus.VERIFIED_BY_AUTHORIZED_PROVIDER
    assert flaky.calls == 2

    always_timeout = _FlakyMockProvider(fail_times=5)
    reg.register(always_timeout)
    down = reg.verify(req)
    assert down.status == ProviderVerificationStatus.VERIFICATION_UNAVAILABLE
    assert down.authoritative_verification is False
    assert always_timeout.calls == 2


# ---------------------------------------------------------------------------
# Area 5 — Biometric PAD contract, scenario matrix, FAR/FRR/FTE/FTA & audit
# ---------------------------------------------------------------------------
def test_area5_pad_adapter_fails_closed_and_protects_biometric_audit():
    assert len(PAD_TEST_SCENARIO_MATRIX) == 8
    no_consent = default_pad_adapter.assess_liveness(b"x" * 128, consent_confirmed=False)
    assert no_consent.status == "MANUAL_REVIEW_REQUIRED"
    assert no_consent.liveness_verified is False
    assert no_consent.iso_30107_3_certified is False

    tiny = default_pad_adapter.assess_liveness(b"x" * 10, consent_confirmed=True)
    assert tiny.status == "INVALID_INPUT"

    res = default_pad_adapter.assess_liveness(b"x" * 128, consent_confirmed=True)
    assert res.status == "NOT_IMPLEMENTED"
    assert res.liveness_verified is False
    assert res.iso_30107_3_certified is False
    assert res.manual_review_required is True

    audit = build_biometric_audit_metadata(
        case_ref="CASE-BIO-1",
        capture_bytes=b"SECRET_IMAGE_BYTES" * 10,
        pad_result=res,
        consent_confirmed=True,
    )
    assert audit["biometric_data_logged"] is False
    assert "SECRET_IMAGE_BYTES" not in str(audit)

    rates = evaluate_biometric_and_pad_rates(
        enrollment_attempts=10,
        enrollment_failures=1,
        acquisition_attempts=20,
        acquisition_failures=2,
        labeled_similarity_pairs=[(85.0, True), (80.0, True), (30.0, False), (40.0, False)],
    )
    assert rates["fte_rate"] == 0.1
    assert rates["fta_rate"] == 0.1
    assert rates["threshold_metrics"] is not None
    assert rates["iso_30107_3_certified"] is False


# ---------------------------------------------------------------------------
# Area 7 — Production Nginx & PostgreSQL template safety
# ---------------------------------------------------------------------------
def test_area7_nginx_and_postgres_templates_are_safe():
    nginx_txt = (ROOT_DIR / "infra" / "nginx" / "sentinel.conf.example").read_text(encoding="utf-8")
    assert "TLSv1.2 TLSv1.3" in nginx_txt
    assert "client_max_body_size 15m;" in nginx_txt
    assert "Strict-Transport-Security" in nginx_txt
    assert "BEGIN PRIVATE KEY" not in nginx_txt

    pg_sql = (ROOT_DIR / "infra" / "postgres" / "verify_pg_compatibility.sql").read_text(encoding="utf-8")
    upper = pg_sql.upper()
    for forbidden in ("DROP ", "DELETE ", "TRUNCATE ", "ALTER ", "UPDATE ", "INSERT "):
        assert forbidden not in upper

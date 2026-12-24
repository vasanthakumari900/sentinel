from datetime import datetime, timedelta, timezone
import hashlib
import io
import json
import os

import cv2
import numpy as np
import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa
from cryptography.x509.oid import NameOID
from pypdf import PdfWriter

from app.core.config import settings
from app.services.ai.document_preprocessor import DocumentPreprocessor
from app.services.ai.face_service import FaceService
from app.services.ai.integration_interfaces import (
    ONNXSyntheticMediaAdapter,
    StandardPKIPassiveAuthVerifier,
)
from app.services.ai.ocr_service import OCRService
from app.services.security.file_validator import FileValidationError, _validate_pdf_container
from app.services.storage.storage_service import StorageService


def _generate_csca_and_ds(
    *,
    ds_days_before: int = 1,
    ds_days_after: int = 30,
    csca_is_ca: bool = True,
    use_ec: bool = False,
):
    now = datetime.now(timezone.utc)
    if use_ec:
        csca_key = ec.generate_private_key(ec.SECP256R1())
        ds_key = ec.generate_private_key(ec.SECP256R1())
    else:
        csca_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        ds_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    csca_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Synthetic Test CSCA")])
    csca_cert = (
        x509.CertificateBuilder()
        .subject_name(csca_name)
        .issuer_name(csca_name)
        .public_key(csca_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=5))
        .not_valid_after(now + timedelta(days=365))
        .add_extension(x509.BasicConstraints(ca=csca_is_ca, path_length=None), critical=True)
        .sign(csca_key, hashes.SHA256())
    )

    ds_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Synthetic Test DS")])
    ds_cert = (
        x509.CertificateBuilder()
        .subject_name(ds_name)
        .issuer_name(csca_name)
        .public_key(ds_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=ds_days_before))
        .not_valid_after(now + timedelta(days=ds_days_after))
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .sign(csca_key, hashes.SHA256())
    )

    csca_pem = csca_cert.public_bytes(serialization.Encoding.PEM)
    ds_pem = ds_cert.public_bytes(serialization.Encoding.PEM)
    return csca_pem, ds_pem, ds_key


def _build_signed_sod(ds_pem: bytes, ds_key, dg_bytes_map: dict, alg_name: str = "SHA-256"):
    hash_fn = {"SHA-256": hashlib.sha256, "SHA-384": hashlib.sha384, "SHA-512": hashlib.sha512}[alg_name]
    alg_obj = {"SHA-256": hashes.SHA256(), "SHA-384": hashes.SHA384(), "SHA-512": hashes.SHA512()}[alg_name]
    dg_hashes_bytes = {k: hash_fn(v).digest() for k, v in dg_bytes_map.items()}
    dg_hashes_hex = {k: v.hex() for k, v in dg_hashes_bytes.items()}
    canonical = json.dumps(
        {"hash_algorithm": alg_name, "dg_hashes": dg_hashes_hex},
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    if isinstance(ds_key, rsa.RSAPrivateKey):
        sig = ds_key.sign(canonical, padding.PKCS1v15(), alg_obj)
    else:
        sig = ds_key.sign(canonical, ec.ECDSA(alg_obj))
    envelope = {
        "hash_algorithm": alg_name,
        "dg_hashes": dg_hashes_hex,
        "ds_cert_pem": ds_pem.decode("utf-8"),
        "signature_hex": sig.hex(),
    }
    return json.dumps(envelope).encode("utf-8"), dg_hashes_bytes


def test_preprocessor_quality_metrics_detect_resolution_glare_and_darkness():
    # Crisp mid-tone textured document >= 400px with high contrast and no glare
    good = np.full((500, 700, 3), 195, dtype=np.uint8)
    cv2.rectangle(good, (40, 40), (660, 460), (90, 90, 90), 8)
    cv2.rectangle(good, (60, 60), (240, 240), (110, 110, 110), -1)
    cv2.putText(good, "SENTINEL QUALITY", (60, 360), cv2.FONT_HERSHEY_SIMPLEX, 1.8, (85, 85, 85), 4)
    q_good = DocumentPreprocessor.analyze_quality(good)
    assert q_good["quality_status"] == "GOOD"
    assert q_good["resolution"] == {"width": 700, "height": 500}
    assert q_good["low_resolution"] is False
    assert q_good["has_glare_risk"] is False
    assert q_good["is_underexposed"] is False

    # Low resolution image with strong contrast and sharp edges
    small = cv2.resize(good, (280, 200), interpolation=cv2.INTER_AREA)
    q_small = DocumentPreprocessor.analyze_quality(small)
    assert q_small["low_resolution"] is True
    assert q_small["quality_status"] == "LOW_RESOLUTION"

    # Overexposed glare image (high-contrast text avoids LOW_CONTRAST)
    glare = np.full((500, 700, 3), 252, dtype=np.uint8)
    cv2.putText(glare, "GLARE TEST", (80, 250), cv2.FONT_HERSHEY_SIMPLEX, 2.2, (0, 0, 0), 8)
    cv2.rectangle(glare, (20, 20), (140, 140), (0, 0, 0), -1)
    q_glare = DocumentPreprocessor.analyze_quality(glare)
    assert q_glare["has_glare_risk"] is True
    assert q_glare["quality_status"] == "OVEREXPOSED_GLARE"

    # Underexposed dark image with crisp white shapes (contrast >= 20, mean brightness < 45)
    dark = np.full((500, 700, 3), 10, dtype=np.uint8)
    cv2.putText(dark, "DARK TEST", (80, 250), cv2.FONT_HERSHEY_SIMPLEX, 2.2, (240, 240, 240), 6)
    cv2.rectangle(dark, (20, 20), (140, 140), (200, 200, 200), -1)
    q_dark = DocumentPreprocessor.analyze_quality(dark)
    assert q_dark["is_underexposed"] is True
    assert q_dark["quality_status"] == "UNDEREXPOSED"


def test_ocr_extract_text_available_reflects_runtime_readiness(monkeypatch):
    svc = OCRService()
    monkeypatch.setattr(svc, "get_runtime_status", lambda: {"image_ocr_ready": False})
    monkeypatch.setattr(svc, "_run_easyocr", lambda *args, **kwargs: None)
    monkeypatch.setattr(svc, "_run_tesseract", lambda *args, **kwargs: None)
    blank = np.full((120, 300, 3), 255, dtype=np.uint8)
    out = svc.extract_text(blank)
    assert out["extracted_text"] == ""
    assert out["available"] is False


def test_face_crop_quality_and_far_frr_calibration():
    assert FaceService.assess_face_crop_quality(np.array([], dtype=np.uint8))["quality_acceptable"] is False

    tiny = np.full((32, 32, 3), 128, dtype=np.uint8)
    q_tiny = FaceService.assess_face_crop_quality(tiny)
    assert "LOW_RESOLUTION_FACE" in q_tiny["issues"]
    assert q_tiny["quality_acceptable"] is False

    dark_face = np.full((80, 80, 3), 15, dtype=np.uint8)
    cv2.rectangle(dark_face, (10, 10), (70, 70), (75, 75, 75), 2)
    q_dark = FaceService.assess_face_crop_quality(dark_face)
    assert "UNDEREXPOSED_FACE" in q_dark["issues"]

    labeled = [(88.0, True), (82.0, True), (76.0, True), (45.0, False), (52.0, False), (61.0, False)]
    metrics = FaceService.evaluate_threshold_metrics(labeled, thresholds=[50.0, 70.0, 80.0])
    assert metrics["genuine_count"] == 3
    assert metrics["impostor_count"] == 3
    assert metrics["calibrated_production_model"] is False
    row_70 = next(r for r in metrics["curve"] if r["threshold"] == 70.0)
    assert row_70["far"] == 0.0
    assert row_70["frr"] == 0.0
    assert row_70["tar"] == 1.0

    with pytest.raises(ValueError):
        FaceService.evaluate_threshold_metrics([(90.0, True)])


def test_evaluate_threshold_metrics_rejects_empty_thresholds_under_optimized_python():
    """Empty explicit threshold grids must fail with ValueError even under `python -O`."""
    import subprocess
    import sys

    labeled = [(90.0, True), (20.0, False)]
    with pytest.raises(ValueError, match="thresholds must contain at least one value"):
        FaceService.evaluate_threshold_metrics(labeled, thresholds=[])

    env = dict(
        os.environ,
        ENVIRONMENT="test",
        PYTHONPATH=os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")),
    )
    code = (
        "from app.services.ai.face_service import FaceService\n"
        "try:\n"
        "    FaceService.evaluate_threshold_metrics([(90.0, True), (20.0, False)], thresholds=[])\n"
        "except ValueError as exc:\n"
        "    assert 'thresholds must contain at least one value' in str(exc)\n"
        "else:\n"
        "    raise SystemExit('expected ValueError for empty thresholds')\n"
    )
    proc = subprocess.run(
        [sys.executable, "-O", "-c", code],
        capture_output=True,
        text=True,
        env=env,
        timeout=60,
    )
    assert proc.returncode == 0, proc.stderr


def test_onnx_adapter_fails_closed_for_missing_unpinned_and_tampered(tmp_path):
    missing = ONNXSyntheticMediaAdapter(str(tmp_path / "missing.onnx"))
    res_missing = missing.infer(b"img")
    assert res_missing["status"] == "MODEL_MISSING"
    assert res_missing["onnx_inference_executed"] is False
    assert res_missing["score"] is None

    model_file = tmp_path / "fake.onnx"
    model_file.write_bytes(b"placeholder-bytes")
    unpinned = ONNXSyntheticMediaAdapter(str(model_file))
    assert unpinned.infer(b"img")["status"] == "HASH_PIN_REQUIRED"

    tampered = ONNXSyntheticMediaAdapter(str(model_file), expected_sha256="0" * 64)
    assert tampered.infer(b"img")["status"] == "HASH_MISMATCH"

    good_sha = hashlib.sha256(b"placeholder-bytes").hexdigest()
    pinned = ONNXSyntheticMediaAdapter(str(model_file), expected_sha256=good_sha)
    out = pinned.infer(b"img")
    assert out["onnx_inference_executed"] is False
    assert out["status"] in ("RUNTIME_UNAVAILABLE", "MODEL_IO_CONTRACT_NOT_CONFIGURED")


def test_pki_passive_auth_verifier_validates_chain_and_fails_closed():
    unconfigured = StandardPKIPassiveAuthVerifier()
    assert unconfigured.verify_sod(b"{}", {})["status"] == "NOT_CONFIGURED"

    csca_pem, ds_pem, ds_key = _generate_csca_and_ds(use_ec=False)
    dg_map = {"DG1": b"P<INDTEST<<SYNTHETIC", "DG2": b"synthetic-portrait-placeholder"}
    sod_bytes, dg_hashes = _build_signed_sod(ds_pem, ds_key, dg_map, alg_name="SHA-256")

    verifier = StandardPKIPassiveAuthVerifier([csca_pem])
    ok = verifier.verify_sod(sod_bytes, dg_hashes)
    assert ok["verified"] is True
    assert ok["status"] == "VERIFIED"
    assert ok["checked_dgs"] == ["DG1", "DG2"]

    # ECDSA chain support
    ec_csca, ec_ds, ec_key = _generate_csca_and_ds(use_ec=True)
    ec_sod, ec_dgs = _build_signed_sod(ec_ds, ec_key, dg_map, alg_name="SHA-384")
    assert StandardPKIPassiveAuthVerifier([ec_csca]).verify_sod(ec_sod, ec_dgs)["verified"] is True

    # Tampered DG hash fails
    bad_dgs = dict(dg_hashes)
    bad_dgs["DG1"] = hashlib.sha256(b"TAMPERED").digest()
    assert verifier.verify_sod(sod_bytes, bad_dgs)["status"] == "DATA_GROUP_HASH_MISMATCH"

    # Untrusted root fails
    rogue_csca, rogue_ds, rogue_key = _generate_csca_and_ds()
    rogue_sod, rogue_dgs = _build_signed_sod(rogue_ds, rogue_key, dg_map)
    assert verifier.verify_sod(rogue_sod, rogue_dgs)["status"] == "UNTRUSTED_OR_INVALID_CHAIN"
    assert rogue_csca != csca_pem

    # Tampered signature fails
    env = json.loads(sod_bytes.decode("utf-8"))
    env["signature_hex"] = "00" * (len(env["signature_hex"]) // 2)
    assert verifier.verify_sod(json.dumps(env).encode("utf-8"), dg_hashes)["status"] == "INVALID_SOD_SIGNATURE"

    # Expired DS cert fails
    exp_csca, exp_ds, exp_key = _generate_csca_and_ds(ds_days_before=10, ds_days_after=-1)
    exp_sod, exp_dgs = _build_signed_sod(exp_ds, exp_key, dg_map)
    assert StandardPKIPassiveAuthVerifier([exp_csca]).verify_sod(exp_sod, exp_dgs)["status"] == "DS_CERT_EXPIRED_OR_NOT_YET_VALID"

    # Non-CA cert masquerading as CSCA fails
    nonca_csca, nonca_ds, nonca_key = _generate_csca_and_ds(csca_is_ca=False)
    nonca_sod, nonca_dgs = _build_signed_sod(nonca_ds, nonca_key, dg_map)
    assert StandardPKIPassiveAuthVerifier([nonca_csca]).verify_sod(nonca_sod, nonca_dgs)["status"] == "UNTRUSTED_OR_INVALID_CHAIN"


def test_pdf_validator_rejects_encrypted_pdf_and_page_aa():
    from pypdf.generic import DictionaryObject, NameObject

    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    writer.encrypt("TempPass123!")
    buf = io.BytesIO()
    writer.write(buf)
    with pytest.raises(FileValidationError, match="encrypted|password"):
        _validate_pdf_container(buf.getvalue())

    aa_writer = PdfWriter()
    page = aa_writer.add_blank_page(width=200, height=200)
    page[NameObject("/AA")] = DictionaryObject()
    aa_buf = io.BytesIO()
    aa_writer.write(aa_buf)
    with pytest.raises(FileValidationError, match="automatic action"):
        _validate_pdf_container(aa_buf.getvalue())


def test_storage_ensure_safe_path_blocks_traversal(tmp_path, monkeypatch):
    storage_dir = tmp_path / "evidence"
    derived_dir = tmp_path / "derived"
    reports_dir = tmp_path / "reports"
    outside_dir = tmp_path / "outside"
    for d in (storage_dir, derived_dir, reports_dir, outside_dir):
        d.mkdir()
    monkeypatch.setattr(settings, "STORAGE_DIR", str(storage_dir))
    monkeypatch.setattr(settings, "DERIVED_DIR", str(derived_dir))
    monkeypatch.setattr(settings, "REPORTS_DIR", str(reports_dir))

    with pytest.raises(ValueError):
        StorageService._ensure_safe_path(os.path.join(str(storage_dir), "..", "outside", "secret.txt"))


def test_storage_ensure_safe_path_blocks_symlinks(tmp_path, monkeypatch):
    storage_dir = tmp_path / "evidence"
    derived_dir = tmp_path / "derived"
    reports_dir = tmp_path / "reports"
    outside_dir = tmp_path / "outside"
    for d in (storage_dir, derived_dir, reports_dir, outside_dir):
        d.mkdir()
    monkeypatch.setattr(settings, "STORAGE_DIR", str(storage_dir))
    monkeypatch.setattr(settings, "DERIVED_DIR", str(derived_dir))
    monkeypatch.setattr(settings, "REPORTS_DIR", str(reports_dir))

    outside_file = outside_dir / "secret.txt"
    outside_file.write_text("do-not-read", encoding="utf-8")
    link_path = storage_dir / "escape.enc"
    try:
        os.symlink(str(outside_file), str(link_path))
    except (OSError, NotImplementedError):
        pytest.skip("OS policy does not allow creating symlinks without elevated privileges.")
    with pytest.raises(ValueError):
        StorageService._ensure_safe_path(str(link_path))

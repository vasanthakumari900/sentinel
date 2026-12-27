"""Fail-closed loader for operator-provisioned ICAO CSCA trust material (Phase D.4).

- Never bundles, downloads, or fabricates certificates.
- Never trusts self-signed or uploaded certificates automatically.
- Uses strict symlink-free regular-file checks and byte caps from `path_safety`.
- Never exposes filesystem paths, certificate contents, or secret values in API responses.
"""
import os
from typing import Any, Dict, List, Optional, Tuple

from app.core.config import settings
from app.services.security.icao_passive_auth import (
    ICAOPassiveAuthVerifier,
    MAX_CRL_BYTES,
    MAX_MASTER_LIST_BYTES,
)
from app.services.security.path_safety import (
    UnsafePathError,
    open_regular_file_no_follow,
    validate_no_symlink_path,
)

MAX_CERT_FILE_BYTES = 256 * 1024
STATUS_CSCA_NOT_CONFIGURED = "CSCA_NOT_CONFIGURED"
STATUS_CSCA_LOAD_ERROR = "CSCA_LOAD_ERROR"


def _read_bounded_regular(filepath: str, max_bytes: int) -> bytes:
    clean = validate_no_symlink_path(filepath, expect_dir=False)
    size = os.path.getsize(clean)
    if size <= 0 or size > max_bytes:
        raise ValueError("Trust artifact file size out of safe bounds.")
    fh, _ = open_regular_file_no_follow(clean, mode="rb")
    with fh:
        data = fh.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise ValueError("Trust artifact exceeded byte limit while reading.")
    return data


def _load_crls_from_dir(crl_dir: Optional[str]) -> List[bytes]:
    if not crl_dir:
        return []
    clean_dir = validate_no_symlink_path(crl_dir, expect_dir=True)
    out: List[bytes] = []
    for entry in sorted(os.listdir(clean_dir)):
        if not entry.lower().endswith((".crl", ".der", ".pem")):
            continue
        full = os.path.join(clean_dir, entry)
        out.append(_read_bounded_regular(full, MAX_CRL_BYTES))
    return out


def load_configured_icao_verifier() -> Tuple[Optional[ICAOPassiveAuthVerifier], str, str]:
    """Loads an `ICAOPassiveAuthVerifier` strictly from operator-configured trust settings.

    Returns `(verifier_or_none, status_code, safe_message)`.
    """
    csca_dir = settings.ICAO_CSCA_DIR
    ml_path = settings.ICAO_MASTER_LIST_PATH
    mlsc_path = settings.ICAO_MLSC_ANCHOR_PATH

    if not csca_dir and not (ml_path and mlsc_path):
        return (
            None,
            STATUS_CSCA_NOT_CONFIGURED,
            "No operator-provisioned ICAO CSCA trust bundle is configured.",
        )

    try:
        crls = _load_crls_from_dir(settings.ICAO_CRL_DIR)
        if ml_path and mlsc_path:
            ml_bytes = _read_bounded_regular(ml_path, MAX_MASTER_LIST_BYTES)
            anchor_bytes = _read_bounded_regular(mlsc_path, MAX_CERT_FILE_BYTES)
            verifier = ICAOPassiveAuthVerifier.from_master_list(
                ml_bytes,
                [anchor_bytes],
                crl_bytes_list=crls,
                revocation_required=bool(settings.ICAO_REVOCATION_REQUIRED),
            )
            return verifier, "CONFIGURED", "ICAO CSCA Master List loaded against pinned MLSC anchor."

        clean_csca_dir = validate_no_symlink_path(str(csca_dir), expect_dir=True)
        cert_blobs: List[bytes] = []
        for entry in sorted(os.listdir(clean_csca_dir)):
            if not entry.lower().endswith((".pem", ".crt", ".cer", ".der")):
                continue
            full = os.path.join(clean_csca_dir, entry)
            cert_blobs.append(_read_bounded_regular(full, MAX_CERT_FILE_BYTES))
        if not cert_blobs:
            return (
                None,
                STATUS_CSCA_NOT_CONFIGURED,
                "Configured ICAO CSCA trust store contains no certificate files.",
            )
        verifier = ICAOPassiveAuthVerifier(
            csca_cert_bytes=cert_blobs,
            crl_bytes_list=crls,
            revocation_required=bool(settings.ICAO_REVOCATION_REQUIRED),
        )
        return verifier, "CONFIGURED", "ICAO CSCA certificate trust store loaded."
    except (UnsafePathError, OSError, ValueError) as exc:
        return (
            None,
            STATUS_CSCA_LOAD_ERROR,
            f"Failed to load configured ICAO CSCA trust bundle ({type(exc).__name__}); failing closed.",
        )


def _onnx_capability_status() -> Tuple[str, str]:
    deepfake_path = settings.ONNX_DEEPFAKE_MODEL_PATH
    deepfake_pin = settings.ONNX_DEEPFAKE_EXPECTED_SHA256
    bio_path = settings.BIOMETRIC_ONNX_MODEL_PATH
    bio_pin = settings.BIOMETRIC_ONNX_EXPECTED_SHA256

    if not deepfake_path and not bio_path:
        return "NOT_CONFIGURED", "No licensed ONNX model weights or SHA-256 pins are configured."

    any_ok = False
    for path, pin in ((deepfake_path, deepfake_pin), (bio_path, bio_pin)):
        if not path:
            continue
        if not pin:
            return "ERROR", "ONNX model path is configured without a required 64-character SHA-256 pin."
        try:
            validate_no_symlink_path(path, expect_dir=False)
            any_ok = True
        except UnsafePathError:
            return "ERROR", "Configured ONNX model path failed symlink/regular-file validation."
    return (
        ("CONFIGURED", "Pinned ONNX model path(s) validated (provider remains fail-closed until wired).")
        if any_ok
        else ("NOT_CONFIGURED", "No licensed ONNX model weights configured.")
    )


def get_capability_readiness_report() -> Dict[str, Any]:
    """Returns read-only capability disclosures without exposing paths, keys, or secrets."""
    verifier, csca_status, csca_note = load_configured_icao_verifier()
    csca_state = (
        "CONFIGURED"
        if verifier is not None
        else ("ERROR" if csca_status == STATUS_CSCA_LOAD_ERROR else "NOT_CONFIGURED")
    )
    onnx_state, onnx_note = _onnx_capability_status()
    return {
        "capabilities": [
            {
                "id": "icao_csca_certificates",
                "label": "ICAO CSCA Certificates",
                "status": csca_state,
                "detail": csca_note,
            },
            {
                "id": "icao_ef_sod_verification",
                "label": "ICAO EF.SOD Passive Authentication",
                "status": "CONFIGURED" if verifier is not None else "NOT_CONFIGURED",
                "detail": (
                    "Verifier wired into screening pipeline and backed by operator CSCA trust store."
                    if verifier is not None
                    else "Verifier wired fail-closed; requires operator CSCA trust bundle and uploaded EF.SOD chip object."
                ),
            },
            {
                "id": "signed_qr_verification_keys",
                "label": "Signed QR Verification Keys",
                "status": "NOT_SUPPORTED",
                "detail": "Offline UIDAI Secure QR signature verification keys are not provisioned or supported in this build.",
            },
            {
                "id": "onnx_model_weights",
                "label": "ONNX Deepfake / Biometric Weights",
                "status": onnx_state,
                "detail": onnx_note,
            },
            {
                "id": "government_issuer_integrations",
                "label": "Government / Issuer Registry Integrations",
                "status": "NOT_AVAILABLE",
                "detail": "No live government or authoritative issuer verification API is integrated.",
            },
            {
                "id": "liveness_pad_capability",
                "label": "Liveness / Presentation-Attack Detection (PAD)",
                "status": "NOT_AVAILABLE",
                "detail": "Hardware or ISO-certified liveness/PAD detection is not implemented.",
            },
        ],
        "disclaimer": (
            "Capability readiness statuses disclose environment configuration only; "
            "they are not authentication claims for any individual case."
        ),
    }

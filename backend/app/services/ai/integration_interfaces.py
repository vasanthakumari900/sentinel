"""Integration contracts for postponed external verification capabilities.

These interfaces deliberately fail closed and return explicit NOT_IMPLEMENTED
responses with documented prerequisites rather than simulating accuracy scores,
cryptographic verification, or blockchain transactions.
"""
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import hmac
import importlib.util
import json
import os
from typing import Any, Dict, List, Optional, Protocol

from cryptography import x509
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa

from app.services.security.path_safety import (
    UnsafePathError,
    open_regular_file_no_follow,
    validate_no_symlink_path,
)


@dataclass(frozen=True)
class CapabilityStatus:
    capability: str
    status: str
    implemented: bool
    reason: str
    prerequisites: List[str]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "capability": self.capability,
            "status": self.status,
            "implemented": self.implemented,
            "reason": self.reason,
            "prerequisites": list(self.prerequisites),
        }


class SyntheticMediaONNXProvider(Protocol):
    """Contract for a licensed, evaluated ONNX deepfake/synthetic-media classifier."""

    def infer(self, image_bytes: bytes) -> Dict[str, Any]: ...


class CalibratedBiometricProvider(Protocol):
    """Contract for a calibrated biometric face embedding & FAR/FRR matcher."""

    def compare(self, doc_face_bytes: bytes, selfie_bytes: bytes) -> Dict[str, Any]: ...


class IssuerPKIPassiveAuthProvider(Protocol):
    """Contract for ICAO Doc 9303 Passive Authentication using official CSCA trust lists."""

    def verify_sod(self, sod_bytes: bytes, dg_hashes: Dict[str, bytes]) -> Dict[str, Any]: ...


class ExternalBlockchainAnchorProvider(Protocol):
    """Contract for anchoring SHA-256 evidence digests to an external blockchain network."""

    async def anchor_digest(self, sha256_hex: str, metadata: Dict[str, str]) -> Dict[str, Any]: ...


POSTPONED_CAPABILITIES: List[CapabilityStatus] = [
    CapabilityStatus(
        capability="onnx_synthetic_media_inference",
        status="NOT_IMPLEMENTED",
        implemented=False,
        reason="No licensed, benchmark-evaluated ONNX synthetic-media model weights are bundled.",
        prerequisites=[
            "Licensed ONNX model artifact with documented provenance",
            "Authorized synthetic/authentic evaluation dataset and threshold calibration",
            "Runtime integrity check (SHA-256 pinning) on model weights",
        ],
    ),
    CapabilityStatus(
        capability="calibrated_biometric_verification",
        status="NOT_IMPLEMENTED",
        implemented=False,
        reason="Existing HOG similarity is an uncalibrated heuristic; calibrated face embeddings are absent.",
        prerequisites=[
            "Licensed face-recognition embedding model",
            "Authorized evaluation set with demographic bias & FAR/FRR reporting",
            "Documented biometric consent and retention governance",
        ],
    ),
    CapabilityStatus(
        capability="issuer_pki_passive_auth",
        status="NOT_IMPLEMENTED",
        implemented=False,
        reason="No CSCA master list / X.509 issuer trust store or eMRTD chip SOD reader is configured.",
        prerequisites=[
            "Official CSCA/DS certificate trust store and CRL/OCSP refresh pipeline",
            "CMS/PKCS#7 SOD signature and data-group hash verification module",
            "Valid test vectors from authorized specimen eMRTDs",
        ],
    ),
    CapabilityStatus(
        capability="external_blockchain_anchoring",
        status="NOT_IMPLEMENTED",
        implemented=False,
        reason="Internal DB SHA-256 / HMAC-SHA256 hash chain only; no external tx broadcasting implemented.",
        prerequisites=[
            "Approved external network RPC endpoint and funded signing key in HSM/secret manager",
            "Smart contract deployment audit and transaction confirmation polling",
            "Retry, failure alerting, and independent block-explorer verification",
        ],
    ),
]


def get_postponed_capabilities_report() -> List[Dict[str, Any]]:
    """Return structured honest status entries for all unimplemented advanced capabilities."""
    return [cap.to_dict() for cap in POSTPONED_CAPABILITIES]


def get_configured_icao_verifier(
    *,
    verification_time: Optional[datetime] = None,
) -> Optional[IssuerPKIPassiveAuthProvider]:
    """
    Returns an `ICAOPassiveAuthVerifier` strictly when official local Master List and
    pinned MLSC anchor paths are configured; returns None (fail-closed) otherwise.
    """
    from app.core.config import settings
    from app.services.security.icao_passive_auth import ICAOPassiveAuthVerifier

    return ICAOPassiveAuthVerifier.from_configured_settings(
        master_list_path=settings.ICAO_MASTER_LIST_PATH,
        mlsc_anchor_path=settings.ICAO_MLSC_ANCHOR_PATH,
        crl_dir=settings.ICAO_CRL_DIR,
        revocation_required=settings.ICAO_REVOCATION_REQUIRED,
        verification_time=verification_time,
    )


def _verify_cert_signature_by_issuer(
    subject_cert: x509.Certificate,
    issuer_cert: x509.Certificate,
) -> None:
    """Cryptographically verifies subject_cert signature using issuer_cert's public key."""
    pub = issuer_cert.public_key()
    sig_hash = subject_cert.signature_hash_algorithm
    if isinstance(pub, rsa.RSAPublicKey):
        if sig_hash is None:
            raise InvalidSignature("RSA certificate signature missing hash algorithm.")
        pub.verify(subject_cert.signature, subject_cert.tbs_certificate_bytes, padding.PKCS1v15(), sig_hash)
        return
    if isinstance(pub, ec.EllipticCurvePublicKey):
        if sig_hash is None:
            raise InvalidSignature("ECDSA certificate signature missing hash algorithm.")
        pub.verify(subject_cert.signature, subject_cert.tbs_certificate_bytes, ec.ECDSA(sig_hash))
        return
    raise InvalidSignature(f"Unsupported issuer public key type: {type(pub).__name__}.")


def _verify_payload_signature(
    pub_key: Any,
    signature: bytes,
    payload: bytes,
    hash_alg: hashes.HashAlgorithm,
) -> None:
    if isinstance(pub_key, rsa.RSAPublicKey):
        pub_key.verify(signature, payload, padding.PKCS1v15(), hash_alg)
        return
    if isinstance(pub_key, ec.EllipticCurvePublicKey):
        pub_key.verify(signature, payload, ec.ECDSA(hash_alg))
        return
    raise InvalidSignature(f"Unsupported Document Signer key type: {type(pub_key).__name__}.")


_HASH_ALGORITHMS = {
    "SHA-256": (hashlib.sha256, hashes.SHA256()),
    "SHA-384": (hashlib.sha384, hashes.SHA384()),
    "SHA-512": (hashlib.sha512, hashes.SHA512()),
}


class ONNXSyntheticMediaAdapter:
    """
    Fail-closed ONNX synthetic-media adapter with SHA-256 model weight pinning.

    Never fabricates inference scores when onnxruntime, weights, or matching
    pinned SHA-256 hashes are absent.
    """

    def __init__(self, model_path: Optional[str] = None, expected_sha256: Optional[str] = None) -> None:
        self.model_path = model_path
        self.expected_sha256 = expected_sha256.strip().lower() if expected_sha256 else None

    def get_readiness(self) -> Dict[str, Any]:
        ort_installed = importlib.util.find_spec("onnxruntime") is not None
        if not self.model_path or not str(self.model_path).strip():
            return {
                "ready": False,
                "status": "MODEL_MISSING",
                "onnxruntime_installed": ort_installed,
                "model_hash_verified": False,
                "reason": "No ONNX synthetic-media model artifact is configured or present on disk.",
            }
        try:
            safe_model_path = validate_no_symlink_path(self.model_path, expect_dir=False)
        except UnsafePathError as exc:
            return {
                "ready": False,
                "status": "MODEL_MISSING",
                "onnxruntime_installed": ort_installed,
                "model_hash_verified": False,
                "reason": f"Configured ONNX model path rejected: {exc}",
            }
        if not self.expected_sha256:
            return {
                "ready": False,
                "status": "HASH_PIN_REQUIRED",
                "onnxruntime_installed": ort_installed,
                "model_hash_verified": False,
                "reason": "Refusing to load unpinned ONNX weights; configure expected SHA-256 digest.",
            }
        digest = hashlib.sha256()
        try:
            fh, _ = open_regular_file_no_follow(safe_model_path, mode="rb")
            with fh:
                for chunk in iter(lambda: fh.read(1024 * 1024), b""):
                    digest.update(chunk)
        except UnsafePathError as exc:
            return {
                "ready": False,
                "status": "MODEL_MISSING",
                "onnxruntime_installed": ort_installed,
                "model_hash_verified": False,
                "reason": f"Configured ONNX model path rejected: {exc}",
            }
        actual = digest.hexdigest()
        if not hmac.compare_digest(actual, self.expected_sha256):
            return {
                "ready": False,
                "status": "HASH_MISMATCH",
                "onnxruntime_installed": ort_installed,
                "model_hash_verified": False,
                "reason": "ONNX model SHA-256 digest does not match pinned value; refusing execution.",
            }
        if not ort_installed:
            return {
                "ready": False,
                "status": "RUNTIME_UNAVAILABLE",
                "onnxruntime_installed": False,
                "model_hash_verified": True,
                "reason": "onnxruntime package is not installed in this environment.",
            }
        return {
            "ready": True,
            "status": "READY",
            "onnxruntime_installed": True,
            "model_hash_verified": True,
            "reason": "Pinned ONNX artifact verified and onnxruntime available.",
        }

    def infer(self, image_bytes: bytes) -> Dict[str, Any]:
        readiness = self.get_readiness()
        if not readiness["ready"]:
            return {
                "status": readiness["status"],
                "onnx_inference_executed": False,
                "calibrated_probability": False,
                "score": None,
                "reason": readiness["reason"],
            }
        return {
            "status": "MODEL_IO_CONTRACT_NOT_CONFIGURED",
            "onnx_inference_executed": False,
            "calibrated_probability": False,
            "score": None,
            "reason": (
                "Verified ONNX model and runtime detected, but model-specific preprocessing/output "
                "head calibration must be wired for the chosen licensed artifact."
            ),
        }


class StandardPKIPassiveAuthVerifier:
    """
    Fail-closed X.509 certificate-chain and signed manifest data-group hash verifier
    for ICAO Doc 9303 Passive Authentication integration.

    Accepts an explicitly configured CSCA root trust store (PEM certificates) and
    validates a JSON-encoded signed manifest (`sod_bytes`) carrying:
      - `hash_algorithm`: SHA-256 | SHA-384 | SHA-512
      - `dg_hashes`: mapping of data-group IDs (e.g. "DG1", "DG2") to hex digests
      - `ds_cert_pem`: Document Signer X.509 certificate (PEM)
      - `signature_hex`: RSA PKCS1v15 or ECDSA signature over canonical manifest JSON

    Note: Does NOT parse raw binary eMRTD ASN.1/CMS `EF.SOD` files or bundle official
    government CSCA Master Lists; fails closed with `NOT_CONFIGURED` when no trust store
    is supplied. Never claims issuer authenticity without a matching trusted CSCA signature.
    """

    def __init__(self, csca_cert_pems: Optional[List[bytes]] = None) -> None:
        self._csca_certs: List[x509.Certificate] = []
        for pem in csca_cert_pems or []:
            cert = x509.load_pem_x509_certificate(pem)
            self._csca_certs.append(cert)

    def verify_sod(
        self,
        sod_bytes: bytes,
        dg_hashes: Dict[str, bytes],
        *,
        verification_time: Optional[datetime] = None,
    ) -> Dict[str, Any]:
        if not self._csca_certs:
            return {
                "verified": False,
                "status": "NOT_CONFIGURED",
                "reason": "No CSCA trust store is configured. Passive Authentication cannot verify issuer authenticity.",
            }
        now = verification_time or datetime.now(timezone.utc)
        if now.tzinfo is None:
            now = now.replace(tzinfo=timezone.utc)

        try:
            envelope = json.loads(sod_bytes.decode("utf-8"))
            alg_name = str(envelope["hash_algorithm"]).upper()
            if alg_name not in _HASH_ALGORITHMS:
                return {"verified": False, "status": "UNSUPPORTED_HASH_ALGORITHM", "reason": f"Unsupported hash: {alg_name}"}
            ds_pem = envelope["ds_cert_pem"].encode("utf-8")
            manifest_dgs = envelope["dg_hashes"]
            signature = bytes.fromhex(envelope["signature_hex"])
            if not isinstance(manifest_dgs, dict) or not manifest_dgs:
                return {"verified": False, "status": "INVALID_SOD_MANIFEST", "reason": "SOD manifest contains no data-group hashes."}
        except Exception as exc:
            return {"verified": False, "status": "INVALID_SOD_FORMAT", "reason": f"Malformed SOD envelope: {type(exc).__name__}"}

        try:
            ds_cert = x509.load_pem_x509_certificate(ds_pem)
        except Exception as exc:
            return {"verified": False, "status": "INVALID_DS_CERT", "reason": f"Invalid Document Signer cert: {type(exc).__name__}"}

        if not (ds_cert.not_valid_before_utc <= now <= ds_cert.not_valid_after_utc):
            return {"verified": False, "status": "DS_CERT_EXPIRED_OR_NOT_YET_VALID", "reason": "Document Signer certificate is outside its validity window."}

        trusted_issuer: Optional[x509.Certificate] = None
        for csca in self._csca_certs:
            if not (csca.not_valid_before_utc <= now <= csca.not_valid_after_utc):
                continue
            try:
                bc = csca.extensions.get_extension_for_class(x509.BasicConstraints).value
                if not bc.ca:
                    continue
            except x509.ExtensionNotFound:
                continue
            if ds_cert.issuer != csca.subject:
                continue
            try:
                _verify_cert_signature_by_issuer(ds_cert, csca)
                trusted_issuer = csca
                break
            except InvalidSignature:
                continue

        if trusted_issuer is None:
            return {"verified": False, "status": "UNTRUSTED_OR_INVALID_CHAIN", "reason": "Document Signer certificate does not chain to any valid configured CSCA trust anchor."}

        _, hash_alg = _HASH_ALGORITHMS[alg_name]
        canonical_payload = json.dumps(
            {"hash_algorithm": alg_name, "dg_hashes": manifest_dgs},
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        try:
            _verify_payload_signature(ds_cert.public_key(), signature, canonical_payload, hash_alg)
        except InvalidSignature:
            return {"verified": False, "status": "INVALID_SOD_SIGNATURE", "reason": "SOD manifest signature verification failed against Document Signer public key."}

        mismatched: List[str] = []
        missing: List[str] = []
        for dg_id, expected_hex in manifest_dgs.items():
            if dg_id not in dg_hashes:
                missing.append(dg_id)
                continue
            actual_val = dg_hashes[dg_id]
            actual_hex = actual_val.hex() if isinstance(actual_val, (bytes, bytearray)) else str(actual_val)
            if not hmac.compare_digest(actual_hex.lower(), str(expected_hex).lower()):
                mismatched.append(dg_id)

        if missing or mismatched:
            return {
                "verified": False,
                "status": "DATA_GROUP_HASH_MISMATCH",
                "missing_dgs": sorted(missing),
                "mismatched_dgs": sorted(mismatched),
                "reason": "One or more data-group hashes are missing or do not match the signed SOD manifest.",
            }

        return {
            "verified": True,
            "status": "VERIFIED",
            "hash_algorithm": alg_name,
            "checked_dgs": sorted(manifest_dgs.keys()),
            "ds_subject": ds_cert.subject.rfc4514_string(),
            "csca_subject": trusted_issuer.subject.rfc4514_string(),
            "reason": "X.509 DS certificate chain, SOD signature, and data-group hashes verified against configured CSCA trust store.",
        }

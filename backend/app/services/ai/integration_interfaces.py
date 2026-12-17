"""Integration contracts for postponed external verification capabilities.

These interfaces deliberately fail closed and return explicit NOT_IMPLEMENTED
responses with documented prerequisites rather than simulating accuracy scores,
cryptographic verification, or blockchain transactions.
"""
from dataclasses import dataclass
from typing import Any, Dict, List, Protocol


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

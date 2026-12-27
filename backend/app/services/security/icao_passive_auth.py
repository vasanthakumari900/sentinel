"""ICAO Doc 9303 Passive Authentication verifier (CMS EF.SOD, CSCA, CRL & DG hashes).

Implements strict DER CMS `SignedData` parsing, `LDSSecurityObject` extraction
(OIDs `2.23.136.1.1.1` and `1.3.27.1.1.1`), `CscaMasterList` (`2.23.136.1.1.2`)
loading against an independently pinned trust anchor, CSCA link-certificate chain
validation, Document Signer certificate validation, RSA PKCS#1 v1.5 / RSA-PSS /
ECDSA signature verification over DER `SET OF Attribute`, CRL revocation checks,
constant-time Data Group hash verification, and `EF.DG1` <-> MRZ reconciliation.

Security guarantees:
- Fails closed on missing trust material, missing/expired CRLs (when required),
  weak/unsupported algorithms, malformed/indefinite-length DER, trailing bytes,
  oversized payloads, unsigned extra Data Groups, or any signature/hash mismatch.
- NEVER trusts certificates merely because they appear inside an uploaded `EF.SOD`
  or `CscaMasterList`.
- NEVER promotes MRZ check-digit validation to cryptographic verification.
- Optical-only documents without `EF.SOD` remain `EF_SOD_NOT_PRESENT` (`verified=False`).
- Does NOT bundle any fabricated certificates, official Master Lists, or CRLs.
"""
from collections import deque
from datetime import datetime, timezone
import hashlib
import hmac
import os
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

from asn1crypto import cms, core
from cryptography import x509
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa
from cryptography.x509.oid import ExtensionOID

from app.services.security.path_safety import (
    UnsafePathError,
    open_regular_file_no_follow,
    validate_no_symlink_path,
)

# Explicit Stage 4B verification statuses
STATUS_EF_SOD_NOT_PRESENT = "EF_SOD_NOT_PRESENT"
STATUS_NOT_APPLICABLE = "NOT_APPLICABLE"
STATUS_MALFORMED_EF_SOD = "MALFORMED_EF_SOD"
STATUS_UNSUPPORTED_ALGORITHM = "UNSUPPORTED_ALGORITHM"
STATUS_UNTRUSTED_CSCA = "UNTRUSTED_CSCA"
STATUS_INVALID_DS_CERTIFICATE = "INVALID_DS_CERTIFICATE"
STATUS_EXPIRED_DS_CERTIFICATE = "EXPIRED_DS_CERTIFICATE"
STATUS_INVALID_CMS_SIGNATURE = "INVALID_CMS_SIGNATURE"
STATUS_CERT_REVOKED = "CERT_REVOKED"
STATUS_REVOCATION_UNKNOWN = "REVOCATION_UNKNOWN"
STATUS_DATA_GROUP_MISSING = "DATA_GROUP_MISSING"
STATUS_DATA_GROUP_HASH_MISMATCH = "DATA_GROUP_HASH_MISMATCH"
STATUS_DG1_MRZ_MISMATCH = "DG1_MRZ_MISMATCH"
STATUS_VERIFIED = "PASSIVE_AUTHENTICATION_VERIFIED"

# Size & recursion bounds
MAX_EF_SOD_BYTES = 256 * 1024
MAX_MASTER_LIST_BYTES = 20 * 1024 * 1024
MAX_CRL_BYTES = 10 * 1024 * 1024
MAX_DG_BYTES = 20 * 1024 * 1024
MAX_DER_DEPTH = 32
MAX_CHAIN_DEPTH = 4
MIN_RSA_KEY_BITS = 2048

# ICAO OIDs
LDS_SECURITY_OBJECT_OIDS = frozenset({"2.23.136.1.1.1", "1.3.27.1.1.1"})
CSCA_MASTER_LIST_OID = "2.23.136.1.1.2"
CONTENT_TYPE_ATTR_OID = "1.2.840.113549.1.9.3"
MESSAGE_DIGEST_ATTR_OID = "1.2.840.113549.1.9.4"
RSA_ENCRYPTION_OID = "1.2.840.113549.1.1.1"
RSA_PSS_OID = "1.2.840.113549.1.1.10"
MGF1_OID = "1.2.840.113549.1.1.8"
EC_PUBLIC_KEY_OID = "1.2.840.10045.2.1"

# Strict SHA-2 allowlist (MD5, SHA-1, SHA-224, and unknown OIDs rejected)
_HASH_OIDS: Dict[str, Tuple[str, Any, Any, int]] = {
    "2.16.840.1.101.3.4.2.1": ("SHA-256", hashlib.sha256, hashes.SHA256, 32),
    "2.16.840.1.101.3.4.2.2": ("SHA-384", hashlib.sha384, hashes.SHA384, 48),
    "2.16.840.1.101.3.4.2.3": ("SHA-512", hashlib.sha512, hashes.SHA512, 64),
}

_HASH_NAMES_TO_OIDS: Dict[str, str] = {
    "sha256": "2.16.840.1.101.3.4.2.1",
    "sha-256": "2.16.840.1.101.3.4.2.1",
    "sha384": "2.16.840.1.101.3.4.2.2",
    "sha-384": "2.16.840.1.101.3.4.2.2",
    "sha512": "2.16.840.1.101.3.4.2.3",
    "sha-512": "2.16.840.1.101.3.4.2.3",
}

_RSA_PKCS1_SIG_OIDS: Dict[str, str] = {
    "1.2.840.113549.1.1.11": "2.16.840.1.101.3.4.2.1",  # sha256WithRSAEncryption
    "1.2.840.113549.1.1.12": "2.16.840.1.101.3.4.2.2",  # sha384WithRSAEncryption
    "1.2.840.113549.1.1.13": "2.16.840.1.101.3.4.2.3",  # sha512WithRSAEncryption
}

_ECDSA_SIG_OIDS: Dict[str, str] = {
    "1.2.840.10045.4.3.2": "2.16.840.1.101.3.4.2.1",  # ecdsa-with-SHA256
    "1.2.840.10045.4.3.3": "2.16.840.1.101.3.4.2.2",  # ecdsa-with-SHA384
    "1.2.840.10045.4.3.4": "2.16.840.1.101.3.4.2.3",  # ecdsa-with-SHA512
}

_APPROVED_EC_CURVES = frozenset(
    {
        "secp256r1",
        "secp384r1",
        "secp521r1",
        "brainpoolP256r1",
        "brainpoolP384r1",
        "brainpoolP512r1",
    }
)


# ---------------------------------------------------------------------------
# Strict ASN.1 DER structural classes (ICAO Doc 9303 Part 11 / 12)
# ---------------------------------------------------------------------------

class _DataGroupHash(core.Sequence):
    _fields = [
        ("data_group_number", core.Integer),
        ("data_group_hash_value", core.OctetString),
    ]


class _DataGroupHashes(core.SequenceOf):
    _child_spec = _DataGroupHash


class _AlgorithmIdentifier(core.Sequence):
    _fields = [
        ("algorithm", core.ObjectIdentifier),
        ("parameters", core.Any, {"optional": True}),
    ]


class _LDSVersionInfo(core.Sequence):
    _fields = [
        ("lds_version", core.PrintableString),
        ("unicode_version", core.PrintableString),
    ]


class _LDSSecurityObject(core.Sequence):
    _fields = [
        ("version", core.Integer),
        ("hash_algorithm", _AlgorithmIdentifier),
        ("data_group_hash_values", _DataGroupHashes),
        ("lds_version_info", _LDSVersionInfo, {"optional": True}),
    ]


class _CertList(core.SetOf):
    _child_spec = core.Any


class _CscaMasterList(core.Sequence):
    _fields = [
        ("version", core.Integer),
        ("cert_list", _CertList),
    ]


class _RSASSAPSSParams(core.Sequence):
    _fields = [
        ("hash_algorithm", _AlgorithmIdentifier, {"explicit": 0, "optional": True}),
        ("mask_gen_algorithm", _AlgorithmIdentifier, {"explicit": 1, "optional": True}),
        ("salt_length", core.Integer, {"explicit": 2, "optional": True}),
        ("trailer_field", core.Integer, {"explicit": 3, "optional": True}),
    ]


# ---------------------------------------------------------------------------
# Strict DER framing validator (rejects BER indefinite lengths & trailing bytes)
# ---------------------------------------------------------------------------

def _parse_der_tlv(data: bytes, offset: int, limit: int) -> Tuple[int, int, int, int]:
    """Parses one strict DER TLV header returning (first_tag_byte, header_end, value_end, tag_num)."""
    if offset >= limit:
        raise ValueError("Truncated DER tag.")
    first = data[offset]
    tag_num = first & 0x1F
    pos = offset + 1
    if tag_num == 0x1F:
        tag_num = 0
        count = 0
        while True:
            if pos >= limit:
                raise ValueError("Truncated high-tag-number DER tag.")
            b = data[pos]
            pos += 1
            count += 1
            if count == 1 and b == 0x80:
                raise ValueError("Non-minimal high-tag-number DER encoding.")
            tag_num = (tag_num << 7) | (b & 0x7F)
            if count > 4:
                raise ValueError("DER tag number exceeds supported width.")
            if not (b & 0x80):
                break
        if tag_num < 31:
            raise ValueError("High-tag-number form used for tag < 31.")

    if pos >= limit:
        raise ValueError("Truncated DER length byte.")
    length_byte = data[pos]
    pos += 1
    if length_byte == 0x80:
        raise ValueError("Indefinite-length BER encoding is not permitted; strict DER required.")
    if length_byte < 0x80:
        length = length_byte
    else:
        num_octets = length_byte & 0x7F
        if num_octets == 0 or num_octets > 4:
            raise ValueError("Unsupported DER length octet count.")
        if pos + num_octets > limit:
            raise ValueError("Truncated DER long-form length.")
        len_bytes = data[pos:pos + num_octets]
        if len_bytes[0] == 0x00:
            raise ValueError("Non-minimal DER long-form length (leading zero byte).")
        length = int.from_bytes(len_bytes, "big")
        if length < 128:
            raise ValueError("Non-minimal DER long-form length for value < 128.")
        pos += num_octets

    end = pos + length
    if end > limit:
        raise ValueError("DER element length exceeds container boundary.")
    return first, pos, end, tag_num


def _validate_strict_der_range(data: bytes, start: int, limit: int, depth: int = 0) -> None:
    if depth > MAX_DER_DEPTH:
        raise ValueError("DER nesting depth exceeded maximum limit.")
    pos = start
    while pos < limit:
        first, val_start, val_end, _ = _parse_der_tlv(data, pos, limit)
        if first & 0x20:  # Constructed tag
            _validate_strict_der_range(data, val_start, val_end, depth + 1)
        pos = val_end
    if pos != limit:
        raise ValueError("Trailing bytes inside DER container.")


def _validate_strict_der_document(data: bytes, *, max_bytes: int) -> bytes:
    """Validates non-empty size-bounded bytes contain exactly one strict DER TLV with no trailing data."""
    if not isinstance(data, (bytes, bytearray)) or len(data) == 0:
        raise ValueError("DER input is empty or not bytes.")
    raw = bytes(data)
    if len(raw) > max_bytes:
        raise ValueError(f"DER input exceeds maximum permitted size ({max_bytes} bytes).")
    first, val_start, val_end, _ = _parse_der_tlv(raw, 0, len(raw))
    if val_end != len(raw):
        raise ValueError("Trailing data detected after top-level DER structure.")
    if first & 0x20:
        _validate_strict_der_range(raw, val_start, val_end, 1)
    return raw


def _unwrap_ef_sod_to_cms(raw_sod: bytes) -> bytes:
    """Accepts strict DER CMS ContentInfo (`0x30`) or ICAO EF.SOD wrapper tag (`0x77`)."""
    raw = _validate_strict_der_document(raw_sod, max_bytes=MAX_EF_SOD_BYTES)
    if raw[0] == 0x77:
        _, val_start, val_end, _ = _parse_der_tlv(raw, 0, len(raw))
        inner = raw[val_start:val_end]
        inner = _validate_strict_der_document(inner, max_bytes=MAX_EF_SOD_BYTES)
        if inner[0] != 0x30:
            raise ValueError("Wrapped EF.SOD payload must contain a DER SEQUENCE (CMS ContentInfo).")
        return inner
    if raw[0] != 0x30:
        raise ValueError("EF.SOD must be a DER SEQUENCE (CMS ContentInfo) or tag 0x77 wrapper.")
    return raw


# ---------------------------------------------------------------------------
# Certificate / Key / Algorithm Helpers
# ---------------------------------------------------------------------------

def _as_utc(dt: Optional[datetime]) -> datetime:
    if dt is None:
        return datetime.now(timezone.utc)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _cert_fingerprint(cert: x509.Certificate) -> bytes:
    return cert.fingerprint(hashes.SHA256())


def _is_self_issued(cert: x509.Certificate) -> bool:
    return cert.subject == cert.issuer


def _check_public_key_strength(pub_key: Any) -> Tuple[bool, Optional[str]]:
    if isinstance(pub_key, rsa.RSAPublicKey):
        if pub_key.key_size < MIN_RSA_KEY_BITS:
            return False, f"RSA key size {pub_key.key_size} is below minimum {MIN_RSA_KEY_BITS} bits."
        return True, None
    if isinstance(pub_key, ec.EllipticCurvePublicKey):
        curve_name = pub_key.curve.name
        if curve_name not in _APPROVED_EC_CURVES:
            return False, f"Unsupported elliptic curve '{curve_name}'."
        return True, None
    return False, f"Unsupported public key type '{type(pub_key).__name__}'."


def _get_cert_sig_hash_oid(cert: x509.Certificate) -> Optional[str]:
    h_alg = cert.signature_hash_algorithm
    if h_alg is None:
        return None
    return _HASH_NAMES_TO_OIDS.get(h_alg.name.lower())


def _get_crl_sig_hash_oid(crl_obj: x509.CertificateRevocationList) -> Optional[str]:
    h_alg = crl_obj.signature_hash_algorithm
    if h_alg is None:
        return None
    return _HASH_NAMES_TO_OIDS.get(h_alg.name.lower())


def _parse_rsa_pss_padding(
    raw_params_der: Optional[bytes],
    expected_digest_oid: str,
    rsa_key_size_bits: int,
) -> Tuple[Optional[padding.PSS], Optional[str]]:
    """Validates RSASSA-PSS parameters against allowlist and returns cryptography PSS padding."""
    if raw_params_der is None:
        return None, "RSASSA-PSS requires explicit parameters."
    try:
        pss_params = _RSASSAPSSParams.load(raw_params_der, strict=True)
    except Exception as exc:
        return None, f"Malformed RSASSA-PSS parameters: {type(exc).__name__}."

    hash_alg_obj = pss_params["hash_algorithm"]
    mgf_obj = pss_params["mask_gen_algorithm"]
    salt_len_obj = pss_params["salt_length"]
    trailer_obj = pss_params["trailer_field"]

    hash_oid = (
        hash_alg_obj["algorithm"].dotted
        if hash_alg_obj.native is not None
        else "1.3.14.3.2.26"  # RFC 4055 default is SHA-1 -> rejected below
    )
    if hash_oid not in _HASH_OIDS:
        return None, f"Unsupported or weak RSA-PSS hash algorithm OID: {hash_oid}."
    if hash_oid != expected_digest_oid:
        return None, "RSA-PSS hash algorithm does not match SignerInfo digestAlgorithm."

    if mgf_obj.native is None:
        return None, "RSA-PSS maskGenAlgorithm is missing (default MGF1-SHA1 is disallowed)."
    if mgf_obj["algorithm"].dotted != MGF1_OID:
        return None, f"Unsupported RSA-PSS maskGenAlgorithm OID: {mgf_obj['algorithm'].dotted}."
    mgf_param = mgf_obj["parameters"]
    if mgf_param.native is None:
        return None, "RSA-PSS MGF1 hash parameter missing."
    mgf_hash_alg = _AlgorithmIdentifier.load(mgf_param.dump(), strict=True)
    mgf_hash_oid = mgf_hash_alg["algorithm"].dotted
    if mgf_hash_oid != hash_oid:
        return None, "RSA-PSS MGF1 hash algorithm must match PSS hashAlgorithm."

    trailer = int(trailer_obj.native) if trailer_obj.native is not None else 1
    if trailer != 1:
        return None, f"Unsupported RSA-PSS trailerField: {trailer}."

    _, _, hash_cls, digest_len = _HASH_OIDS[hash_oid]
    salt_len = int(salt_len_obj.native) if salt_len_obj.native is not None else 20
    key_bytes = (rsa_key_size_bits + 7) // 8
    max_salt = key_bytes - digest_len - 2
    if salt_len < 20 or salt_len > max_salt:
        return None, f"RSA-PSS saltLength {salt_len} is outside allowed bounds [20, {max_salt}]."

    return padding.PSS(mgf=padding.MGF1(hash_cls()), salt_length=salt_len), None


def _verify_cert_or_crl_signature(
    *,
    tbs_bytes: bytes,
    signature: bytes,
    sig_alg_oid: str,
    sig_alg_params_der: Optional[bytes],
    sig_hash_oid: Optional[str],
    issuer_cert: x509.Certificate,
) -> Tuple[bool, str, Optional[str]]:
    """
    Verifies an X.509 certificate or CRL signature against `issuer_cert`.
    Returns `(ok, error_status, reason)`.
    """
    issuer_pub = issuer_cert.public_key()
    key_ok, key_err = _check_public_key_strength(issuer_pub)
    if not key_ok:
        return False, STATUS_UNSUPPORTED_ALGORITHM, key_err

    if sig_hash_oid is None or sig_hash_oid not in _HASH_OIDS:
        return False, STATUS_UNSUPPORTED_ALGORITHM, "Certificate/CRL uses unsupported or weak signature hash algorithm."

    _, _, hash_cls, _ = _HASH_OIDS[sig_hash_oid]
    try:
        if isinstance(issuer_pub, rsa.RSAPublicKey):
            if sig_alg_oid == RSA_PSS_OID:
                pss_pad, pss_err = _parse_rsa_pss_padding(sig_alg_params_der, sig_hash_oid, issuer_pub.key_size)
                if pss_pad is None:
                    return False, STATUS_UNSUPPORTED_ALGORITHM, pss_err
                issuer_pub.verify(signature, tbs_bytes, pss_pad, hash_cls())
                return True, "", None
            if sig_alg_oid in _RSA_PKCS1_SIG_OIDS:
                if _RSA_PKCS1_SIG_OIDS[sig_alg_oid] != sig_hash_oid:
                    return False, STATUS_UNSUPPORTED_ALGORITHM, "Mismatched RSA signature algorithm/hash OID."
                issuer_pub.verify(signature, tbs_bytes, padding.PKCS1v15(), hash_cls())
                return True, "", None
            return False, STATUS_UNSUPPORTED_ALGORITHM, f"Unsupported RSA signature OID: {sig_alg_oid}."

        if isinstance(issuer_pub, ec.EllipticCurvePublicKey):
            if sig_alg_oid not in _ECDSA_SIG_OIDS:
                return False, STATUS_UNSUPPORTED_ALGORITHM, f"Unsupported ECDSA signature OID: {sig_alg_oid}."
            if _ECDSA_SIG_OIDS[sig_alg_oid] != sig_hash_oid:
                return False, STATUS_UNSUPPORTED_ALGORITHM, "Mismatched ECDSA signature algorithm/hash OID."
            issuer_pub.verify(signature, tbs_bytes, ec.ECDSA(hash_cls()))
            return True, "", None
    except InvalidSignature:
        return False, STATUS_UNTRUSTED_CSCA, "Issuer cryptographic signature verification failed."
    except Exception as exc:
        return False, STATUS_UNTRUSTED_CSCA, f"Signature verification error: {type(exc).__name__}."
    return False, STATUS_UNSUPPORTED_ALGORITHM, "Unsupported issuer key algorithm."


def _extract_sig_alg_params_der_from_x509(obj_der: bytes, is_crl: bool = False) -> Tuple[str, Optional[bytes]]:
    """Extracts (signature_algorithm_oid, raw_params_der_or_None) strictly from DER cert/CRL."""
    from asn1crypto import crl as asn1_crl
    from asn1crypto import x509 as asn1_x509

    parsed = asn1_crl.CertificateList.load(obj_der, strict=True) if is_crl else asn1_x509.Certificate.load(obj_der, strict=True)
    sig_alg = parsed["signature_algorithm"]
    oid = sig_alg["algorithm"].dotted
    params = sig_alg["parameters"]
    params_der = params.dump() if params.native is not None else None
    return oid, params_der


def _check_ca_constraints(cert: x509.Certificate) -> Tuple[bool, str]:
    try:
        bc = cert.extensions.get_extension_for_class(x509.BasicConstraints).value
    except x509.ExtensionNotFound:
        return False, "CA certificate missing BasicConstraints extension."
    if not bc.ca:
        return False, "Certificate BasicConstraints.ca must be True for CSCA/link certificates."
    try:
        ku = cert.extensions.get_extension_for_class(x509.KeyUsage).value
    except x509.ExtensionNotFound:
        return False, "CA certificate missing KeyUsage extension."
    if not ku.key_cert_sign:
        return False, "CA certificate KeyUsage.key_cert_sign must be True."
    return True, ""


def _check_ds_cert_constraints(cert: x509.Certificate, now: datetime) -> Tuple[bool, str, str]:
    if not (cert.not_valid_before_utc <= now <= cert.not_valid_after_utc):
        return False, STATUS_EXPIRED_DS_CERTIFICATE, "Document Signer certificate is outside its validity period."
    try:
        bc = cert.extensions.get_extension_for_class(x509.BasicConstraints).value
        if bc.ca:
            return False, STATUS_INVALID_DS_CERTIFICATE, "Document Signer certificate must not be a CA certificate."
    except x509.ExtensionNotFound:
        pass
    try:
        ku = cert.extensions.get_extension_for_class(x509.KeyUsage).value
    except x509.ExtensionNotFound:
        return False, STATUS_INVALID_DS_CERTIFICATE, "Document Signer certificate missing required KeyUsage extension."
    if not ku.digital_signature:
        return False, STATUS_INVALID_DS_CERTIFICATE, "Document Signer certificate KeyUsage.digital_signature must be True."
    key_ok, key_err = _check_public_key_strength(cert.public_key())
    if not key_ok:
        return False, STATUS_UNSUPPORTED_ALGORITHM, key_err or "Weak Document Signer public key."
    return True, "", ""


def _aki_matches_ski(child: x509.Certificate, issuer: x509.Certificate) -> bool:
    try:
        aki = child.extensions.get_extension_for_class(x509.AuthorityKeyIdentifier).value.key_identifier
    except x509.ExtensionNotFound:
        return True
    if aki is None:
        return True
    try:
        ski = issuer.extensions.get_extension_for_class(x509.SubjectKeyIdentifier).value.digest
    except x509.ExtensionNotFound:
        return True
    return hmac.compare_digest(aki, ski)


def _aki_matches_ski_for_crl(crl_obj: x509.CertificateRevocationList, issuer: x509.Certificate) -> bool:
    try:
        aki = crl_obj.extensions.get_extension_for_class(x509.AuthorityKeyIdentifier).value.key_identifier
    except x509.ExtensionNotFound:
        return True
    if aki is None:
        return True
    try:
        ski = issuer.extensions.get_extension_for_class(x509.SubjectKeyIdentifier).value.digest
    except x509.ExtensionNotFound:
        return True
    return hmac.compare_digest(aki, ski)


def _crl_scope_allows_cert(crl_obj: x509.CertificateRevocationList, cert: x509.Certificate) -> Tuple[bool, Optional[str]]:
    """Rejects delta CRLs and scoped IssuingDistributionPoint CRLs that do not cover `cert`."""
    try:
        crl_obj.extensions.get_extension_for_oid(ExtensionOID.DELTA_CRL_INDICATOR)
        return False, "Delta CRL cannot satisfy base revocation verification."
    except x509.ExtensionNotFound:
        pass

    try:
        idp = crl_obj.extensions.get_extension_for_class(x509.IssuingDistributionPoint).value
    except x509.ExtensionNotFound:
        return True, None

    if idp.indirect_crl:
        return False, "Indirect CRLs are not accepted for Passive Authentication."
    if idp.only_some_reasons is not None:
        return False, "Reason-scoped CRL cannot satisfy full revocation verification."

    cert_is_ca = False
    try:
        cert_is_ca = bool(cert.extensions.get_extension_for_class(x509.BasicConstraints).value.ca)
    except x509.ExtensionNotFound:
        cert_is_ca = False

    if idp.only_contains_user_certs and cert_is_ca:
        return False, "CRL covers only end-entity certificates, not CA/link certificates."
    if idp.only_contains_ca_certs and not cert_is_ca:
        return False, "CRL covers only CA certificates, not Document Signer certificates."
    return True, None


def _check_path_length_constraints(intermediates: List[x509.Certificate]) -> Tuple[bool, Optional[str]]:
    """Enforces RFC 5280 BasicConstraints.path_length across intermediate CA certificates.

    `intermediates` is ordered leaf-adjacent first: `[link_issued_ds, ..., root_issued_link]`.
    """
    non_self_issued_below = 0
    for ca_cert in intermediates:
        try:
            bc = ca_cert.extensions.get_extension_for_class(x509.BasicConstraints).value
        except x509.ExtensionNotFound:
            return False, "Intermediate CA certificate missing BasicConstraints."
        if bc.path_length is not None and non_self_issued_below > bc.path_length:
            return False, (
                f"CA certificate pathLenConstraint ({bc.path_length}) exceeded by "
                f"{non_self_issued_below} subordinate non-self-issued CA(s)."
            )
        if not _is_self_issued(ca_cert):
            non_self_issued_below += 1
    return True, None


def _load_certificate_auto(raw_bytes: bytes) -> x509.Certificate:
    if b"-----BEGIN CERTIFICATE-----" in raw_bytes:
        return x509.load_pem_x509_certificate(raw_bytes)
    _validate_strict_der_document(raw_bytes, max_bytes=256 * 1024)
    return x509.load_der_x509_certificate(raw_bytes)


def _load_crl_auto(raw_bytes: bytes) -> Tuple[x509.CertificateRevocationList, bytes]:
    if not raw_bytes or len(raw_bytes) > MAX_CRL_BYTES:
        raise ValueError("CRL is empty or exceeds maximum permitted size.")
    if b"-----BEGIN X509 CRL-----" in raw_bytes:
        crl_obj = x509.load_pem_x509_crl(raw_bytes)
        from cryptography.hazmat.primitives.serialization import Encoding

        der_bytes = crl_obj.public_bytes(Encoding.DER)
        return crl_obj, der_bytes
    der_bytes = _validate_strict_der_document(raw_bytes, max_bytes=MAX_CRL_BYTES)
    return x509.load_der_x509_crl(der_bytes), der_bytes


def _load_multiple_pems(raw_bytes: bytes) -> List[x509.Certificate]:
    if b"-----BEGIN CERTIFICATE-----" not in raw_bytes:
        return [_load_certificate_auto(raw_bytes)]
    certs: List[x509.Certificate] = []
    marker = b"-----END CERTIFICATE-----"
    chunks = raw_bytes.split(marker)
    for chunk in chunks:
        if b"-----BEGIN CERTIFICATE-----" in chunk:
            pem = chunk[chunk.index(b"-----BEGIN CERTIFICATE-----"):] + marker + b"\n"
            certs.append(x509.load_pem_x509_certificate(pem))
    return certs


def _verify_cms_signed_data_core(
    cms_bytes: bytes,
    expected_content_type_oids: Iterable[str],
) -> Dict[str, Any]:
    """
    Strictly parses DER CMS `SignedData`, extracts `encapContentInfo`, resolves the single
    `SignerInfo` to a Document/Master-List Signer cert, verifies signed attributes
    (`content-type` + `message-digest`), and verifies the cryptographic CMS signature.
    """
    allowed_cts = set(expected_content_type_oids)
    try:
        content_info = cms.ContentInfo.load(cms_bytes, strict=True)
    except Exception as exc:
        return {"ok": False, "status": STATUS_MALFORMED_EF_SOD, "reason": f"Malformed CMS ContentInfo: {type(exc).__name__}."}

    if content_info["content_type"].native != "signed_data":
        return {"ok": False, "status": STATUS_MALFORMED_EF_SOD, "reason": "CMS ContentInfo must be SignedData."}

    signed_data = content_info["content"]
    sd_version = signed_data["version"].native
    if sd_version not in ("v1", "v3"):
        return {"ok": False, "status": STATUS_MALFORMED_EF_SOD, "reason": f"Unsupported CMS SignedData version: {sd_version}."}

    encap = signed_data["encap_content_info"]
    econtent_type_oid = encap["content_type"].dotted
    if econtent_type_oid not in allowed_cts:
        return {
            "ok": False,
            "status": STATUS_MALFORMED_EF_SOD,
            "reason": f"Unexpected encapsulated contentType OID: {econtent_type_oid}.",
        }
    econtent_obj = encap["content"]
    if econtent_obj.native is None or not isinstance(econtent_obj.native, (bytes, bytearray)):
        return {"ok": False, "status": STATUS_MALFORMED_EF_SOD, "reason": "Encapsulated CMS content payload is missing."}
    econtent_bytes = bytes(econtent_obj.native)

    signer_infos = signed_data["signer_infos"]
    if len(signer_infos) != 1:
        return {
            "ok": False,
            "status": STATUS_MALFORMED_EF_SOD,
            "reason": f"Expected exactly 1 CMS SignerInfo (got {len(signer_infos)}).",
        }
    signer_info = signer_infos[0]
    si_version = signer_info["version"].native
    if si_version not in ("v1", "v3"):
        return {"ok": False, "status": STATUS_MALFORMED_EF_SOD, "reason": f"Unsupported CMS SignerInfo version: {si_version}."}

    digest_alg_oid = signer_info["digest_algorithm"]["algorithm"].dotted
    if digest_alg_oid not in _HASH_OIDS:
        return {
            "ok": False,
            "status": STATUS_UNSUPPORTED_ALGORITHM,
            "reason": f"Unsupported or weak CMS digestAlgorithm OID: {digest_alg_oid}.",
        }
    alg_name, hashlib_fn, hash_cls, _ = _HASH_OIDS[digest_alg_oid]

    # Parse embedded certificates strictly (untrusted until chained to configured anchor!)
    embedded_certs: List[Tuple[x509.Certificate, bytes]] = []
    certs_field = signed_data["certificates"]
    if certs_field.native is not None:
        for cert_choice in certs_field:
            if cert_choice.name != "certificate":
                continue
            try:
                c_der = cert_choice.chosen.dump()
                _validate_strict_der_document(c_der, max_bytes=256 * 1024)
                embedded_certs.append((x509.load_der_x509_certificate(c_der), c_der))
            except Exception as exc:
                return {
                    "ok": False,
                    "status": STATUS_INVALID_DS_CERTIFICATE,
                    "reason": f"Malformed embedded signer certificate: {type(exc).__name__}.",
                }

    # Resolve SignerIdentifier uniquely
    sid = signer_info["sid"]
    matches: List[Tuple[x509.Certificate, bytes]] = []
    if sid.name == "issuer_and_serial_number":
        ias = sid.chosen
        sid_serial = int(ias["serial_number"].native)
        sid_issuer_der = ias["issuer"].dump()
        from asn1crypto import x509 as asn1_x509

        for cert_obj, cert_der in embedded_certs:
            parsed_asn1 = asn1_x509.Certificate.load(cert_der, strict=True)
            if (
                int(cert_obj.serial_number) == sid_serial
                and parsed_asn1["tbs_certificate"]["issuer"].dump() == sid_issuer_der
            ):
                matches.append((cert_obj, cert_der))
    elif sid.name == "subject_key_identifier":
        target_ski = bytes(sid.chosen.native)
        for cert_obj, cert_der in embedded_certs:
            try:
                ski_ext = cert_obj.extensions.get_extension_for_class(x509.SubjectKeyIdentifier).value.digest
                if hmac.compare_digest(ski_ext, target_ski):
                    matches.append((cert_obj, cert_der))
            except x509.ExtensionNotFound:
                continue
    else:
        return {"ok": False, "status": STATUS_INVALID_DS_CERTIFICATE, "reason": f"Unsupported SignerIdentifier: {sid.name}."}

    if len(matches) != 1:
        return {
            "ok": False,
            "status": STATUS_INVALID_DS_CERTIFICATE,
            "reason": f"Unable to uniquely resolve SignerIdentifier to one certificate (found {len(matches)}).",
        }
    signer_cert, signer_cert_der = matches[0]

    # Signed attributes are mandatory under our strict Passive Auth policy
    signed_attrs = signer_info["signed_attrs"]
    if signed_attrs.native is None or len(signed_attrs) == 0:
        return {
            "ok": False,
            "status": STATUS_MALFORMED_EF_SOD,
            "reason": "CMS signedAttrs (content-type and message-digest) are required.",
        }

    ct_values: List[str] = []
    md_values: List[bytes] = []
    for attr in signed_attrs:
        attr_oid = attr["type"].dotted
        vals = attr["values"]
        if attr_oid == CONTENT_TYPE_ATTR_OID:
            for v in vals:
                ct_values.append(v.dotted if isinstance(v, core.ObjectIdentifier) else str(v.native))
        elif attr_oid == MESSAGE_DIGEST_ATTR_OID:
            for v in vals:
                if not isinstance(v.native, (bytes, bytearray)):
                    return {"ok": False, "status": STATUS_MALFORMED_EF_SOD, "reason": "messageDigest attribute must be OCTET STRING."}
                md_values.append(bytes(v.native))

    if len(ct_values) != 1 or ct_values[0] != econtent_type_oid:
        return {
            "ok": False,
            "status": STATUS_MALFORMED_EF_SOD,
            "reason": "CMS content-type signed attribute missing, duplicated, or mismatched.",
        }
    if len(md_values) != 1:
        return {
            "ok": False,
            "status": STATUS_MALFORMED_EF_SOD,
            "reason": "CMS message-digest signed attribute missing or duplicated.",
        }
    expected_md = hashlib_fn(econtent_bytes).digest()
    if not hmac.compare_digest(expected_md, md_values[0]):
        return {
            "ok": False,
            "status": STATUS_INVALID_CMS_SIGNATURE,
            "reason": "CMS message-digest signed attribute does not match encapsulated content digest.",
        }

    # Re-encode IMPLICIT [0] signedAttrs as EXPLICIT SET OF (0x31) per RFC 5652 section 5.4
    raw_sa_der = signed_attrs.dump()
    if not raw_sa_der or raw_sa_der[0] != 0xA0:
        return {
            "ok": False,
            "status": STATUS_MALFORMED_EF_SOD,
            "reason": "Unexpected DER encoding tag on CMS signedAttrs (expected 0xA0).",
        }
    signed_attrs_set_der = b"\x31" + raw_sa_der[1:]

    sig_alg = signer_info["signature_algorithm"]
    sig_alg_oid = sig_alg["algorithm"].dotted
    sig_params_der = sig_alg["parameters"].dump() if sig_alg["parameters"].native is not None else None
    signature_bytes = bytes(signer_info["signature"].native)

    signer_pub = signer_cert.public_key()
    key_ok, key_err = _check_public_key_strength(signer_pub)
    if not key_ok:
        return {"ok": False, "status": STATUS_UNSUPPORTED_ALGORITHM, "reason": key_err}

    # Verify CMS signature against signer_cert public key with strict algorithm allowlist
    try:
        if isinstance(signer_pub, rsa.RSAPublicKey):
            if sig_alg_oid == RSA_PSS_OID:
                pss_pad, pss_err = _parse_rsa_pss_padding(sig_params_der, digest_alg_oid, signer_pub.key_size)
                if pss_pad is None:
                    return {"ok": False, "status": STATUS_UNSUPPORTED_ALGORITHM, "reason": pss_err}
                signer_pub.verify(signature_bytes, signed_attrs_set_der, pss_pad, hash_cls())
                sig_alg_label = f"RSA-PSS-{alg_name}"
            elif sig_alg_oid == RSA_ENCRYPTION_OID:
                signer_pub.verify(signature_bytes, signed_attrs_set_der, padding.PKCS1v15(), hash_cls())
                sig_alg_label = f"RSA-PKCS1v15-{alg_name}"
            elif sig_alg_oid in _RSA_PKCS1_SIG_OIDS:
                if _RSA_PKCS1_SIG_OIDS[sig_alg_oid] != digest_alg_oid:
                    return {
                        "ok": False,
                        "status": STATUS_UNSUPPORTED_ALGORITHM,
                        "reason": "CMS RSA signatureAlgorithm hash does not match digestAlgorithm.",
                    }
                signer_pub.verify(signature_bytes, signed_attrs_set_der, padding.PKCS1v15(), hash_cls())
                sig_alg_label = f"RSA-PKCS1v15-{alg_name}"
            else:
                return {
                    "ok": False,
                    "status": STATUS_UNSUPPORTED_ALGORITHM,
                    "reason": f"Unsupported CMS RSA signatureAlgorithm OID: {sig_alg_oid}.",
                }
        elif isinstance(signer_pub, ec.EllipticCurvePublicKey):
            if sig_alg_oid not in _ECDSA_SIG_OIDS:
                return {
                    "ok": False,
                    "status": STATUS_UNSUPPORTED_ALGORITHM,
                    "reason": f"Unsupported CMS ECDSA signatureAlgorithm OID: {sig_alg_oid}.",
                }
            if _ECDSA_SIG_OIDS[sig_alg_oid] != digest_alg_oid:
                return {
                    "ok": False,
                    "status": STATUS_UNSUPPORTED_ALGORITHM,
                    "reason": "CMS ECDSA signatureAlgorithm hash does not match digestAlgorithm.",
                }
            signer_pub.verify(signature_bytes, signed_attrs_set_der, ec.ECDSA(hash_cls()))
            sig_alg_label = f"ECDSA-{alg_name}"
        else:
            return {
                "ok": False,
                "status": STATUS_UNSUPPORTED_ALGORITHM,
                "reason": f"Unsupported signer key type: {type(signer_pub).__name__}.",
            }
    except InvalidSignature:
        return {
            "ok": False,
            "status": STATUS_INVALID_CMS_SIGNATURE,
            "reason": "CMS SignedData signature verification failed against Document Signer public key.",
        }
    except Exception as exc:
        return {
            "ok": False,
            "status": STATUS_INVALID_CMS_SIGNATURE,
            "reason": f"CMS signature verification error: {type(exc).__name__}.",
        }

    return {
        "ok": True,
        "econtent_type_oid": econtent_type_oid,
        "econtent_bytes": econtent_bytes,
        "digest_alg_oid": digest_alg_oid,
        "hash_algorithm": alg_name,
        "signature_algorithm": sig_alg_label,
        "signer_cert": signer_cert,
        "signer_cert_der": signer_cert_der,
        "embedded_certs": embedded_certs,
    }


def _parse_lds_security_object(lds_bytes: bytes) -> Dict[str, Any]:
    """Strictly parses ICAO Doc 9303 LDSSecurityObject DER payload."""
    try:
        _validate_strict_der_document(lds_bytes, max_bytes=MAX_EF_SOD_BYTES)
        lds = _LDSSecurityObject.load(lds_bytes, strict=True)
    except Exception as exc:
        return {"ok": False, "status": STATUS_MALFORMED_EF_SOD, "reason": f"Malformed LDSSecurityObject: {type(exc).__name__}."}

    version = int(lds["version"].native)
    if version not in (0, 1):
        return {"ok": False, "status": STATUS_MALFORMED_EF_SOD, "reason": f"Unsupported LDSSecurityObject version: {version}."}

    hash_oid = lds["hash_algorithm"]["algorithm"].dotted
    if hash_oid not in _HASH_OIDS:
        return {
            "ok": False,
            "status": STATUS_UNSUPPORTED_ALGORITHM,
            "reason": f"Unsupported or weak LDSSecurityObject hashAlgorithm OID: {hash_oid}.",
        }
    alg_name, hashlib_fn, _, expected_len = _HASH_OIDS[hash_oid]

    dg_entries = lds["data_group_hash_values"]
    if len(dg_entries) == 0:
        return {"ok": False, "status": STATUS_MALFORMED_EF_SOD, "reason": "LDSSecurityObject contains zero Data Group hashes."}

    dg_hashes: Dict[int, bytes] = {}
    for entry in dg_entries:
        dg_num = int(entry["data_group_number"].native)
        if dg_num < 1 or dg_num > 16:
            return {"ok": False, "status": STATUS_MALFORMED_EF_SOD, "reason": f"Invalid Data Group number: {dg_num}."}
        if dg_num in dg_hashes:
            return {"ok": False, "status": STATUS_MALFORMED_EF_SOD, "reason": f"Duplicate Data Group hash entry: DG{dg_num}."}
        digest = bytes(entry["data_group_hash_value"].native)
        if len(digest) != expected_len:
            return {
                "ok": False,
                "status": STATUS_MALFORMED_EF_SOD,
                "reason": f"DG{dg_num} digest length {len(digest)} does not match {alg_name} ({expected_len} bytes).",
            }
        dg_hashes[dg_num] = digest

    return {
        "ok": True,
        "version": version,
        "hash_oid": hash_oid,
        "hash_algorithm": alg_name,
        "hashlib_fn": hashlib_fn,
        "dg_hashes": dg_hashes,
    }


def _extract_dg1_mrz_text(dg1_bytes: bytes) -> Optional[str]:
    """Extracts ASCII MRZ payload from ICAO EF.DG1 (tag 0x61 -> 0x5F1F) or raw MRZ bytes."""
    if not dg1_bytes:
        return None
    if dg1_bytes[0] == 0x61:
        raw = _validate_strict_der_document(dg1_bytes, max_bytes=4096)
        _, v_start, v_end, _ = _parse_der_tlv(raw, 0, len(raw))
        inner_first, in_start, in_end, tag_num = _parse_der_tlv(raw, v_start, v_end)
        if inner_first != 0x5F or tag_num != 0x1F or in_end != v_end:
            return None
        mrz_raw = raw[in_start:in_end]
    else:
        mrz_raw = dg1_bytes
    try:
        text = mrz_raw.decode("ascii")
    except UnicodeDecodeError:
        return None
    compact = text.replace("\r", "").replace("\n", "").strip().upper()
    if len(compact) in (72, 88, 90):
        return compact
    return None


def _normalize_mrz_compact(value: str) -> str:
    return "".join(str(value or "").split()).upper()


class ICAOPassiveAuthVerifier:
    """
    Fail-closed ICAO Doc 9303 Passive Authentication verifier over binary CMS `EF.SOD`.
    """

    def __init__(
        self,
        *,
        csca_cert_bytes: Optional[Sequence[bytes]] = None,
        csca_link_cert_bytes: Optional[Sequence[bytes]] = None,
        crl_bytes_list: Optional[Sequence[bytes]] = None,
        revocation_required: bool = True,
    ) -> None:
        self.revocation_required = bool(revocation_required)
        self._csca_anchors: Dict[bytes, x509.Certificate] = {}
        self._csca_anchor_ders: Dict[bytes, bytes] = {}
        self._link_certs: Dict[bytes, x509.Certificate] = {}
        self._link_cert_ders: Dict[bytes, bytes] = {}
        self._crls: List[Tuple[x509.CertificateRevocationList, bytes]] = []

        from cryptography.hazmat.primitives.serialization import Encoding

        for raw in csca_cert_bytes or []:
            for cert in _load_multiple_pems(raw):
                fp = _cert_fingerprint(cert)
                self._csca_anchors[fp] = cert
                self._csca_anchor_ders[fp] = cert.public_bytes(Encoding.DER)

        for raw in csca_link_cert_bytes or []:
            for cert in _load_multiple_pems(raw):
                fp = _cert_fingerprint(cert)
                self._link_certs[fp] = cert
                self._link_cert_ders[fp] = cert.public_bytes(Encoding.DER)

        for raw_crl in crl_bytes_list or []:
            self._crls.append(_load_crl_auto(raw_crl))

    @classmethod
    def from_master_list(
        cls,
        master_list_bytes: bytes,
        mlsc_anchor_pems: Sequence[bytes],
        *,
        verification_time: Optional[datetime] = None,
        crl_bytes_list: Optional[Sequence[bytes]] = None,
        revocation_required: bool = True,
    ) -> "ICAOPassiveAuthVerifier":
        """
        Loads CSCAs and link certificates from a DER CMS `CscaMasterList` (OID `2.23.136.1.1.2`)
        ONLY after verifying its signature against an independently pinned MLSC / UN CSCA anchor.
        """
        if not mlsc_anchor_pems:
            raise ValueError("At least one independently pinned MLSC/CSCA trust anchor is required.")
        now = _as_utc(verification_time)
        ml_der = _validate_strict_der_document(master_list_bytes, max_bytes=MAX_MASTER_LIST_BYTES)
        cms_res = _verify_cms_signed_data_core(ml_der, {CSCA_MASTER_LIST_OID})
        if not cms_res["ok"]:
            raise ValueError(f"Master List CMS verification failed ({cms_res['status']}): {cms_res['reason']}")

        anchor_verifier = cls(
            csca_cert_bytes=mlsc_anchor_pems,
            crl_bytes_list=crl_bytes_list,
            revocation_required=False,
        )
        chain_res = anchor_verifier._validate_signer_chain(cms_res["signer_cert"], now)
        if not chain_res["ok"]:
            raise ValueError(f"Master List signer failed anchor chain validation ({chain_res['status']}): {chain_res['reason']}")
        if crl_bytes_list:
            ml_chain = [cms_res["signer_cert"]] + list(chain_res["intermediates"]) + [chain_res["anchor_cert"]]
            for child, issuer in zip(ml_chain, ml_chain[1:]):
                rev_state, rev_reason = anchor_verifier._check_revocation_for_cert(child, issuer, now)
                if rev_state == "REVOKED":
                    raise ValueError(f"Master List signer chain certificate is revoked: {rev_reason}")

        ml_obj = _CscaMasterList.load(cms_res["econtent_bytes"], strict=True)
        if int(ml_obj["version"].native) != 0:
            raise ValueError(f"Unsupported CscaMasterList version: {ml_obj['version'].native}.")

        csca_ders: List[bytes] = []
        link_ders: List[bytes] = []
        for raw_cert in ml_obj["cert_list"]:
            cert_der = raw_cert.dump()
            _validate_strict_der_document(cert_der, max_bytes=256 * 1024)
            cert_obj = x509.load_der_x509_certificate(cert_der)
            ca_ok, _ = _check_ca_constraints(cert_obj)
            if not ca_ok:
                continue
            if _is_self_issued(cert_obj):
                csca_ders.append(cert_der)
            else:
                link_ders.append(cert_der)

        if not csca_ders:
            raise ValueError("Verified CscaMasterList contained zero valid CSCA root certificates.")

        return cls(
            csca_cert_bytes=csca_ders,
            csca_link_cert_bytes=link_ders,
            crl_bytes_list=crl_bytes_list,
            revocation_required=revocation_required,
        )

    @classmethod
    def from_configured_settings(
        cls,
        *,
        master_list_path: Optional[str] = None,
        mlsc_anchor_path: Optional[str] = None,
        crl_dir: Optional[str] = None,
        revocation_required: bool = True,
        verification_time: Optional[datetime] = None,
    ) -> Optional["ICAOPassiveAuthVerifier"]:
        """
        Builds a verifier strictly from explicitly configured local trust files.
        Returns None (fail-closed) when trust material is absent or fails symlink/file-type checks.
        """
        if not master_list_path or not mlsc_anchor_path:
            return None
        try:
            ml_fh, _ = open_regular_file_no_follow(master_list_path, mode="rb")
            with ml_fh:
                ml_bytes = ml_fh.read(MAX_MASTER_LIST_BYTES + 1)
            anchor_fh, _ = open_regular_file_no_follow(mlsc_anchor_path, mode="rb")
            with anchor_fh:
                anchor_bytes = anchor_fh.read(MAX_CRL_BYTES + 1)
        except UnsafePathError:
            return None

        crl_blobs: List[bytes] = []
        if crl_dir:
            try:
                safe_crl_dir = validate_no_symlink_path(crl_dir, expect_dir=True)
            except UnsafePathError:
                return None
            for fname in sorted(os.listdir(safe_crl_dir)):
                if not fname.lower().endswith((".crl", ".der", ".pem")):
                    continue
                fpath = os.path.join(safe_crl_dir, fname)
                try:
                    crl_fh, _ = open_regular_file_no_follow(fpath, mode="rb")
                    with crl_fh:
                        crl_blobs.append(crl_fh.read(MAX_CRL_BYTES + 1))
                except UnsafePathError:
                    continue

        return cls.from_master_list(
            ml_bytes,
            [anchor_bytes],
            verification_time=verification_time,
            crl_bytes_list=crl_blobs,
            revocation_required=revocation_required,
        )

    def _validate_signer_chain(
        self,
        signer_cert: x509.Certificate,
        now: datetime,
    ) -> Dict[str, Any]:
        """BFS chain validation from DS cert -> optional CSCA link cert(s) -> pinned CSCA anchor."""
        # Map candidate CA certs by subject
        all_cas: List[Tuple[bytes, x509.Certificate, bytes, bool]] = []
        for fp, cert in self._csca_anchors.items():
            all_cas.append((fp, cert, self._csca_anchor_ders[fp], True))
        for fp, cert in self._link_certs.items():
            if fp not in self._csca_anchors:
                all_cas.append((fp, cert, self._link_cert_ders[fp], False))

        # Queue holds (current_cert, current_der, chain_so_far_without_leaf)
        queue: deque = deque([(signer_cert, None, [])])
        visited: Set[bytes] = {_cert_fingerprint(signer_cert)}
        saw_algo_error: Optional[str] = None

        while queue:
            current_cert, current_der, intermediates = queue.popleft()
            if len(intermediates) >= MAX_CHAIN_DEPTH:
                continue
            if current_der is None:
                from cryptography.hazmat.primitives.serialization import Encoding

                current_der = current_cert.public_bytes(Encoding.DER)
            try:
                sig_oid, sig_params_der = _extract_sig_alg_params_der_from_x509(current_der, is_crl=False)
            except Exception as exc:
                return {"ok": False, "status": STATUS_INVALID_DS_CERTIFICATE, "reason": f"Malformed cert DER: {type(exc).__name__}."}
            sig_hash_oid = _get_cert_sig_hash_oid(current_cert)

            for cand_fp, cand_cert, cand_der, is_anchor in all_cas:
                if cand_cert.subject != current_cert.issuer:
                    continue
                if not (cand_cert.not_valid_before_utc <= now <= cand_cert.not_valid_after_utc):
                    continue
                ca_ok, _ = _check_ca_constraints(cand_cert)
                if not ca_ok:
                    continue
                if not _aki_matches_ski(current_cert, cand_cert):
                    continue
                sig_ok, err_status, err_reason = _verify_cert_or_crl_signature(
                    tbs_bytes=current_cert.tbs_certificate_bytes,
                    signature=current_cert.signature,
                    sig_alg_oid=sig_oid,
                    sig_alg_params_der=sig_params_der,
                    sig_hash_oid=sig_hash_oid,
                    issuer_cert=cand_cert,
                )
                if not sig_ok:
                    if err_status == STATUS_UNSUPPORTED_ALGORITHM and err_reason:
                        saw_algo_error = err_reason
                    continue
                if is_anchor:
                    path_ok, path_err = _check_path_length_constraints(intermediates)
                    if not path_ok:
                        if path_err:
                            saw_algo_error = path_err
                        continue
                    try:
                        anchor_bc = cand_cert.extensions.get_extension_for_class(x509.BasicConstraints).value
                        non_self_issued_cnt = sum(1 for c in intermediates if not _is_self_issued(c))
                        if anchor_bc.path_length is not None and non_self_issued_cnt > anchor_bc.path_length:
                            saw_algo_error = (
                                f"CSCA trust anchor pathLenConstraint ({anchor_bc.path_length}) exceeded."
                            )
                            continue
                    except x509.ExtensionNotFound:
                        pass
                    return {
                        "ok": True,
                        "anchor_cert": cand_cert,
                        "intermediates": intermediates,
                    }
                if cand_fp not in visited:
                    visited.add(cand_fp)
                    queue.append((cand_cert, cand_der, intermediates + [cand_cert]))

        if saw_algo_error:
            return {"ok": False, "status": STATUS_UNSUPPORTED_ALGORITHM, "reason": saw_algo_error}
        return {
            "ok": False,
            "status": STATUS_UNTRUSTED_CSCA,
            "reason": "Document Signer certificate does not chain to any valid configured CSCA trust anchor.",
        }

    def _check_revocation_for_cert(
        self,
        cert: x509.Certificate,
        issuer_cert: x509.Certificate,
        now: datetime,
    ) -> Tuple[str, Optional[str]]:
        """
        Checks configured CRLs signed by `issuer_cert` covering `cert`.
        Returns one of: ("GOOD", None), ("REVOKED", reason), ("UNKNOWN", reason).
        """
        matching_valid_crl_found = False
        last_crl_issue: Optional[str] = None

        try:
            ku = issuer_cert.extensions.get_extension_for_class(x509.KeyUsage).value
            issuer_can_sign_crl = bool(ku.crl_sign)
        except x509.ExtensionNotFound:
            issuer_can_sign_crl = False

        for crl_obj, crl_der in self._crls:
            if crl_obj.issuer != issuer_cert.subject:
                continue
            if not _aki_matches_ski_for_crl(crl_obj, issuer_cert):
                last_crl_issue = "CRL AuthorityKeyIdentifier does not match issuer SubjectKeyIdentifier."
                continue
            scope_ok, scope_err = _crl_scope_allows_cert(crl_obj, cert)
            if not scope_ok:
                last_crl_issue = scope_err
                continue
            if not issuer_can_sign_crl:
                last_crl_issue = "Issuer certificate lacks KeyUsage.crl_sign."
                continue
            try:
                crl_sig_oid, crl_params_der = _extract_sig_alg_params_der_from_x509(crl_der, is_crl=True)
            except Exception:
                last_crl_issue = "Malformed CRL DER structure."
                continue
            sig_ok, _, sig_err = _verify_cert_or_crl_signature(
                tbs_bytes=crl_obj.tbs_certlist_bytes,
                signature=crl_obj.signature,
                sig_alg_oid=crl_sig_oid,
                sig_alg_params_der=crl_params_der,
                sig_hash_oid=_get_crl_sig_hash_oid(crl_obj),
                issuer_cert=issuer_cert,
            )
            if not sig_ok:
                last_crl_issue = sig_err or "CRL signature validation failed."
                continue
            this_upd = crl_obj.last_update_utc
            next_upd = crl_obj.next_update_utc
            if this_upd is None or this_upd > now:
                last_crl_issue = "CRL thisUpdate is missing or in the future."
                continue
            if next_upd is None or now > next_upd:
                last_crl_issue = "CRL is expired (nextUpdate passed)."
                continue

            matching_valid_crl_found = True
            revoked_entry = crl_obj.get_revoked_certificate_by_serial_number(cert.serial_number)
            if revoked_entry is not None:
                return "REVOKED", f"Certificate serial {hex(cert.serial_number)} is listed as revoked on CRL."

        if matching_valid_crl_found:
            return "GOOD", None
        return "UNKNOWN", last_crl_issue or "No valid, fresh CRL is configured for certificate issuer."

    @staticmethod
    def _fail(status: str, reason: str, **extra: Any) -> Dict[str, Any]:
        out: Dict[str, Any] = {
            "verified": False,
            "document_authenticity_verified": False,
            "trust_chain_established": False,
            "status": status,
            "reason": reason,
        }
        out.update(extra)
        return out

    def verify_passive_auth(
        self,
        sod_bytes: Optional[bytes],
        data_groups: Optional[Dict[str, bytes]] = None,
        *,
        expected_mrz_text: Optional[str] = None,
        verification_time: Optional[datetime] = None,
    ) -> Dict[str, Any]:
        """Executes full ICAO Doc 9303 Passive Authentication over binary CMS `EF.SOD`."""
        if sod_bytes is None or (isinstance(sod_bytes, (bytes, bytearray)) and len(sod_bytes) == 0):
            return self._fail(
                STATUS_EF_SOD_NOT_PRESENT,
                "No binary EF.SOD provided (optical-only documents cannot undergo Passive Authentication).",
            )

        if not self._csca_anchors:
            return self._fail(
                STATUS_UNTRUSTED_CSCA,
                "No CSCA trust anchor store is configured; failing closed.",
            )

        now = _as_utc(verification_time)

        # 1. Strict DER framing & optional 0x77 EF.SOD unwrap
        try:
            cms_bytes = _unwrap_ef_sod_to_cms(sod_bytes)
        except ValueError as exc:
            return self._fail(STATUS_MALFORMED_EF_SOD, str(exc))

        # 2. CMS SignedData parse, SignerIdentifier resolution, signedAttrs, and signature check
        cms_res = _verify_cms_signed_data_core(cms_bytes, LDS_SECURITY_OBJECT_OIDS)
        if not cms_res["ok"]:
            return self._fail(cms_res["status"], cms_res["reason"])

        ds_cert: x509.Certificate = cms_res["signer_cert"]

        # 3. Document Signer certificate time bounds, BasicConstraints, KeyUsage & key strength
        ds_ok, ds_err_status, ds_err_reason = _check_ds_cert_constraints(ds_cert, now)
        if not ds_ok:
            return self._fail(ds_err_status, ds_err_reason)

        # 4. CSCA trust chain (supports CSCA link certificates)
        chain_res = self._validate_signer_chain(ds_cert, now)
        if not chain_res["ok"]:
            return self._fail(chain_res["status"], chain_res["reason"])
        anchor_cert: x509.Certificate = chain_res["anchor_cert"]
        intermediates: List[x509.Certificate] = chain_res["intermediates"]

        # 5. Parse LDSSecurityObject strictly and confirm digest algorithm consistency
        lds_res = _parse_lds_security_object(cms_res["econtent_bytes"])
        if not lds_res["ok"]:
            return self._fail(lds_res["status"], lds_res["reason"])
        if lds_res["hash_oid"] != cms_res["digest_alg_oid"]:
            return self._fail(
                STATUS_UNSUPPORTED_ALGORITHM,
                "LDSSecurityObject hashAlgorithm does not match CMS SignerInfo digestAlgorithm.",
            )

        # 6. CRL revocation checks across leaf DS cert + any link certificates
        chain_nodes: List[Tuple[x509.Certificate, x509.Certificate]] = []
        full_chain = [ds_cert] + intermediates + [anchor_cert]
        for child, issuer in zip(full_chain, full_chain[1:]):
            chain_nodes.append((child, issuer))

        revocation_statuses: List[str] = []
        for child, issuer in chain_nodes:
            rev_state, rev_reason = self._check_revocation_for_cert(child, issuer, now)
            if rev_state == "REVOKED":
                return self._fail(
                    STATUS_CERT_REVOKED,
                    rev_reason or "Certificate is revoked.",
                    trust_chain_established=True,
                )
            if rev_state == "UNKNOWN" and self.revocation_required:
                return self._fail(
                    STATUS_REVOCATION_UNKNOWN,
                    rev_reason or "Required revocation status could not be determined.",
                    trust_chain_established=True,
                )
            revocation_statuses.append(rev_state)

        overall_revocation = "GOOD" if all(s == "GOOD" for s in revocation_statuses) else "UNKNOWN_NOT_REQUIRED"

        # 7. Constant-time Data Group hash verification
        supplied_dgs: Dict[str, bytes] = {}
        for k, v in (data_groups or {}).items():
            norm_k = str(k).strip().upper()
            if not isinstance(v, (bytes, bytearray)) or len(v) > MAX_DG_BYTES:
                return self._fail(STATUS_MALFORMED_EF_SOD, f"Invalid or oversized Data Group payload: {norm_k}.")
            supplied_dgs[norm_k] = bytes(v)

        signed_dg_nums = sorted(lds_res["dg_hashes"].keys())
        expected_dg_keys = {f"DG{num}" for num in signed_dg_nums}
        missing_dgs = sorted(expected_dg_keys - set(supplied_dgs.keys()))
        if missing_dgs:
            return self._fail(
                STATUS_DATA_GROUP_MISSING,
                f"Missing signed Data Group(s): {', '.join(missing_dgs)}.",
                missing_dgs=missing_dgs,
            )

        unsigned_extra_dgs = sorted(set(supplied_dgs.keys()) - expected_dg_keys)
        if unsigned_extra_dgs:
            return self._fail(
                STATUS_DATA_GROUP_HASH_MISMATCH,
                f"Supplied Data Group(s) not covered by signed EF.SOD: {', '.join(unsigned_extra_dgs)}.",
                unsigned_extra_dgs=unsigned_extra_dgs,
                trust_chain_established=True,
            )

        hashlib_fn = lds_res["hashlib_fn"]
        mismatched_dgs: List[str] = []
        for dg_num in signed_dg_nums:
            dg_key = f"DG{dg_num}"
            computed_digest = hashlib_fn(supplied_dgs[dg_key]).digest()
            if not hmac.compare_digest(computed_digest, lds_res["dg_hashes"][dg_num]):
                mismatched_dgs.append(dg_key)
        if mismatched_dgs:
            return self._fail(
                STATUS_DATA_GROUP_HASH_MISMATCH,
                f"Data Group hash mismatch for: {', '.join(mismatched_dgs)}.",
                mismatched_dgs=mismatched_dgs,
                trust_chain_established=True,
            )

        # 8. Optional DG1 <-> MRZ binding check
        dg1_mrz_status = "NOT_CHECKED"
        if expected_mrz_text is not None and str(expected_mrz_text).strip():
            if "DG1" not in supplied_dgs:
                return self._fail(
                    STATUS_DATA_GROUP_MISSING,
                    "DG1 is required to verify extracted MRZ text against signed chip data.",
                    missing_dgs=["DG1"],
                    trust_chain_established=True,
                )
            dg1_mrz = _extract_dg1_mrz_text(supplied_dgs["DG1"])
            norm_expected = _normalize_mrz_compact(expected_mrz_text)
            if dg1_mrz is None or not hmac.compare_digest(dg1_mrz, norm_expected):
                return self._fail(
                    STATUS_DG1_MRZ_MISMATCH,
                    "Signed EF.DG1 MRZ content does not match the provided MRZ lines.",
                    trust_chain_established=True,
                )
            dg1_mrz_status = "MATCH"

        return {
            "verified": True,
            "document_authenticity_verified": True,
            "trust_chain_established": True,
            "status": STATUS_VERIFIED,
            "lds_content_type_oid": cms_res["econtent_type_oid"],
            "hash_algorithm": lds_res["hash_algorithm"],
            "signature_algorithm": cms_res["signature_algorithm"],
            "checked_dgs": sorted(expected_dg_keys),
            "dg1_mrz_binding": dg1_mrz_status,
            "revocation_status": overall_revocation,
            "chain_depth": len(intermediates) + 1,
            "ds_subject": ds_cert.subject.rfc4514_string(),
            "csca_subject": anchor_cert.subject.rfc4514_string(),
            "reason": (
                "Binary CMS EF.SOD signature, CSCA certificate chain, Data Group hashes"
                + (", and DG1/MRZ binding" if dg1_mrz_status == "MATCH" else "")
                + " verified."
            ),
        }

    def verify_sod(self, sod_bytes: bytes, dg_hashes: Dict[str, bytes]) -> Dict[str, Any]:
        """Protocol adapter matching `IssuerPKIPassiveAuthProvider`."""
        return self.verify_passive_auth(sod_bytes, dg_hashes)


def verify_document_passive_auth(
    doc_type: str,
    sod_bytes: Optional[bytes] = None,
    data_groups: Optional[Dict[str, bytes]] = None,
    *,
    verifier: Optional[ICAOPassiveAuthVerifier] = None,
    expected_mrz_text: Optional[str] = None,
    verification_time: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Convenience entry point keeping optical-only uploads honestly non-verified."""
    norm_type = str(doc_type or "").strip().upper()
    if norm_type and norm_type not in ("PASSPORT", "EMRTD", "TD1", "TD2", "TD3", "NATIONAL_ID_EMRTD", "PRIMARY_IDENTITY"):
        if sod_bytes is None:
            return {
                "verified": False,
                "document_authenticity_verified": False,
                "status": STATUS_NOT_APPLICABLE,
                "reason": f"Passive Authentication is not applicable for optical document type '{norm_type}'.",
            }
    if sod_bytes is None or len(sod_bytes) == 0:
        return {
            "verified": False,
            "document_authenticity_verified": False,
            "status": STATUS_EF_SOD_NOT_PRESENT,
            "reason": "No binary EF.SOD chip object provided; MRZ check digits alone are non-cryptographic.",
        }
    if verifier is None:
        return {
            "verified": False,
            "document_authenticity_verified": False,
            "status": STATUS_UNTRUSTED_CSCA,
            "reason": "No configured ICAO CSCA trust store is available; failing closed.",
        }
    return verifier.verify_passive_auth(
        sod_bytes,
        data_groups,
        expected_mrz_text=expected_mrz_text,
        verification_time=verification_time,
    )

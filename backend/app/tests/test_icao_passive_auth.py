"""Synthetic test-only unit & negative tests for ICAO Doc 9303 Passive Authentication.

IMPORTANT: All X.509 certificates, CSCA anchors, CRLs, CMS SignedData structures,
CscaMasterList containers, and EF.SOD/DG1 payloads in this file are generated
ephemerally in-memory purely for automated testing. They must NEVER be used as
production trust anchors or cited as genuine passport verification evidence.
"""
from datetime import datetime, timedelta, timezone
import hashlib
import os
import sys
from typing import Any, Dict, List, Optional, Tuple

from asn1crypto import algos, cms, core, x509 as asn1_x509
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa
from cryptography.x509.oid import ExtensionOID, NameOID
import pytest

os.environ["ENVIRONMENT"] = "test"
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from app.core.config import Settings  # noqa: E402
from app.services.ai.integration_interfaces import get_configured_icao_verifier  # noqa: E402
from app.services.security.icao_passive_auth import (  # noqa: E402
    CSCA_MASTER_LIST_OID,
    ICAOPassiveAuthVerifier,
    MAX_EF_SOD_BYTES,
    STATUS_CERT_REVOKED,
    STATUS_DATA_GROUP_HASH_MISMATCH,
    STATUS_DATA_GROUP_MISSING,
    STATUS_DG1_MRZ_MISMATCH,
    STATUS_EF_SOD_NOT_PRESENT,
    STATUS_EXPIRED_DS_CERTIFICATE,
    STATUS_INVALID_CMS_SIGNATURE,
    STATUS_INVALID_DS_CERTIFICATE,
    STATUS_MALFORMED_EF_SOD,
    STATUS_NOT_APPLICABLE,
    STATUS_REVOCATION_UNKNOWN,
    STATUS_UNSUPPORTED_ALGORITHM,
    STATUS_UNTRUSTED_CSCA,
    STATUS_VERIFIED,
    _CscaMasterList,
    _DataGroupHash,
    _DataGroupHashes,
    _LDSSecurityObject,
    _parse_der_tlv,
    verify_document_passive_auth,
)

NOW = datetime(2026, 6, 15, 12, 0, 0, tzinfo=timezone.utc)

SYNTH_TD3_MRZ_L1 = "P<UTOTEST<<SYNTHETIC<HOLDER<<<<<<<<<<<<<<<<<"
SYNTH_TD3_MRZ_L2 = "X000000006UTO9001018M3001011<<<<<<<<<<<<<<02"
SYNTH_TD3_MRZ_FULL = SYNTH_TD3_MRZ_L1 + SYNTH_TD3_MRZ_L2

_HASH_MAP = {
    "SHA-1": ("1.3.14.3.2.26", hashlib.sha1, hashes.SHA1),
    "SHA-256": ("2.16.840.1.101.3.4.2.1", hashlib.sha256, hashes.SHA256),
    "SHA-384": ("2.16.840.1.101.3.4.2.2", hashlib.sha384, hashes.SHA384),
    "SHA-512": ("2.16.840.1.101.3.4.2.3", hashlib.sha512, hashes.SHA512),
}


def _der_len(n: int) -> bytes:
    if n < 0x80:
        return bytes([n])
    raw = n.to_bytes((n.bit_length() + 7) // 8, "big")
    return bytes([0x80 | len(raw)]) + raw


def _wrap_tlv(tag_bytes: bytes, content: bytes) -> bytes:
    return tag_bytes + _der_len(len(content)) + content


def _make_dg1(mrz_text: str = SYNTH_TD3_MRZ_FULL) -> bytes:
    return _wrap_tlv(b"\x61", _wrap_tlv(b"\x5f\x1f", mrz_text.encode("ascii")))


def _gen_key(kind: str = "rsa"):
    if kind == "ec":
        return ec.generate_private_key(ec.SECP256R1())
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


def _issue_cert(
    *,
    subject_cn: str,
    issuer_cert: Optional[x509.Certificate],
    issuer_key: Any,
    subject_key: Any,
    is_ca: bool,
    digital_signature: bool = True,
    key_cert_sign: bool = False,
    crl_sign: bool = False,
    include_ku: bool = True,
    include_bc: bool = True,
    days_before: int = 30,
    days_after: int = 365,
    hash_alg: Any = None,
    use_pss: bool = False,
) -> x509.Certificate:
    subj = x509.Name([x509.NameAttribute(NameOID.COUNTRY_NAME, "XX"), x509.NameAttribute(NameOID.COMMON_NAME, subject_cn)])
    issuer = issuer_cert.subject if issuer_cert is not None else subj
    builder = (
        x509.CertificateBuilder()
        .subject_name(subj)
        .issuer_name(issuer)
        .public_key(subject_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(NOW - timedelta(days=days_before))
        .not_valid_after(NOW + timedelta(days=days_after))
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(subject_key.public_key()), critical=False)
    )
    if issuer_cert is not None:
        builder = builder.add_extension(
            x509.AuthorityKeyIdentifier.from_issuer_public_key(issuer_key.public_key()),
            critical=False,
        )
    if include_bc:
        builder = builder.add_extension(x509.BasicConstraints(ca=is_ca, path_length=None), critical=True)
    if include_ku:
        builder = builder.add_extension(
            x509.KeyUsage(
                digital_signature=digital_signature,
                content_commitment=False,
                key_encipherment=False,
                data_encipherment=False,
                key_agreement=False,
                key_cert_sign=key_cert_sign,
                crl_sign=crl_sign,
                encipher_only=False,
                decipher_only=False,
            ),
            critical=True,
        )
    alg = hash_alg if hash_alg is not None else hashes.SHA256()
    if use_pss and isinstance(issuer_key, rsa.RSAPrivateKey):
        return builder.sign(
            issuer_key,
            alg,
            rsa_padding=padding.PSS(mgf=padding.MGF1(alg), salt_length=alg.digest_size),
        )
    return builder.sign(issuer_key, alg)


def _issue_crl(
    issuer_cert: x509.Certificate,
    issuer_key: Any,
    revoked_serials: Optional[List[int]] = None,
    *,
    last_update: Optional[datetime] = None,
    next_update: Optional[datetime] = None,
) -> bytes:
    builder = (
        x509.CertificateRevocationListBuilder()
        .issuer_name(issuer_cert.subject)
        .last_update(last_update or (NOW - timedelta(days=1)))
        .next_update(next_update or (NOW + timedelta(days=7)))
    )
    for serial in revoked_serials or []:
        builder = builder.add_revoked_certificate(
            x509.RevokedCertificateBuilder()
            .serial_number(serial)
            .revocation_date(NOW - timedelta(hours=2))
            .build()
        )
    return builder.sign(issuer_key, hashes.SHA256()).public_bytes(serialization.Encoding.DER)


def _build_lds_bytes(
    data_groups: Dict[str, bytes],
    *,
    hash_name: str = "SHA-256",
    version: int = 0,
) -> bytes:
    hash_oid, hashlib_fn, _ = _HASH_MAP[hash_name]
    entries = []
    for k, v in sorted(data_groups.items()):
        dg_num = int(k.upper().replace("DG", ""))
        entries.append(
            _DataGroupHash(
                {
                    "data_group_number": dg_num,
                    "data_group_hash_value": hashlib_fn(v).digest(),
                }
            )
        )
    lds = _LDSSecurityObject(
        {
            "version": version,
            "hash_algorithm": {"algorithm": hash_oid, "parameters": core.Null()},
            "data_group_hash_values": _DataGroupHashes(entries),
        }
    )
    return lds.dump()


def _sign_cms_signed_data(
    *,
    content_type_oid: str,
    econtent_bytes: bytes,
    signer_cert: x509.Certificate,
    signer_key: Any,
    digest_name: str = "SHA-256",
    sig_mode: str = "rsa_pkcs1",  # rsa_pkcs1 | rsa_pss | ecdsa
    use_ski_sid: bool = False,
    override_md: Optional[bytes] = None,
    corrupt_signature: bool = False,
    extra_certs: Optional[List[x509.Certificate]] = None,
    omit_signed_attrs: bool = False,
) -> bytes:
    digest_oid, hashlib_fn, hash_cls = _HASH_MAP[digest_name]
    md = override_md if override_md is not None else hashlib_fn(econtent_bytes).digest()

    signer_der = signer_cert.public_bytes(serialization.Encoding.DER)
    signer_asn1 = asn1_x509.Certificate.load(signer_der)

    if use_ski_sid:
        ski_val = signer_cert.extensions.get_extension_for_class(x509.SubjectKeyIdentifier).value.digest
        sid = cms.SignerIdentifier({"subject_key_identifier": ski_val})
        si_version = 3
        sd_version = 3
    else:
        sid = cms.SignerIdentifier(
            {
                "issuer_and_serial_number": {
                    "issuer": signer_asn1["tbs_certificate"]["issuer"],
                    "serial_number": signer_cert.serial_number,
                }
            }
        )
        si_version = 1
        sd_version = 3

    if omit_signed_attrs:
        signed_attrs_obj = None
        payload_to_sign = econtent_bytes
    else:
        attrs = cms.CMSAttributes(
            [
                {"type": "content_type", "values": [content_type_oid]},
                {"type": "message_digest", "values": [md]},
            ]
        )
        raw_attrs_der = attrs.dump()
        assert raw_attrs_der[0] == 0x31
        payload_to_sign = raw_attrs_der
        signed_attrs_obj = attrs

    h_inst = hash_cls()
    if sig_mode == "rsa_pss":
        pss_pad = padding.PSS(mgf=padding.MGF1(hash_cls()), salt_length=h_inst.digest_size)
        sig_bytes = signer_key.sign(payload_to_sign, pss_pad, h_inst)
        sig_alg = algos.SignedDigestAlgorithm(
            {
                "algorithm": "1.2.840.113549.1.1.10",
                "parameters": algos.RSASSAPSSParams(
                    {
                        "hash_algorithm": {"algorithm": digest_oid, "parameters": core.Null()},
                        "mask_gen_algorithm": {
                            "algorithm": "1.2.840.113549.1.1.8",
                            "parameters": algos.DigestAlgorithm({"algorithm": digest_oid, "parameters": core.Null()}),
                        },
                        "salt_length": h_inst.digest_size,
                        "trailer_field": 1,
                    }
                ),
            }
        )
    elif sig_mode == "ecdsa":
        ec_oid = {
            "SHA-256": "1.2.840.10045.4.3.2",
            "SHA-384": "1.2.840.10045.4.3.3",
            "SHA-512": "1.2.840.10045.4.3.4",
            "SHA-1": "1.2.840.10045.4.1",
        }[digest_name]
        sig_bytes = signer_key.sign(payload_to_sign, ec.ECDSA(h_inst))
        sig_alg = algos.SignedDigestAlgorithm({"algorithm": ec_oid})
    else:
        rsa_oid = {
            "SHA-256": "1.2.840.113549.1.1.11",
            "SHA-384": "1.2.840.113549.1.1.12",
            "SHA-512": "1.2.840.113549.1.1.13",
            "SHA-1": "1.2.840.113549.1.1.5",
        }[digest_name]
        sig_bytes = signer_key.sign(payload_to_sign, padding.PKCS1v15(), h_inst)
        sig_alg = algos.SignedDigestAlgorithm({"algorithm": rsa_oid, "parameters": core.Null()})

    if corrupt_signature:
        flipped = bytearray(sig_bytes)
        flipped[-1] ^= 0xFF
        sig_bytes = bytes(flipped)

    si_dict = {
        "version": si_version,
        "sid": sid,
        "digest_algorithm": {"algorithm": digest_oid, "parameters": core.Null()},
        "signature_algorithm": sig_alg,
        "signature": sig_bytes,
    }
    if signed_attrs_obj is not None:
        si_dict["signed_attrs"] = signed_attrs_obj

    cert_choices = [cms.CertificateChoices({"certificate": signer_asn1})]
    for exc_cert in extra_certs or []:
        cert_choices.append(
            cms.CertificateChoices({"certificate": asn1_x509.Certificate.load(exc_cert.public_bytes(serialization.Encoding.DER))})
        )

    signed_data = cms.SignedData(
        {
            "version": sd_version,
            "digest_algorithms": [{"algorithm": digest_oid, "parameters": core.Null()}],
            "encap_content_info": {
                "content_type": content_type_oid,
                "content": core.ParsableOctetString(econtent_bytes),
            },
            "certificates": cert_choices,
            "signer_infos": [si_dict],
        }
    )
    ci = cms.ContentInfo({"content_type": "signed_data", "content": signed_data})
    return ci.dump()


def _make_full_chain_fixture(
    *,
    key_kind: str = "rsa",
    ds_days_before: int = 30,
    ds_days_after: int = 365,
    ds_is_ca: bool = False,
    ds_digital_signature: bool = True,
    ds_include_ku: bool = True,
    hash_name: str = "SHA-256",
    sig_mode: str = "rsa_pkcs1",
    lds_oid: str = "2.23.136.1.1.1",
    wrap_77: bool = True,
    use_ski_sid: bool = False,
) -> Dict[str, Any]:
    csca_key = _gen_key(key_kind)
    csca_cert = _issue_cert(
        subject_cn="SYNTHETIC TEST CSCA (NOT PRODUCTION)",
        issuer_cert=None,
        issuer_key=csca_key,
        subject_key=csca_key,
        is_ca=True,
        digital_signature=False,
        key_cert_sign=True,
        crl_sign=True,
    )
    ds_key = _gen_key(key_kind)
    ds_cert = _issue_cert(
        subject_cn="SYNTHETIC TEST DS (NOT PRODUCTION)",
        issuer_cert=csca_cert,
        issuer_key=csca_key,
        subject_key=ds_key,
        is_ca=ds_is_ca,
        digital_signature=ds_digital_signature,
        key_cert_sign=ds_is_ca,
        include_ku=ds_include_ku,
        days_before=ds_days_before,
        days_after=ds_days_after,
    )
    dgs = {"DG1": _make_dg1(), "DG2": b"synthetic-dg2-placeholder-not-real-photo"}
    lds_bytes = _build_lds_bytes(dgs, hash_name=hash_name)
    cms_bytes = _sign_cms_signed_data(
        content_type_oid=lds_oid,
        econtent_bytes=lds_bytes,
        signer_cert=ds_cert,
        signer_key=ds_key,
        digest_name=hash_name,
        sig_mode=sig_mode,
        use_ski_sid=use_ski_sid,
    )
    sod_bytes = _wrap_tlv(b"\x77", cms_bytes) if wrap_77 else cms_bytes
    crl_bytes = _issue_crl(csca_cert, csca_key)
    return {
        "csca_key": csca_key,
        "csca_cert": csca_cert,
        "csca_pem": csca_cert.public_bytes(serialization.Encoding.PEM),
        "ds_key": ds_key,
        "ds_cert": ds_cert,
        "dgs": dgs,
        "lds_bytes": lds_bytes,
        "cms_bytes": cms_bytes,
        "sod_bytes": sod_bytes,
        "crl_bytes": crl_bytes,
    }


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

def test_valid_synthetic_rsa_pkcs1_both_lds_oids_and_ski():
    for oid in ("2.23.136.1.1.1", "1.3.27.1.1.1"):
        fx = _make_full_chain_fixture(lds_oid=oid, wrap_77=True, use_ski_sid=(oid == "1.3.27.1.1.1"))
        verifier = ICAOPassiveAuthVerifier(
            csca_cert_bytes=[fx["csca_pem"]],
            crl_bytes_list=[fx["crl_bytes"]],
            revocation_required=True,
        )
        res = verifier.verify_passive_auth(
            fx["sod_bytes"],
            fx["dgs"],
            expected_mrz_text=f"{SYNTH_TD3_MRZ_L1}\n{SYNTH_TD3_MRZ_L2}",
            verification_time=NOW,
        )
        assert res["verified"] is True
        assert res["document_authenticity_verified"] is True
        assert res["status"] == STATUS_VERIFIED
        assert res["lds_content_type_oid"] == oid
        assert res["dg1_mrz_binding"] == "MATCH"
        assert res["revocation_status"] == "GOOD"
        assert res["checked_dgs"] == ["DG1", "DG2"]


def test_valid_rsa_pss_and_ecdsa_verification():
    fx_pss = _make_full_chain_fixture(key_kind="rsa", sig_mode="rsa_pss", hash_name="SHA-256", wrap_77=False)
    v_pss = ICAOPassiveAuthVerifier(csca_cert_bytes=[fx_pss["csca_pem"]], crl_bytes_list=[fx_pss["crl_bytes"]])
    res_pss = v_pss.verify_passive_auth(fx_pss["sod_bytes"], fx_pss["dgs"], verification_time=NOW)
    assert res_pss["verified"] is True
    assert res_pss["signature_algorithm"] == "RSA-PSS-SHA-256"

    fx_ec = _make_full_chain_fixture(key_kind="ec", sig_mode="ecdsa", hash_name="SHA-384")
    v_ec = ICAOPassiveAuthVerifier(csca_cert_bytes=[fx_ec["csca_pem"]], crl_bytes_list=[fx_ec["crl_bytes"]])
    res_ec = v_ec.verify_passive_auth(fx_ec["sod_bytes"], fx_ec["dgs"], verification_time=NOW)
    assert res_ec["verified"] is True
    assert res_ec["signature_algorithm"] == "ECDSA-SHA-384"


def test_master_list_loading_and_csca_link_certificate():
    old_csca_key = _gen_key("rsa")
    old_csca = _issue_cert(
        subject_cn="SYNTHETIC OLD CSCA",
        issuer_cert=None,
        issuer_key=old_csca_key,
        subject_key=old_csca_key,
        is_ca=True,
        digital_signature=False,
        key_cert_sign=True,
        crl_sign=True,
    )
    new_csca_key = _gen_key("rsa")
    new_csca = _issue_cert(
        subject_cn="SYNTHETIC NEW CSCA",
        issuer_cert=None,
        issuer_key=new_csca_key,
        subject_key=new_csca_key,
        is_ca=True,
        digital_signature=False,
        key_cert_sign=True,
        crl_sign=True,
    )
    link_cert = _issue_cert(
        subject_cn="SYNTHETIC NEW CSCA",
        issuer_cert=old_csca,
        issuer_key=old_csca_key,
        subject_key=new_csca_key,
        is_ca=True,
        digital_signature=False,
        key_cert_sign=True,
        crl_sign=True,
    )
    ds_key = _gen_key("rsa")
    ds_cert = _issue_cert(
        subject_cn="SYNTHETIC LINKED DS",
        issuer_cert=new_csca,
        issuer_key=new_csca_key,
        subject_key=ds_key,
        is_ca=False,
        digital_signature=True,
    )
    dgs = {"DG1": _make_dg1()}
    lds = _build_lds_bytes(dgs)
    sod = _wrap_tlv(b"\x77", _sign_cms_signed_data(content_type_oid="2.23.136.1.1.1", econtent_bytes=lds, signer_cert=ds_cert, signer_key=ds_key))

    link_verifier = ICAOPassiveAuthVerifier(
        csca_cert_bytes=[old_csca.public_bytes(serialization.Encoding.PEM)],
        csca_link_cert_bytes=[link_cert.public_bytes(serialization.Encoding.PEM)],
        crl_bytes_list=[_issue_crl(old_csca, old_csca_key), _issue_crl(new_csca, new_csca_key)],
        revocation_required=True,
    )
    res_link = link_verifier.verify_passive_auth(sod, dgs, verification_time=NOW)
    assert res_link["verified"] is True
    assert res_link["chain_depth"] == 2

    # Master List CMS loading anchored to an independent MLSC root
    mlsc_root_key = _gen_key("rsa")
    mlsc_root = _issue_cert(
        subject_cn="SYNTHETIC UN CSCA TEST",
        issuer_cert=None,
        issuer_key=mlsc_root_key,
        subject_key=mlsc_root_key,
        is_ca=True,
        digital_signature=False,
        key_cert_sign=True,
        crl_sign=True,
    )
    mlsc_signer_key = _gen_key("rsa")
    mlsc_signer = _issue_cert(
        subject_cn="SYNTHETIC MLSC TEST",
        issuer_cert=mlsc_root,
        issuer_key=mlsc_root_key,
        subject_key=mlsc_signer_key,
        is_ca=False,
        digital_signature=True,
    )
    ml_payload = _CscaMasterList(
        {
            "version": 0,
            "cert_list": [core.Any.load(new_csca.public_bytes(serialization.Encoding.DER))],
        }
    ).dump()
    ml_cms = _sign_cms_signed_data(
        content_type_oid=CSCA_MASTER_LIST_OID,
        econtent_bytes=ml_payload,
        signer_cert=mlsc_signer,
        signer_key=mlsc_signer_key,
    )
    ml_verifier = ICAOPassiveAuthVerifier.from_master_list(
        ml_cms,
        [mlsc_root.public_bytes(serialization.Encoding.PEM)],
        verification_time=NOW,
        crl_bytes_list=[_issue_crl(new_csca, new_csca_key)],
        revocation_required=True,
    )
    assert ml_verifier.verify_passive_auth(sod, dgs, verification_time=NOW)["verified"] is True

    # Rogue MLSC anchor must reject the Master List
    with pytest.raises(ValueError, match="anchor chain validation"):
        ICAOPassiveAuthVerifier.from_master_list(
            ml_cms,
            [old_csca.public_bytes(serialization.Encoding.PEM)],
            verification_time=NOW,
        )


def test_tampered_ef_sod_and_invalid_cms_signature():
    fx = _make_full_chain_fixture(wrap_77=False)
    v = ICAOPassiveAuthVerifier(csca_cert_bytes=[fx["csca_pem"]], crl_bytes_list=[fx["crl_bytes"]])

    # Corrupt CMS signature bytes directly
    bad_sig_cms = _sign_cms_signed_data(
        content_type_oid="2.23.136.1.1.1",
        econtent_bytes=fx["lds_bytes"],
        signer_cert=fx["ds_cert"],
        signer_key=fx["ds_key"],
        corrupt_signature=True,
    )
    assert v.verify_passive_auth(bad_sig_cms, fx["dgs"], verification_time=NOW)["status"] == STATUS_INVALID_CMS_SIGNATURE

    # Tamper messageDigest attribute
    bad_md_cms = _sign_cms_signed_data(
        content_type_oid="2.23.136.1.1.1",
        econtent_bytes=fx["lds_bytes"],
        signer_cert=fx["ds_cert"],
        signer_key=fx["ds_key"],
        override_md=b"\x00" * 32,
    )
    assert v.verify_passive_auth(bad_md_cms, fx["dgs"], verification_time=NOW)["status"] == STATUS_INVALID_CMS_SIGNATURE

    # Flip byte in serialized EF.SOD -> either MALFORMED_EF_SOD or INVALID_CMS_SIGNATURE (never verified)
    tampered = bytearray(fx["sod_bytes"])
    tampered[-10] ^= 0x55
    t_res = v.verify_passive_auth(bytes(tampered), fx["dgs"], verification_time=NOW)
    assert t_res["verified"] is False
    assert t_res["status"] in (STATUS_MALFORMED_EF_SOD, STATUS_INVALID_CMS_SIGNATURE, STATUS_DATA_GROUP_HASH_MISMATCH)


def test_untrusted_csca_invalid_and_expired_ds_cert():
    fx = _make_full_chain_fixture()
    other_csca_key = _gen_key("rsa")
    other_csca = _issue_cert(
        subject_cn="ROGUE CSCA",
        issuer_cert=None,
        issuer_key=other_csca_key,
        subject_key=other_csca_key,
        is_ca=True,
        digital_signature=False,
        key_cert_sign=True,
        crl_sign=True,
    )
    untrusted_v = ICAOPassiveAuthVerifier(csca_cert_bytes=[other_csca.public_bytes(serialization.Encoding.PEM)])
    assert untrusted_v.verify_passive_auth(fx["sod_bytes"], fx["dgs"], verification_time=NOW)["status"] == STATUS_UNTRUSTED_CSCA

    # CA cert masquerading as DS cert -> INVALID_DS_CERTIFICATE
    fx_ca_ds = _make_full_chain_fixture(ds_is_ca=True)
    v_ca_ds = ICAOPassiveAuthVerifier(csca_cert_bytes=[fx_ca_ds["csca_pem"]], crl_bytes_list=[fx_ca_ds["crl_bytes"]])
    assert v_ca_ds.verify_passive_auth(fx_ca_ds["sod_bytes"], fx_ca_ds["dgs"], verification_time=NOW)["status"] == STATUS_INVALID_DS_CERTIFICATE

    # DS cert missing KeyUsage -> INVALID_DS_CERTIFICATE
    fx_no_ku = _make_full_chain_fixture(ds_include_ku=False)
    v_no_ku = ICAOPassiveAuthVerifier(csca_cert_bytes=[fx_no_ku["csca_pem"]], crl_bytes_list=[fx_no_ku["crl_bytes"]])
    assert v_no_ku.verify_passive_auth(fx_no_ku["sod_bytes"], fx_no_ku["dgs"], verification_time=NOW)["status"] == STATUS_INVALID_DS_CERTIFICATE

    # Expired DS cert -> EXPIRED_DS_CERTIFICATE
    fx_exp = _make_full_chain_fixture(ds_days_before=30, ds_days_after=-1)
    v_exp = ICAOPassiveAuthVerifier(csca_cert_bytes=[fx_exp["csca_pem"]], crl_bytes_list=[fx_exp["crl_bytes"]])
    assert v_exp.verify_passive_auth(fx_exp["sod_bytes"], fx_exp["dgs"], verification_time=NOW)["status"] == STATUS_EXPIRED_DS_CERTIFICATE


def test_revocation_revoked_expired_crl_and_missing_required_crl():
    fx = _make_full_chain_fixture()

    # Revoked DS cert
    rev_crl = _issue_crl(fx["csca_cert"], fx["csca_key"], revoked_serials=[fx["ds_cert"].serial_number])
    v_rev = ICAOPassiveAuthVerifier(csca_cert_bytes=[fx["csca_pem"]], crl_bytes_list=[rev_crl], revocation_required=True)
    assert v_rev.verify_passive_auth(fx["sod_bytes"], fx["dgs"], verification_time=NOW)["status"] == STATUS_CERT_REVOKED

    # Expired CRL with revocation_required=True -> REVOCATION_UNKNOWN
    exp_crl = _issue_crl(
        fx["csca_cert"],
        fx["csca_key"],
        last_update=NOW - timedelta(days=10),
        next_update=NOW - timedelta(days=1),
    )
    v_exp_crl = ICAOPassiveAuthVerifier(csca_cert_bytes=[fx["csca_pem"]], crl_bytes_list=[exp_crl], revocation_required=True)
    assert v_exp_crl.verify_passive_auth(fx["sod_bytes"], fx["dgs"], verification_time=NOW)["status"] == STATUS_REVOCATION_UNKNOWN

    # Missing required CRL -> REVOCATION_UNKNOWN (never silently accepted!)
    v_no_crl = ICAOPassiveAuthVerifier(csca_cert_bytes=[fx["csca_pem"]], revocation_required=True)
    assert v_no_crl.verify_passive_auth(fx["sod_bytes"], fx["dgs"], verification_time=NOW)["status"] == STATUS_REVOCATION_UNKNOWN


def test_missing_dg_tampered_dg1_unsigned_extra_dg_and_mrz_mismatch():
    fx = _make_full_chain_fixture()
    v = ICAOPassiveAuthVerifier(csca_cert_bytes=[fx["csca_pem"]], crl_bytes_list=[fx["crl_bytes"]])

    # Missing DG2
    assert v.verify_passive_auth(fx["sod_bytes"], {"DG1": fx["dgs"]["DG1"]}, verification_time=NOW)["status"] == STATUS_DATA_GROUP_MISSING

    # Tampered DG1
    bad_dgs = dict(fx["dgs"])
    bad_dgs["DG1"] = _make_dg1(SYNTH_TD3_MRZ_FULL[:-1] + "9")
    assert v.verify_passive_auth(fx["sod_bytes"], bad_dgs, verification_time=NOW)["status"] == STATUS_DATA_GROUP_HASH_MISMATCH

    # Unsigned extra DG smuggled alongside signed DGs
    extra_dgs = dict(fx["dgs"])
    extra_dgs["DG3"] = b"unsigned-extra"
    assert v.verify_passive_auth(fx["sod_bytes"], extra_dgs, verification_time=NOW)["status"] == STATUS_DATA_GROUP_HASH_MISMATCH

    # DG1 <-> MRZ mismatch
    mrz_bad = v.verify_passive_auth(
        fx["sod_bytes"],
        fx["dgs"],
        expected_mrz_text="P<UTOOTHER<<HOLDER<<<<<<<<<<<<<<<<<<<<<<<<<<X000000006UTO9001018M3001011<<<<<<<<<<<<<<02",
        verification_time=NOW,
    )
    assert mrz_bad["status"] == STATUS_DG1_MRZ_MISMATCH


def test_unsupported_hash_algorithm_malformed_der_oversized_and_trailing_garbage():
    fx = _make_full_chain_fixture()
    v = ICAOPassiveAuthVerifier(csca_cert_bytes=[fx["csca_pem"]], crl_bytes_list=[fx["crl_bytes"]])

    # SHA-1 rejected
    fx_sha1 = _make_full_chain_fixture(hash_name="SHA-1", sig_mode="rsa_pkcs1")
    v_sha1 = ICAOPassiveAuthVerifier(csca_cert_bytes=[fx_sha1["csca_pem"]], crl_bytes_list=[fx_sha1["crl_bytes"]])
    assert v_sha1.verify_passive_auth(fx_sha1["sod_bytes"], fx_sha1["dgs"], verification_time=NOW)["status"] == STATUS_UNSUPPORTED_ALGORITHM

    # Indefinite-length BER rejected
    assert v.verify_passive_auth(b"\x30\x80\x02\x01\x01\x00\x00", fx["dgs"], verification_time=NOW)["status"] == STATUS_MALFORMED_EF_SOD

    # Random malformed bytes rejected
    assert v.verify_passive_auth(b"\x30\x05\xff\xff", fx["dgs"], verification_time=NOW)["status"] == STATUS_MALFORMED_EF_SOD

    # Trailing garbage rejected
    assert v.verify_passive_auth(fx["sod_bytes"] + b"\x00", fx["dgs"], verification_time=NOW)["status"] == STATUS_MALFORMED_EF_SOD

    # Oversized input rejected
    assert v.verify_passive_auth(b"\x30" * (MAX_EF_SOD_BYTES + 1), fx["dgs"], verification_time=NOW)["status"] == STATUS_MALFORMED_EF_SOD

    # Missing signedAttrs rejected
    no_sa = _sign_cms_signed_data(
        content_type_oid="2.23.136.1.1.1",
        econtent_bytes=fx["lds_bytes"],
        signer_cert=fx["ds_cert"],
        signer_key=fx["ds_key"],
        omit_signed_attrs=True,
    )
    assert v.verify_passive_auth(no_sa, fx["dgs"], verification_time=NOW)["status"] == STATUS_MALFORMED_EF_SOD


def test_optical_only_and_unconfigured_trust_store_fail_closed():
    fx = _make_full_chain_fixture()

    # Optical-only passport without EF.SOD -> EF_SOD_NOT_PRESENT
    opt_passport = verify_document_passive_auth("PASSPORT", sod_bytes=None)
    assert opt_passport["verified"] is False
    assert opt_passport["status"] == STATUS_EF_SOD_NOT_PRESENT

    # Optical-only PAN -> NOT_APPLICABLE
    opt_pan = verify_document_passive_auth("TAX_IDENTITY_PAN", sod_bytes=None)
    assert opt_pan["verified"] is False
    assert opt_pan["status"] == STATUS_NOT_APPLICABLE

    # EF.SOD present but no trust store -> UNTRUSTED_CSCA
    no_store = verify_document_passive_auth("PASSPORT", sod_bytes=fx["sod_bytes"], data_groups=fx["dgs"], verifier=None)
    assert no_store["verified"] is False
    assert no_store["status"] == STATUS_UNTRUSTED_CSCA

    empty_verifier = ICAOPassiveAuthVerifier()
    assert empty_verifier.verify_passive_auth(fx["sod_bytes"], fx["dgs"], verification_time=NOW)["status"] == STATUS_UNTRUSTED_CSCA

    # Default config returns None (fail-closed)
    assert get_configured_icao_verifier(verification_time=NOW) is None

    s = Settings(ENVIRONMENT="test")
    assert s.ICAO_MASTER_LIST_PATH is None
    assert s.ICAO_MLSC_ANCHOR_PATH is None
    assert s.ICAO_CRL_DIR is None
    assert s.ICAO_REVOCATION_REQUIRED is True


def test_icao_path_length_constraint_enforced():
    """Synthetic test: path_length=0 intermediate CA cannot sit above another non-self-issued CA."""
    root_key = _gen_key("rsa")
    root_cert = _issue_cert(
        subject_cn="SYNTH-ROOT-PL",
        issuer_cert=None,
        issuer_key=root_key,
        subject_key=root_key,
        is_ca=True,
        digital_signature=False,
        key_cert_sign=True,
        crl_sign=True,
    )
    mid_key = _gen_key("rsa")
    mid_subj = x509.Name([x509.NameAttribute(NameOID.COUNTRY_NAME, "XX"), x509.NameAttribute(NameOID.COMMON_NAME, "SYNTH-MID-PL0")])
    mid_cert = (
        x509.CertificateBuilder()
        .subject_name(mid_subj)
        .issuer_name(root_cert.subject)
        .public_key(mid_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(NOW - timedelta(days=10))
        .not_valid_after(NOW + timedelta(days=100))
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(mid_key.public_key()), critical=False)
        .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(root_key.public_key()), critical=False)
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=False, content_commitment=False, key_encipherment=False,
                data_encipherment=False, key_agreement=False, key_cert_sign=True,
                crl_sign=True, encipher_only=False, decipher_only=False,
            ),
            critical=True,
        )
        .sign(root_key, hashes.SHA256())
    )
    sub_key = _gen_key("rsa")
    sub_cert = _issue_cert(
        subject_cn="SYNTH-SUB-CA",
        issuer_cert=mid_cert,
        issuer_key=mid_key,
        subject_key=sub_key,
        is_ca=True,
        digital_signature=False,
        key_cert_sign=True,
        crl_sign=True,
    )
    ds_key = _gen_key("rsa")
    ds_cert = _issue_cert(
        subject_cn="SYNTH-DS-DEEP",
        issuer_cert=sub_cert,
        issuer_key=sub_key,
        subject_key=ds_key,
        is_ca=False,
        digital_signature=True,
    )
    dgs = {"DG1": _make_dg1()}
    lds = _build_lds_bytes(dgs)
    sod = _sign_cms_signed_data(
        content_type_oid="2.23.136.1.1.1",
        econtent_bytes=lds,
        signer_cert=ds_cert,
        signer_key=ds_key,
    )
    verifier = ICAOPassiveAuthVerifier(
        csca_cert_bytes=[root_cert.public_bytes(serialization.Encoding.DER)],
        csca_link_cert_bytes=[
            mid_cert.public_bytes(serialization.Encoding.DER),
            sub_cert.public_bytes(serialization.Encoding.DER),
        ],
        revocation_required=False,
    )
    res = verifier.verify_passive_auth(sod, dgs, verification_time=NOW)
    assert res["verified"] is False
    assert res["status"] == STATUS_UNSUPPORTED_ALGORITHM
    assert "pathLenConstraint" in res["reason"]


def _build_custom_crl(
    issuer_cert: x509.Certificate,
    issuer_key: Any,
    *,
    aki_key: Any = None,
    revoked_serials: Optional[List[int]] = None,
    delta_base_number: Optional[int] = None,
    only_ca_certs: bool = False,
) -> bytes:
    builder = (
        x509.CertificateRevocationListBuilder()
        .issuer_name(issuer_cert.subject)
        .last_update(NOW - timedelta(days=1))
        .next_update(NOW + timedelta(days=7))
    )
    if aki_key is not None:
        builder = builder.add_extension(
            x509.AuthorityKeyIdentifier.from_issuer_public_key(aki_key.public_key()),
            critical=False,
        )
    if delta_base_number is not None:
        builder = builder.add_extension(x509.DeltaCRLIndicator(delta_base_number), critical=True)
    if only_ca_certs:
        builder = builder.add_extension(
            x509.IssuingDistributionPoint(
                full_name=None,
                relative_name=None,
                only_contains_user_certs=False,
                only_contains_ca_certs=True,
                only_some_reasons=None,
                indirect_crl=False,
                only_contains_attribute_certs=False,
            ),
            critical=True,
        )
    for serial in revoked_serials or []:
        builder = builder.add_revoked_certificate(
            x509.RevokedCertificateBuilder()
            .serial_number(serial)
            .revocation_date(NOW - timedelta(hours=1))
            .build()
        )
    return builder.sign(issuer_key, hashes.SHA256()).public_bytes(serialization.Encoding.DER)


def test_icao_rejects_delta_crl_mismatched_aki_and_ca_scoped_crl():
    """Synthetic test: delta CRLs, wrong-key AKI CRLs, and CA-only IDP CRLs cannot prove DS non-revocation."""
    csca_key = _gen_key("rsa")
    csca_cert = _issue_cert(
        subject_cn="SYNTH-CSCA-CRL-SCOPE",
        issuer_cert=None,
        issuer_key=csca_key,
        subject_key=csca_key,
        is_ca=True,
        digital_signature=False,
        key_cert_sign=True,
        crl_sign=True,
    )
    other_key = _gen_key("rsa")
    ds_key = _gen_key("rsa")
    ds_cert = _issue_cert(
        subject_cn="SYNTH-DS-CRL-SCOPE",
        issuer_cert=csca_cert,
        issuer_key=csca_key,
        subject_key=ds_key,
        is_ca=False,
        digital_signature=True,
    )
    dgs = {"DG1": _make_dg1()}
    lds = _build_lds_bytes(dgs)
    sod = _sign_cms_signed_data(
        content_type_oid="2.23.136.1.1.1",
        econtent_bytes=lds,
        signer_cert=ds_cert,
        signer_key=ds_key,
    )
    csca_der = csca_cert.public_bytes(serialization.Encoding.DER)

    # 1. Delta CRL rejected
    delta_crl = _build_custom_crl(csca_cert, csca_key, aki_key=csca_key, delta_base_number=1)
    r_delta = ICAOPassiveAuthVerifier(csca_cert_bytes=[csca_der], crl_bytes_list=[delta_crl], revocation_required=True).verify_passive_auth(sod, dgs, verification_time=NOW)
    assert r_delta["verified"] is False
    assert r_delta["status"] == STATUS_REVOCATION_UNKNOWN

    # 2. Mismatched AKI on CRL (same-DN rollover safety)
    bad_aki_crl = _build_custom_crl(csca_cert, csca_key, aki_key=other_key)
    r_aki = ICAOPassiveAuthVerifier(csca_cert_bytes=[csca_der], crl_bytes_list=[bad_aki_crl], revocation_required=True).verify_passive_auth(sod, dgs, verification_time=NOW)
    assert r_aki["verified"] is False
    assert r_aki["status"] == STATUS_REVOCATION_UNKNOWN

    # 3. CA-only IssuingDistributionPoint CRL cannot cover end-entity DS cert
    ca_only_crl = _build_custom_crl(csca_cert, csca_key, aki_key=csca_key, only_ca_certs=True)
    r_scope = ICAOPassiveAuthVerifier(csca_cert_bytes=[csca_der], crl_bytes_list=[ca_only_crl], revocation_required=True).verify_passive_auth(sod, dgs, verification_time=NOW)
    assert r_scope["verified"] is False
    assert r_scope["status"] == STATUS_REVOCATION_UNKNOWN


def test_icao_master_list_rejects_revoked_mlsc_signer():
    """Synthetic test: from_master_list rejects a CscaMasterList whose signer cert is revoked on supplied CRL."""
    un_key = _gen_key("rsa")
    un_cert = _issue_cert(
        subject_cn="SYNTH-UN-CSCA-ML",
        issuer_cert=None,
        issuer_key=un_key,
        subject_key=un_key,
        is_ca=True,
        digital_signature=False,
        key_cert_sign=True,
        crl_sign=True,
    )
    mlsc_key = _gen_key("rsa")
    mlsc_cert = _issue_cert(
        subject_cn="SYNTH-MLSC-REVOKED",
        issuer_cert=un_cert,
        issuer_key=un_key,
        subject_key=mlsc_key,
        is_ca=False,
        digital_signature=True,
    )
    csca_key = _gen_key("rsa")
    csca_cert = _issue_cert(
        subject_cn="SYNTH-COUNTRY-CSCA",
        issuer_cert=None,
        issuer_key=csca_key,
        subject_key=csca_key,
        is_ca=True,
        digital_signature=False,
        key_cert_sign=True,
        crl_sign=True,
    )
    ml_payload = _CscaMasterList(
        {"version": 0, "cert_list": [core.Any.load(csca_cert.public_bytes(serialization.Encoding.DER))]}
    ).dump()
    ml_cms = _sign_cms_signed_data(
        content_type_oid=CSCA_MASTER_LIST_OID,
        econtent_bytes=ml_payload,
        signer_cert=mlsc_cert,
        signer_key=mlsc_key,
    )
    revoking_crl = _build_custom_crl(
        un_cert, un_key, aki_key=un_key, revoked_serials=[mlsc_cert.serial_number]
    )
    with pytest.raises(ValueError, match="revoked"):
        ICAOPassiveAuthVerifier.from_master_list(
            ml_cms,
            [un_cert.public_bytes(serialization.Encoding.DER)],
            verification_time=NOW,
            crl_bytes_list=[revoking_crl],
        )

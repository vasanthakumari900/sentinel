"""Deterministic Evidence-Based Trust Assessment Engine (Phase C).

Strictly distinct from:
- V9 `RiskAggregationEngine` (kept untouched for backward compatibility).
- Phase B/B.1 `DecisionEngine` (remains authoritative for PASS / REVIEW / FAIL).

Design principles:
- Seven explicitly defined evidence categories with configurable, justified
  (marked provisional until real-world benchmark calibration) weights summing to 1.00.
- No single category exceeds 0.25 weight (prevents dominance).
- Deduplicates evidence items by `(category, verification_method, source_document)`
  so repeated records cannot inflate scores.
- Keeps trust_score, evidence_completeness, verification_coverage,
  confidence_indicator, and authenticity_verified strictly separate.
- Missing/unavailable evidence earns 0.0 points and NEVER counts as verified
  coverage or as evidence of fraud.
- OCR-only MRZ mismatches, missing CSCA trust material, unanchored CMS failures,
  heuristic image anomalies, and uncalibrated biometrics never establish fraud
  or verified authenticity.
- Zero simulated government integrations; zero fabricated liveness/PAD checks.
"""
from datetime import datetime, timezone
import re
from typing import Any, Dict, List, Optional, Tuple

from app.services.security.pii_redactor import sanitize_audit_text

TRUST_POLICY_VERSION = "sentinel-trust-v1.0"
TRUST_ENGINE_VERSION = "evidence-trust-engine-1.0.0"

# Evidence states
ST_VERIFIED = "VERIFIED"
ST_FAILED = "FAILED"
ST_INCONCLUSIVE = "INCONCLUSIVE"
ST_NOT_AVAILABLE = "NOT_AVAILABLE"
ST_NOT_APPLICABLE = "NOT_APPLICABLE"

# Categories
CAT_INTEGRITY = "DOCUMENT_INTEGRITY"
CAT_STRUCTURE = "DOCUMENT_STRUCTURE"
CAT_CONSISTENCY = "IDENTITY_CONSISTENCY"
CAT_CRYPTO = "CRYPTOGRAPHIC_VERIFICATION"
CAT_FORENSICS = "IMAGE_FORENSICS"
CAT_BIOMETRICS = "BIOMETRIC_VERIFICATION"
CAT_EXTERNAL = "EXTERNAL_VERIFICATION"

ALL_CATEGORIES = (
    CAT_INTEGRITY,
    CAT_STRUCTURE,
    CAT_CONSISTENCY,
    CAT_CRYPTO,
    CAT_FORENSICS,
    CAT_BIOMETRICS,
    CAT_EXTERNAL,
)

# Configurable provisional policy weights (sum = 1.00, max single weight = 0.25)
DEFAULT_POLICY_WEIGHTS: Dict[str, Dict[str, Any]] = {
    CAT_CRYPTO: {
        "weight": 0.25,
        "provisional": True,
        "label": "Cryptographic Verification",
        "justification": "Highest evidentiary weight for verifiable issuer signatures (ICAO EF.SOD PA / signed QR with verified key). Provisional until benchmark calibration.",
    },
    CAT_EXTERNAL: {
        "weight": 0.20,
        "provisional": True,
        "label": "External Authoritative Verification",
        "justification": "Reserved for independent authoritative issuer responses. Not implemented offline (earns 0.0 honestly without penalty or simulation).",
    },
    CAT_INTEGRITY: {
        "weight": 0.15,
        "provisional": True,
        "label": "Document Integrity",
        "justification": "Local SHA-256 original-byte integrity and original-vs-processed provenance. Verifies stored evidence integrity, not external issuer origin.",
    },
    CAT_CONSISTENCY: {
        "weight": 0.15,
        "provisional": True,
        "label": "Identity Consistency",
        "justification": "MRZ check-digit syntax, MRZ-OCR agreement, and pairwise cross-document field consistency. OCR-only discrepancies stay INCONCLUSIVE.",
    },
    CAT_STRUCTURE: {
        "weight": 0.10,
        "provisional": True,
        "label": "Document Structure",
        "justification": "Classification, boundary detection, image quality, OCR extraction status, and structured field presence (readiness, not authenticity).",
    },
    CAT_FORENSICS: {
        "weight": 0.10,
        "provisional": True,
        "label": "Image Forensics",
        "justification": "Diagnostic pixel/frequency heuristics (ELA, Noise, ORB, FFT). Uncalibrated indicators are capped and never independently prove forgery.",
    },
    CAT_BIOMETRICS: {
        "weight": 0.05,
        "provisional": True,
        "label": "Biometric Verification",
        "justification": "Kept intentionally low until calibrated facial embeddings and real liveness/PAD detection are integrated. Respects consent withdrawal.",
    },
}

# Reliability-to-support factor for VERIFIED items (uncalibrated heuristics strictly capped at 0.40)
_RELIABILITY_FACTOR: Dict[str, float] = {
    "CRYPTOGRAPHIC_AUTHORITATIVE": 1.00,
    "EXTERNAL_AUTHORITATIVE": 1.00,
    "DETERMINISTIC_STRUCTURAL": 0.75,
    "CORROBORATED_CONSISTENCY": 0.70,
    "HEURISTIC_UNCALIBRATED": 0.40,
    "UNAVAILABLE": 0.00,
}

# Configurable score-band thresholds (provisional)
DEFAULT_BAND_THRESHOLDS = {
    "HIGH_EVIDENCE_SUPPORT": 75.0,
    "MODERATE_EVIDENCE_SUPPORT": 45.0,
    "LIMITED_EVIDENCE_SUPPORT": 15.0,
}

_SUPPORTED_ID_STATES = frozenset(
    {"PASSPORT", "NATIONAL_ID", "DRIVING_LICENSE", "OTHER_SUPPORTED_ID"}
)
_PA_CRITICAL_FAILS = frozenset(
    {"INVALID_CMS_SIGNATURE", "DATA_GROUP_HASH_MISMATCH", "CERT_REVOKED", "DG1_MRZ_MISMATCH"}
)
_QR_CRYPTO_INVALID = frozenset({"INVALID", "SIGNATURE_INVALID", "FAILED", "TAMPERED"})
_PATH_HINT_RE = re.compile(r"[A-Za-z]:\\[^\s]+|/(?:app|tmp|var|etc|home|users)/[^\s]+", re.IGNORECASE)
_AADHAAR_HINT_RE = re.compile(r"\b\d{4}[\s-]\d{4}[\s-]\d{4}\b|\b\d{12}\b")


def _safe_text(value: Any, max_len: int = 360) -> str:
    if value is None:
        return ""
    cleaned = _PATH_HINT_RE.sub("[REDACTED_PATH]", str(value))
    cleaned = _AADHAAR_HINT_RE.sub("[REDACTED_ID]", cleaned)
    return sanitize_audit_text(cleaned, max_len=max_len) or ""


def _doc_class_state(doc: Dict[str, Any]) -> str:
    cls_info = doc.get("classification") or {}
    if isinstance(cls_info, dict) and cls_info.get("classification_state"):
        return str(cls_info["classification_state"]).strip().upper()
    ocr_cls = (doc.get("ocr_out") or {}).get("classification") or {}
    if isinstance(ocr_cls, dict) and ocr_cls.get("classification_state"):
        return str(ocr_cls["classification_state"]).strip().upper()
    raw = str(doc.get("doc_type") or "").strip().upper()
    if raw == "PASSPORT":
        return "PASSPORT"
    if raw in ("NATIONAL_ID_AADHAAR", "TAX_IDENTITY_PAN"):
        return "NATIONAL_ID"
    if raw in ("DRIVING_LICENCE", "DRIVING_LICENSE"):
        return "DRIVING_LICENSE"
    if raw == "OTHER_SUPPORTED_ID":
        return "OTHER_SUPPORTED_ID"
    return "UNKNOWN"


def _make_item(
    *,
    evidence_id: str,
    category: str,
    evidence_source: str,
    verification_method: str,
    verification_status: str,
    timestamp: str,
    independent_verification: bool,
    cryptographic_verification: bool,
    reliability_classification: str,
    applicable_document_type: str,
    evidence_reference: Optional[str],
    reason: str,
    limitations: List[str],
    policy_version: str,
) -> Dict[str, Any]:
    return {
        "evidence_id": evidence_id,
        "category": category,
        "evidence_source": evidence_source,
        "verification_method": verification_method,
        "verification_status": verification_status,
        "verification_timestamp": timestamp,
        "independent_verification": bool(independent_verification),
        "cryptographic_verification": bool(cryptographic_verification),
        "reliability_classification": reliability_classification,
        "applicable_document_type": applicable_document_type or "UNKNOWN",
        "evidence_reference": _safe_text(evidence_reference, 120) if evidence_reference else None,
        "reason": _safe_text(reason, 360),
        "limitations": [_safe_text(lim, 240) for lim in limitations if lim],
        "policy_version": policy_version,
    }


def _status_priority_for_dedup(item: Dict[str, Any]) -> Tuple[int, int, int]:
    """When duplicate `(category, method, doc)` entries arrive, prefer authoritative/failed deterministically."""
    st = item["verification_status"]
    st_rank = {
        ST_FAILED: 5,
        ST_VERIFIED: 4,
        ST_INCONCLUSIVE: 3,
        ST_NOT_AVAILABLE: 2,
        ST_NOT_APPLICABLE: 1,
    }.get(st, 0)
    crypto_rank = 1 if item["cryptographic_verification"] else 0
    indep_rank = 1 if item["independent_verification"] else 0
    return (crypto_rank, indep_rank, st_rank)


class EvidenceTrustEngine:
    """Deterministic, explainable Phase C evidence-based trust scoring engine."""

    POLICY_VERSION = TRUST_POLICY_VERSION
    ENGINE_VERSION = TRUST_ENGINE_VERSION

    @classmethod
    def get_policy_metadata(cls) -> Dict[str, Any]:
        return {
            "policy_version": cls.POLICY_VERSION,
            "engine_version": cls.ENGINE_VERSION,
            "categories": DEFAULT_POLICY_WEIGHTS,
            "total_weight": round(sum(c["weight"] for c in DEFAULT_POLICY_WEIGHTS.values()), 4),
            "max_single_category_weight": max(c["weight"] for c in DEFAULT_POLICY_WEIGHTS.values()),
            "band_thresholds": DEFAULT_BAND_THRESHOLDS,
            "reliability_factors": _RELIABILITY_FACTOR,
            "disclaimer": (
                "Scores measure the strength of available evidence under provisional policy weights. "
                "They are NOT calibrated probabilities of authenticity and never authorize PASS independently."
            ),
            "unimplemented_capabilities": [
                "Live external government issuer verification APIs",
                "Hardware/ISO liveness and presentation-attack detection (PAD)",
                "Bundled official ICAO CSCA Master Lists and CRLs",
                "Real-world benchmark calibration of heuristic weights",
            ],
        }

    @classmethod
    def assess_case(
        cls,
        *,
        documents: List[Dict[str, Any]],
        ocr_results: Optional[List[Dict[str, Any]]] = None,
        forensics_results: Optional[List[Dict[str, Any]]] = None,
        qr_mrz_analysis: Optional[Dict[str, Any]] = None,
        cross_doc_analysis: Optional[Dict[str, Any]] = None,
        face_analysis: Optional[Dict[str, Any]] = None,
        synthetic_analysis: Optional[Dict[str, Any]] = None,
        passive_auth_results: Optional[List[Dict[str, Any]]] = None,
        integrity_checks: Optional[Dict[str, Any]] = None,
        external_verification_results: Optional[List[Dict[str, Any]]] = None,
        consent_status: Optional[str] = None,
        require_selfie: bool = False,
        assessment_timestamp: Optional[str] = None,
        policy_weights: Optional[Dict[str, float]] = None,
        policy_version: str = TRUST_POLICY_VERSION,
    ) -> Dict[str, Any]:
        """Produces a deterministic, non-inflating, explainable trust assessment."""
        ts = assessment_timestamp or datetime.now(timezone.utc).isoformat()
        weights: Dict[str, float] = {}
        for cat in ALL_CATEGORIES:
            raw_w = (policy_weights or {}).get(cat, DEFAULT_POLICY_WEIGHTS[cat]["weight"])
            weights[cat] = max(0.0, float(raw_w))
        w_sum = sum(weights.values())
        if w_sum > 0 and abs(w_sum - 1.0) > 1e-6:
            weights = {cat: w / w_sum for cat, w in weights.items()}

        safe_docs = [d for d in (documents or []) if isinstance(d, dict)]
        safe_ocrs = [o for o in (ocr_results or []) if isinstance(o, dict)]
        safe_forensics = [f for f in (forensics_results or []) if isinstance(f, dict)]
        safe_qr_mrz = qr_mrz_analysis if isinstance(qr_mrz_analysis, dict) else {}
        safe_cross = cross_doc_analysis if isinstance(cross_doc_analysis, dict) else {}
        safe_face = face_analysis if isinstance(face_analysis, dict) else {}
        safe_synth = synthetic_analysis if isinstance(synthetic_analysis, dict) else {}
        safe_pa = [p for p in (passive_auth_results or []) if isinstance(p, dict)]
        safe_int = integrity_checks if isinstance(integrity_checks, dict) else {}
        safe_ext = [x for x in (external_verification_results or []) if isinstance(x, dict)]
        consent_withdrawn = str(consent_status or "").strip().upper() == "WITHDRAWN"

        non_selfie_docs = [
            d for d in safe_docs if str(d.get("doc_type") or "").strip().upper() != "LIVE_SELFIE"
        ]
        doc_states = [_doc_class_state(d) for d in non_selfie_docs]
        primary_doc_type = doc_states[0] if doc_states else "UNKNOWN"
        has_passport = "PASSPORT" in doc_states

        raw_items: List[Dict[str, Any]] = []
        seq = 0

        def next_id(prefix: str) -> str:
            nonlocal seq
            seq += 1
            return f"TA-{prefix}-{seq:03d}"

        # ------------------------------------------------------------------
        # A. DOCUMENT INTEGRITY
        # ------------------------------------------------------------------
        int_ok = safe_int.get("original_integrity_verified")
        tampered = bool(safe_int.get("confirmed_tampering") is True or int_ok is False)
        if tampered:
            raw_items.append(
                _make_item(
                    evidence_id=next_id("INT"),
                    category=CAT_INTEGRITY,
                    evidence_source="storage_and_ledger_integrity",
                    verification_method="ORIGINAL_FILE_SHA256",
                    verification_status=ST_FAILED,
                    timestamp=ts,
                    independent_verification=True,
                    cryptographic_verification=True,
                    reliability_classification="CRYPTOGRAPHIC_AUTHORITATIVE",
                    applicable_document_type=primary_doc_type,
                    evidence_reference=safe_int.get("document_id"),
                    reason="Stored original evidence bytes failed SHA-256 integrity comparison against recorded hash.",
                    limitations=["Internal storage integrity failure; distinct from external issuer signature verification."],
                    policy_version=policy_version,
                )
            )
        elif int_ok is True:
            raw_items.append(
                _make_item(
                    evidence_id=next_id("INT"),
                    category=CAT_INTEGRITY,
                    evidence_source="storage_and_ledger_integrity",
                    verification_method="ORIGINAL_FILE_SHA256",
                    verification_status=ST_VERIFIED,
                    timestamp=ts,
                    independent_verification=True,
                    cryptographic_verification=True,
                    reliability_classification="CRYPTOGRAPHIC_AUTHORITATIVE",
                    applicable_document_type=primary_doc_type,
                    evidence_reference=f"DOCS:{len(non_selfie_docs)}",
                    reason="Original uploaded evidence bytes matched recorded SHA-256 fingerprints with no alteration.",
                    limitations=["Confirms internal evidence preservation since upload; does not prove document issuer authenticity."],
                    policy_version=policy_version,
                )
            )
        else:
            raw_items.append(
                _make_item(
                    evidence_id=next_id("INT"),
                    category=CAT_INTEGRITY,
                    evidence_source="storage_and_ledger_integrity",
                    verification_method="ORIGINAL_FILE_SHA256",
                    verification_status=ST_NOT_AVAILABLE,
                    timestamp=ts,
                    independent_verification=False,
                    cryptographic_verification=False,
                    reliability_classification="UNAVAILABLE",
                    applicable_document_type=primary_doc_type,
                    evidence_reference=None,
                    reason="Original evidence SHA-256 integrity attestation was not provided.",
                    limitations=["Unavailable integrity check cannot increase trust score."],
                    policy_version=policy_version,
                )
            )

        # Original vs processed separation check (from Phase A preprocessing metadata)
        for idx, f_item in enumerate(safe_forensics):
            preproc = f_item.get("preprocessing_meta") or (f_item.get("compression_artifacts") or {}).get("preprocessing")
            if isinstance(preproc, dict) and preproc.get("original_bytes_modified") is False:
                doc_id = str(f_item.get("document_id") or f"DOC_{idx + 1}")
                raw_items.append(
                    _make_item(
                        evidence_id=next_id("INT"),
                        category=CAT_INTEGRITY,
                        evidence_source="document_preprocessor",
                        verification_method="ORIGINAL_VS_PROCESSED_SEPARATION",
                        verification_status=ST_VERIFIED,
                        timestamp=ts,
                        independent_verification=False,
                        cryptographic_verification=False,
                        reliability_classification="DETERMINISTIC_STRUCTURAL",
                        applicable_document_type=primary_doc_type,
                        evidence_reference=doc_id,
                        reason="Preprocessed derivative image stored separately without mutating original evidence bytes.",
                        limitations=["Preserves provenance only; does not validate identity content."],
                        policy_version=policy_version,
                    )
                )

        # ------------------------------------------------------------------
        # B. DOCUMENT STRUCTURE
        # ------------------------------------------------------------------
        for idx, doc in enumerate(non_selfie_docs):
            doc_id = str(doc.get("document_id") or f"DOC_{idx + 1}")
            st_cls = _doc_class_state(doc)
            is_supported = st_cls in _SUPPORTED_ID_STATES
            raw_items.append(
                _make_item(
                    evidence_id=next_id("STR"),
                    category=CAT_STRUCTURE,
                    evidence_source="document_classifier",
                    verification_method="DOCUMENT_CLASSIFICATION",
                    verification_status=ST_VERIFIED if is_supported else ST_INCONCLUSIVE,
                    timestamp=ts,
                    independent_verification=False,
                    cryptographic_verification=False,
                    reliability_classification="DETERMINISTIC_STRUCTURAL",
                    applicable_document_type=st_cls,
                    evidence_reference=doc_id,
                    reason=(
                        f"Classified as supported identity type {st_cls}."
                        if is_supported
                        else f"Classified as {st_cls}; unsupported or unknown documents cannot earn structural clearance."
                    ),
                    limitations=["Rule-based heuristic classification only; not issuer authentication."],
                    policy_version=policy_version,
                )
            )

        if not non_selfie_docs:
            raw_items.append(
                _make_item(
                    evidence_id=next_id("STR"),
                    category=CAT_STRUCTURE,
                    evidence_source="document_inventory",
                    verification_method="DOCUMENT_CLASSIFICATION",
                    verification_status=ST_NOT_AVAILABLE,
                    timestamp=ts,
                    independent_verification=False,
                    cryptographic_verification=False,
                    reliability_classification="UNAVAILABLE",
                    applicable_document_type="UNKNOWN",
                    evidence_reference=None,
                    reason="No identity document available for structural evaluation.",
                    limitations=["Missing document cannot be counted as verified."],
                    policy_version=policy_version,
                )
            )

        for idx, o_item in enumerate(safe_ocrs):
            doc_id = str(o_item.get("document_id") or f"DOC_{idx + 1}")
            meta = o_item.get("processing_metadata") if isinstance(o_item.get("processing_metadata"), dict) else {}
            ocr_state = str(o_item.get("analysis_state") or meta.get("analysis_state") or "EXECUTED").upper()
            fields = o_item.get("structured_fields") if isinstance(o_item.get("structured_fields"), dict) else {}
            has_core = bool(str(fields.get("name") or "").strip()) and bool(str(fields.get("document_number") or "").strip())
            if ocr_state in ("NOT_CONFIGURED", "EXECUTION_ERROR"):
                ev_st, reason = ST_NOT_AVAILABLE, f"OCR unavailable or errored ({ocr_state}); never treated as fraud."
                rel = "UNAVAILABLE"
            elif has_core:
                ev_st, reason = ST_VERIFIED, "Structured identity fields extracted (text presence only; raw OCR % never proves authenticity)."
                rel = "DETERMINISTIC_STRUCTURAL"
            else:
                ev_st, reason = ST_INCONCLUSIVE, "Expected structured identity fields were incomplete or illegible."
                rel = "HEURISTIC_UNCALIBRATED"
            raw_items.append(
                _make_item(
                    evidence_id=next_id("STR"),
                    category=CAT_STRUCTURE,
                    evidence_source="ocr_service",
                    verification_method="OCR_FIELD_COMPLETENESS",
                    verification_status=ev_st,
                    timestamp=ts,
                    independent_verification=False,
                    cryptographic_verification=False,
                    reliability_classification=rel,
                    applicable_document_type=primary_doc_type,
                    evidence_reference=doc_id,
                    reason=reason,
                    limitations=["OCR extraction quality does not establish document authenticity."],
                    policy_version=policy_version,
                )
            )

        # ------------------------------------------------------------------
        # C. IDENTITY CONSISTENCY (MRZ syntax/OCR + Cross-document)
        # ------------------------------------------------------------------
        per_doc_mrz = [m for m in (safe_qr_mrz.get("per_document_mrz") or []) if isinstance(m, dict)]
        if not per_doc_mrz and isinstance(safe_qr_mrz.get("mrz_analysis"), dict):
            per_doc_mrz = [safe_qr_mrz["mrz_analysis"]]
        for idx, m_item in enumerate(per_doc_mrz):
            doc_id = str(m_item.get("document_id") or f"DOC_{idx + 1}")
            mrz_det = bool(m_item.get("mrz_detected"))
            mrz_req = bool(m_item.get("mrz_required", has_passport))
            struct_ok = bool(m_item.get("structure_valid"))
            chk_ok = m_item.get("checksum_valid")
            ocr_st = str(m_item.get("ocr_consistency_status") or "NOT_PRESENT").upper()
            mrz_source = str(m_item.get("mrz_source") or "OCR").strip().upper()
            mrz_indep = bool(m_item.get("independently_verified") is True or mrz_source in ("EF_DG1", "INDEPENDENT_VERIFIED"))
            if not mrz_det:
                ev_st = ST_NOT_AVAILABLE if mrz_req else ST_NOT_APPLICABLE
                reason = "Required MRZ zone absent from passport image." if mrz_req else "MRZ not applicable to this document type."
                rel = "UNAVAILABLE"
            elif struct_ok and chk_ok is False and mrz_indep:
                ev_st = ST_FAILED
                reason = f"Conclusive MRZ check-digit failure on independently verified source ({mrz_source})."
                rel = "CRYPTOGRAPHIC_AUTHORITATIVE" if mrz_source == "EF_DG1" else "DETERMINISTIC_STRUCTURAL"
            elif struct_ok and chk_ok is False and not mrz_indep:
                ev_st = ST_INCONCLUSIVE
                reason = "OCR-only MRZ check-digit mismatch; may stem from OCR character misread (remains REVIEW, not FAIL)."
                rel = "HEURISTIC_UNCALIBRATED"
            elif not struct_ok or chk_ok is None:
                ev_st = ST_INCONCLUSIVE
                reason = "MRZ candidate structure or check digits were incomplete/inconclusive."
                rel = "DETERMINISTIC_STRUCTURAL"
            elif ocr_st == "MISMATCH" or bool(m_item.get("discrepancies_with_ocr")):
                ev_st = ST_INCONCLUSIVE
                reason = "MRZ attributes conflicted with visual OCR extraction; requires manual reconciliation."
                rel = "CORROBORATED_CONSISTENCY"
            elif chk_ok is True and ocr_st == "CONSISTENT":
                ev_st = ST_VERIFIED
                reason = "MRZ check digits valid and consistent with OCR text (non-cryptographic syntax agreement)."
                rel = "DETERMINISTIC_STRUCTURAL"
            else:
                ev_st = ST_INCONCLUSIVE
                reason = "MRZ syntax valid, but OCR field reconciliation was inconclusive."
                rel = "DETERMINISTIC_STRUCTURAL"
            raw_items.append(
                _make_item(
                    evidence_id=next_id("CON"),
                    category=CAT_CONSISTENCY,
                    evidence_source="mrz_service",
                    verification_method="MRZ_VALIDATION_AND_OCR_CONSISTENCY",
                    verification_status=ev_st,
                    timestamp=ts,
                    independent_verification=mrz_indep,
                    cryptographic_verification=(mrz_source == "EF_DG1" and ev_st in (ST_VERIFIED, ST_FAILED)),
                    reliability_classification=rel,
                    applicable_document_type=primary_doc_type,
                    evidence_reference=doc_id,
                    reason=reason,
                    limitations=["Non-cryptographic MRZ check digits cannot detect forged documents with valid checksums."],
                    policy_version=policy_version,
                )
            )

        cross_status = str(safe_cross.get("cross_check_status") or "SINGLE_DOCUMENT_ONLY").upper()
        if cross_status == "CONSISTENT_MATCH":
            raw_items.append(
                _make_item(
                    evidence_id=next_id("CON"),
                    category=CAT_CONSISTENCY,
                    evidence_source="cross_document_service",
                    verification_method="CROSS_DOCUMENT_RECONCILIATION",
                    verification_status=ST_VERIFIED,
                    timestamp=ts,
                    independent_verification=bool(safe_cross.get("provenance_verified") is True),
                    cryptographic_verification=False,
                    reliability_classification="CORROBORATED_CONSISTENCY",
                    applicable_document_type=primary_doc_type,
                    evidence_reference="CASE_MULTI_DOC",
                    reason="Name, DOB, and document attributes reconciled consistently across uploaded documents.",
                    limitations=["Cross-document OCR agreement does not independently establish issuer provenance."],
                    policy_version=policy_version,
                )
            )
        elif cross_status in ("MISMATCH_DETECTED", "PARTIALLY_CONSISTENT"):
            raw_items.append(
                _make_item(
                    evidence_id=next_id("CON"),
                    category=CAT_CONSISTENCY,
                    evidence_source="cross_document_service",
                    verification_method="CROSS_DOCUMENT_RECONCILIATION",
                    verification_status=ST_INCONCLUSIVE,
                    timestamp=ts,
                    independent_verification=False,
                    cryptographic_verification=False,
                    reliability_classification="CORROBORATED_CONSISTENCY",
                    applicable_document_type=primary_doc_type,
                    evidence_reference="CASE_MULTI_DOC",
                    reason=f"Cross-document reconciliation reported {cross_status}; manual review required.",
                    limitations=["OCR mismatches require human verification before asserting contradiction."],
                    policy_version=policy_version,
                )
            )
        else:
            raw_items.append(
                _make_item(
                    evidence_id=next_id("CON"),
                    category=CAT_CONSISTENCY,
                    evidence_source="cross_document_service",
                    verification_method="CROSS_DOCUMENT_RECONCILIATION",
                    verification_status=ST_NOT_APPLICABLE,
                    timestamp=ts,
                    independent_verification=False,
                    cryptographic_verification=False,
                    reliability_classification="UNAVAILABLE",
                    applicable_document_type=primary_doc_type,
                    evidence_reference="CASE_SINGLE_DOC",
                    reason="Fewer than two text-bearing documents present; cross-document check not applicable.",
                    limitations=["Single-document screenings cannot perform multi-document corroboration."],
                    policy_version=policy_version,
                )
            )

        # ------------------------------------------------------------------
        # D. CRYPTOGRAPHIC VERIFICATION (ICAO PA + QR crypto)
        # ------------------------------------------------------------------
        pa_verified = False
        qr_crypto_verified = False
        if safe_pa:
            for idx, pa in enumerate(safe_pa):
                st_pa = str(pa.get("status") or "EF_SOD_NOT_PRESENT").strip().upper()
                chain_ok = bool(pa.get("trust_chain_established") is True)
                doc_id = str(pa.get("document_id") or f"DOC_{idx + 1}")
                if st_pa == "PASSIVE_AUTHENTICATION_VERIFIED" and pa.get("verified") is True:
                    pa_verified = True
                    ev_st, crypto_flag, indep_flag, rel = ST_VERIFIED, True, True, "CRYPTOGRAPHIC_AUTHORITATIVE"
                    reason = "CMS EF.SOD signature, CSCA chain, CRL status, and Data Group hashes verified."
                    lims = ["Validates chip object signature against configured CSCA anchor."]
                elif st_pa in _PA_CRITICAL_FAILS and chain_ok:
                    ev_st, crypto_flag, indep_flag, rel = ST_FAILED, True, True, "CRYPTOGRAPHIC_AUTHORITATIVE"
                    reason = f"Cryptographic Passive Authentication failed against established CSCA chain ({st_pa})."
                    lims = ["Definitive external cryptographic failure."]
                elif st_pa in _PA_CRITICAL_FAILS and not chain_ok:
                    ev_st, crypto_flag, indep_flag, rel = ST_INCONCLUSIVE, False, False, "UNAVAILABLE"
                    reason = f"PA reported {st_pa} without an established CSCA trust chain; remains INCONCLUSIVE."
                    lims = ["Cannot conclude cryptographic failure without an established trust anchor."]
                elif st_pa == "NOT_APPLICABLE":
                    ev_st, crypto_flag, indep_flag, rel = ST_NOT_APPLICABLE, False, False, "UNAVAILABLE"
                    reason = "ICAO Passive Authentication not applicable to this document type."
                    lims = []
                else:
                    ev_st, crypto_flag, indep_flag, rel = ST_NOT_AVAILABLE, False, False, "UNAVAILABLE"
                    reason = f"ICAO Passive Authentication unavailable or trust material missing ({st_pa})."
                    lims = ["Optical-only uploads lack NFC chip EF.SOD; missing trust anchor is NOT a failure."]
                raw_items.append(
                    _make_item(
                        evidence_id=next_id("CRY"),
                        category=CAT_CRYPTO,
                        evidence_source="icao_passive_auth",
                        verification_method="ICAO_EF_SOD_PASSIVE_AUTH",
                        verification_status=ev_st,
                        timestamp=ts,
                        independent_verification=indep_flag,
                        cryptographic_verification=crypto_flag,
                        reliability_classification=rel,
                        applicable_document_type=primary_doc_type,
                        evidence_reference=doc_id,
                        reason=reason,
                        limitations=lims,
                        policy_version=policy_version,
                    )
                )
        else:
            raw_items.append(
                _make_item(
                    evidence_id=next_id("CRY"),
                    category=CAT_CRYPTO,
                    evidence_source="icao_passive_auth",
                    verification_method="ICAO_EF_SOD_PASSIVE_AUTH",
                    verification_status=ST_NOT_AVAILABLE if has_passport else ST_NOT_APPLICABLE,
                    timestamp=ts,
                    independent_verification=False,
                    cryptographic_verification=False,
                    reliability_classification="UNAVAILABLE",
                    applicable_document_type=primary_doc_type,
                    evidence_reference=None,
                    reason=(
                        "Optical-only passport upload contains no NFC chip EF.SOD or CSCA trust bundle."
                        if has_passport
                        else "ICAO Passive Authentication is not applicable to non-eMRTD documents."
                    ),
                    limitations=["No official CSCA Master List / CRL bundle is bundled; never fabricated."],
                    policy_version=policy_version,
                )
            )

        per_doc_qr = [q for q in (safe_qr_mrz.get("per_document_qr") or []) if isinstance(q, dict)]
        if not per_doc_qr and isinstance(safe_qr_mrz.get("qr_analysis"), dict):
            per_doc_qr = [safe_qr_mrz["qr_analysis"]]
        for idx, q_item in enumerate(per_doc_qr):
            doc_id = str(q_item.get("document_id") or f"DOC_{idx + 1}")
            q_st = str(q_item.get("consistency_status") or "NOT_PRESENT").upper()
            q_crypto = str(q_item.get("cryptographic_verification") or "NOT_AVAILABLE").upper()
            key_ok = bool(q_item.get("signing_key_verified") is True or q_item.get("trust_chain_established") is True)
            if q_crypto in _QR_CRYPTO_INVALID and key_ok:
                ev_st, c_flag, i_flag, rel = ST_FAILED, True, True, "CRYPTOGRAPHIC_AUTHORITATIVE"
                reason = f"QR cryptographic signature failed against verified signing key ({q_crypto})."
            elif q_crypto in _QR_CRYPTO_INVALID and not key_ok:
                ev_st, c_flag, i_flag, rel = ST_INCONCLUSIVE, False, False, "UNAVAILABLE"
                reason = f"QR reported {q_crypto} without verified signing key; cannot prove forgery."
            elif q_crypto == "VERIFIED" and q_st == "CONSISTENT":
                qr_crypto_verified = True
                ev_st, c_flag, i_flag, rel = ST_VERIFIED, True, True, "CRYPTOGRAPHIC_AUTHORITATIVE"
                reason = "QR cryptographic signature verified and consistent with document fields."
            elif q_st in ("CONSISTENT", "INCONSISTENT", "CODE_UNREADABLE", "INCONCLUSIVE", "INCONCLUSIVE_FORMAT"):
                ev_st, c_flag, i_flag, rel = ST_INCONCLUSIVE, False, False, "DETERMINISTIC_STRUCTURAL"
                reason = f"QR status {q_st} (unsigned or unverified key; cryptographic issuer proof absent)."
            else:
                ev_st, c_flag, i_flag, rel = ST_NOT_AVAILABLE if bool(q_item.get("qr_required")) else ST_NOT_APPLICABLE, False, False, "UNAVAILABLE"
                reason = "No readable QR payload present (absence is not treated as fraud)."
            raw_items.append(
                _make_item(
                    evidence_id=next_id("CRY"),
                    category=CAT_CRYPTO,
                    evidence_source="qr_service",
                    verification_method="QR_CRYPTOGRAPHIC_VERIFICATION",
                    verification_status=ev_st,
                    timestamp=ts,
                    independent_verification=i_flag,
                    cryptographic_verification=c_flag,
                    reliability_classification=rel,
                    applicable_document_type=primary_doc_type,
                    evidence_reference=doc_id,
                    reason=reason,
                    limitations=["Unsigned XML/text QR payloads do not establish cryptographic issuer authenticity."],
                    policy_version=policy_version,
                )
            )

        # ------------------------------------------------------------------
        # E. IMAGE FORENSICS (heuristic indicators ONLY)
        # ------------------------------------------------------------------
        for idx, f_item in enumerate(safe_forensics):
            doc_id = str(f_item.get("document_id") or f"DOC_{idx + 1}")
            ela_st = str(f_item.get("ela_anomaly_detected") or "NO_ELA_ANOMALY_DETECTED").upper()
            if f_item.get("analysis_executed") is False:
                raw_items.append(
                    _make_item(
                        evidence_id=next_id("FOR"),
                        category=CAT_FORENSICS,
                        evidence_source="image_forensics",
                        verification_method="ELA_RECOMPRESSION",
                        verification_status=ST_NOT_AVAILABLE,
                        timestamp=ts,
                        independent_verification=False,
                        cryptographic_verification=False,
                        reliability_classification="UNAVAILABLE",
                        applicable_document_type=primary_doc_type,
                        evidence_reference=doc_id,
                        reason="ELA forensic analysis did not execute.",
                        limitations=["Unavailable heuristic analysis."],
                        policy_version=policy_version,
                    )
                )
            elif ela_st in ("ANOMALOUS_TAMPERING_INDICATOR", "SUSPICIOUS_RECOMPRESSION", "ANOMALOUS"):
                raw_items.append(
                    _make_item(
                        evidence_id=next_id("FOR"),
                        category=CAT_FORENSICS,
                        evidence_source="image_forensics",
                        verification_method="ELA_RECOMPRESSION",
                        verification_status=ST_INCONCLUSIVE,
                        timestamp=ts,
                        independent_verification=False,
                        cryptographic_verification=False,
                        reliability_classification="HEURISTIC_UNCALIBRATED",
                        applicable_document_type=primary_doc_type,
                        evidence_reference=doc_id,
                        reason=f"Uncalibrated ELA heuristic flagged {ela_st}; diagnostic indicator only (never standalone fraud).",
                        limitations=["Re-saved JPEGs and scans routinely trigger false ELA variance."],
                        policy_version=policy_version,
                    )
                )
            else:
                raw_items.append(
                    _make_item(
                        evidence_id=next_id("FOR"),
                        category=CAT_FORENSICS,
                        evidence_source="image_forensics",
                        verification_method="ELA_RECOMPRESSION",
                        verification_status=ST_VERIFIED,
                        timestamp=ts,
                        independent_verification=False,
                        cryptographic_verification=False,
                        reliability_classification="HEURISTIC_UNCALIBRATED",
                        applicable_document_type=primary_doc_type,
                        evidence_reference=doc_id,
                        reason="No uncalibrated ELA recompression anomaly observed.",
                        limitations=["Clean ELA heuristic does not prove document authenticity."],
                        policy_version=policy_version,
                    )
                )
            # Noise & ORB tracked transparently (NOT_AVAILABLE if forensics never executed, else INCONCLUSIVE telemetry)
            diag_not_executed = f_item.get("analysis_executed") is False
            for method_name, detail_msg in (
                (
                    "NOISE_FLOOR_ANALYSIS",
                    "Noise tile analysis did not execute."
                    if diag_not_executed
                    else "Noise tile disparity retained as uncalibrated diagnostic telemetry only.",
                ),
                (
                    "ORB_COPY_MOVE_ANALYSIS",
                    "ORB copy-move analysis did not execute."
                    if diag_not_executed
                    else "ORB keypoint matching retained as uncalibrated diagnostic telemetry only.",
                ),
            ):
                raw_items.append(
                    _make_item(
                        evidence_id=next_id("FOR"),
                        category=CAT_FORENSICS,
                        evidence_source="image_forensics",
                        verification_method=method_name,
                        verification_status=ST_NOT_AVAILABLE if diag_not_executed else ST_INCONCLUSIVE,
                        timestamp=ts,
                        independent_verification=False,
                        cryptographic_verification=False,
                        reliability_classification="UNAVAILABLE" if diag_not_executed else "HEURISTIC_UNCALIBRATED",
                        applicable_document_type=primary_doc_type,
                        evidence_reference=doc_id,
                        reason=detail_msg,
                        limitations=["Excluded from fraud conclusions due to high uncalibrated false-positive/negative rates."],
                        policy_version=policy_version,
                    )
                )

        # ------------------------------------------------------------------
        # F. BIOMETRIC VERIFICATION (respects consent; NO fake liveness!)
        # ------------------------------------------------------------------
        face_st = str(safe_face.get("match_status") or "").upper()
        face_cal = bool(safe_face.get("calibrated") is True)
        if consent_withdrawn or face_st == "CONSENT_WITHDRAWN":
            raw_items.append(
                _make_item(
                    evidence_id=next_id("BIO"),
                    category=CAT_BIOMETRICS,
                    evidence_source="face_service",
                    verification_method="FACE_MATCHING",
                    verification_status=ST_NOT_APPLICABLE,
                    timestamp=ts,
                    independent_verification=False,
                    cryptographic_verification=False,
                    reliability_classification="UNAVAILABLE",
                    applicable_document_type="LIVE_SELFIE",
                    evidence_reference=None,
                    reason="Biometric consent withdrawn; facial processing excluded.",
                    limitations=["Biometric telemetry scrubbed in compliance with consent withdrawal."],
                    policy_version=policy_version,
                )
            )
        elif face_st == "MATCH" and face_cal:
            raw_items.append(
                _make_item(
                    evidence_id=next_id("BIO"),
                    category=CAT_BIOMETRICS,
                    evidence_source="face_service",
                    verification_method="FACE_MATCHING",
                    verification_status=ST_VERIFIED,
                    timestamp=ts,
                    independent_verification=True,
                    cryptographic_verification=False,
                    reliability_classification="CORROBORATED_CONSISTENCY",
                    applicable_document_type="LIVE_SELFIE",
                    evidence_reference="LIVE_SELFIE",
                    reason="Calibrated facial embedding match passed configured threshold.",
                    limitations=["Liveness/PAD is not implemented; biometric match alone does not confirm physical presence."],
                    policy_version=policy_version,
                )
            )
        elif face_st in ("MATCH", "POSSIBLE_MATCH", "NO_MATCH", "FACE_NOT_DETECTED", "FACE_NOT_DETECTED_IN_SECONDARY"):
            raw_items.append(
                _make_item(
                    evidence_id=next_id("BIO"),
                    category=CAT_BIOMETRICS,
                    evidence_source="face_service",
                    verification_method="FACE_MATCHING",
                    verification_status=ST_INCONCLUSIVE,
                    timestamp=ts,
                    independent_verification=False,
                    cryptographic_verification=False,
                    reliability_classification="HEURISTIC_UNCALIBRATED",
                    applicable_document_type="LIVE_SELFIE",
                    evidence_reference="LIVE_SELFIE",
                    reason="Biometric comparison is uncalibrated or inconclusive; cannot verify identity or confirm mismatch.",
                    limitations=["HOG grayscale similarity is uncalibrated; liveness/PAD detection is not implemented."],
                    policy_version=policy_version,
                )
            )
        else:
            raw_items.append(
                _make_item(
                    evidence_id=next_id("BIO"),
                    category=CAT_BIOMETRICS,
                    evidence_source="face_service",
                    verification_method="FACE_MATCHING",
                    verification_status=ST_NOT_AVAILABLE if require_selfie else ST_NOT_APPLICABLE,
                    timestamp=ts,
                    independent_verification=False,
                    cryptographic_verification=False,
                    reliability_classification="UNAVAILABLE",
                    applicable_document_type="LIVE_SELFIE" if require_selfie else primary_doc_type,
                    evidence_reference=None,
                    reason=(
                        "Required live selfie was not supplied (missing evidence is not a mismatch)."
                        if require_selfie
                        else "Document-only screening without live selfie."
                    ),
                    limitations=["No calibrated biometric matcher or liveness/PAD check active."],
                    policy_version=policy_version,
                )
            )

        # Explicit honest liveness status
        if require_selfie or (safe_face.get("selfie_uploaded") and not consent_withdrawn):
            raw_items.append(
                _make_item(
                    evidence_id=next_id("BIO"),
                    category=CAT_BIOMETRICS,
                    evidence_source="liveness_service",
                    verification_method="LIVENESS_PAD",
                    verification_status=ST_NOT_AVAILABLE,
                    timestamp=ts,
                    independent_verification=False,
                    cryptographic_verification=False,
                    reliability_classification="UNAVAILABLE",
                    applicable_document_type="LIVE_SELFIE",
                    evidence_reference=None,
                    reason="Liveness / presentation-attack detection (PAD) is not implemented in this build.",
                    limitations=["Do not claim physical live-presence assurance without certified PAD."],
                    policy_version=policy_version,
                )
            )

        # Synthetic FFT indicator (only when executed & consent active)
        synth_risk = str(safe_synth.get("synthetic_risk") or "").upper()
        if not consent_withdrawn and synth_risk in ("LOW_SYNTHETIC_RISK", "MODERATE_SYNTHETIC_RISK", "HIGH_SYNTHETIC_RISK"):
            raw_items.append(
                _make_item(
                    evidence_id=next_id("FOR"),
                    category=CAT_FORENSICS,
                    evidence_source="synthetic_media_service",
                    verification_method="FFT_SPECTRAL_ANALYSIS",
                    verification_status=ST_VERIFIED if synth_risk == "LOW_SYNTHETIC_RISK" else ST_INCONCLUSIVE,
                    timestamp=ts,
                    independent_verification=False,
                    cryptographic_verification=False,
                    reliability_classification="HEURISTIC_UNCALIBRATED",
                    applicable_document_type="LIVE_SELFIE",
                    evidence_reference="LIVE_SELFIE",
                    reason=f"Uncalibrated FFT spectral indicator reported {synth_risk}.",
                    limitations=["Spectral heuristics do not substitute for calibrated deepfake detection models."],
                    policy_version=policy_version,
                )
            )

        # ------------------------------------------------------------------
        # G. EXTERNAL VERIFICATION (never simulated!)
        # ------------------------------------------------------------------
        external_verified = False
        if safe_ext:
            for idx, ext in enumerate(safe_ext):
                ext_st = str(ext.get("status") or ST_NOT_AVAILABLE).upper()
                is_auth = bool(ext.get("authoritative") is True and ext.get("response_integrity_verified") is True)
                if ext_st == "VERIFIED" and is_auth:
                    external_verified = True
                    ev_st, c_flag, i_flag, rel = ST_VERIFIED, True, True, "EXTERNAL_AUTHORITATIVE"
                elif ext_st == "FAILED" and is_auth:
                    ev_st, c_flag, i_flag, rel = ST_FAILED, True, True, "EXTERNAL_AUTHORITATIVE"
                else:
                    ev_st, c_flag, i_flag, rel = ST_NOT_AVAILABLE, False, False, "UNAVAILABLE"
                raw_items.append(
                    _make_item(
                        evidence_id=next_id("EXT"),
                        category=CAT_EXTERNAL,
                        evidence_source=str(ext.get("source_identity") or "external_verifier"),
                        verification_method="AUTHORITATIVE_ISSUER_CHECK",
                        verification_status=ev_st,
                        timestamp=str(ext.get("timestamp") or ts),
                        independent_verification=i_flag,
                        cryptographic_verification=c_flag,
                        reliability_classification=rel,
                        applicable_document_type=primary_doc_type,
                        evidence_reference=ext.get("reference"),
                        reason=str(ext.get("reason") or f"External verification status: {ev_st}."),
                        limitations=["Ordinary internal database lookups never count as authoritative external verification."],
                        policy_version=policy_version,
                    )
                )
        else:
            raw_items.append(
                _make_item(
                    evidence_id=next_id("EXT"),
                    category=CAT_EXTERNAL,
                    evidence_source="external_issuer_registry",
                    verification_method="AUTHORITATIVE_ISSUER_CHECK",
                    verification_status=ST_NOT_AVAILABLE,
                    timestamp=ts,
                    independent_verification=False,
                    cryptographic_verification=False,
                    reliability_classification="UNAVAILABLE",
                    applicable_document_type=primary_doc_type,
                    evidence_reference=None,
                    reason="No external authoritative issuer verification integration is configured.",
                    limitations=["SENTINEL does not simulate government database checks."],
                    policy_version=policy_version,
                )
            )

        # ------------------------------------------------------------------
        # DEDUPLICATION — duplicate evidence can NEVER inflate the score!
        # ------------------------------------------------------------------
        deduped_map: Dict[Tuple[str, str, Optional[str]], Dict[str, Any]] = {}
        for item in raw_items:
            key = (item["category"], item["verification_method"], item["evidence_reference"])
            existing = deduped_map.get(key)
            if existing is None or _status_priority_for_dedup(item) > _status_priority_for_dedup(existing):
                deduped_map[key] = item
        evidence_items = list(deduped_map.values())

        # ------------------------------------------------------------------
        # PER-CATEGORY SCORING & EXPLANATIONS
        # ------------------------------------------------------------------
        category_scores: Dict[str, Any] = {}
        total_points = 0.0
        has_authoritative_failure = False
        missing_categories: List[str] = []

        for cat in ALL_CATEGORIES:
            cat_items = [e for e in evidence_items if e["category"] == cat]
            applicable = [e for e in cat_items if e["verification_status"] != ST_NOT_APPLICABLE]
            verified = [e for e in applicable if e["verification_status"] == ST_VERIFIED]
            failed = [e for e in applicable if e["verification_status"] == ST_FAILED]
            inconclusive = [e for e in applicable if e["verification_status"] == ST_INCONCLUSIVE]
            not_avail = [e for e in applicable if e["verification_status"] == ST_NOT_AVAILABLE]
            not_app = [e for e in cat_items if e["verification_status"] == ST_NOT_APPLICABLE]

            weight = round(weights[cat], 4)
            max_points = round(weight * 100.0, 2)
            cat_meta = DEFAULT_POLICY_WEIGHTS[cat]

            cat_auth_fail = any(
                e["reliability_classification"] in ("CRYPTOGRAPHIC_AUTHORITATIVE", "EXTERNAL_AUTHORITATIVE")
                for e in failed
            )
            if cat_auth_fail:
                has_authoritative_failure = True

            if not applicable:
                support_ratio = 0.0
                earned = 0.0
                cat_status = ST_NOT_APPLICABLE
                explanation = f"No applicable evidence items for {cat_meta['label']} on this document type (0.0 points earned)."
                unverified_note = "Not applicable for current document/workflow."
            elif cat_auth_fail or failed:
                support_ratio = 0.0
                earned = 0.0
                cat_status = ST_FAILED
                explanation = f"Definitive failure observed in {cat_meta['label']} ({len(failed)} failed item(s)); category earns 0.0 / {max_points} points."
                unverified_note = "; ".join(e["reason"] for e in failed[:2])
            elif verified:
                factors = [
                    _RELIABILITY_FACTOR.get(e["reliability_classification"], 0.0)
                    for e in applicable
                    if e["verification_status"] == ST_VERIFIED
                ]
                # Denominator is ALL applicable items so missing/inconclusive items NEVER inflate ratio!
                support_ratio = round(sum(factors) / len(applicable), 4)
                earned = round(support_ratio * max_points, 2)
                cat_status = ST_VERIFIED if (len(verified) == len(applicable)) else ST_INCONCLUSIVE
                explanation = (
                    f"{len(verified)}/{len(applicable)} applicable item(s) verified in {cat_meta['label']} "
                    f"(reliability-adjusted ratio={support_ratio}, points={earned}/{max_points})."
                )
                unverified_note = (
                    f"{len(inconclusive)} inconclusive, {len(not_avail)} unavailable."
                    if (inconclusive or not_avail)
                    else "All applicable checks in this category executed cleanly."
                )
            elif inconclusive:
                support_ratio = 0.0
                earned = 0.0
                cat_status = ST_INCONCLUSIVE
                explanation = f"{len(inconclusive)} inconclusive item(s) in {cat_meta['label']}; earns 0.0 / {max_points} points."
                unverified_note = "Requires manual review or stronger independent evidence."
            else:
                support_ratio = 0.0
                earned = 0.0
                cat_status = ST_NOT_AVAILABLE
                missing_categories.append(cat)
                explanation = f"{cat_meta['label']} evidence is unavailable (0.0 / {max_points} points; unavailable is NOT treated as fraud)."
                unverified_note = "Verification source or input artifact was not available."

            total_points += earned
            category_scores[cat] = {
                "category": cat,
                "label": cat_meta["label"],
                "status": cat_status,
                "weight": weight,
                "provisional_weight": bool(cat_meta["provisional"]),
                "max_points": max_points,
                "points_earned": earned,
                "support_ratio": support_ratio,
                "applicable_count": len(applicable),
                "verified_count": len(verified),
                "failed_count": len(failed),
                "inconclusive_count": len(inconclusive),
                "not_available_count": len(not_avail),
                "not_applicable_count": len(not_app),
                "checked": [e["verification_method"] for e in cat_items],
                "explanation": _safe_text(explanation, 360),
                "what_remains_unverified": _safe_text(unverified_note, 260),
                "weight_justification": cat_meta["justification"],
            }

        trust_score = round(max(0.0, min(100.0, total_points)), 1)

        # ------------------------------------------------------------------
        # COVERAGE, COMPLETENESS, CONFIDENCE & AUTHENTICITY (ALL SEPARATE!)
        # ------------------------------------------------------------------
        all_applicable = [e for e in evidence_items if e["verification_status"] != ST_NOT_APPLICABLE]
        n_app = len(all_applicable)
        n_ver = sum(1 for e in all_applicable if e["verification_status"] == ST_VERIFIED)
        n_fail = sum(1 for e in all_applicable if e["verification_status"] == ST_FAILED)
        n_inc = sum(1 for e in all_applicable if e["verification_status"] == ST_INCONCLUSIVE)
        n_na = sum(1 for e in all_applicable if e["verification_status"] == ST_NOT_AVAILABLE)
        n_napp = sum(1 for e in evidence_items if e["verification_status"] == ST_NOT_APPLICABLE)

        # Coverage counts ONLY strictly VERIFIED items (missing/inconclusive/NA NEVER inflate!)
        verification_coverage = round((n_ver / n_app) * 100.0, 1) if n_app > 0 else 0.0
        # Completeness counts conclusive determinations (VERIFIED + FAILED)
        evidence_completeness = round(((n_ver + n_fail) / n_app) * 100.0, 1) if n_app > 0 else 0.0

        authenticity_verified = bool((pa_verified or qr_crypto_verified or external_verified) and not has_authoritative_failure)

        if n_app == 0 or not non_selfie_docs:
            score_interpretation = "INSUFFICIENT_EVIDENCE"
            confidence_indicator = "INSUFFICIENT"
        elif has_authoritative_failure:
            score_interpretation = "INSUFFICIENT_EVIDENCE"
            confidence_indicator = "HIGH"
        elif authenticity_verified and trust_score >= DEFAULT_BAND_THRESHOLDS["HIGH_EVIDENCE_SUPPORT"]:
            score_interpretation = "HIGH_EVIDENCE_SUPPORT"
            confidence_indicator = "HIGH"
        elif trust_score >= DEFAULT_BAND_THRESHOLDS["MODERATE_EVIDENCE_SUPPORT"]:
            score_interpretation = "MODERATE_EVIDENCE_SUPPORT"
            confidence_indicator = "MODERATE" if authenticity_verified else "LOW"
        elif trust_score >= DEFAULT_BAND_THRESHOLDS["LIMITED_EVIDENCE_SUPPORT"]:
            score_interpretation = "LIMITED_EVIDENCE_SUPPORT"
            confidence_indicator = "LOW"
        else:
            score_interpretation = "INSUFFICIENT_EVIDENCE"
            confidence_indicator = "INSUFFICIENT"

        limitations: List[str] = [
            "Trust score measures available evidence support under provisional policy weights — NOT a probability that a document is genuine.",
            "Phase B DecisionEngine remains authoritative for PASS / REVIEW / FAIL; a high score never authorizes PASS alone.",
        ]
        if not authenticity_verified:
            limitations.append(
                "Cryptographic issuer verification and external authoritative verification were NOT established."
            )
        if not safe_ext:
            limitations.append("No external government/issuer registry integration is configured.")
        if missing_categories:
            limitations.append(f"Unavailable evidence categories: {', '.join(missing_categories)}.")
        if require_selfie or (safe_face.get("selfie_uploaded") and not consent_withdrawn):
            limitations.append("Hardware/ISO liveness and presentation-attack detection (PAD) are not implemented.")

        coverage_summary = {
            "applicable_categories": [c for c in ALL_CATEGORIES if category_scores[c]["applicable_count"] > 0],
            "missing_categories": missing_categories,
            "total_evidence_items": len(evidence_items),
            "applicable_count": n_app,
            "verified_count": n_ver,
            "failed_count": n_fail,
            "inconclusive_count": n_inc,
            "not_available_count": n_na,
            "not_applicable_count": n_napp,
            "verification_coverage": verification_coverage,
            "evidence_completeness": evidence_completeness,
            "document_classifications": doc_states,
            "authoritative_failure_detected": has_authoritative_failure,
        }

        return {
            "trust_score": trust_score,
            "score_interpretation": score_interpretation,
            "evidence_completeness": evidence_completeness,
            "verification_coverage": verification_coverage,
            "confidence_indicator": confidence_indicator,
            "authenticity_verified": authenticity_verified,
            "category_scores": category_scores,
            "evidence_items": evidence_items,
            "coverage_summary": coverage_summary,
            "limitations": limitations,
            "policy_version": policy_version,
            "engine_version": cls.ENGINE_VERSION,
            "assessment_timestamp": ts,
        }


evidence_trust_engine = EvidenceTrustEngine()

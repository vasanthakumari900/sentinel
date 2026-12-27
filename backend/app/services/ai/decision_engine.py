"""Deterministic, explainable PASS / REVIEW / FAIL decision engine (Phase B).

Separates final screening decisions from the V9 non-probabilistic trust score.

Core principles:
- PASS requires sufficient verified supporting evidence under document-specific
  policy rules and zero unresolved contradictions or mandatory reviews.
- REVIEW is the safe default for uncertainty, unsupported/unknown documents,
  missing data, unavailable verification services, or heuristic indicators.
- FAIL requires definitive authoritative/conclusive contradictory evidence
  (e.g., cryptographic integrity failure, confirmed evidence tampering, or
  conclusive ICAO check-digit failure on a cleanly parsed MRZ zone).
- Low OCR confidence, heuristic ELA/noise/ORB/FFT anomalies, absent QR/selfie,
  or unavailable Passive Authentication NEVER independently produce FAIL.
- All narrative fields are PII-redacted before leaving the engine.
"""
from datetime import datetime, timezone
import re
from typing import Any, Dict, List, Optional, Tuple

from app.services.security.pii_redactor import sanitize_audit_text

POLICY_VERSION = "sentinel-decision-v1.0"

# Valid evidence states
EV_VERIFIED = "VERIFIED"
EV_FAILED = "FAILED"
EV_INCONCLUSIVE = "INCONCLUSIVE"
EV_NOT_AVAILABLE = "NOT_AVAILABLE"
EV_NOT_APPLICABLE = "NOT_APPLICABLE"

# Reliability classifications
REL_CRYPTO = "CRYPTOGRAPHIC_AUTHORITATIVE"
REL_STRUCTURAL = "DETERMINISTIC_STRUCTURAL"
REL_CORROBORATED = "CORROBORATED_CONSISTENCY"
REL_HEURISTIC = "HEURISTIC_UNCALIBRATED"
REL_UNAVAILABLE = "UNAVAILABLE"

# Supported ID classification states (from Phase A DocumentClassifier)
SUPPORTED_CLASSIFICATION_STATES = frozenset(
    {"PASSPORT", "NATIONAL_ID", "DRIVING_LICENSE", "OTHER_SUPPORTED_ID"}
)

# Definitive ICAO Doc 9303 Passive Authentication failure codes
_PA_CRITICAL_FAILURES = frozenset(
    {
        "INVALID_CMS_SIGNATURE",
        "DATA_GROUP_HASH_MISMATCH",
        "CERT_REVOKED",
        "DG1_MRZ_MISMATCH",
    }
)
_PA_UNAVAILABLE_STATES = frozenset(
    {
        "EF_SOD_NOT_PRESENT",
        "NOT_APPLICABLE",
        "UNTRUSTED_CSCA",
        "REVOCATION_UNKNOWN",
        "DATA_GROUP_MISSING",
        "UNSUPPORTED_ALGORITHM",
        "MALFORMED_EF_SOD",
        "INVALID_DS_CERTIFICATE",
        "EXPIRED_DS_CERTIFICATE",
    }
)
_QR_CRYPTO_INVALID_STATES = frozenset({"INVALID", "SIGNATURE_INVALID", "FAILED", "TAMPERED"})
_PATH_HINT_RE = re.compile(r"[A-Za-z]:\\[^\s]+|/(?:app|tmp|var|etc|home|users)/[^\s]+", re.IGNORECASE)


def _safe_text(value: Any, max_len: int = 400) -> str:
    if value is None:
        return ""
    cleaned = _PATH_HINT_RE.sub("[REDACTED_PATH]", str(value))
    return sanitize_audit_text(cleaned, max_len=max_len) or ""


def _safe_metadata(data: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Keep only compact, non-PII diagnostic metadata keys."""
    if not isinstance(data, dict):
        return {}
    safe: Dict[str, Any] = {}
    for k, v in data.items():
        if k in {
            "preprocessed_image_path",
            "storage_path",
            "derived_path",
            "ela_heatmap_path",
            "extracted_text",
            "decoded_text",
            "raw_payload",
            "name",
            "dob",
            "document_number",
            "mrz_raw_lines",
            "parsed_fields",
            "structured_fields",
            "email",
            "phone",
            "address",
        }:
            continue
        if isinstance(v, (bool, int, float)) or v is None:
            safe[str(k)] = v
        elif isinstance(v, str):
            safe[str(k)] = _safe_text(v, max_len=120)
    return safe


def _evidence_item(
    *,
    evidence_id: str,
    category: str,
    method: str,
    result: str,
    severity: str,
    reliability: str,
    source_document: Optional[str],
    source_service: str,
    timestamp: str,
    verification_details: str,
    related_rule_id: Optional[str],
    reason_code: str,
    metadata: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    return {
        "evidence_id": evidence_id,
        "category": category,
        "method": method,
        "result": result,
        "severity": severity,
        "reliability": reliability,
        "source_document": _safe_text(source_document, max_len=80) if source_document else None,
        "source_service": source_service,
        "timestamp": timestamp,
        "verification_details": _safe_text(verification_details, max_len=400),
        "related_rule_id": related_rule_id,
        "metadata": _safe_metadata(metadata),
        "reason_code": reason_code,
    }


def _rule_result(
    *,
    rule_id: str,
    priority: int,
    category: str,
    description: str,
    outcome: str,
    effect: str,
    evidence_ids: List[str],
    reason_code: str,
    explanation: str,
) -> Dict[str, Any]:
    return {
        "rule_id": rule_id,
        "priority": priority,
        "category": category,
        "description": description,
        "outcome": outcome,
        "effect": effect,
        "evidence_ids": list(dict.fromkeys(evidence_ids)),
        "reason_code": reason_code,
        "explanation": _safe_text(explanation, max_len=400),
    }


def _normalize_classification_state(doc_entry: Dict[str, Any]) -> str:
    cls_info = doc_entry.get("classification") or {}
    if isinstance(cls_info, dict) and cls_info.get("classification_state"):
        return str(cls_info["classification_state"]).strip().upper()
    ocr_meta = (doc_entry.get("ocr_out") or {}).get("classification") or {}
    if isinstance(ocr_meta, dict) and ocr_meta.get("classification_state"):
        return str(ocr_meta["classification_state"]).strip().upper()
    raw_type = str(doc_entry.get("doc_type") or "").strip().upper()
    if raw_type == "PASSPORT":
        return "PASSPORT"
    if raw_type in ("NATIONAL_ID_AADHAAR", "TAX_IDENTITY_PAN"):
        return "NATIONAL_ID"
    if raw_type in ("DRIVING_LICENCE", "DRIVING_LICENSE"):
        return "DRIVING_LICENSE"
    if raw_type == "OTHER_SUPPORTED_ID":
        return "OTHER_SUPPORTED_ID"
    return "UNKNOWN"


class DecisionEngine:
    """Deterministic, priority-ordered rule engine producing PASS / REVIEW / FAIL."""

    POLICY_VERSION = POLICY_VERSION

    @classmethod
    def get_policy_metadata(cls) -> Dict[str, Any]:
        return {
            "policy_version": cls.POLICY_VERSION,
            "outcomes": ["PASS", "REVIEW", "FAIL"],
            "document_specific_pass_requirements": {
                "PASSPORT": [
                    "Supported PASSPORT classification",
                    "Original evidence SHA-256 integrity VERIFIED",
                    "ICAO Doc 9303 Passive Authentication VERIFIED",
                    "Valid parsed MRZ with passing check digits and consistent OCR reconciliation",
                    "No unresolved contradiction or mandatory review",
                ],
                "NATIONAL_ID": [
                    "Supported NATIONAL_ID classification",
                    "Original evidence SHA-256 integrity VERIFIED",
                    "Verified cryptographic QR signature OR authoritative issuer verification",
                    "Consistent structured identity fields",
                    "No unresolved contradiction or mandatory review",
                ],
                "DRIVING_LICENSE": [
                    "Supported DRIVING_LICENSE classification",
                    "Original evidence SHA-256 integrity VERIFIED",
                    "Verified cryptographic QR signature OR authoritative issuer verification",
                    "No unresolved contradiction or mandatory review",
                ],
                "OTHER_SUPPORTED_ID": [
                    "Supported OTHER_SUPPORTED_ID classification",
                    "Original evidence SHA-256 integrity VERIFIED",
                    "Verified cryptographic QR signature OR authoritative issuer verification",
                    "No unresolved contradiction or mandatory review",
                ],
            },
            "non_fatal_signals": [
                "LOW_OCR_CONFIDENCE",
                "UNSUPPORTED_DOCUMENT_TYPE",
                "MISSING_QR_DATA",
                "UNAVAILABLE_PASSIVE_AUTH_OR_TRUST_BUNDLE",
                "INCONCLUSIVE_BIOMETRIC_COMPARISON",
                "HEURISTIC_ELA_NOISE_ORB_FFT_ANOMALIES",
            ],
        }

    @classmethod
    def evaluate_case_decision(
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
        risk_output: Optional[Dict[str, Any]] = None,
        consent_status: Optional[str] = None,
        require_selfie: bool = False,
        decision_timestamp: Optional[str] = None,
        policy_version: str = POLICY_VERSION,
    ) -> Dict[str, Any]:
        """Evaluates screening evidence deterministically and returns full explanation."""
        ts = decision_timestamp or datetime.now(timezone.utc).isoformat()
        ev_items: List[Dict[str, Any]] = []
        rule_results: List[Dict[str, Any]] = []
        mandatory_review_reasons: List[Dict[str, Any]] = []

        safe_docs = [d for d in (documents or []) if isinstance(d, dict)]
        safe_ocrs = [o for o in (ocr_results or []) if isinstance(o, dict)]
        safe_forensics = [f for f in (forensics_results or []) if isinstance(f, dict)]
        safe_qr_mrz = qr_mrz_analysis if isinstance(qr_mrz_analysis, dict) else {}
        safe_cross = cross_doc_analysis if isinstance(cross_doc_analysis, dict) else {}
        safe_face = face_analysis if isinstance(face_analysis, dict) else {}
        safe_synth = synthetic_analysis if isinstance(synthetic_analysis, dict) else {}
        safe_pa_list = [p for p in (passive_auth_results or []) if isinstance(p, dict)]
        safe_integrity = integrity_checks if isinstance(integrity_checks, dict) else {}
        safe_risk = risk_output if isinstance(risk_output, dict) else {}

        non_selfie_docs = [
            d for d in safe_docs if str(d.get("doc_type") or "").strip().upper() != "LIVE_SELFIE"
        ]
        consent_withdrawn = str(consent_status or "").strip().upper() == "WITHDRAWN"

        ev_counter = 0

        def next_ev_id(prefix: str) -> str:
            nonlocal ev_counter
            ev_counter += 1
            return f"{prefix}-{ev_counter:03d}"

        # Track rule inputs
        fail_triggers: List[Tuple[str, str, List[str], str]] = []  # (rule_id, code, ev_ids, msg)
        review_triggers: List[Tuple[str, str, List[str], str]] = []

        # ------------------------------------------------------------------
        # 1. EVIDENCE COLLECTION (authoritative -> structural -> heuristic -> unavailable)
        # ------------------------------------------------------------------

        # 1a. Original evidence SHA-256 / confirmed tampering
        integrity_verified = safe_integrity.get("original_integrity_verified")
        tampered_flag = bool(
            safe_integrity.get("confirmed_tampering") is True
            or safe_integrity.get("evidence_tampered") is True
            or integrity_verified is False
        )
        integrity_ev_id = next_ev_id("EV-INT")
        if tampered_flag:
            ev_items.append(
                _evidence_item(
                    evidence_id=integrity_ev_id,
                    category="EVIDENCE_INTEGRITY",
                    method="SHA256_AND_TAMPER_CHECK",
                    result=EV_FAILED,
                    severity="CRITICAL",
                    reliability=REL_CRYPTO,
                    source_document=safe_integrity.get("document_id"),
                    source_service="storage_and_ledger_integrity",
                    timestamp=ts,
                    verification_details=str(
                        safe_integrity.get("details")
                        or "Confirmed original evidence hash mismatch or tampering detected."
                    ),
                    related_rule_id="FAIL-001",
                    reason_code="EVIDENCE_INTEGRITY_TAMPERED",
                    metadata={
                        "original_integrity_verified": integrity_verified,
                        "confirmed_tampering": bool(safe_integrity.get("confirmed_tampering", False)),
                    },
                )
            )
            fail_triggers.append(
                (
                    "FAIL-001" if integrity_verified is False else "FAIL-003",
                    "INTERNAL_FILE_INTEGRITY_MISMATCH" if integrity_verified is False else "CONFIRMED_EVIDENCE_TAMPERING",
                    [integrity_ev_id],
                    (
                        "Internal stored evidence SHA-256 mismatch (local file integrity failure; distinct from external issuer authenticity)."
                        if integrity_verified is False
                        else "Confirmed evidence tampering detected."
                    ),
                )
            )
        elif integrity_verified is True:
            ev_items.append(
                _evidence_item(
                    evidence_id=integrity_ev_id,
                    category="EVIDENCE_INTEGRITY",
                    method="SHA256_ORIGINAL_BYTES",
                    result=EV_VERIFIED,
                    severity="INFO",
                    reliability=REL_CRYPTO,
                    source_document=None,
                    source_service="storage_and_ledger_integrity",
                    timestamp=ts,
                    verification_details="Original uploaded evidence bytes match recorded SHA-256 integrity hash.",
                    related_rule_id="PASS-003",
                    reason_code="ORIGINAL_INTEGRITY_VERIFIED",
                    metadata={"document_count": len(non_selfie_docs)},
                )
            )
        else:
            ev_items.append(
                _evidence_item(
                    evidence_id=integrity_ev_id,
                    category="EVIDENCE_INTEGRITY",
                    method="SHA256_ORIGINAL_BYTES",
                    result=EV_NOT_AVAILABLE,
                    severity="LOW",
                    reliability=REL_UNAVAILABLE,
                    source_document=None,
                    source_service="storage_and_ledger_integrity",
                    timestamp=ts,
                    verification_details="Original evidence integrity attestation was not supplied to decision evaluation.",
                    related_rule_id="REV-002",
                    reason_code="INTEGRITY_CHECK_NOT_AVAILABLE",
                )
            )

        # 1b. Explicit authoritative contradiction signal (if supplied by authoritative source)
        auth_contradiction = bool(safe_integrity.get("authoritative_contradiction") is True)
        if auth_contradiction:
            ac_id = next_ev_id("EV-ACON")
            ev_items.append(
                _evidence_item(
                    evidence_id=ac_id,
                    category="AUTHORITATIVE_CONSISTENCY",
                    method="AUTHORITATIVE_SOURCE_COMPARISON",
                    result=EV_FAILED,
                    severity="CRITICAL",
                    reliability=REL_CRYPTO,
                    source_document=safe_integrity.get("document_id"),
                    source_service="authoritative_verification",
                    timestamp=ts,
                    verification_details=str(
                        safe_integrity.get("authoritative_contradiction_details")
                        or "Identity data contradicted an independently verified authoritative source."
                    ),
                    related_rule_id="FAIL-005",
                    reason_code="AUTHORITATIVE_ID_CONTRADICTION",
                )
            )
            fail_triggers.append(
                (
                    "FAIL-005",
                    "AUTHORITATIVE_ID_CONTRADICTION",
                    [ac_id],
                    "Verified identity-data contradiction supported by authoritative evidence.",
                )
            )

        # 1c. Document classification (per non-selfie document)
        doc_class_states: List[str] = []
        unsupported_or_unknown_ev_ids: List[str] = []
        for idx, doc_entry in enumerate(non_selfie_docs):
            cls_state = _normalize_classification_state(doc_entry)
            doc_class_states.append(cls_state)
            doc_id = str(doc_entry.get("document_id") or f"DOC_{idx + 1}")
            cls_ev_id = next_ev_id("EV-CLS")
            if cls_state in SUPPORTED_CLASSIFICATION_STATES:
                ev_items.append(
                    _evidence_item(
                        evidence_id=cls_ev_id,
                        category="DOCUMENT_CLASSIFICATION",
                        method="MULTI_SIGNAL_RULE_CLASSIFIER",
                        result=EV_VERIFIED,
                        severity="INFO",
                        reliability=REL_STRUCTURAL,
                        source_document=doc_id,
                        source_service="document_classifier",
                        timestamp=ts,
                        verification_details=f"Document classified as supported type {cls_state} (not an authenticity proof).",
                        related_rule_id="PASS-001",
                        reason_code=f"CLASSIFICATION_SUPPORTED_{cls_state}",
                        metadata={"classification_state": cls_state},
                    )
                )
            else:
                ev_items.append(
                    _evidence_item(
                        evidence_id=cls_ev_id,
                        category="DOCUMENT_CLASSIFICATION",
                        method="MULTI_SIGNAL_RULE_CLASSIFIER",
                        result=EV_INCONCLUSIVE,
                        severity="MEDIUM",
                        reliability=REL_STRUCTURAL,
                        source_document=doc_id,
                        source_service="document_classifier",
                        timestamp=ts,
                        verification_details=(
                            "Document classified as NON_ID_UNSUPPORTED (non-identity document requires manual review)."
                            if cls_state == "NON_ID_UNSUPPORTED"
                            else "Document classification is UNKNOWN; cannot apply identity-specific verification rules."
                        ),
                        related_rule_id="REV-001",
                        reason_code=f"CLASSIFICATION_{cls_state}",
                        metadata={"classification_state": cls_state},
                    )
                )
                unsupported_or_unknown_ev_ids.append(cls_ev_id)

        if not non_selfie_docs:
            no_doc_id = next_ev_id("EV-CLS")
            ev_items.append(
                _evidence_item(
                    evidence_id=no_doc_id,
                    category="DOCUMENT_CLASSIFICATION",
                    method="DOCUMENT_INVENTORY",
                    result=EV_NOT_AVAILABLE,
                    severity="MEDIUM",
                    reliability=REL_UNAVAILABLE,
                    source_document=None,
                    source_service="document_classifier",
                    timestamp=ts,
                    verification_details="No identity document was submitted for classification or verification.",
                    related_rule_id="REV-001",
                    reason_code="NO_IDENTITY_DOCUMENT",
                )
            )
            unsupported_or_unknown_ev_ids.append(no_doc_id)

        if unsupported_or_unknown_ev_ids:
            review_triggers.append(
                (
                    "REV-001",
                    "UNSUPPORTED_OR_UNKNOWN_DOCUMENT",
                    unsupported_or_unknown_ev_ids,
                    "Document classification is UNKNOWN, NON_ID_UNSUPPORTED, or absent; manual review required.",
                )
            )

        # 1d. OCR extraction & image quality (NEVER triggers FAIL alone)
        ocr_service_unavailable_ids: List[str] = []
        ocr_quality_review_ids: List[str] = []
        has_extracted_structured_id = False
        for idx, o_item in enumerate(safe_ocrs):
            doc_id = str(o_item.get("document_id") or f"DOC_{idx + 1}")
            ocr_state = str(o_item.get("analysis_state") or "EXECUTED").strip().upper()
            meta_obj = o_item.get("processing_metadata") if isinstance(o_item.get("processing_metadata"), dict) else {}
            if not o_item.get("analysis_state") and meta_obj.get("analysis_state"):
                ocr_state = str(meta_obj["analysis_state"]).strip().upper()
            fields = o_item.get("structured_fields") if isinstance(o_item.get("structured_fields"), dict) else {}
            has_id_num = bool(str(fields.get("document_number") or "").strip())
            has_name = bool(str(fields.get("name") or "").strip())
            raw_conf = o_item.get("ocr_confidence")
            if raw_conf is None:
                raw_conf = meta_obj.get("extraction_confidence")

            if ocr_state in ("NOT_CONFIGURED", "EXECUTION_ERROR"):
                ev_id = next_ev_id("EV-OCR")
                ev_items.append(
                    _evidence_item(
                        evidence_id=ev_id,
                        category="OCR_EXTRACTION",
                        method="TEXT_EXTRACTION",
                        result=EV_NOT_AVAILABLE,
                        severity="MEDIUM",
                        reliability=REL_UNAVAILABLE,
                        source_document=doc_id,
                        source_service="ocr_service",
                        timestamp=ts,
                        verification_details=f"OCR service unavailable or errored ({ocr_state}); treated as missing evidence, not fraud.",
                        related_rule_id="REV-002",
                        reason_code=f"OCR_{ocr_state}",
                        metadata={"analysis_state": ocr_state},
                    )
                )
                ocr_service_unavailable_ids.append(ev_id)
            elif ocr_state == "EXECUTED_NO_TEXT" or (not has_id_num and not has_name):
                ev_id = next_ev_id("EV-OCR")
                ev_items.append(
                    _evidence_item(
                        evidence_id=ev_id,
                        category="OCR_EXTRACTION",
                        method="TEXT_EXTRACTION",
                        result=EV_INCONCLUSIVE,
                        severity="LOW",
                        reliability=REL_HEURISTIC,
                        source_document=doc_id,
                        source_service="ocr_service",
                        timestamp=ts,
                        verification_details="Insufficient legible text or identity fields extracted (never treated as proof of forgery).",
                        related_rule_id="REV-003",
                        reason_code="OCR_INSUFFICIENT_FIELDS",
                        metadata={"analysis_state": ocr_state, "has_id_number": has_id_num, "has_name": has_name},
                    )
                )
                ocr_quality_review_ids.append(ev_id)
            elif raw_conf is not None and float(raw_conf) < 60.0:
                has_extracted_structured_id = has_extracted_structured_id or (has_id_num and has_name)
                ev_id = next_ev_id("EV-OCR")
                ev_items.append(
                    _evidence_item(
                        evidence_id=ev_id,
                        category="OCR_EXTRACTION",
                        method="TEXT_EXTRACTION",
                        result=EV_INCONCLUSIVE,
                        severity="LOW",
                        reliability=REL_HEURISTIC,
                        source_document=doc_id,
                        source_service="ocr_service",
                        timestamp=ts,
                        verification_details="Low OCR token readability confidence; requires review rather than rejection.",
                        related_rule_id="REV-003",
                        reason_code="OCR_LOW_CONFIDENCE",
                        metadata={"ocr_confidence": round(float(raw_conf), 1), "calibrated": False},
                    )
                )
                ocr_quality_review_ids.append(ev_id)
            else:
                if has_id_num and has_name:
                    has_extracted_structured_id = True
                ev_id = next_ev_id("EV-OCR")
                ev_items.append(
                    _evidence_item(
                        evidence_id=ev_id,
                        category="OCR_EXTRACTION",
                        method="TEXT_EXTRACTION",
                        result=EV_VERIFIED if (has_id_num and has_name) else EV_INCONCLUSIVE,
                        severity="INFO" if (has_id_num and has_name) else "LOW",
                        reliability=REL_STRUCTURAL,
                        source_document=doc_id,
                        source_service="ocr_service",
                        timestamp=ts,
                        verification_details=(
                            "Structured identity fields extracted (text readability only; not issuer authenticity)."
                            if (has_id_num and has_name)
                            else "Partial identity fields extracted; complete identity structure unconfirmed."
                        ),
                        related_rule_id="PASS-001" if (has_id_num and has_name) else "REV-003",
                        reason_code="OCR_FIELDS_EXTRACTED" if (has_id_num and has_name) else "OCR_PARTIAL_FIELDS",
                        metadata={"has_id_number": has_id_num, "has_name": has_name, "calibrated": False},
                    )
                )
                if not (has_id_num and has_name):
                    ocr_quality_review_ids.append(ev_id)

        # Check preprocessing quality flags from forensics or doc entries
        for idx, f_item in enumerate(safe_forensics):
            doc_id = str(f_item.get("document_id") or f"DOC_{idx + 1}")
            q_meta = f_item.get("quality_meta") or {}
            q_status = str(q_meta.get("quality_status") or f_item.get("image_quality") or "").strip().upper()
            if q_status in ("BLANK_OR_UNIFORM", "LOW_RESOLUTION", "POOR_BLURRY", "INVALID_EMPTY_IMAGE"):
                ev_id = next_ev_id("EV-QTY")
                ev_items.append(
                    _evidence_item(
                        evidence_id=ev_id,
                        category="IMAGE_QUALITY",
                        method="OPENCV_QUALITY_ASSESSMENT",
                        result=EV_INCONCLUSIVE,
                        severity="LOW",
                        reliability=REL_HEURISTIC,
                        source_document=doc_id,
                        source_service="document_preprocessor",
                        timestamp=ts,
                        verification_details=f"Document image quality flagged {q_status}; unreadable imagery requires review, not rejection.",
                        related_rule_id="REV-003",
                        reason_code=f"IMAGE_QUALITY_{q_status}",
                        metadata={"quality_status": q_status},
                    )
                )
                ocr_quality_review_ids.append(ev_id)

        if ocr_service_unavailable_ids:
            review_triggers.append(
                (
                    "REV-002",
                    "SERVICE_UNAVAILABLE",
                    ocr_service_unavailable_ids,
                    "Verification service (OCR) was unavailable or errored; safe fallback to REVIEW.",
                )
            )
        if ocr_quality_review_ids:
            review_triggers.append(
                (
                    "REV-003",
                    "INSUFFICIENT_OCR_OR_QUALITY",
                    ocr_quality_review_ids,
                    "OCR readability or image quality is insufficient for automated clearance.",
                )
            )

        # 1e. ICAO Doc 9303 Passive Authentication
        pa_verified = False
        pa_unavailable_ids: List[str] = []
        pa_fail_ids: List[str] = []
        for idx, pa in enumerate(safe_pa_list):
            pa_status = str(pa.get("status") or "EF_SOD_NOT_PRESENT").strip().upper()
            trust_chain_ok = bool(pa.get("trust_chain_established") is True)
            doc_id = str(pa.get("document_id") or f"DOC_{idx + 1}")
            ev_id = next_ev_id("EV-PA")
            if pa_status == "PASSIVE_AUTHENTICATION_VERIFIED" and pa.get("verified") is True:
                pa_verified = True
                ev_items.append(
                    _evidence_item(
                        evidence_id=ev_id,
                        category="CRYPTOGRAPHIC_AUTHENTICATION",
                        method="ICAO_PASSIVE_AUTHENTICATION",
                        result=EV_VERIFIED,
                        severity="INFO",
                        reliability=REL_CRYPTO,
                        source_document=doc_id,
                        source_service="icao_passive_auth",
                        timestamp=ts,
                        verification_details="CMS EF.SOD signature, CSCA chain, revocation check, and Data Group hashes verified.",
                        related_rule_id="PASS-001",
                        reason_code="PA_VERIFIED",
                        metadata={"status": pa_status, "trust_chain_established": True},
                    )
                )
            elif pa_status in _PA_CRITICAL_FAILURES and trust_chain_ok:
                ev_items.append(
                    _evidence_item(
                        evidence_id=ev_id,
                        category="CRYPTOGRAPHIC_AUTHENTICATION",
                        method="ICAO_PASSIVE_AUTHENTICATION",
                        result=EV_FAILED,
                        severity="CRITICAL",
                        reliability=REL_CRYPTO,
                        source_document=doc_id,
                        source_service="icao_passive_auth",
                        timestamp=ts,
                        verification_details=f"External ICAO Passive Authentication failed against validated trust chain ({pa_status}).",
                        related_rule_id="FAIL-006",
                        reason_code=f"PA_{pa_status}",
                        metadata={"status": pa_status, "trust_chain_established": True},
                    )
                )
                pa_fail_ids.append(ev_id)
            elif pa_status in _PA_CRITICAL_FAILURES and not trust_chain_ok:
                ev_items.append(
                    _evidence_item(
                        evidence_id=ev_id,
                        category="CRYPTOGRAPHIC_AUTHENTICATION",
                        method="ICAO_PASSIVE_AUTHENTICATION",
                        result=EV_INCONCLUSIVE,
                        severity="MEDIUM",
                        reliability=REL_UNAVAILABLE,
                        source_document=doc_id,
                        source_service="icao_passive_auth",
                        timestamp=ts,
                        verification_details=(
                            f"Passive Authentication reported {pa_status} without an established CSCA trust chain; "
                            "routed to REVIEW rather than definitive cryptographic FAIL."
                        ),
                        related_rule_id="REV-004",
                        reason_code="PA_UNTRUSTED_CHAIN_INCONCLUSIVE",
                        metadata={"status": pa_status, "trust_chain_established": False},
                    )
                )
                pa_unavailable_ids.append(ev_id)
            else:
                state = EV_NOT_APPLICABLE if pa_status == "NOT_APPLICABLE" else EV_NOT_AVAILABLE
                ev_items.append(
                    _evidence_item(
                        evidence_id=ev_id,
                        category="CRYPTOGRAPHIC_AUTHENTICATION",
                        method="ICAO_PASSIVE_AUTHENTICATION",
                        result=state,
                        severity="LOW",
                        reliability=REL_UNAVAILABLE,
                        source_document=doc_id,
                        source_service="icao_passive_auth",
                        timestamp=ts,
                        verification_details=f"ICAO Passive Authentication unavailable or trust material absent ({pa_status}); not a fraud signal.",
                        related_rule_id="REV-004",
                        reason_code=f"PA_{pa_status}",
                        metadata={"status": pa_status, "trust_chain_established": trust_chain_ok},
                    )
                )
                if state == EV_NOT_AVAILABLE:
                    pa_unavailable_ids.append(ev_id)

        if pa_fail_ids:
            fail_triggers.append(
                (
                    "FAIL-006",
                    "EXTERNAL_CRYPTO_AUTH_FAILURE",
                    pa_fail_ids,
                    "External document-authenticity failure verified against an established CSCA trust chain.",
                )
            )

        has_passport = "PASSPORT" in doc_class_states
        if has_passport and not pa_verified and not pa_fail_ids:
            if not pa_unavailable_ids:
                ev_id = next_ev_id("EV-PA")
                ev_items.append(
                    _evidence_item(
                        evidence_id=ev_id,
                        category="CRYPTOGRAPHIC_AUTHENTICATION",
                        method="ICAO_PASSIVE_AUTHENTICATION",
                        result=EV_NOT_AVAILABLE,
                        severity="LOW",
                        reliability=REL_UNAVAILABLE,
                        source_document=None,
                        source_service="icao_passive_auth",
                        timestamp=ts,
                        verification_details="EF.SOD cryptographic passive authentication data or CSCA trust bundle is unavailable for this optical passport.",
                        related_rule_id="REV-004",
                        reason_code="PA_TRUST_OR_SOD_UNAVAILABLE",
                    )
                )
                pa_unavailable_ids.append(ev_id)
            review_triggers.append(
                (
                    "REV-004",
                    "PASSIVE_AUTH_UNAVAILABLE",
                    pa_unavailable_ids,
                    "Passive Authentication data or CSCA trust anchor unavailable; optical passports require REVIEW.",
                )
            )
        elif pa_unavailable_ids and not pa_fail_ids:
            review_triggers.append(
                (
                    "REV-004",
                    "PASSIVE_AUTH_UNAVAILABLE",
                    pa_unavailable_ids,
                    "Passive Authentication check could not be completed due to missing trust material or data.",
                )
            )

        # 1f. MRZ verification (document-specific; conclusive check-digit failure ONLY when cleanly parsed)
        per_doc_mrz = [m for m in (safe_qr_mrz.get("per_document_mrz") or []) if isinstance(m, dict)]
        if not per_doc_mrz and isinstance(safe_qr_mrz.get("mrz_analysis"), dict):
            per_doc_mrz = [safe_qr_mrz["mrz_analysis"]]

        mrz_verified_ok = False
        mrz_fail_ids: List[str] = []
        mrz_conflict_ids: List[str] = []
        mrz_missing_ids: List[str] = []
        for idx, m_item in enumerate(per_doc_mrz):
            doc_id = str(m_item.get("document_id") or f"DOC_{idx + 1}")
            mrz_det = bool(m_item.get("mrz_detected"))
            mrz_req = bool(m_item.get("mrz_required"))
            struct_ok = bool(m_item.get("structure_valid"))
            chk_ok = m_item.get("checksum_valid")
            mrz_fmt = str(m_item.get("mrz_format") or "")
            ocr_st = str(m_item.get("ocr_consistency_status") or "NOT_PRESENT").upper()
            mrz_source = str(m_item.get("mrz_source") or "OCR").strip().upper()
            mrz_independent = bool(
                m_item.get("independently_verified") is True or mrz_source in ("EF_DG1", "INDEPENDENT_VERIFIED")
            )
            ev_id = next_ev_id("EV-MRZ")

            if not mrz_det:
                ev_items.append(
                    _evidence_item(
                        evidence_id=ev_id,
                        category="DOCUMENT_SYNTAX_MRZ",
                        method="ICAO_9303_MRZ_PARSER",
                        result=EV_NOT_AVAILABLE if mrz_req else EV_NOT_APPLICABLE,
                        severity="MEDIUM" if mrz_req else "INFO",
                        reliability=REL_UNAVAILABLE if mrz_req else REL_STRUCTURAL,
                        source_document=doc_id,
                        source_service="mrz_service",
                        timestamp=ts,
                        verification_details=(
                            "Required MRZ zone was not detected in passport document."
                            if mrz_req
                            else "MRZ check is not required for this document type."
                        ),
                        related_rule_id="REV-009" if mrz_req else None,
                        reason_code="MRZ_MISSING_REQUIRED" if mrz_req else "MRZ_NOT_APPLICABLE",
                        metadata={"mrz_required": mrz_req, "mrz_source": mrz_source},
                    )
                )
                if mrz_req:
                    mrz_missing_ids.append(ev_id)
            elif struct_ok and mrz_fmt in ("TD1", "TD2", "TD3") and chk_ok is False and mrz_independent:
                ev_items.append(
                    _evidence_item(
                        evidence_id=ev_id,
                        category="DOCUMENT_SYNTAX_MRZ",
                        method="ICAO_9303_CHECK_DIGIT",
                        result=EV_FAILED,
                        severity="HIGH",
                        reliability=REL_CRYPTO if mrz_source == "EF_DG1" else REL_STRUCTURAL,
                        source_document=doc_id,
                        source_service="mrz_service",
                        timestamp=ts,
                        verification_details=f"Conclusive ICAO Doc 9303 ({mrz_fmt}) check-digit failure on independently verified MRZ ({mrz_source}).",
                        related_rule_id="FAIL-004",
                        reason_code="MRZ_INDEPENDENT_CHECKDIGIT_FAILED",
                        metadata={
                            "mrz_format": mrz_fmt,
                            "structure_valid": struct_ok,
                            "checksum_valid": False,
                            "mrz_source": mrz_source,
                            "independently_verified": True,
                        },
                    )
                )
                mrz_fail_ids.append(ev_id)
            elif struct_ok and mrz_fmt in ("TD1", "TD2", "TD3") and chk_ok is False and not mrz_independent:
                ev_items.append(
                    _evidence_item(
                        evidence_id=ev_id,
                        category="DOCUMENT_SYNTAX_MRZ",
                        method="OCR_MRZ_CHECK_DIGIT",
                        result=EV_INCONCLUSIVE,
                        severity="MEDIUM",
                        reliability=REL_HEURISTIC,
                        source_document=doc_id,
                        source_service="mrz_service",
                        timestamp=ts,
                        verification_details=(
                            f"OCR-extracted MRZ ({mrz_fmt}) failed check digits; OCR-only mismatches may stem from "
                            "character misreads and NEVER independently establish fraud (routed to REVIEW)."
                        ),
                        related_rule_id="REV-009",
                        reason_code="MRZ_OCR_CHECKDIGIT_UNVERIFIED",
                        metadata={
                            "mrz_format": mrz_fmt,
                            "structure_valid": struct_ok,
                            "checksum_valid": False,
                            "mrz_source": mrz_source,
                            "independently_verified": False,
                        },
                    )
                )
                mrz_missing_ids.append(ev_id)
            elif not struct_ok or chk_ok is None:
                ev_items.append(
                    _evidence_item(
                        evidence_id=ev_id,
                        category="DOCUMENT_SYNTAX_MRZ",
                        method="ICAO_9303_MRZ_PARSER",
                        result=EV_INCONCLUSIVE,
                        severity="MEDIUM",
                        reliability=REL_STRUCTURAL,
                        source_document=doc_id,
                        source_service="mrz_service",
                        timestamp=ts,
                        verification_details="MRZ candidate detected but structure or check digits could not be conclusively parsed.",
                        related_rule_id="REV-003",
                        reason_code="MRZ_STRUCTURE_INCONCLUSIVE",
                        metadata={"mrz_format": mrz_fmt, "structure_valid": struct_ok},
                    )
                )
                mrz_missing_ids.append(ev_id)
            elif ocr_st == "MISMATCH" or bool(m_item.get("discrepancies_with_ocr")):
                ev_items.append(
                    _evidence_item(
                        evidence_id=ev_id,
                        category="DOCUMENT_SYNTAX_MRZ",
                        method="ICAO_9303_MRZ_OCR_RECONCILE",
                        result=EV_INCONCLUSIVE,
                        severity="HIGH",
                        reliability=REL_CORROBORATED,
                        source_document=doc_id,
                        source_service="mrz_service",
                        timestamp=ts,
                        verification_details="Valid MRZ lines disagree with OCR text fields; manual reconciliation required.",
                        related_rule_id="REV-007",
                        reason_code="MRZ_OCR_CONFLICT",
                        metadata={"mrz_format": mrz_fmt, "ocr_consistency_status": ocr_st},
                    )
                )
                mrz_conflict_ids.append(ev_id)
            elif chk_ok is True and ocr_st == "CONSISTENT":
                mrz_verified_ok = True
                ev_items.append(
                    _evidence_item(
                        evidence_id=ev_id,
                        category="DOCUMENT_SYNTAX_MRZ",
                        method="ICAO_9303_CHECK_DIGIT",
                        result=EV_VERIFIED,
                        severity="INFO",
                        reliability=REL_STRUCTURAL,
                        source_document=doc_id,
                        source_service="mrz_service",
                        timestamp=ts,
                        verification_details=f"ICAO Doc 9303 ({mrz_fmt}) MRZ check digits valid and consistent with OCR (non-cryptographic).",
                        related_rule_id="PASS-001",
                        reason_code="MRZ_SYNTAX_AND_OCR_CONSISTENT",
                        metadata={"mrz_format": mrz_fmt, "checksum_valid": True},
                    )
                )
            else:
                ev_items.append(
                    _evidence_item(
                        evidence_id=ev_id,
                        category="DOCUMENT_SYNTAX_MRZ",
                        method="ICAO_9303_MRZ_PARSER",
                        result=EV_INCONCLUSIVE,
                        severity="LOW",
                        reliability=REL_STRUCTURAL,
                        source_document=doc_id,
                        source_service="mrz_service",
                        timestamp=ts,
                        verification_details="MRZ check digits valid, but OCR field comparison is inconclusive.",
                        related_rule_id="REV-009",
                        reason_code="MRZ_OCR_INCONCLUSIVE",
                        metadata={"mrz_format": mrz_fmt, "ocr_consistency_status": ocr_st},
                    )
                )
                mrz_missing_ids.append(ev_id)

        if mrz_fail_ids:
            fail_triggers.append(
                (
                    "FAIL-004",
                    "MRZ_CONCL_CHECKDIGIT_FAILURE",
                    mrz_fail_ids,
                    "Conclusive ICAO Doc 9303 MRZ check-digit failure on validly structured MRZ.",
                )
            )
        if mrz_missing_ids:
            review_triggers.append(
                (
                    "REV-009",
                    "MISSING_REQUIRED_VERIFICATION",
                    mrz_missing_ids,
                    "Required MRZ zone or conclusive MRZ-OCR verification data is missing/inconclusive.",
                )
            )

        # 1g. QR verification (missing QR is NOT a failure!)
        per_doc_qr = [q for q in (safe_qr_mrz.get("per_document_qr") or []) if isinstance(q, dict)]
        if not per_doc_qr and isinstance(safe_qr_mrz.get("qr_analysis"), dict):
            per_doc_qr = [safe_qr_mrz["qr_analysis"]]

        qr_crypto_verified = False
        qr_crypto_invalid_ids: List[str] = []
        qr_review_ids: List[str] = []
        qr_conflict_ids: List[str] = []
        for idx, q_item in enumerate(per_doc_qr):
            doc_id = str(q_item.get("document_id") or f"DOC_{idx + 1}")
            q_status = str(q_item.get("consistency_status") or "NOT_PRESENT").strip().upper()
            q_crypto = str(q_item.get("cryptographic_verification") or "NOT_AVAILABLE").strip().upper()
            q_key_trusted = bool(
                q_item.get("signing_key_verified") is True or q_item.get("trust_chain_established") is True
            )
            q_req = bool(q_item.get("qr_required"))
            ev_id = next_ev_id("EV-QR")

            if q_crypto in _QR_CRYPTO_INVALID_STATES and q_key_trusted:
                ev_items.append(
                    _evidence_item(
                        evidence_id=ev_id,
                        category="QR_VERIFICATION",
                        method="QR_CRYPTOGRAPHIC_SIGNATURE",
                        result=EV_FAILED,
                        severity="CRITICAL",
                        reliability=REL_CRYPTO,
                        source_document=doc_id,
                        source_service="qr_service",
                        timestamp=ts,
                        verification_details=f"Cryptographic QR signature verification failed against verified signing key ({q_crypto}).",
                        related_rule_id="FAIL-002",
                        reason_code="QR_CRYPTO_SIGNATURE_INVALID",
                        metadata={"cryptographic_verification": q_crypto, "signing_key_verified": True},
                    )
                )
                qr_crypto_invalid_ids.append(ev_id)
            elif q_crypto in _QR_CRYPTO_INVALID_STATES and not q_key_trusted:
                ev_items.append(
                    _evidence_item(
                        evidence_id=ev_id,
                        category="QR_VERIFICATION",
                        method="QR_CRYPTOGRAPHIC_SIGNATURE",
                        result=EV_INCONCLUSIVE,
                        severity="MEDIUM",
                        reliability=REL_UNAVAILABLE,
                        source_document=doc_id,
                        source_service="qr_service",
                        timestamp=ts,
                        verification_details=(
                            f"QR signature reported {q_crypto} without a verified signing key or trust chain; "
                            "routed to REVIEW rather than definitive cryptographic FAIL."
                        ),
                        related_rule_id="REV-005",
                        reason_code="QR_SIGNING_KEY_UNVERIFIED",
                        metadata={"cryptographic_verification": q_crypto, "signing_key_verified": False},
                    )
                )
                qr_review_ids.append(ev_id)
            elif q_crypto == "VERIFIED" and q_status == "CONSISTENT":
                qr_crypto_verified = True
                ev_items.append(
                    _evidence_item(
                        evidence_id=ev_id,
                        category="QR_VERIFICATION",
                        method="QR_CRYPTOGRAPHIC_SIGNATURE",
                        result=EV_VERIFIED,
                        severity="INFO",
                        reliability=REL_CRYPTO,
                        source_document=doc_id,
                        source_service="qr_service",
                        timestamp=ts,
                        verification_details="QR payload signature cryptographically verified and consistent with document fields.",
                        related_rule_id="PASS-001",
                        reason_code="QR_CRYPTO_VERIFIED",
                        metadata={"consistency_status": q_status, "cryptographic_verification": q_crypto},
                    )
                )
            elif q_status == "INCONSISTENT":
                ev_items.append(
                    _evidence_item(
                        evidence_id=ev_id,
                        category="QR_VERIFICATION",
                        method="QR_PAYLOAD_RECONCILIATION",
                        result=EV_INCONCLUSIVE,
                        severity="HIGH",
                        reliability=REL_CORROBORATED,
                        source_document=doc_id,
                        source_service="qr_service",
                        timestamp=ts,
                        verification_details="Decoded QR fields conflict with OCR text; requires manual review to rule out OCR error vs alteration.",
                        related_rule_id="REV-007",
                        reason_code="QR_OCR_CONFLICT",
                        metadata={"consistency_status": q_status, "cryptographic_verification": q_crypto},
                    )
                )
                qr_conflict_ids.append(ev_id)
            elif q_status in ("CODE_UNREADABLE", "INCONCLUSIVE", "INCONCLUSIVE_FORMAT"):
                ev_items.append(
                    _evidence_item(
                        evidence_id=ev_id,
                        category="QR_VERIFICATION",
                        method="QR_DECODE",
                        result=EV_INCONCLUSIVE,
                        severity="LOW",
                        reliability=REL_STRUCTURAL,
                        source_document=doc_id,
                        source_service="qr_service",
                        timestamp=ts,
                        verification_details=f"QR code could not be conclusively decoded ({q_status}); missing/unreadable QR does not establish fraud.",
                        related_rule_id="REV-005",
                        reason_code=f"QR_{q_status}",
                        metadata={"consistency_status": q_status},
                    )
                )
                qr_review_ids.append(ev_id)
            elif q_status == "CONSISTENT":
                ev_items.append(
                    _evidence_item(
                        evidence_id=ev_id,
                        category="QR_VERIFICATION",
                        method="QR_PAYLOAD_SYNTAX",
                        result=EV_INCONCLUSIVE,
                        severity="INFO",
                        reliability=REL_STRUCTURAL,
                        source_document=doc_id,
                        source_service="qr_service",
                        timestamp=ts,
                        verification_details="Unsigned QR payload matches OCR fields syntactically; cryptographic issuer signature not verified.",
                        related_rule_id="REV-010",
                        reason_code="QR_CONSISTENT_UNSIGNED",
                        metadata={"consistency_status": q_status, "cryptographic_verification": q_crypto},
                    )
                )
            else:
                state = EV_NOT_AVAILABLE if q_req else EV_NOT_APPLICABLE
                ev_items.append(
                    _evidence_item(
                        evidence_id=ev_id,
                        category="QR_VERIFICATION",
                        method="QR_DECODE",
                        result=state,
                        severity="INFO",
                        reliability=REL_UNAVAILABLE,
                        source_document=doc_id,
                        source_service="qr_service",
                        timestamp=ts,
                        verification_details="No QR code present; absence of QR data is never treated as a fraud failure.",
                        related_rule_id="REV-005" if q_req else None,
                        reason_code="QR_NOT_PRESENT",
                        metadata={"qr_required": q_req},
                    )
                )
                if q_req:
                    qr_review_ids.append(ev_id)

        if qr_crypto_invalid_ids:
            fail_triggers.append(
                (
                    "FAIL-002",
                    "QR_CRYPTO_SIGNATURE_INVALID",
                    qr_crypto_invalid_ids,
                    "QR cryptographic signature verification failed.",
                )
            )
        if qr_review_ids:
            review_triggers.append(
                (
                    "REV-005",
                    "QR_INCONCLUSIVE_OR_UNREADABLE",
                    qr_review_ids,
                    "QR code was unreadable, inconclusive, or missing where required.",
                )
            )

        # 1h. Cross-document reconciliation
        cross_status = str(safe_cross.get("cross_check_status") or "SINGLE_DOCUMENT_ONLY").strip().upper()
        cross_conflict_ids: List[str] = []
        cross_ev_id = next_ev_id("EV-XDOC")
        if cross_status == "MISMATCH_DETECTED":
            ev_items.append(
                _evidence_item(
                    evidence_id=cross_ev_id,
                    category="CROSS_DOCUMENT_RECONCILIATION",
                    method="PAIRWISE_FIELD_COMPARISON",
                    result=EV_INCONCLUSIVE,
                    severity="HIGH",
                    reliability=REL_CORROBORATED,
                    source_document=None,
                    source_service="cross_document_service",
                    timestamp=ts,
                    verification_details="Conflicting identity attributes observed across OCR-extracted documents; manual review required.",
                    related_rule_id="REV-007",
                    reason_code="CROSS_DOC_MISMATCH",
                    metadata={"cross_check_status": cross_status, "discrepancy_count": len(safe_cross.get("discrepancies") or [])},
                )
            )
            cross_conflict_ids.append(cross_ev_id)
        elif cross_status == "PARTIALLY_CONSISTENT":
            ev_items.append(
                _evidence_item(
                    evidence_id=cross_ev_id,
                    category="CROSS_DOCUMENT_RECONCILIATION",
                    method="PAIRWISE_FIELD_COMPARISON",
                    result=EV_INCONCLUSIVE,
                    severity="LOW",
                    reliability=REL_CORROBORATED,
                    source_document=None,
                    source_service="cross_document_service",
                    timestamp=ts,
                    verification_details="Minor or partial identity-field variations detected across documents.",
                    related_rule_id="REV-007",
                    reason_code="CROSS_DOC_PARTIAL",
                    metadata={"cross_check_status": cross_status},
                )
            )
            cross_conflict_ids.append(cross_ev_id)
        elif cross_status == "CONSISTENT_MATCH":
            ev_items.append(
                _evidence_item(
                    evidence_id=cross_ev_id,
                    category="CROSS_DOCUMENT_RECONCILIATION",
                    method="PAIRWISE_FIELD_COMPARISON",
                    result=EV_VERIFIED,
                    severity="INFO",
                    reliability=REL_CORROBORATED,
                    source_document=None,
                    source_service="cross_document_service",
                    timestamp=ts,
                    verification_details="Extracted identity fields are consistent across submitted documents.",
                    related_rule_id="PASS-002",
                    reason_code="CROSS_DOC_CONSISTENT",
                    metadata={"cross_check_status": cross_status},
                )
            )
        else:
            ev_items.append(
                _evidence_item(
                    evidence_id=cross_ev_id,
                    category="CROSS_DOCUMENT_RECONCILIATION",
                    method="PAIRWISE_FIELD_COMPARISON",
                    result=EV_NOT_APPLICABLE,
                    severity="INFO",
                    reliability=REL_UNAVAILABLE,
                    source_document=None,
                    source_service="cross_document_service",
                    timestamp=ts,
                    verification_details="Single document submitted; cross-document reconciliation not applicable.",
                    related_rule_id=None,
                    reason_code="CROSS_DOC_SINGLE_DOCUMENT",
                    metadata={"cross_check_status": cross_status},
                )
            )

        all_conflict_ids = mrz_conflict_ids + qr_conflict_ids + cross_conflict_ids
        if all_conflict_ids:
            review_triggers.append(
                (
                    "REV-007",
                    "CONFLICTING_IDENTITY_ATTRIBUTES",
                    all_conflict_ids,
                    "Conflicting identity attributes detected across OCR/MRZ/QR comparisons; manual review required.",
                )
            )

        # 1i. Biometric face comparison & synthetic-media heuristic (NEVER standalone FAIL; privacy-safe when withdrawn)
        bio_review_ids: List[str] = []
        face_status = str(safe_face.get("match_status") or "").strip().upper()
        face_calibrated = bool(safe_face.get("calibrated") is True)
        if consent_withdrawn or face_status == "CONSENT_WITHDRAWN":
            ev_id = next_ev_id("EV-BIO")
            ev_items.append(
                _evidence_item(
                    evidence_id=ev_id,
                    category="BIOMETRIC_VERIFICATION",
                    method="BIOMETRIC_CONSENT_GATE",
                    result=EV_NOT_APPLICABLE,
                    severity="INFO",
                    reliability=REL_UNAVAILABLE,
                    source_document=None,
                    source_service="face_service",
                    timestamp=ts,
                    verification_details="Biometric consent withdrawn; biometric telemetry excluded from decision.",
                    related_rule_id="REV-006" if require_selfie else None,
                    reason_code="BIOMETRIC_CONSENT_WITHDRAWN",
                )
            )
            if require_selfie:
                bio_review_ids.append(ev_id)
        elif face_status == "MATCH" and face_calibrated:
            ev_id = next_ev_id("EV-BIO")
            ev_items.append(
                _evidence_item(
                    evidence_id=ev_id,
                    category="BIOMETRIC_VERIFICATION",
                    method="CALIBRATED_FACE_MATCH",
                    result=EV_VERIFIED,
                    severity="INFO",
                    reliability=REL_CORROBORATED,
                    source_document="LIVE_SELFIE",
                    source_service="face_service",
                    timestamp=ts,
                    verification_details="Calibrated facial comparison matched above configured threshold.",
                    related_rule_id="PASS-001",
                    reason_code="BIOMETRIC_MATCH_VERIFIED",
                    metadata={"calibrated": True},
                )
            )
        elif face_status in ("MATCH", "POSSIBLE_MATCH", "FACE_NOT_DETECTED", "FACE_NOT_DETECTED_IN_SECONDARY", "NO_MATCH"):
            ev_id = next_ev_id("EV-BIO")
            ev_items.append(
                _evidence_item(
                    evidence_id=ev_id,
                    category="BIOMETRIC_VERIFICATION",
                    method="UNCALIBRATED_FACE_COMPARISON",
                    result=EV_INCONCLUSIVE,
                    severity="MEDIUM" if face_status == "NO_MATCH" else "LOW",
                    reliability=REL_HEURISTIC,
                    source_document="LIVE_SELFIE",
                    source_service="face_service",
                    timestamp=ts,
                    verification_details="Facial comparison is uncalibrated or inconclusive; requires human review, not automated fraud rejection.",
                    related_rule_id="REV-006",
                    reason_code=f"BIOMETRIC_{face_status}_UNCALIBRATED" if not face_calibrated else f"BIOMETRIC_{face_status}",
                    metadata={"calibrated": face_calibrated, "match_status": face_status},
                )
            )
            bio_review_ids.append(ev_id)
        elif require_selfie:
            ev_id = next_ev_id("EV-BIO")
            ev_items.append(
                _evidence_item(
                    evidence_id=ev_id,
                    category="BIOMETRIC_VERIFICATION",
                    method="SELFIE_REQUIREMENT",
                    result=EV_NOT_AVAILABLE,
                    severity="MEDIUM",
                    reliability=REL_UNAVAILABLE,
                    source_document=None,
                    source_service="face_service",
                    timestamp=ts,
                    verification_details="Workflow required a live selfie, which was not provided.",
                    related_rule_id="REV-006",
                    reason_code="REQUIRED_SELFIE_MISSING",
                )
            )
            bio_review_ids.append(ev_id)

        if bio_review_ids:
            review_triggers.append(
                (
                    "REV-006",
                    "BIOMETRIC_INCONCLUSIVE",
                    bio_review_ids,
                    "Biometric verification is required, inconclusive, or uncalibrated; routed to REVIEW.",
                )
            )

        # 1j. Heuristic image forensics & synthetic-media FFT (strictly REVIEW, NEVER standalone FAIL!)
        heuristic_review_ids: List[str] = []
        for idx, f_item in enumerate(safe_forensics):
            doc_id = str(f_item.get("document_id") or f"DOC_{idx + 1}")
            ela_st = str(f_item.get("ela_anomaly_detected") or "NO_ELA_ANOMALY_DETECTED").strip().upper()
            if ela_st in ("ANOMALOUS_TAMPERING_INDICATOR", "SUSPICIOUS_RECOMPRESSION", "ANOMALOUS"):
                ev_id = next_ev_id("EV-FOR")
                ev_items.append(
                    _evidence_item(
                        evidence_id=ev_id,
                        category="IMAGE_FORENSICS_HEURISTIC",
                        method="ELA_RECOMPRESSION",
                        result=EV_INCONCLUSIVE,
                        severity="MEDIUM",
                        reliability=REL_HEURISTIC,
                        source_document=doc_id,
                        source_service="image_forensics",
                        timestamp=ts,
                        verification_details=f"Uncalibrated ELA heuristic flagged {ela_st}; heuristic anomalies trigger REVIEW, never automatic FAIL.",
                        related_rule_id="REV-008",
                        reason_code="HEURISTIC_ELA_ANOMALY",
                        metadata={"ela_status": ela_st, "calibrated": False},
                    )
                )
                heuristic_review_ids.append(ev_id)
            elif f_item.get("analysis_executed") is False and ela_st != "CONSENT_REQUIRED":
                ev_id = next_ev_id("EV-FOR")
                ev_items.append(
                    _evidence_item(
                        evidence_id=ev_id,
                        category="IMAGE_FORENSICS_HEURISTIC",
                        method="ELA_RECOMPRESSION",
                        result=EV_NOT_AVAILABLE,
                        severity="LOW",
                        reliability=REL_UNAVAILABLE,
                        source_document=doc_id,
                        source_service="image_forensics",
                        timestamp=ts,
                        verification_details="Image forensics did not execute for this document.",
                        related_rule_id="REV-002",
                        reason_code="FORENSICS_NOT_EXECUTED",
                    )
                )
                ocr_service_unavailable_ids.append(ev_id)
            elif ela_st != "CONSENT_REQUIRED":
                ev_id = next_ev_id("EV-FOR")
                ev_items.append(
                    _evidence_item(
                        evidence_id=ev_id,
                        category="IMAGE_FORENSICS_HEURISTIC",
                        method="ELA_RECOMPRESSION",
                        result=EV_VERIFIED,
                        severity="INFO",
                        reliability=REL_HEURISTIC,
                        source_document=doc_id,
                        source_service="image_forensics",
                        timestamp=ts,
                        verification_details="No uncalibrated ELA recompression anomaly detected (does not establish authenticity).",
                        related_rule_id=None,
                        reason_code="HEURISTIC_ELA_CLEAN",
                        metadata={"ela_status": ela_st, "calibrated": False},
                    )
                )

        synth_risk = str(safe_synth.get("synthetic_risk") or "").strip().upper()
        if not consent_withdrawn and synth_risk in ("MODERATE_SYNTHETIC_RISK", "HIGH_SYNTHETIC_RISK"):
            ev_id = next_ev_id("EV-SYN")
            ev_items.append(
                _evidence_item(
                    evidence_id=ev_id,
                    category="SYNTHETIC_MEDIA_HEURISTIC",
                    method="FFT_SPECTRAL_ANALYSIS",
                    result=EV_INCONCLUSIVE,
                    severity="MEDIUM",
                    reliability=REL_HEURISTIC,
                    source_document="LIVE_SELFIE",
                    source_service="synthetic_media_service",
                    timestamp=ts,
                    verification_details=f"Uncalibrated FFT heuristic flagged {synth_risk}; routed to REVIEW, never automatic FAIL.",
                    related_rule_id="REV-008",
                    reason_code="HEURISTIC_SYNTHETIC_INDICATOR",
                    metadata={"synthetic_risk": synth_risk, "calibrated": False},
                )
            )
            heuristic_review_ids.append(ev_id)

        if heuristic_review_ids:
            review_triggers.append(
                (
                    "REV-008",
                    "HEURISTIC_ANOMALY_REVIEW",
                    heuristic_review_ids,
                    "Uncalibrated heuristic forensic or spectral indicator observed; routed to REVIEW, not FAIL.",
                )
            )

        # 1k. Document-specific positive verification gate (PASS-001)
        authoritative_verified_flag = bool(safe_integrity.get("authoritative_verified") is True)
        all_docs_supported = bool(doc_class_states) and all(
            st in SUPPORTED_CLASSIFICATION_STATES for st in doc_class_states
        )
        doc_specific_pass_satisfied = False
        pass_evidence_ids: List[str] = []

        if all_docs_supported and integrity_verified is True:
            if has_passport:
                doc_specific_pass_satisfied = bool(pa_verified and mrz_verified_ok)
            else:
                doc_specific_pass_satisfied = bool(
                    (qr_crypto_verified or authoritative_verified_flag)
                    and (has_extracted_structured_id or qr_crypto_verified or authoritative_verified_flag)
                )
            if doc_specific_pass_satisfied:
                pass_evidence_ids = [
                    e["evidence_id"] for e in ev_items if e["result"] == EV_VERIFIED
                ]

        if not doc_specific_pass_satisfied and not fail_triggers:
            insufficient_ids = [
                e["evidence_id"]
                for e in ev_items
                if e["result"] in (EV_NOT_AVAILABLE, EV_INCONCLUSIVE)
            ] or [integrity_ev_id]
            review_triggers.append(
                (
                    "REV-010",
                    "NO_SUFFICIENT_POSITIVE_PROOF",
                    insufficient_ids[:8],
                    "Sufficient independently verified document-specific supporting evidence is absent for PASS.",
                )
            )

        # ------------------------------------------------------------------
        # 2. DETERMINISTIC PRIORITY-ORDERED RULE EVALUATION
        # ------------------------------------------------------------------
        fail_map: Dict[str, Tuple[str, List[str], str]] = {}
        for r_id, code, eids, msg in fail_triggers:
            fail_map.setdefault(r_id, (code, [], msg))[1].extend(eids)

        rev_map: Dict[str, Tuple[str, List[str], str]] = {}
        for r_id, code, eids, msg in review_triggers:
            rev_map.setdefault(r_id, (code, [], msg))[1].extend(eids)

        rule_specs = [
            ("FAIL-001", 100, "CRITICAL_FAILURE", "Internal stored evidence file-integrity mismatch (SHA-256)", "FAIL"),
            ("FAIL-002", 110, "CRITICAL_FAILURE", "QR cryptographic signature failure against verified signing key", "FAIL"),
            ("FAIL-003", 120, "CRITICAL_FAILURE", "Confirmed evidence tampering", "FAIL"),
            ("FAIL-004", 130, "CRITICAL_FAILURE", "Conclusive ICAO Doc 9303 check-digit failure on independently verified MRZ", "FAIL"),
            ("FAIL-005", 140, "CRITICAL_FAILURE", "Verified identity contradiction against authoritative evidence", "FAIL"),
            ("FAIL-006", 150, "CRITICAL_FAILURE", "External ICAO Passive Authentication failure against established trust chain", "FAIL"),
            ("REV-001", 200, "MANDATORY_REVIEW", "Unsupported, unknown, or missing document classification", "REVIEW"),
            ("REV-002", 210, "MANDATORY_REVIEW", "Required verification service unavailable or errored", "REVIEW"),
            ("REV-003", 220, "MANDATORY_REVIEW", "Insufficient OCR readability or image quality", "REVIEW"),
            ("REV-004", 230, "MANDATORY_REVIEW", "Passive Authentication data or CSCA trust anchor unavailable", "REVIEW"),
            ("REV-005", 240, "MANDATORY_REVIEW", "QR code unreadable, inconclusive, unverified key, or missing where required", "REVIEW"),
            ("REV-006", 250, "MANDATORY_REVIEW", "Biometric comparison missing, inconclusive, or uncalibrated", "REVIEW"),
            ("REV-007", 260, "MANDATORY_REVIEW", "Conflicting identity attributes requiring manual reconciliation", "REVIEW"),
            ("REV-008", 270, "MANDATORY_REVIEW", "Uncalibrated heuristic forensic or spectral anomaly indicator", "REVIEW"),
            ("REV-009", 280, "MANDATORY_REVIEW", "Required MRZ/verification data missing, malformed, or OCR-only mismatch", "REVIEW"),
            ("REV-010", 290, "MANDATORY_REVIEW", "Insufficient verified supporting evidence for automated PASS", "REVIEW"),
        ]

        for r_id, priority, category, desc, effect in rule_specs:
            if effect == "FAIL" and r_id in fail_map:
                code, eids, msg = fail_map[r_id]
                rule_results.append(
                    _rule_result(
                        rule_id=r_id,
                        priority=priority,
                        category=category,
                        description=desc,
                        outcome="TRIGGERED",
                        effect="FAIL",
                        evidence_ids=eids,
                        reason_code=code,
                        explanation=msg,
                    )
                )
            elif effect == "REVIEW" and r_id in rev_map:
                code, eids, msg = rev_map[r_id]
                rule_results.append(
                    _rule_result(
                        rule_id=r_id,
                        priority=priority,
                        category=category,
                        description=desc,
                        outcome="TRIGGERED",
                        effect="REVIEW",
                        evidence_ids=eids,
                        reason_code=code,
                        explanation=msg,
                    )
                )
                mandatory_review_reasons.append(
                    {"rule_id": r_id, "reason_code": code, "message": _safe_text(msg, 300)}
                )
            else:
                rule_results.append(
                    _rule_result(
                        rule_id=r_id,
                        priority=priority,
                        category=category,
                        description=desc,
                        outcome="NOT_TRIGGERED",
                        effect=effect,
                        evidence_ids=[],
                        reason_code=f"{r_id}_CLEAR",
                        explanation=f"{desc} did not trigger.",
                    )
                )

        # Positive pass gate rules (300–320)
        rule_results.append(
            _rule_result(
                rule_id="PASS-001",
                priority=300,
                category="PASS_GATE",
                description="Document-specific verified supporting evidence satisfied",
                outcome="SATISFIED" if (doc_specific_pass_satisfied and not fail_map and not rev_map) else "NOT_TRIGGERED",
                effect="PASS",
                evidence_ids=pass_evidence_ids if doc_specific_pass_satisfied else [],
                reason_code="DOC_SPECIFIC_VERIFICATION_PASS" if doc_specific_pass_satisfied else "DOC_SPECIFIC_PASS_NOT_MET",
                explanation=(
                    "Supported classification, original SHA-256 integrity, and document-specific authoritative/structural checks passed."
                    if (doc_specific_pass_satisfied and not fail_map and not rev_map)
                    else "Document-specific verified proof or clear review gates were not fully satisfied."
                ),
            )
        )
        cross_verified = cross_status == "CONSISTENT_MATCH"
        rule_results.append(
            _rule_result(
                rule_id="PASS-002",
                priority=310,
                category="SUPPORTING_CHECK",
                description="Cross-document identity consistency check",
                outcome=(
                    "SATISFIED"
                    if cross_verified
                    else ("NOT_APPLICABLE" if cross_status == "SINGLE_DOCUMENT_ONLY" else "NOT_TRIGGERED")
                ),
                effect="INFO",
                evidence_ids=[cross_ev_id],
                reason_code="CROSS_DOC_CONSISTENT" if cross_verified else cross_status,
                explanation=(
                    "Multiple submitted documents agreed on extracted identity attributes."
                    if cross_verified
                    else f"Cross-document reconciliation status: {cross_status}."
                ),
            )
        )
        rule_results.append(
            _rule_result(
                rule_id="PASS-003",
                priority=320,
                category="SUPPORTING_CHECK",
                description="Original uploaded evidence SHA-256 integrity",
                outcome="SATISFIED" if integrity_verified is True else "NOT_TRIGGERED",
                effect="INFO",
                evidence_ids=[integrity_ev_id],
                reason_code="ORIGINAL_INTEGRITY_VERIFIED" if integrity_verified is True else "ORIGINAL_INTEGRITY_UNCONFIRMED",
                explanation=(
                    "Original uploaded evidence SHA-256 matched recorded hash."
                    if integrity_verified is True
                    else "Original evidence hash attestation was unavailable or failed."
                ),
            )
        )

        # ------------------------------------------------------------------
        # 3. FINAL DETERMINISTIC DECISION SELECTION (FAIL > REVIEW > PASS)
        # ------------------------------------------------------------------
        if fail_map:
            primary_rule_id = min(fail_map.keys(), key=lambda r: int(r.split("-")[1]))
            primary_code, _, primary_msg = fail_map[primary_rule_id]
            decision = "FAIL"
            decision_code = f"DEC_FAIL_{primary_code}"
            decision_reason = f"{primary_msg} (rule {primary_rule_id})."
            confidence_level = "HIGH"
        elif rev_map or not doc_specific_pass_satisfied:
            primary_rule_id = min(rev_map.keys(), key=lambda r: int(r.split("-")[1])) if rev_map else "REV-010"
            primary_code, _, primary_msg = rev_map.get(
                primary_rule_id,
                ("NO_SUFFICIENT_POSITIVE_PROOF", [], "Insufficient verified supporting evidence for automated PASS."),
            )
            decision = "REVIEW"
            decision_code = f"DEC_REVIEW_{primary_code}"
            decision_reason = f"{primary_msg} Uncertain or incomplete evidence is routed to human review rather than rejected."
            confidence_level = "INSUFFICIENT" if primary_rule_id in ("REV-001", "REV-002", "REV-010") else "LOW"
        else:
            decision = "PASS"
            decision_code = "DEC_PASS_VERIFIED_EVIDENCE"
            decision_reason = (
                "Supported document classification, original evidence integrity, and document-specific verification checks "
                "passed with no unresolved contradictions. PASS indicates policy rules were satisfied; it does not guarantee legal authenticity."
            )
            confidence_level = "HIGH" if (pa_verified or qr_crypto_verified) else "MODERATE"

        # ------------------------------------------------------------------
        # 4. CATEGORIZED EVIDENCE BUCKETS
        # ------------------------------------------------------------------
        positive_evidence = [e for e in ev_items if e["result"] == EV_VERIFIED]
        negative_evidence = [e for e in ev_items if e["result"] == EV_FAILED]
        missing_evidence = [e for e in ev_items if e["result"] in (EV_NOT_AVAILABLE,)]
        conflicting_evidence = [
            e
            for e in ev_items
            if e["reason_code"] in ("MRZ_OCR_CONFLICT", "QR_OCR_CONFLICT", "CROSS_DOC_MISMATCH", "CROSS_DOC_PARTIAL", "AUTHORITATIVE_ID_CONTRADICTION")
        ]

        evidence_summary = {
            "total_evidence_items": len(ev_items),
            "verified_count": len(positive_evidence),
            "failed_count": len(negative_evidence),
            "inconclusive_count": sum(1 for e in ev_items if e["result"] == EV_INCONCLUSIVE),
            "missing_count": len(missing_evidence),
            "not_applicable_count": sum(1 for e in ev_items if e["result"] == EV_NOT_APPLICABLE),
            "conflicting_count": len(conflicting_evidence),
            "triggered_fail_rules": len(fail_map),
            "triggered_review_rules": len(rev_map),
            "document_classifications": doc_class_states,
            "trust_score_is_separate": True,
            "trust_score_snapshot": safe_risk.get("final_trust_score"),
            "risk_level_snapshot": safe_risk.get("risk_level"),
            "human_generated": False,
            "is_cryptographic_verification": False,
            "pass_guarantees_authenticity": False,
        }

        return {
            "decision": decision,
            "decision_code": decision_code,
            "decision_reason": _safe_text(decision_reason, 600),
            "confidence_level": confidence_level,
            "evidence_summary": evidence_summary,
            "positive_evidence": positive_evidence,
            "negative_evidence": negative_evidence,
            "missing_evidence": missing_evidence,
            "conflicting_evidence": conflicting_evidence,
            "mandatory_review_reasons": mandatory_review_reasons,
            "rule_results": rule_results,
            "evidence_items": ev_items,
            "policy_version": policy_version,
            "decision_timestamp": ts,
        }

    @classmethod
    def evaluate_case_decision_safe(cls, **kwargs: Any) -> Dict[str, Any]:
        """Fail-safe wrapper: engine errors ALWAYS produce REVIEW, never silent PASS."""
        try:
            return cls.evaluate_case_decision(**kwargs)
        except Exception as exc:
            ts = datetime.now(timezone.utc).isoformat()
            err_id = "EV-ERR-001"
            ev_err = _evidence_item(
                evidence_id=err_id,
                category="DECISION_ENGINE",
                method="SAFE_FALLBACK",
                result=EV_NOT_AVAILABLE,
                severity="HIGH",
                reliability=REL_UNAVAILABLE,
                source_document=None,
                source_service="decision_engine",
                timestamp=ts,
                verification_details=f"Decision evaluation encountered an internal error ({type(exc).__name__}).",
                related_rule_id="REV-002",
                reason_code="DECISION_ENGINE_ERROR",
            )
            rule_err = _rule_result(
                rule_id="REV-002",
                priority=210,
                category="MANDATORY_REVIEW",
                description="Required verification or decision dependency failed safely",
                outcome="TRIGGERED",
                effect="REVIEW",
                evidence_ids=[err_id],
                reason_code="DECISION_ENGINE_ERROR",
                explanation="Decision evaluation failed safely; case routed to manual REVIEW.",
            )
            return {
                "decision": "REVIEW",
                "decision_code": "DEC_REVIEW_ENGINE_ERROR",
                "decision_reason": "Decision evaluation encountered an unexpected error and failed safely to REVIEW.",
                "confidence_level": "INSUFFICIENT",
                "evidence_summary": {
                    "total_evidence_items": 1,
                    "verified_count": 0,
                    "failed_count": 0,
                    "inconclusive_count": 0,
                    "missing_count": 1,
                    "not_applicable_count": 0,
                    "conflicting_count": 0,
                    "triggered_fail_rules": 0,
                    "triggered_review_rules": 1,
                    "trust_score_is_separate": True,
                    "pass_guarantees_authenticity": False,
                },
                "positive_evidence": [],
                "negative_evidence": [],
                "missing_evidence": [ev_err],
                "conflicting_evidence": [],
                "mandatory_review_reasons": [
                    {
                        "rule_id": "REV-002",
                        "reason_code": "DECISION_ENGINE_ERROR",
                        "message": "Decision engine failed safely to REVIEW.",
                    }
                ],
                "rule_results": [rule_err],
                "evidence_items": [ev_err],
                "policy_version": kwargs.get("policy_version") or POLICY_VERSION,
                "decision_timestamp": ts,
            }


decision_engine = DecisionEngine()

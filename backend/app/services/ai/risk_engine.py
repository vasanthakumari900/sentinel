import re
from typing import Any, Dict, List, Optional, Tuple
from app.services.ai.image_forensics import ELA_NO_ANOMALY_STATUS, normalize_ela_status

ASSURANCE_LEVEL_RANK = {
    "CRYPTOGRAPHICALLY_VERIFIED": 4,
    "CONSISTENCY_CORROBORATED": 3,
    "SYNTACTIC_AND_HEURISTIC_ONLY": 2,
    "UNVERIFIED_INSUFFICIENT": 1,
    "COMPROMISED_OR_CONTRADICTORY": 0,
}

_PAN_FORMAT_RE = re.compile(r"^[A-Z]{5}[0-9]{4}[A-Z]$")
_AADHAAR_FORMAT_RE = re.compile(r"^(?:\d{12}|[X*]{4,8}\d{4})$", re.IGNORECASE)
_PASSPORT_FORMAT_RE = re.compile(r"^[A-Z][0-9]{7,8}$")
_DL_FORMAT_RE = re.compile(r"^(?:[A-Z]{2}\d{2}(?:19|20)\d{2}\d{7}|[A-Z0-9]{8,20})$")
_EPIC_FORMAT_RE = re.compile(r"^(?:[A-Z]{3}[0-9]{7}|[A-Z]{2}/?[0-9]{2}/?[0-9]{3}/?[0-9]{6})$")

_QR_PRIORITY = {
    "INCONSISTENT": 5,
    "CODE_UNREADABLE": 4,
    "INCONCLUSIVE": 3,
    "INCONCLUSIVE_FORMAT": 3,
    "CONSISTENT": 2,
    "NOT_PRESENT": 1,
}


def _check_entry(
    *,
    check_id: str,
    document_id: str,
    document_type: str,
    dimension: str,
    required_for_coverage: bool,
    availability: str,
    evidence_tier: str,
    outcome: str,
    normalized_score: Optional[float],
    scoring_eligible: bool,
    weight: float,
    points_earned: float,
    calibration_status: str,
    explanation: str,
) -> Dict[str, Any]:
    return {
        "check_id": check_id,
        "document_id": document_id,
        "document_type": document_type,
        "dimension": dimension,
        "required_for_coverage": required_for_coverage,
        "availability": availability,
        "evidence_tier": evidence_tier,
        "outcome": outcome,
        "normalized_score": round(float(normalized_score), 1) if normalized_score is not None else None,
        "scoring_eligible": scoring_eligible,
        "weight": round(float(weight), 4),
        "points_earned": round(float(points_earned), 2),
        "calibration_status": calibration_status,
        "calibrated_probability": False,
        "explanation": explanation,
    }


def _infer_doc_type(
    idx: int,
    ocr_entry: Optional[Dict[str, Any]],
    forensic_entry: Optional[Dict[str, Any]],
    qr_entry: Optional[Dict[str, Any]],
    mrz_entry: Optional[Dict[str, Any]],
) -> str:
    # Respect explicit classifier rejection (prevents marksheets/non-IDs from being relabeled via stray OCR regex hints).
    if isinstance(ocr_entry, dict):
        cls_info = ocr_entry.get("classification")
        if isinstance(cls_info, dict):
            cls_state = str(cls_info.get("classification_state") or "").upper()
            if cls_state in ("NON_ID_UNSUPPORTED", "UNKNOWN"):
                return "UNKNOWN / REQUIRES REVIEW"
    for src in (qr_entry, mrz_entry, ocr_entry, forensic_entry):
        if isinstance(src, dict):
            dt = src.get("doc_type")
            if dt and str(dt).upper() not in ("UNKNOWN", "UNKNOWN / REQUIRES REVIEW", "PRIMARY_IDENTITY"):
                return str(dt).upper()
    if isinstance(ocr_entry, dict):
        fields = ocr_entry.get("structured_fields") or {}
        hint = fields.get("document_type_hint")
        if hint:
            return str(hint).upper()
    if isinstance(mrz_entry, dict) and mrz_entry.get("mrz_detected"):
        return "PASSPORT"
    if isinstance(qr_entry, dict) and qr_entry.get("detected"):
        fmt = str(qr_entry.get("payload_format") or "")
        if "AADHAAR" in fmt:
            return "NATIONAL_ID_AADHAAR"
    if isinstance(ocr_entry, dict) and ocr_entry.get("doc_type"):
        return str(ocr_entry["doc_type"]).upper()
    return f"DOCUMENT_{idx + 1}_UNKNOWN"


def _validate_syntactic_format(doc_type: str, structured_fields: Dict[str, Any]) -> Tuple[bool, str]:
    dt = str(doc_type or "").upper()
    if dt in ("UNKNOWN", "UNKNOWN / REQUIRES REVIEW", "NON_ID_UNSUPPORTED"):
        return False, "Unsupported or unclassified document type; identity ID syntax validation not applicable"
    raw_id = re.sub(r"[\s-]+", "", str(structured_fields.get("document_number") or "")).upper()
    has_name = bool(str(structured_fields.get("name") or "").strip())
    if dt == "TAX_IDENTITY_PAN":
        pan_ok = bool(_PAN_FORMAT_RE.fullmatch(raw_id))
        return pan_ok and has_name, "PAN format syntax valid" if pan_ok else "PAN format missing or invalid"
    if dt == "NATIONAL_ID_AADHAAR":
        id_ok = bool(_AADHAAR_FORMAT_RE.fullmatch(raw_id))
        return id_ok and has_name, "Aadhaar pattern extracted" if id_ok else "Aadhaar identifier missing or non-standard"
    if dt == "PASSPORT":
        pp_ok = bool(_PASSPORT_FORMAT_RE.fullmatch(raw_id)) or len(raw_id) >= 6
        return pp_ok and has_name, "Passport identifier extracted" if pp_ok else "Passport identifier missing"
    if dt in ("DRIVING_LICENCE", "DRIVING_LICENSE"):
        dl_ok = bool(_DL_FORMAT_RE.fullmatch(raw_id))
        return dl_ok and has_name, "Driving licence identifier syntax valid" if dl_ok else "Driving licence identifier missing or invalid"
    if dt == "OTHER_SUPPORTED_ID":
        epic_ok = bool(_EPIC_FORMAT_RE.fullmatch(raw_id))
        return epic_ok and has_name, "Civic ID / EPIC identifier syntax valid" if epic_ok else "Civic ID / EPIC identifier missing or invalid"
    has_id = bool(raw_id)
    return has_id and has_name, (
        "Document ID and name extracted"
        if (has_id and has_name)
        else ("Partial identity fields extracted" if (has_id or has_name) else "No structured identity fields extracted")
    )


def _worst_qr(qr_items: List[Dict[str, Any]]) -> Dict[str, Any]:
    if not qr_items:
        return {"detected": False, "consistency_status": "NOT_PRESENT"}
    return max(
        qr_items,
        key=lambda q: (
            _QR_PRIORITY.get(str(q.get("consistency_status") or "NOT_PRESENT").upper(), 3),
            1 if q.get("applicable_for_doc_type") else 0,
            1 if q.get("detected") else 0,
        ),
    )


def _mrz_rank(m: Dict[str, Any]) -> Tuple[int, int, int]:
    det = bool(m.get("mrz_detected"))
    chk = m.get("checksum_valid")
    struct_ok = bool(m.get("structure_valid", det and m.get("mrz_format") != "UNKNOWN_MRZ"))
    ocr_st = str(m.get("ocr_consistency_status") or "NOT_PRESENT").upper()
    if det and (chk is False or not struct_ok):
        tier = 5
    elif det and (ocr_st == "MISMATCH" or bool(m.get("discrepancies_with_ocr"))):
        tier = 4
    elif det and (ocr_st == "INCONCLUSIVE" or chk is None):
        tier = 3
    elif det and chk is True and ocr_st == "CONSISTENT":
        tier = 2
    else:
        tier = 1
    return (tier, 1 if m.get("applicable_for_doc_type") else 0, 1 if det else 0)


def _worst_mrz(mrz_items: List[Dict[str, Any]]) -> Dict[str, Any]:
    if not mrz_items:
        return {"mrz_detected": False, "checksum_valid": None, "ocr_consistency_status": "NOT_PRESENT"}
    return max(mrz_items, key=_mrz_rank)


class RiskAggregationEngine:
    """
    Evidence-based, strictly non-inflating multi-dimension risk aggregation engine.

    Design Guarantees:
        - Missing, unreadable, NOT_APPLICABLE, or NOT_CONFIGURED signals receive 0.0 positive
          earned points (no phantom 50-75 neutral scores) and score=None in evidence_checks.
        - Additive bounded contribution pools guarantee monotonicity: removing any optional or
          required signal into missing/unreadable/unconfigured can never increase
          identity_trust_score or authenticity_assurance_level.
        - Uncalibrated Noise Inconsistency and ORB Copy-Move carry scoring weight 0.0
          (diagnostic telemetry only) and never inflate or distort trust scores.
        - OCR extraction confidence never acts as an identity trust bonus and OCR values are
          never double counted across independent trust weights.
        - calibrated_probability is always False; CRYPTOGRAPHICALLY_VERIFIED requires verified
          cryptographic issuer signature / Passive Authentication.
    """

    @staticmethod
    def calculate_trust_score(
        forensics_results: List[Dict[str, Any]],
        ocr_results: List[Dict[str, Any]],
        face_analysis: Dict[str, Any],
        qr_mrz_analysis: Dict[str, Any],
        cross_doc_analysis: Dict[str, Any],
        synthetic_analysis: Dict[str, Any],
        workflow_config: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Computes transparent evidence_checks, four score dimensions, and monotone trust score."""
        evidence_checks: List[Dict[str, Any]] = []
        excluded_diagnostic_signals: List[Dict[str, Any]] = []
        image_quality_telemetry: List[Dict[str, Any]] = []
        contributing_factors: List[str] = []
        escalation_reasons: List[str] = []

        safe_wf = workflow_config if isinstance(workflow_config, dict) else {}
        safe_face = face_analysis if isinstance(face_analysis, dict) else {}
        safe_qr_mrz = qr_mrz_analysis if isinstance(qr_mrz_analysis, dict) else {}
        safe_cross = cross_doc_analysis if isinstance(cross_doc_analysis, dict) else {}
        safe_synth = synthetic_analysis if isinstance(synthetic_analysis, dict) else {}

        require_selfie = bool(
            safe_wf.get(
                "require_selfie",
                safe_face.get("selfie_required", safe_synth.get("selfie_required", False)),
            )
        )

        # Normalize per-document inputs cleanly
        raw_forensics = [
            f for f in (forensics_results or [])
            if isinstance(f, dict)
            and any(k in f for k in ("ela_anomaly_detected", "noise_status", "copy_move_clones_found", "ela_score"))
        ]
        raw_ocrs = [o for o in (ocr_results or []) if isinstance(o, dict)]
        per_doc_qr_raw = [q for q in (safe_qr_mrz.get("per_document_qr") or []) if isinstance(q, dict)]
        per_doc_mrz_raw = [m for m in (safe_qr_mrz.get("per_document_mrz") or []) if isinstance(m, dict)]

        if not per_doc_qr_raw and isinstance(safe_qr_mrz.get("qr_analysis"), dict):
            per_doc_qr_raw = [dict(safe_qr_mrz["qr_analysis"])]
        if not per_doc_mrz_raw and isinstance(safe_qr_mrz.get("mrz_analysis"), dict):
            per_doc_mrz_raw = [dict(safe_qr_mrz["mrz_analysis"])]

        non_selfie_forensics = [f for f in raw_forensics if str(f.get("doc_type") or "").upper() != "LIVE_SELFIE"]
        if not non_selfie_forensics and raw_forensics:
            non_selfie_forensics = raw_forensics

        # Index per-document records by document_id when provided to avoid cross-document drift
        for_by_id = {str(f["document_id"]): f for f in non_selfie_forensics if f.get("document_id")}
        qr_by_id = {str(q["document_id"]): q for q in per_doc_qr_raw if q.get("document_id")}
        mrz_by_id = {str(m["document_id"]): m for m in per_doc_mrz_raw if m.get("document_id")}

        num_docs = max(len(non_selfie_forensics), len(raw_ocrs), len(per_doc_qr_raw), len(per_doc_mrz_raw))

        has_critical_contradiction = False
        has_incomplete_qr_or_mrz = False
        has_heuristic_review_indicator = False
        has_ela_anomaly = False
        has_synth_high = False
        ela_worst_points = 0.0
        ela_worst_norm: Optional[float] = None
        ela_all_clean = len(non_selfie_forensics) > 0
        ela_anomalies_seen = False

        doc_struct_scores: List[float] = []
        has_valid_structured_identity = False
        contradiction_count = 0

        # -------------------------------------------------------------
        # 1. PER-DOCUMENT TECHNICAL, QUALITY & DIAGNOSTIC CHECKS
        # -------------------------------------------------------------
        for idx in range(num_docs):
            o_item = raw_ocrs[idx] if idx < len(raw_ocrs) else None
            base_doc_id = (o_item or {}).get("document_id") or (
                non_selfie_forensics[idx].get("document_id") if idx < len(non_selfie_forensics) else None
            )
            f_item = (
                for_by_id.get(str(base_doc_id))
                if (base_doc_id and str(base_doc_id) in for_by_id)
                else (non_selfie_forensics[idx] if idx < len(non_selfie_forensics) else None)
            )
            q_item = (
                qr_by_id.get(str(base_doc_id))
                if (base_doc_id and str(base_doc_id) in qr_by_id)
                else (per_doc_qr_raw[idx] if idx < len(per_doc_qr_raw) else None)
            )
            m_item = (
                mrz_by_id.get(str(base_doc_id))
                if (base_doc_id and str(base_doc_id) in mrz_by_id)
                else (per_doc_mrz_raw[idx] if idx < len(per_doc_mrz_raw) else None)
            )

            doc_id = str(
                (o_item or {}).get("document_id")
                or (f_item or {}).get("document_id")
                or (q_item or {}).get("document_id")
                or (m_item or {}).get("document_id")
                or f"DOC_{idx + 1}"
            )
            doc_type = _infer_doc_type(idx, o_item, f_item, q_item, m_item)

            # A. Image Quality (Telemetry only - separate from identity trust)
            q_meta = (o_item or {}).get("quality_meta") or (f_item or {}).get("quality_meta")
            if isinstance(q_meta, dict):
                image_quality_telemetry.append(
                    {
                        "document_id": doc_id,
                        "document_type": doc_type,
                        "laplacian_blur_score": q_meta.get("laplacian_blur_score"),
                        "quality_status": q_meta.get("quality_status"),
                        "is_blurry": q_meta.get("is_blurry"),
                        "scoring_eligible": False,
                    }
                )

            # B. ELA Recompression Heuristic (weight in Technical Validity; Noise/Copy-Move excluded at weight=0.0)
            if f_item is None:
                ela_all_clean = False
                evidence_checks.append(
                    _check_entry(
                        check_id="ela_recompression",
                        document_id=doc_id,
                        document_type=doc_type,
                        dimension="TECHNICAL_VALIDITY",
                        required_for_coverage=True,
                        availability="NOT_CONFIGURED",
                        evidence_tier="HEURISTIC_UNCALIBRATED",
                        outcome="MISSING",
                        normalized_score=None,
                        scoring_eligible=False,
                        weight=0.0,
                        points_earned=0.0,
                        calibration_status="UNCALIBRATED_HEURISTIC",
                        explanation="ELA pixel recompression telemetry missing or not executed (excluded with 0.0 points).",
                    )
                )
            else:
                norm_ela = normalize_ela_status(f_item.get("ela_anomaly_detected"))
                if f_item.get("analysis_executed") is False or norm_ela in ("NOT_APPLICABLE", "CONSENT_REQUIRED", ""):
                    ela_all_clean = False
                    evidence_checks.append(
                        _check_entry(
                            check_id="ela_recompression",
                            document_id=doc_id,
                            document_type=doc_type,
                            dimension="TECHNICAL_VALIDITY",
                            required_for_coverage=False,
                            availability="NOT_APPLICABLE",
                            evidence_tier="HEURISTIC_UNCALIBRATED",
                            outcome="MISSING",
                            normalized_score=None,
                            scoring_eligible=False,
                            weight=0.0,
                            points_earned=0.0,
                            calibration_status="UNCALIBRATED_HEURISTIC",
                            explanation="ELA analysis was not executed or is not applicable for this artifact (0.0 points).",
                        )
                    )
                    continue
                if norm_ela == "ANOMALOUS_TAMPERING_INDICATOR":
                    ela_all_clean = False
                    ela_anomalies_seen = True
                    has_ela_anomaly = True
                    has_heuristic_review_indicator = True
                    ela_norm = 20.0
                    ela_pts = 0.0
                    ela_outcome = "SUSPICIOUS_ANOMALY"
                    contributing_factors.append(f"{doc_id}: ELA heuristic observed elevated recompression variance ({f_item.get('ela_score')}).")
                    escalation_reasons.append(f"{doc_id}: ELA recompression anomaly indicator requires manual review.")
                elif norm_ela == "SUSPICIOUS_RECOMPRESSION":
                    ela_all_clean = False
                    ela_anomalies_seen = True
                    has_heuristic_review_indicator = True
                    ela_norm = 55.0
                    ela_pts = 0.0
                    ela_outcome = "SUSPICIOUS_ANOMALY"
                    contributing_factors.append(f"{doc_id}: Moderate ELA recompression variance observed.")
                    escalation_reasons.append(f"{doc_id}: Moderate ELA recompression artifact requires review.")
                else:
                    ela_norm = 100.0
                    ela_pts = 16.0
                    ela_outcome = "PASSED"

                ela_worst_norm = ela_norm if ela_worst_norm is None else min(ela_worst_norm, ela_norm)
                ela_worst_points = ela_pts if idx == 0 else min(ela_worst_points, ela_pts)

                evidence_checks.append(
                    _check_entry(
                        check_id="ela_recompression",
                        document_id=doc_id,
                        document_type=doc_type,
                        dimension="TECHNICAL_VALIDITY",
                        required_for_coverage=True,
                        availability="EXECUTED",
                        evidence_tier="HEURISTIC_UNCALIBRATED",
                        outcome=ela_outcome,
                        normalized_score=ela_norm,
                        scoring_eligible=True,
                        weight=0.40,
                        points_earned=ela_pts,
                        calibration_status="SYNTHETIC_EVALUATED_NON_PROBABILITY",
                        explanation=(
                            f"ELA check executed cleanly ({norm_ela}, mean={f_item.get('ela_score')}); absence of ELA anomaly does not establish issuer authenticity."
                            if ela_outcome == "PASSED"
                            else f"ELA check flagged {norm_ela} (mean={f_item.get('ela_score')}); uncalibrated heuristic requires human review."
                        ),
                    )
                )

                # Uncalibrated Noise Inconsistency & ORB Copy-Move -> strictly 0.0 scoring weight (Diagnostic Telemetry only)
                noise_st = f_item.get("noise_status", "UNIFORM_NOISE_FLOOR")
                noise_var = f_item.get("noise_variance", 0.0)
                clones = int(f_item.get("copy_move_clones_found", 0) or 0)

                for diag_id, diag_note in (
                    (
                        "noise_inconsistency",
                        f"Noise tile disparity ({noise_st}, variance={noise_var}) retained as diagnostic telemetry only; excluded from scoring (weight=0.0, Phase 3 recall=0%).",
                    ),
                    (
                        "orb_copy_move",
                        f"ORB copy-move matcher ({clones} cloned keypoint pairs) retained as diagnostic telemetry only; excluded from scoring (weight=0.0, Phase 3 FPR=100% on text).",
                    ),
                ):
                    evidence_checks.append(
                        _check_entry(
                            check_id=diag_id,
                            document_id=doc_id,
                            document_type=doc_type,
                            dimension="DIAGNOSTIC_TELEMETRY",
                            required_for_coverage=False,
                            availability="EXECUTED",
                            evidence_tier="HEURISTIC_UNCALIBRATED",
                            outcome="INCONCLUSIVE",
                            normalized_score=None,
                            scoring_eligible=False,
                            weight=0.0,
                            points_earned=0.0,
                            calibration_status="UNCALIBRATED_DIAGNOSTIC_ONLY",
                            explanation=diag_note,
                        )
                    )
                    excluded_diagnostic_signals.append(
                        {"check_id": diag_id, "document_id": doc_id, "weight": 0.0, "reason": diag_note}
                    )

            # C. OCR Format & Structural Completeness (NO bonus from raw ocr_confidence %)
            if o_item is None:
                evidence_checks.append(
                    _check_entry(
                        check_id="doc_structure_format",
                        document_id=doc_id,
                        document_type=doc_type,
                        dimension="TECHNICAL_VALIDITY",
                        required_for_coverage=True,
                        availability="NOT_CONFIGURED",
                        evidence_tier="DETERMINISTIC_SYNTAX_AND_PARSING",
                        outcome="MISSING",
                        normalized_score=None,
                        scoring_eligible=False,
                        weight=0.0,
                        points_earned=0.0,
                        calibration_status="NOT_IMPLEMENTED",
                        explanation="OCR structured output missing; cannot verify document text or syntactic format (0.0 points).",
                    )
                )
            else:
                fields = o_item.get("structured_fields") or {}
                ocr_state = str(o_item.get("analysis_state") or "EXECUTED").upper()
                has_id = bool(str(fields.get("document_number") or "").strip())
                has_name = bool(str(fields.get("name") or "").strip())
                syntax_ok, syntax_reason = _validate_syntactic_format(doc_type, fields)

                if ocr_state in ("NOT_CONFIGURED", "EXECUTION_ERROR"):
                    evidence_checks.append(
                        _check_entry(
                            check_id="doc_structure_format",
                            document_id=doc_id,
                            document_type=doc_type,
                            dimension="TECHNICAL_VALIDITY",
                            required_for_coverage=True,
                            availability=ocr_state,
                            evidence_tier="DETERMINISTIC_SYNTAX_AND_PARSING",
                            outcome="MISSING",
                            normalized_score=None,
                            scoring_eligible=False,
                            weight=0.0,
                            points_earned=0.0,
                            calibration_status="NOT_IMPLEMENTED",
                            explanation=f"OCR execution unavailable ({ocr_state}); syntactic format unverified.",
                        )
                    )
                else:
                    if syntax_ok and has_id and has_name:
                        has_valid_structured_identity = True
                        doc_struct_scores.append(90.0)
                        st_outcome = "PASSED"
                        st_norm = 90.0
                    elif has_id or has_name:
                        doc_struct_scores.append(55.0)
                        st_outcome = "INCONCLUSIVE"
                        st_norm = 55.0
                    else:
                        doc_struct_scores.append(20.0)
                        st_outcome = "SUSPICIOUS_ANOMALY" if doc_type == "TAX_IDENTITY_PAN" else "INCONCLUSIVE"
                        st_norm = 20.0
                        contributing_factors.append(f"{doc_id}: Expected structured identity fields were not extracted.")

                    evidence_checks.append(
                        _check_entry(
                            check_id="doc_structure_format",
                            document_id=doc_id,
                            document_type=doc_type,
                            dimension="TECHNICAL_VALIDITY",
                            required_for_coverage=True,
                            availability="EXECUTED",
                            evidence_tier="DETERMINISTIC_SYNTAX_AND_PARSING",
                            outcome=st_outcome,
                            normalized_score=st_norm,
                            scoring_eligible=True,
                            weight=0.25,
                            points_earned=10.0 if st_outcome == "PASSED" else 0.0,
                            calibration_status="VALIDATED_DETERMINISTIC",
                            explanation=(
                                f"Syntactic field check ({syntax_reason}). Raw OCR confidence ({o_item.get('ocr_confidence', 0)}%) "
                                "reflects stream/engine readability only and does not act as an identity trust bonus."
                            ),
                        )
                    )
                    excluded_diagnostic_signals.append(
                        {
                            "check_id": "ocr_raw_extraction_confidence",
                            "document_id": doc_id,
                            "weight": 0.0,
                            "reason": "Raw OCR/PDF stream confidence separated from identity trust scoring to avoid native-PDF bias and OCR double counting.",
                        }
                    )

        if not non_selfie_forensics:
            contributing_factors.append("Document forensic analysis did not execute; integrity unverified.")

        # -------------------------------------------------------------
        # 2. PER-DOCUMENT QR & MRZ EVIDENCE LEDGER (PRESERVED PER DOC)
        # -------------------------------------------------------------
        qr_crypto_verified = False
        qr_valid_plain_count = 0
        mrz_auth_verified = False
        mrz_syntax_consistent_count = 0
        mrz_syntax_inconclusive_count = 0
        qr_worst_item = _worst_qr(per_doc_qr_raw)
        mrz_worst_item = _worst_mrz(per_doc_mrz_raw)

        for idx, q in enumerate(per_doc_qr_raw):
            q_doc_id = str(q.get("document_id") or f"DOC_{idx + 1}")
            q_doc_type = str(q.get("doc_type") or _infer_doc_type(idx, None, None, q, None)).upper()
            q_status = str(q.get("consistency_status") or "NOT_PRESENT").upper()
            q_applicable = bool(q.get("applicable_for_doc_type", q.get("detected", False)))
            q_crypto = str(q.get("cryptographic_verification") or "NOT_APPLICABLE").upper()
            q_struct_ok = bool(q.get("structure_valid", False))

            if q_status == "NOT_PRESENT":
                evidence_checks.append(
                    _check_entry(
                        check_id="qr_verification",
                        document_id=q_doc_id,
                        document_type=q_doc_type,
                        dimension="CONSISTENCY",
                        required_for_coverage=False,
                        availability="NOT_PRESENT" if q_doc_type != "PASSPORT" else "NOT_APPLICABLE",
                        evidence_tier="DETERMINISTIC_SYNTAX_AND_PARSING",
                        outcome="MISSING",
                        normalized_score=None,
                        scoring_eligible=False,
                        weight=0.0,
                        points_earned=0.0,
                        calibration_status="VALIDATED_DETERMINISTIC",
                        explanation=f"No QR/Barcode detected on {q_doc_id} ({q_doc_type}); absent QR is not treated as fraud and earns 0.0 points.",
                    )
                )
            elif q_status == "CODE_UNREADABLE":
                has_incomplete_qr_or_mrz = True
                contributing_factors.append(f"{q_doc_id}: Detected QR code/payload could not be decoded or parsed cleanly (CODE_UNREADABLE).")
                escalation_reasons.append(f"{q_doc_id}: Unreadable or malformed QR payload requires review.")
                evidence_checks.append(
                    _check_entry(
                        check_id="qr_verification",
                        document_id=q_doc_id,
                        document_type=q_doc_type,
                        dimension="CONSISTENCY",
                        required_for_coverage=True,
                        availability="UNREADABLE",
                        evidence_tier="CONSISTENCY_RECONCILIATION",
                        outcome="INCONCLUSIVE",
                        normalized_score=None,
                        scoring_eligible=False,
                        weight=0.0,
                        points_earned=0.0,
                        calibration_status="SYNTHETIC_EVALUATED_NON_PROBABILITY",
                        explanation=f"QR code detected on {q_doc_id} was unreadable or malformed (CODE_UNREADABLE); excluded from positive score (0.0 points).",
                    )
                )
            elif q_status in ("INCONCLUSIVE", "INCONCLUSIVE_FORMAT"):
                has_incomplete_qr_or_mrz = True
                contributing_factors.append(f"{q_doc_id}: QR verification incomplete or unverified offline ({q_status}).")
                escalation_reasons.append(f"{q_doc_id}: Incomplete QR verification ({q_status}) requires manual review.")
                evidence_checks.append(
                    _check_entry(
                        check_id="qr_verification",
                        document_id=q_doc_id,
                        document_type=q_doc_type,
                        dimension="CONSISTENCY",
                        required_for_coverage=bool(q_applicable),
                        availability="EXECUTED",
                        evidence_tier="CONSISTENCY_RECONCILIATION",
                        outcome="INCONCLUSIVE",
                        normalized_score=None,
                        scoring_eligible=False,
                        weight=0.0,
                        points_earned=0.0,
                        calibration_status="SYNTHETIC_EVALUATED_NON_PROBABILITY",
                        explanation=f"QR decoded on {q_doc_id}, but full identifier verification could not be completed ({q_status}); 0.0 points awarded.",
                    )
                )
            elif q_status == "INCONSISTENT":
                has_critical_contradiction = True
                contradiction_count += 1
                contributing_factors.append(f"{q_doc_id}: High risk — decoded QR identity fields contradict OCR text.")
                escalation_reasons.append(f"{q_doc_id}: Critical contradiction — QR payload INCONSISTENT with OCR.")
                evidence_checks.append(
                    _check_entry(
                        check_id="qr_verification",
                        document_id=q_doc_id,
                        document_type=q_doc_type,
                        dimension="CONSISTENCY",
                        required_for_coverage=True,
                        availability="EXECUTED",
                        evidence_tier="CONSISTENCY_RECONCILIATION",
                        outcome="FAILED_CONTRADICTION",
                        normalized_score=0.0,
                        scoring_eligible=True,
                        weight=0.30,
                        points_earned=0.0,
                        calibration_status="SYNTHETIC_EVALUATED_NON_PROBABILITY",
                        explanation=f"QR payload on {q_doc_id} contradicts visual OCR fields (score capped at <= 49.0).",
                    )
                )
            elif q_status == "CONSISTENT":
                is_crypto = q_crypto == "VERIFIED"
                if is_crypto:
                    qr_crypto_verified = True
                else:
                    qr_valid_plain_count += 1
                evidence_checks.append(
                    _check_entry(
                        check_id="qr_payload_structure",
                        document_id=q_doc_id,
                        document_type=q_doc_type,
                        dimension="TECHNICAL_VALIDITY",
                        required_for_coverage=True,
                        availability="EXECUTED",
                        evidence_tier="DETERMINISTIC_SYNTAX_AND_PARSING",
                        outcome="PASSED" if (q_struct_ok or is_crypto or "XML" in str(q.get("payload_format") or "") or q_status == "CONSISTENT") else "INCONCLUSIVE",
                        normalized_score=90.0 if is_crypto else 85.0,
                        scoring_eligible=True,
                        weight=0.15,
                        points_earned=0.0,  # Avoid double counting QR in both technical & consistency point budgets
                        calibration_status="VALIDATED_DETERMINISTIC",
                        explanation=f"QR payload structure valid on {q_doc_id} (offline issuer signature NOT verified)." if not is_crypto else f"QR signature verified on {q_doc_id}.",
                    )
                )
                evidence_checks.append(
                    _check_entry(
                        check_id="qr_ocr_consistency",
                        document_id=q_doc_id,
                        document_type=q_doc_type,
                        dimension="CONSISTENCY",
                        required_for_coverage=True,
                        availability="EXECUTED",
                        evidence_tier="CRYPTOGRAPHIC" if is_crypto else "CONSISTENCY_RECONCILIATION",
                        outcome="PASSED",
                        normalized_score=100.0 if is_crypto else 90.0,
                        scoring_eligible=True,
                        weight=0.30,
                        points_earned=56.0 if is_crypto else 16.0,
                        calibration_status="VALIDATED_CRYPTOGRAPHIC" if is_crypto else "SYNTHETIC_EVALUATED_NON_PROBABILITY",
                        explanation=(
                            f"QR signature cryptographically verified and matched OCR on {q_doc_id}."
                            if is_crypto
                            else f"Unsigned QR payload matched OCR fields on {q_doc_id} (local consistency only; not issuer signature proof)."
                        ),
                    )
                )

        # Evaluate per-document MRZ checks preserving individual outcomes
        mrz_detected_any = False
        mrz_any_contradiction = False
        mrz_any_valid_syntax = False
        mrz_worst_ocr_status = str(mrz_worst_item.get("ocr_consistency_status") or "NOT_PRESENT").upper()
        mrz_worst_chk = mrz_worst_item.get("checksum_valid")
        mrz_worst_struct = bool(mrz_worst_item.get("structure_valid", bool(mrz_worst_item.get("mrz_detected")) and mrz_worst_item.get("mrz_format") != "UNKNOWN_MRZ"))

        for idx, m in enumerate(per_doc_mrz_raw):
            m_doc_id = str(m.get("document_id") or f"DOC_{idx + 1}")
            m_doc_type = str(m.get("doc_type") or _infer_doc_type(idx, None, None, None, m)).upper()
            m_det = bool(m.get("mrz_detected", False))
            m_chk = m.get("checksum_valid")
            m_struct = bool(m.get("structure_valid", m_det and m.get("mrz_format") != "UNKNOWN_MRZ"))
            m_ocr = str(m.get("ocr_consistency_status") or ("INCONCLUSIVE" if m_det else "NOT_PRESENT")).upper()
            m_disc = m.get("discrepancies_with_ocr") or []
            m_auth = bool(m.get("document_authenticity_verified", False))
            m_req = bool(m.get("mrz_required", m_doc_type == "PASSPORT"))

            if not m_det:
                evidence_checks.append(
                    _check_entry(
                        check_id="mrz_validation",
                        document_id=m_doc_id,
                        document_type=m_doc_type,
                        dimension="TECHNICAL_VALIDITY",
                        required_for_coverage=m_req,
                        availability="NOT_PRESENT" if m_req else "NOT_APPLICABLE",
                        evidence_tier="DETERMINISTIC_SYNTAX_AND_PARSING",
                        outcome="MISSING",
                        normalized_score=None,
                        scoring_eligible=False,
                        weight=0.0,
                        points_earned=0.0,
                        calibration_status="VALIDATED_DETERMINISTIC",
                        explanation=(
                            f"Expected Passport MRZ not detected on {m_doc_id}."
                            if m_req
                            else f"Passport MRZ not required/present on {m_doc_id} ({m_doc_type}); excluded cleanly (0.0 points)."
                        ),
                    )
                )
                if m_req:
                    has_incomplete_qr_or_mrz = True
                    contributing_factors.append(f"{m_doc_id}: Expected Passport MRZ lines were not detected.")
                    escalation_reasons.append(f"{m_doc_id}: Missing required Passport MRZ requires manual review.")
                continue

            mrz_detected_any = True
            if m_chk is False or not m_struct:
                mrz_any_contradiction = True
                has_critical_contradiction = True
                contradiction_count += 1
                contributing_factors.append(f"{m_doc_id}: High risk — ICAO MRZ check-digit or format validation failed.")
                escalation_reasons.append(f"{m_doc_id}: Critical contradiction — invalid MRZ check digit or structure.")
                evidence_checks.append(
                    _check_entry(
                        check_id="mrz_check_digits",
                        document_id=m_doc_id,
                        document_type=m_doc_type,
                        dimension="TECHNICAL_VALIDITY",
                        required_for_coverage=True,
                        availability="EXECUTED",
                        evidence_tier="DETERMINISTIC_SYNTAX_AND_PARSING",
                        outcome="FAILED_CONTRADICTION",
                        normalized_score=0.0,
                        scoring_eligible=True,
                        weight=0.20,
                        points_earned=0.0,
                        calibration_status="VALIDATED_DETERMINISTIC",
                        explanation=f"MRZ check-digit validation failed on {m_doc_id} (score capped at <= 49.0).",
                    )
                )
            elif m_disc or m_ocr == "MISMATCH":
                mrz_any_contradiction = True
                has_critical_contradiction = True
                contradiction_count += 1
                contributing_factors.append(f"{m_doc_id}: High risk — MRZ fields contradict extracted OCR record.")
                escalation_reasons.append(f"{m_doc_id}: Critical identity contradiction — MRZ fields contradict OCR.")
                evidence_checks.append(
                    _check_entry(
                        check_id="mrz_check_digits",
                        document_id=m_doc_id,
                        document_type=m_doc_type,
                        dimension="TECHNICAL_VALIDITY",
                        required_for_coverage=True,
                        availability="EXECUTED",
                        evidence_tier="DETERMINISTIC_SYNTAX_AND_PARSING",
                        outcome="PASSED",
                        normalized_score=85.0,
                        scoring_eligible=True,
                        weight=0.20,
                        points_earned=0.0,
                        calibration_status="VALIDATED_DETERMINISTIC",
                        explanation=f"ICAO 9303 check-digit syntax passed on {m_doc_id} (non-cryptographic), but visual OCR text contradicted MRZ.",
                    )
                )
                evidence_checks.append(
                    _check_entry(
                        check_id="mrz_ocr_consistency",
                        document_id=m_doc_id,
                        document_type=m_doc_type,
                        dimension="CONSISTENCY",
                        required_for_coverage=True,
                        availability="EXECUTED",
                        evidence_tier="CONSISTENCY_RECONCILIATION",
                        outcome="FAILED_CONTRADICTION",
                        normalized_score=0.0,
                        scoring_eligible=True,
                        weight=0.25,
                        points_earned=0.0,
                        calibration_status="SYNTHETIC_EVALUATED_NON_PROBABILITY",
                        explanation=f"MRZ fields contradict OCR text on {m_doc_id}; triggers contradiction escalation.",
                    )
                )
            else:
                mrz_any_valid_syntax = True
                if m_auth:
                    mrz_auth_verified = True
                is_consistent = m_ocr == "CONSISTENT"
                if is_consistent:
                    mrz_syntax_consistent_count += 1
                else:
                    mrz_syntax_inconclusive_count += 1
                    has_incomplete_qr_or_mrz = True

                evidence_checks.append(
                    _check_entry(
                        check_id="mrz_check_digits",
                        document_id=m_doc_id,
                        document_type=m_doc_type,
                        dimension="TECHNICAL_VALIDITY",
                        required_for_coverage=True,
                        availability="EXECUTED",
                        evidence_tier="CRYPTOGRAPHIC" if m_auth else "DETERMINISTIC_SYNTAX_AND_PARSING",
                        outcome="PASSED",
                        normalized_score=100.0 if m_auth else 85.0,
                        scoring_eligible=True,
                        weight=0.20,
                        points_earned=4.0,
                        calibration_status="VALIDATED_DETERMINISTIC",
                        explanation=f"ICAO Doc 9303 check digits valid on {m_doc_id} (non-cryptographic syntax check only; Passive Auth NOT verified)."
                        if not m_auth
                        else f"MRZ Passive Authentication verified on {m_doc_id}.",
                    )
                )
                evidence_checks.append(
                    _check_entry(
                        check_id="mrz_ocr_consistency",
                        document_id=m_doc_id,
                        document_type=m_doc_type,
                        dimension="CONSISTENCY",
                        required_for_coverage=True,
                        availability="EXECUTED",
                        evidence_tier="CONSISTENCY_RECONCILIATION",
                        outcome="PASSED" if is_consistent else "INCONCLUSIVE",
                        normalized_score=85.0 if is_consistent else None,
                        scoring_eligible=is_consistent,
                        weight=0.25 if is_consistent else 0.0,
                        points_earned=(54.0 if m_auth else 8.0) if is_consistent else 0.0,
                        calibration_status="SYNTHETIC_EVALUATED_NON_PROBABILITY",
                        explanation=(
                            f"MRZ fields match extracted OCR text on {m_doc_id} (syntactic/non-cryptographic agreement only)."
                            if is_consistent
                            else f"MRZ check digits passed, but OCR reconciliation is INCONCLUSIVE on {m_doc_id} (0.0 consistency points)."
                        ),
                    )
                )

        # -------------------------------------------------------------
        # 3. CASE-LEVEL BIOMETRIC, CROSS-DOC & SYNTHETIC CHECKS
        # -------------------------------------------------------------
        face_status = str(safe_face.get("match_status") or "INCONCLUSIVE").upper()
        similarity = safe_face.get("similarity_score")
        face_calibrated = bool(safe_face.get("calibrated", False))
        selfie_uploaded = bool(safe_face.get("selfie_uploaded", True if (safe_synth.get("synthetic_risk") in ("LOW_SYNTHETIC_RISK", "MODERATE_SYNTHETIC_RISK", "HIGH_SYNTHETIC_RISK") and safe_synth.get("applicable") is not False) else False))
        face_points = 0.0

        if face_status == "MATCH":
            face_points = 54.0 if face_calibrated else 8.0
            evidence_checks.append(
                _check_entry(
                    check_id="face_comparison",
                    document_id="SELFIE_PAIR",
                    document_type="LIVE_SELFIE" if selfie_uploaded else "MULTI_DOC_FACE",
                    dimension="CONSISTENCY",
                    required_for_coverage=True,
                    availability="EXECUTED",
                    evidence_tier="CONSISTENCY_RECONCILIATION" if face_calibrated else "BIOMETRIC_UNCALIBRATED",
                    outcome="PASSED",
                    normalized_score=100.0 if face_calibrated else 75.0,
                    scoring_eligible=True,
                    weight=0.35 if face_calibrated else 0.15,
                    points_earned=face_points,
                    calibration_status="VALIDATED_BENCHMARK" if face_calibrated else "UNCALIBRATED_HEURISTIC",
                    explanation=(
                        f"Calibrated facial verification matched ({similarity}% similarity)."
                        if face_calibrated
                        else f"Low-authority uncalibrated HOG/grayscale face similarity matched ({similarity}%); cannot establish identity proof alone."
                    ),
                )
            )
        elif face_status == "POSSIBLE_MATCH":
            face_points = 0.0
            has_heuristic_review_indicator = True
            contributing_factors.append(f"Facial similarity is borderline ({similarity}%, uncalibrated); manual review advised.")
            escalation_reasons.append("Borderline uncalibrated facial similarity requires manual review.")
            evidence_checks.append(
                _check_entry(
                    check_id="face_comparison",
                    document_id="SELFIE_PAIR",
                    document_type="LIVE_SELFIE",
                    dimension="CONSISTENCY",
                    required_for_coverage=True,
                    availability="EXECUTED",
                    evidence_tier="BIOMETRIC_UNCALIBRATED",
                    outcome="INCONCLUSIVE",
                    normalized_score=None,
                    scoring_eligible=False,
                    weight=0.0,
                    points_earned=0.0,
                    calibration_status="UNCALIBRATED_HEURISTIC",
                    explanation=f"Borderline uncalibrated HOG similarity ({similarity}%); human review required (0.0 points).",
                )
            )
        elif face_status == "NO_MATCH":
            has_critical_contradiction = True
            contradiction_count += 1
            contributing_factors.append(f"High risk: Biometric comparison fell below mismatch cutoff ({similarity}% similarity).")
            escalation_reasons.append("Critical biometric contradiction: Face NO_MATCH.")
            evidence_checks.append(
                _check_entry(
                    check_id="face_comparison",
                    document_id="SELFIE_PAIR",
                    document_type="LIVE_SELFIE" if selfie_uploaded else "MULTI_DOC_FACE",
                    dimension="CONSISTENCY",
                    required_for_coverage=True,
                    availability="EXECUTED",
                    evidence_tier="BIOMETRIC_UNCALIBRATED",
                    outcome="FAILED_CONTRADICTION",
                    normalized_score=0.0,
                    scoring_eligible=True,
                    weight=0.25,
                    points_earned=0.0,
                    calibration_status="UNCALIBRATED_HEURISTIC",
                    explanation=f"Biometric comparison reported NO_MATCH ({similarity}%); score capped at <= 49.0.",
                )
            )
        elif face_status in ("FACE_NOT_DETECTED", "FACE_NOT_DETECTED_IN_SECONDARY"):
            face_req = bool(require_selfie or selfie_uploaded or num_docs > 1)
            contributing_factors.append(
                "No human face detected in uploaded secondary capture."
                if face_status == "FACE_NOT_DETECTED_IN_SECONDARY"
                else "No human face region detected in uploaded document."
            )
            if require_selfie or face_status == "FACE_NOT_DETECTED_IN_SECONDARY":
                escalation_reasons.append(f"Face detection unavailable ({face_status}) prevents biometric comparison.")
            evidence_checks.append(
                _check_entry(
                    check_id="face_comparison",
                    document_id="SELFIE_PAIR",
                    document_type="LIVE_SELFIE" if selfie_uploaded else "DOCUMENT_PORTRAIT",
                    dimension="CONSISTENCY",
                    required_for_coverage=face_req,
                    availability="UNREADABLE",
                    evidence_tier="BIOMETRIC_UNCALIBRATED",
                    outcome="INCONCLUSIVE",
                    normalized_score=None,
                    scoring_eligible=False,
                    weight=0.0,
                    points_earned=0.0,
                    calibration_status="UNCALIBRATED_HEURISTIC",
                    explanation=f"Face comparison did not execute ({face_status}); 0.0 points awarded.",
                )
            )
        elif face_status == "CONSENT_WITHDRAWN":
            contributing_factors.append("Biometric facial comparison excluded: biometric consent withdrawn.")
            if require_selfie:
                escalation_reasons.append("Biometric consent withdrawn where live selfie workflow was configured.")
            evidence_checks.append(
                _check_entry(
                    check_id="face_comparison",
                    document_id="SELFIE_PAIR",
                    document_type="LIVE_SELFIE" if require_selfie else "DOCUMENT_ONLY",
                    dimension="CONSISTENCY",
                    required_for_coverage=bool(require_selfie),
                    availability="NOT_APPLICABLE",
                    evidence_tier="BIOMETRIC_UNCALIBRATED",
                    outcome="MISSING",
                    normalized_score=None,
                    scoring_eligible=False,
                    weight=0.0,
                    points_earned=0.0,
                    calibration_status="UNCALIBRATED_HEURISTIC",
                    explanation="Biometric consent withdrawn; facial telemetry scrubbed and excluded (0.0 points).",
                )
            )
        else:
            # SINGLE_FACE_ISOLATED / INCONCLUSIVE (no secondary portrait uploaded)
            avail = "NOT_PRESENT" if (require_selfie and not selfie_uploaded) else "NOT_APPLICABLE"
            if require_selfie and not selfie_uploaded:
                contributing_factors.append("Live selfie is required by workflow but was not uploaded; biometric check incomplete.")
                escalation_reasons.append("Missing required live selfie prevents completion.")
            evidence_checks.append(
                _check_entry(
                    check_id="face_comparison",
                    document_id="SELFIE_PAIR",
                    document_type="LIVE_SELFIE" if require_selfie else "DOCUMENT_ONLY",
                    dimension="CONSISTENCY",
                    required_for_coverage=bool(require_selfie),
                    availability=avail,
                    evidence_tier="BIOMETRIC_UNCALIBRATED",
                    outcome="MISSING",
                    normalized_score=None,
                    scoring_eligible=False,
                    weight=0.0,
                    points_earned=0.0,
                    calibration_status="UNCALIBRATED_HEURISTIC",
                    explanation=(
                        "Missing required live selfie; biometric comparison received 0.0 points."
                        if require_selfie
                        else "Document-only workflow without optional selfie; biometric comparison not applicable (0.0 points, no penalty)."
                    ),
                )
            )

        # Cross-Document Reconciliation
        cross_status = str(safe_cross.get("cross_check_status") or "SINGLE_DOCUMENT_ONLY").upper()
        cross_disc = safe_cross.get("discrepancies") or []
        cross_prov = bool(safe_cross.get("provenance_verified", False))
        cross_points = 0.0

        if cross_status == "CONSISTENT_MATCH":
            cross_points = 54.0 if cross_prov else 10.0
            evidence_checks.append(
                _check_entry(
                    check_id="cross_doc_consistency",
                    document_id="CASE_MULTI_DOC",
                    document_type="CROSS_DOCUMENT",
                    dimension="CONSISTENCY",
                    required_for_coverage=True,
                    availability="EXECUTED",
                    evidence_tier="CONSISTENCY_RECONCILIATION",
                    outcome="PASSED",
                    normalized_score=100.0 if cross_prov else 78.0,
                    scoring_eligible=True,
                    weight=0.25 if cross_prov else 0.15,
                    points_earned=cross_points,
                    calibration_status="VALIDATED_DETERMINISTIC" if cross_prov else "SYNTHETIC_EVALUATED_NON_PROBABILITY",
                    explanation=(
                        "Multi-document identity attributes match across provenance-verified documents."
                        if cross_prov
                        else "OCR Name/DOB fields match across uploaded documents (unverified provenance; cannot establish identity alone)."
                    ),
                )
            )
        elif cross_status == "PARTIALLY_CONSISTENT":
            cross_points = 0.0
            contributing_factors.append("Cross-document attributes showed partial match; manual review advised.")
            evidence_checks.append(
                _check_entry(
                    check_id="cross_doc_consistency",
                    document_id="CASE_MULTI_DOC",
                    document_type="CROSS_DOCUMENT",
                    dimension="CONSISTENCY",
                    required_for_coverage=True,
                    availability="EXECUTED",
                    evidence_tier="CONSISTENCY_RECONCILIATION",
                    outcome="INCONCLUSIVE",
                    normalized_score=None,
                    scoring_eligible=False,
                    weight=0.0,
                    points_earned=0.0,
                    calibration_status="SYNTHETIC_EVALUATED_NON_PROBABILITY",
                    explanation=str(safe_cross.get("summary") or "Partial cross-document field match; review required (0.0 points)."),
                )
            )
        elif cross_status == "MISMATCH_DETECTED":
            has_critical_contradiction = True
            contradiction_count += 1
            contributing_factors.append(f"Identity attributes mismatch across uploaded documents: {'; '.join(cross_disc)}")
            escalation_reasons.append("Critical identity contradiction: Cross-document MISMATCH_DETECTED.")
            evidence_checks.append(
                _check_entry(
                    check_id="cross_doc_consistency",
                    document_id="CASE_MULTI_DOC",
                    document_type="CROSS_DOCUMENT",
                    dimension="CONSISTENCY",
                    required_for_coverage=True,
                    availability="EXECUTED",
                    evidence_tier="CONSISTENCY_RECONCILIATION",
                    outcome="FAILED_CONTRADICTION",
                    normalized_score=0.0,
                    scoring_eligible=True,
                    weight=0.25,
                    points_earned=0.0,
                    calibration_status="SYNTHETIC_EVALUATED_NON_PROBABILITY",
                    explanation=f"Cross-document identity contradiction detected ({'; '.join(cross_disc)}); score capped at <= 49.0.",
                )
            )
        else:
            multi_text_present = len(raw_ocrs) >= 2
            evidence_checks.append(
                _check_entry(
                    check_id="cross_doc_consistency",
                    document_id="CASE_SINGLE_DOC" if not multi_text_present else "CASE_MULTI_DOC",
                    document_type="CROSS_DOCUMENT",
                    dimension="CONSISTENCY",
                    required_for_coverage=multi_text_present,
                    availability="NOT_APPLICABLE" if not multi_text_present else "EXECUTED",
                    evidence_tier="CONSISTENCY_RECONCILIATION",
                    outcome="MISSING" if not multi_text_present else "INCONCLUSIVE",
                    normalized_score=None,
                    scoring_eligible=False,
                    weight=0.0,
                    points_earned=0.0,
                    calibration_status="NOT_IMPLEMENTED",
                    explanation="Single document case; cross-document reconciliation not applicable (0.0 phantom points)."
                    if not multi_text_present
                    else "Cross-document reconciliation yielded inconclusive comparison.",
                )
            )

        # Synthetic Media FFT Check
        synth_risk = str(safe_synth.get("synthetic_risk") or "UNCONFIGURED").upper()
        synth_state = str(safe_synth.get("analysis_state") or "").upper()
        synth_status_tag = str(safe_synth.get("status") or "").upper()
        synth_applicable = safe_synth.get("applicable")
        synth_points = 0.0

        if (
            synth_applicable is False
            or synth_state in ("NOT_APPLICABLE", "CONSENT_WITHDRAWN")
            or synth_status_tag in ("NOT_APPLICABLE_NO_SELFIE", "MISSING_REQUIRED_SELFIE", "CONSENT_WITHDRAWN")
        ):
            synth_withdrawn = synth_state == "CONSENT_WITHDRAWN" or synth_status_tag == "CONSENT_WITHDRAWN"
            is_missing_req = bool(require_selfie)
            evidence_checks.append(
                _check_entry(
                    check_id="synthetic_media_fft",
                    document_id="LIVE_SELFIE",
                    document_type="LIVE_SELFIE" if is_missing_req else "DOCUMENT_ONLY",
                    dimension="TECHNICAL_VALIDITY",
                    required_for_coverage=is_missing_req,
                    availability="NOT_APPLICABLE" if synth_withdrawn else ("NOT_PRESENT" if is_missing_req else "NOT_APPLICABLE"),
                    evidence_tier="HEURISTIC_UNCALIBRATED",
                    outcome="MISSING",
                    normalized_score=None,
                    scoring_eligible=False,
                    weight=0.0,
                    points_earned=0.0,
                    calibration_status="UNCALIBRATED_HEURISTIC",
                    explanation=(
                        "Biometric consent withdrawn; synthetic portrait telemetry scrubbed and excluded (0.0 points)."
                        if synth_withdrawn
                        else "Portrait synthetic analysis skipped (no live selfie uploaded; 0.0 points)."
                    ),
                )
            )
        elif synth_risk == "UNCONFIGURED" or not synth_risk:
            evidence_checks.append(
                _check_entry(
                    check_id="synthetic_media_fft",
                    document_id="LIVE_SELFIE",
                    document_type="LIVE_SELFIE",
                    dimension="TECHNICAL_VALIDITY",
                    required_for_coverage=bool(require_selfie or selfie_uploaded),
                    availability="NOT_CONFIGURED",
                    evidence_tier="HEURISTIC_UNCALIBRATED",
                    outcome="MISSING",
                    normalized_score=None,
                    scoring_eligible=False,
                    weight=0.0,
                    points_earned=0.0,
                    calibration_status="NOT_IMPLEMENTED",
                    explanation="Synthetic media detector unconfigured (0.0 points assigned).",
                )
            )
        elif synth_risk == "LOW_SYNTHETIC_RISK":
            synth_points = 4.0
            evidence_checks.append(
                _check_entry(
                    check_id="synthetic_media_fft",
                    document_id="LIVE_SELFIE",
                    document_type="LIVE_SELFIE",
                    dimension="TECHNICAL_VALIDITY",
                    required_for_coverage=True,
                    availability="EXECUTED",
                    evidence_tier="HEURISTIC_UNCALIBRATED",
                    outcome="PASSED",
                    normalized_score=80.0,
                    scoring_eligible=True,
                    weight=0.15,
                    points_earned=synth_points,
                    calibration_status="UNCALIBRATED_HEURISTIC",
                    explanation="Uncalibrated 2D FFT spectral check flagged no grid anomalies (does not establish portrait authenticity).",
                )
            )
        elif synth_risk == "MODERATE_SYNTHETIC_RISK":
            synth_points = 0.0
            has_heuristic_review_indicator = True
            contributing_factors.append("Moderate spectral irregularities noted by uncalibrated 2D FFT heuristic.")
            evidence_checks.append(
                _check_entry(
                    check_id="synthetic_media_fft",
                    document_id="LIVE_SELFIE",
                    document_type="LIVE_SELFIE",
                    dimension="TECHNICAL_VALIDITY",
                    required_for_coverage=True,
                    availability="EXECUTED",
                    evidence_tier="HEURISTIC_UNCALIBRATED",
                    outcome="SUSPICIOUS_ANOMALY",
                    normalized_score=50.0,
                    scoring_eligible=True,
                    weight=0.15,
                    points_earned=0.0,
                    calibration_status="UNCALIBRATED_HEURISTIC",
                    explanation="Moderate frequency irregularities observed by uncalibrated FFT heuristic (0.0 points).",
                )
            )
        elif synth_risk == "HIGH_SYNTHETIC_RISK":
            has_synth_high = True
            has_heuristic_review_indicator = True
            contributing_factors.append("High synthetic-media spectral artifact flagged by uncalibrated FFT heuristic (review required).")
            escalation_reasons.append("High synthetic-media FFT heuristic requires manual review.")
            evidence_checks.append(
                _check_entry(
                    check_id="synthetic_media_fft",
                    document_id="LIVE_SELFIE",
                    document_type="LIVE_SELFIE",
                    dimension="TECHNICAL_VALIDITY",
                    required_for_coverage=True,
                    availability="EXECUTED",
                    evidence_tier="HEURISTIC_UNCALIBRATED",
                    outcome="SUSPICIOUS_ANOMALY",
                    normalized_score=15.0,
                    scoring_eligible=True,
                    weight=0.15,
                    points_earned=0.0,
                    calibration_status="UNCALIBRATED_HEURISTIC",
                    explanation="Uncalibrated FFT heuristic flagged high-frequency azimuthal spikes; triggers review cap, not confirmed fraud alone.",
                )
            )

        # -------------------------------------------------------------
        # 4. COMPUTE ORTHOGONAL DIMENSIONS & NON-INFLATING TRUST SCORE
        # -------------------------------------------------------------
        # Dimension 1: Evidence Coverage Score
        req_checks = [c for c in evidence_checks if c["required_for_coverage"]]
        if not req_checks:
            evidence_coverage_score = 0.0
        else:
            cov_credits = []
            for c in req_checks:
                if c["availability"] == "EXECUTED" and c["outcome"] != "INCONCLUSIVE":
                    cov_credits.append(1.0)
                elif c["availability"] == "EXECUTED" and c["outcome"] == "INCONCLUSIVE":
                    cov_credits.append(0.5)
                else:
                    cov_credits.append(0.0)
            evidence_coverage_score = round((sum(cov_credits) / len(req_checks)) * 100.0, 1)

        # Dimension 2: Technical Validity Score (over executed, scoring-eligible technical checks only)
        tech_scored = [
            c for c in evidence_checks
            if c["dimension"] == "TECHNICAL_VALIDITY" and c["scoring_eligible"] and c["normalized_score"] is not None and c["weight"] > 0
        ]
        if tech_scored:
            t_wsum = sum(c["weight"] for c in tech_scored)
            technical_validity_score: Optional[float] = round(
                sum(c["normalized_score"] * c["weight"] for c in tech_scored) / t_wsum, 1
            )
        else:
            technical_validity_score = None

        # Dimension 3: Consistency Score (over executed, scoring-eligible consistency checks only)
        cons_scored = [
            c for c in evidence_checks
            if c["dimension"] == "CONSISTENCY" and c["scoring_eligible"] and c["normalized_score"] is not None and c["weight"] > 0
        ]
        if cons_scored:
            c_wsum = sum(c["weight"] for c in cons_scored)
            consistency_score: Optional[float] = round(
                sum(c["normalized_score"] * c["weight"] for c in cons_scored) / c_wsum, 1
            )
        else:
            consistency_score = None

        # Composite Monotone Identity Trust Score (bounded additive points -> removing ANY signal cannot inflate!)
        has_independently_validated_evidence = (
            qr_crypto_verified
            or mrz_auth_verified
            or (face_calibrated and face_status == "MATCH")
            or (cross_prov and cross_status == "CONSISTENT_MATCH")
        )
        tech_points = (
            (ela_worst_points if non_selfie_forensics else 0.0)
            + (10.0 if has_valid_structured_identity else 0.0)
            + (4.0 if (mrz_detected_any and not mrz_any_contradiction and mrz_any_valid_syntax) else 0.0)
            + synth_points
        )

        # Worst-case single corroboration contribution per domain prevents duplicate multi-doc padding
        qr_worst_status = str(qr_worst_item.get("consistency_status") or "NOT_PRESENT").upper()
        if qr_worst_status == "CONSISTENT":
            qr_corr_pts = 56.0 if qr_crypto_verified else 16.0
        else:
            qr_corr_pts = 0.0

        mrz_corr_pts = 0.0
        if mrz_detected_any and not mrz_any_contradiction and mrz_any_valid_syntax and mrz_worst_ocr_status == "CONSISTENT":
            mrz_corr_pts = 54.0 if mrz_auth_verified else 8.0

        corr_sum = qr_corr_pts + mrz_corr_pts + cross_points + face_points
        corr_cap = (
            70.0
            if (qr_crypto_verified or mrz_auth_verified)
            else (62.0 if has_independently_validated_evidence else 42.0)
        )
        bounded_corr = min(corr_cap, corr_sum)

        # Explicitly deduct for observed pixel/spectral anomalies (only on executed heuristics, never on missing evidence)
        anomaly_deduction = 0.0
        if has_ela_anomaly:
            anomaly_deduction += 12.0
        elif ela_anomalies_seen:
            anomaly_deduction += 6.0
        if has_synth_high:
            anomaly_deduction += 10.0

        raw_composite = max(0.0, min(100.0, tech_points + bounded_corr - anomaly_deduction))

        # Insufficient Evidence Check: zero reliable core technical or zero executed non-trivial signals
        executed_scored_checks = [c for c in evidence_checks if c["availability"] == "EXECUTED" and c["scoring_eligible"]]
        has_forensics = len(non_selfie_forensics) > 0
        insufficient_evidence = (
            (len(executed_scored_checks) == 0)
            or (not has_forensics and not raw_ocrs)
            or (not has_forensics and len(executed_scored_checks) < 2)
        )

        # Independent Identity Assurance Policy (Phase 4C / Stage 3 conservative rule):
        # Plain unsigned XML QR, non-cryptographic MRZ check digits, uncalibrated HOG face similarity,
        # OCR-only cross-document agreement, and ELA/FFT heuristics NEVER establish identity assurance or LOW_RISK.
        consistency_signal_count = sum(
            [
                1 if qr_worst_status == "CONSISTENT" else 0,
                1 if (mrz_detected_any and not mrz_any_contradiction and mrz_any_valid_syntax and mrz_worst_ocr_status == "CONSISTENT") else 0,
                1 if cross_status == "CONSISTENT_MATCH" else 0,
                1 if face_status == "MATCH" else 0,
            ]
        )
        has_multi_signal_consistency = consistency_signal_count >= 2
        both_qr_mrz_absent = qr_worst_status == "NOT_PRESENT" and not mrz_detected_any

        has_sufficient_identity_assurance = (
            not insufficient_evidence
            and has_forensics
            and ela_all_clean
            and has_valid_structured_identity
            and not has_critical_contradiction
            and not has_incomplete_qr_or_mrz
            and not has_heuristic_review_indicator
            and not (require_selfie and not selfie_uploaded)
            and face_status not in ("FACE_NOT_DETECTED", "FACE_NOT_DETECTED_IN_SECONDARY", "POSSIBLE_MATCH")
            and not has_synth_high
            and (synth_risk in ("LOW_SYNTHETIC_RISK", "UNCONFIGURED") or synth_applicable is False)
            and has_independently_validated_evidence
            and evidence_coverage_score >= 80.0
        )

        # Apply deterministic policy caps
        final_trust_score = raw_composite
        if insufficient_evidence:
            final_trust_score = 0.0
            contributing_factors.append(
                "Insufficient reliable verification evidence executed; cannot compute a meaningful clearance score."
            )
        if has_critical_contradiction:
            final_trust_score = min(final_trust_score, 49.0)
        if has_incomplete_qr_or_mrz or has_heuristic_review_indicator:
            final_trust_score = min(final_trust_score, 74.0)
        if not has_sufficient_identity_assurance:
            final_trust_score = min(final_trust_score, 78.0)
            if not insufficient_evidence and not has_critical_contradiction and not has_incomplete_qr_or_mrz and not has_heuristic_review_indicator:
                msg = (
                    "Independently validated identity proof is absent "
                    "(non-cryptographic MRZ, unsigned XML QR, uncalibrated HOG face similarity, and OCR cross-document "
                    "agreement establish internal signal consistency at most, not issuer or identity authenticity); "
                    "manual review required."
                )
                if msg not in contributing_factors:
                    contributing_factors.append(msg)
                escalation_reasons.append("No independently validated identity proof; capped below LOW_RISK (REQUIRES_REVIEW).")

        final_trust_score = round(max(0.0, min(100.0, final_trust_score)), 1)

        # Dimension 4: Categorized Authenticity Assurance Level (CRYPTOGRAPHICALLY_VERIFIED unreachable offline)
        if has_critical_contradiction or (has_ela_anomaly and has_synth_high):
            authenticity_assurance_level = "COMPROMISED_OR_CONTRADICTORY"
        elif insufficient_evidence or has_incomplete_qr_or_mrz or (require_selfie and not selfie_uploaded) or face_status in ("FACE_NOT_DETECTED", "FACE_NOT_DETECTED_IN_SECONDARY"):
            authenticity_assurance_level = "UNVERIFIED_INSUFFICIENT"
        elif (qr_crypto_verified or mrz_auth_verified) and has_sufficient_identity_assurance:
            authenticity_assurance_level = "CRYPTOGRAPHICALLY_VERIFIED"
        elif (has_multi_signal_consistency or has_independently_validated_evidence) and not has_heuristic_review_indicator and has_forensics and ela_all_clean and has_valid_structured_identity:
            # Explicit meaning: consistency between available signals ONLY, NOT verified identity or issuer authenticity
            authenticity_assurance_level = "CONSISTENCY_CORROBORATED"
        elif executed_scored_checks:
            authenticity_assurance_level = "SYNTACTIC_AND_HEURISTIC_ONLY"
        else:
            authenticity_assurance_level = "UNVERIFIED_INSUFFICIENT"

        # Risk Level Classification (LOW_RISK strictly blocked without independently validated proof & corroborated assurance)
        if insufficient_evidence:
            risk_level = "INCONCLUSIVE"
            summary = "Insufficient verification evidence executed to assess document trust; human screening required."
        elif has_critical_contradiction:
            if contradiction_count >= 2 or (has_ela_anomaly and contradiction_count >= 1) or final_trust_score < 30.0:
                risk_level = "HIGH_FRAUD_RISK"
                summary = "Multiple or corroborated integrity/identity contradictions detected."
            else:
                risk_level = "SUSPICIOUS"
                summary = "Confirmed identity or integrity contradiction detected; capped at <= 49.0."
        elif has_ela_anomaly and has_synth_high:
            risk_level = "SUSPICIOUS"
            final_trust_score = min(final_trust_score, 49.0)
            summary = "Multiple heuristic tampering and spectral indicators detected across image layers."
        elif (
            has_sufficient_identity_assurance
            and has_independently_validated_evidence
            and authenticity_assurance_level in ("CRYPTOGRAPHICALLY_VERIFIED", "CONSISTENCY_CORROBORATED")
            and final_trust_score >= 80.0
        ):
            risk_level = "LOW_RISK"
            summary = "Independently validated evidence and consistency checks passed without contradictions (non-probabilistic index)."
        else:
            risk_level = "REQUIRES_REVIEW"
            if authenticity_assurance_level == "CONSISTENCY_CORROBORATED":
                summary = (
                    "Available consistency signals agree without independently validated provenance or calibrated verification; "
                    "identity and issuer authenticity are NOT verified (human review required)."
                )
            else:
                summary = (
                    "Incomplete, uncalibrated, or non-cryptographic evidence only; human review required "
                    "(absence of optional QR/selfie is not classified as fraud)."
                )

        if not contributing_factors:
            if risk_level == "LOW_RISK":
                contributing_factors.append(
                    "Multiple consistency checks aligned with non-anomalous pixel telemetry (note: no cryptographic issuer PKI verified)."
                )
            else:
                contributing_factors.append("Verification incomplete or restricted to non-cryptographic checks; manual review advised.")

        # -------------------------------------------------------------
        # 5. LEGACY 6-PILLAR COMPATIBILITY PROJECTION (CONFIDENCE=None, ZERO PHANTOM SCORES)
        # -------------------------------------------------------------
        forensic_legacy_status = (
            "NOT_CONFIGURED"
            if not has_forensics
            else ("REVIEW" if (has_ela_anomaly or ela_anomalies_seen) else "NO_ANOMALY_DETECTED")
        )
        if face_status == "MATCH":
            face_legacy_status, face_legacy_score = ("VERIFIED" if face_calibrated else "REVIEW"), (100.0 if face_calibrated else 75.0)
        elif face_status == "POSSIBLE_MATCH":
            face_legacy_status, face_legacy_score = "REVIEW", 60.0
        elif face_status == "NO_MATCH":
            face_legacy_status, face_legacy_score = "SUSPICIOUS", 0.0
        elif face_status == "CONSENT_WITHDRAWN":
            face_legacy_status, face_legacy_score = "NOT_APPLICABLE", 0.0
        elif face_status in ("FACE_NOT_DETECTED", "FACE_NOT_DETECTED_IN_SECONDARY"):
            face_legacy_status, face_legacy_score = "REVIEW", 0.0
        elif not require_selfie and not selfie_uploaded and num_docs <= 1:
            face_legacy_status, face_legacy_score = "INCONCLUSIVE" if face_status == "SINGLE_FACE_ISOLATED" else "NOT_APPLICABLE", 0.0
        else:
            face_legacy_status, face_legacy_score = "INCONCLUSIVE", 0.0

        ocr_legacy_status = (
            "NOT_CONFIGURED"
            if not raw_ocrs
            else ("EXTRACTED" if has_valid_structured_identity else "REVIEW")
        )
        ocr_legacy_score = round(sum(doc_struct_scores) / len(doc_struct_scores), 1) if doc_struct_scores else 0.0

        if qr_worst_status == "INCONSISTENT" or mrz_any_contradiction:
            qr_mrz_legacy_status, qr_mrz_legacy_score = "SUSPICIOUS", 0.0
        elif qr_worst_status == "CODE_UNREADABLE":
            qr_mrz_legacy_status, qr_mrz_legacy_score = "REVIEW", 0.0
        elif qr_worst_status in ("INCONCLUSIVE", "INCONCLUSIVE_FORMAT"):
            qr_mrz_legacy_status, qr_mrz_legacy_score = "INCONCLUSIVE", 0.0
        elif qr_crypto_verified or mrz_auth_verified or qr_worst_status == "CONSISTENT":
            qr_mrz_legacy_status = "VERIFIED" if (qr_crypto_verified or mrz_auth_verified) else "CONSISTENT"
            qr_mrz_legacy_score = 100.0 if (qr_crypto_verified or mrz_auth_verified) else 90.0
        elif mrz_detected_any and mrz_any_valid_syntax:
            qr_mrz_legacy_status = "INCONCLUSIVE" if mrz_worst_ocr_status == "INCONCLUSIVE" else "REVIEW"
            qr_mrz_legacy_score = 85.0 if mrz_worst_ocr_status == "CONSISTENT" else 40.0
        else:
            qr_mrz_legacy_status, qr_mrz_legacy_score = "NOT_PRESENT", 0.0

        if cross_status == "CONSISTENT_MATCH":
            cross_legacy_status, cross_legacy_score = ("VERIFIED" if cross_prov else "REVIEW"), (100.0 if cross_prov else 78.0)
        elif cross_status == "PARTIALLY_CONSISTENT":
            cross_legacy_status, cross_legacy_score = "REVIEW", 60.0
        elif cross_status == "MISMATCH_DETECTED":
            cross_legacy_status, cross_legacy_score = "SUSPICIOUS", 0.0
        else:
            cross_legacy_status, cross_legacy_score = "INCONCLUSIVE", 0.0

        if (
            synth_applicable is False
            or synth_state in ("NOT_APPLICABLE", "CONSENT_WITHDRAWN")
            or synth_status_tag in ("NOT_APPLICABLE_NO_SELFIE", "MISSING_REQUIRED_SELFIE", "CONSENT_WITHDRAWN")
        ):
            synth_withdrawn = synth_state == "CONSENT_WITHDRAWN" or synth_status_tag == "CONSENT_WITHDRAWN"
            synth_legacy_status, synth_legacy_score = (
                ("NOT_APPLICABLE", 0.0)
                if synth_withdrawn
                else (("NOT_PRESENT" if require_selfie else "NOT_APPLICABLE"), 0.0)
            )
        elif synth_risk == "UNCONFIGURED" or not synth_risk:
            synth_legacy_status, synth_legacy_score = "NOT_CONFIGURED", 0.0
        elif synth_risk == "LOW_SYNTHETIC_RISK":
            synth_legacy_status, synth_legacy_score = "NO_ANOMALY_DETECTED", 80.0
        elif synth_risk in ("MODERATE_SYNTHETIC_RISK", "HIGH_SYNTHETIC_RISK"):
            synth_legacy_status, synth_legacy_score = "REVIEW", (50.0 if synth_risk == "MODERATE_SYNTHETIC_RISK" else 15.0)
        else:
            synth_legacy_status, synth_legacy_score = "INCONCLUSIVE", 0.0

        pillars: List[Dict[str, Any]] = [
            {
                "name": "DOCUMENT_INTEGRITY",
                "display_name": "Document Forensics & ELA Integrity",
                "weight": 0.25,
                "score": round(ela_worst_norm, 1) if ela_worst_norm is not None else 0.0,
                "status": forensic_legacy_status,
                "evidence": "ELA telemetry evaluated (Noise/ORB excluded at weight 0.0)." if has_forensics else "Document forensic telemetry unavailable.",
                "confidence": None,
            },
            {
                "name": "FACE_CONSISTENCY",
                "display_name": "Biometric Facial Consistency",
                "weight": 0.20,
                "score": face_legacy_score,
                "status": face_legacy_status,
                "evidence": str(safe_face.get("details") or "No calibrated biometric match performed."),
                "confidence": None,
            },
            {
                "name": "OCR_CONFIDENCE",
                "display_name": "Document Format & Field Structure",
                "weight": 0.15,
                "score": ocr_legacy_score,
                "status": ocr_legacy_status,
                "evidence": "Syntactic field presence checked (raw OCR % excluded from identity trust)." if raw_ocrs else "No OCR results available.",
                "confidence": None,
            },
            {
                "name": "QR_MRZ_CONSISTENCY",
                "display_name": "QR & MRZ Integrity & Consistency",
                "weight": 0.15,
                "score": qr_mrz_legacy_score,
                "status": qr_mrz_legacy_status,
                "evidence": (
                    f"QR={qr_worst_status}, MRZ={'VALID_SYNTAX' if mrz_any_valid_syntax else ('FAILED' if mrz_any_contradiction else 'NOT_PRESENT')} (non-cryptographic offline)."
                ),
                "confidence": None,
            },
            {
                "name": "CROSS_DOCUMENT_CONSISTENCY",
                "display_name": "Cross-Document Reconciliation",
                "weight": 0.15,
                "score": cross_legacy_score,
                "status": cross_legacy_status,
                "evidence": str(safe_cross.get("summary") or f"Cross-document check: {cross_status}"),
                "confidence": None,
            },
            {
                "name": "SYNTHETIC_MEDIA_INDICATORS",
                "display_name": "Synthetic Media Spectral Heuristic",
                "weight": 0.10,
                "score": synth_legacy_score,
                "status": synth_legacy_status,
                "evidence": str(safe_synth.get("explanation") or f"Synthetic check state: {synth_legacy_status}"),
                "confidence": None,
            },
        ]

        # Evidence Sufficiency Semantics:
        # - insufficient_evidence (alias insufficient_usable_evidence): True ONLY when minimum usable
        #   baseline telemetry failed to execute (cannot produce a review score -> INCONCLUSIVE, 0.0).
        # - insufficient_for_assurance: True whenever independently validated identity assurance
        #   cannot be granted (covers missing baseline, incomplete signals, contradictions, and offline heuristics).
        insufficient_usable_evidence = bool(insufficient_evidence)
        insufficient_for_assurance = not bool(has_sufficient_identity_assurance)

        if insufficient_evidence:
            evidence_sufficiency_state = "INSUFFICIENT_USABLE_EVIDENCE"
            evidence_state_reason = (
                "Insufficient usable verification telemetry executed; score defaulted to 0.0 and case marked INCONCLUSIVE."
            )
        elif has_critical_contradiction or (has_ela_anomaly and has_synth_high):
            evidence_sufficiency_state = "CONTRADICTION_DETECTED"
            evidence_state_reason = (
                "Confirmed contradiction or corroborated severe anomaly detected; assurance compromised regardless of usable pixel scores."
            )
        elif authenticity_assurance_level == "UNVERIFIED_INSUFFICIENT":
            evidence_sufficiency_state = "INCOMPLETE_VERIFICATION_SIGNAL"
            evidence_state_reason = (
                "Usable offline baseline checks executed (review score computed), but an incomplete or unreadable "
                "verification signal prevents identity assurance clearance (UNVERIFIED_INSUFFICIENT)."
            )
        elif not has_independently_validated_evidence or not has_sufficient_identity_assurance:
            evidence_sufficiency_state = "HEURISTIC_ONLY_NO_INDEPENDENT_PROOF"
            evidence_state_reason = (
                "Available heuristic and consistency checks executed cleanly, but independent issuer provenance "
                "or calibrated biometric proof is absent; insufficient for LOW_RISK clearance."
            )
        else:
            evidence_sufficiency_state = "SUFFICIENT_INDEPENDENT_VALIDATION"
            evidence_state_reason = (
                "Sufficient usable telemetry and independently validated identity proof passed cleanly."
            )

        return {
            "final_trust_score": final_trust_score,
            "identity_trust_score": final_trust_score,
            "calibrated_probability": False,
            "risk_level": risk_level,
            "insufficient_evidence": insufficient_evidence,
            "insufficient_usable_evidence": insufficient_usable_evidence,
            "insufficient_for_assurance": insufficient_for_assurance,
            "evidence_sufficiency_state": evidence_sufficiency_state,
            "evidence_state_reason": evidence_state_reason,
            "authenticity_assurance_level": authenticity_assurance_level,
            "score_dimensions": {
                "evidence_coverage_score": evidence_coverage_score,
                "technical_validity_score": technical_validity_score,
                "consistency_score": consistency_score,
                "authenticity_assurance_level": authenticity_assurance_level,
                "evidence_sufficiency_state": evidence_sufficiency_state,
                "identity_trust_score": final_trust_score,
            },
            "evidence_checks": evidence_checks,
            "image_quality_telemetry": image_quality_telemetry,
            "excluded_diagnostic_signals": excluded_diagnostic_signals,
            "summary": summary,
            "pillars": pillars,
            "contributing_factors": contributing_factors,
            "verification_policy": {
                "qr_status": qr_worst_status,
                "mrz_status_details": {
                    "mrz_detected": mrz_detected_any,
                    "structure_valid": mrz_worst_struct if mrz_detected_any else False,
                    "check_digits_valid": mrz_worst_chk,
                    "ocr_consistency_status": mrz_worst_ocr_status if mrz_detected_any else "NOT_PRESENT",
                    "document_authenticity_verified": mrz_auth_verified,
                    "non_cryptographic_syntax_only": bool(mrz_detected_any and mrz_any_valid_syntax and not mrz_auth_verified),
                },
                "both_qr_mrz_absent": both_qr_mrz_absent,
                "independent_identity_sufficient": bool(has_sufficient_identity_assurance),
                "insufficient_evidence": insufficient_evidence,
                "insufficient_usable_evidence": insufficient_usable_evidence,
                "insufficient_for_assurance": insufficient_for_assurance,
                "evidence_sufficiency_state": evidence_sufficiency_state,
                "evidence_state_reason": evidence_state_reason,
                "critical_contradiction": has_critical_contradiction,
                "heuristic_anomaly_review": has_heuristic_review_indicator,
                "incomplete_or_unreadable_qr": has_incomplete_qr_or_mrz,
                "selfie_required": require_selfie,
                "selfie_uploaded": selfie_uploaded,
                "noise_and_orb_excluded": True,
                "escalation_reasons": escalation_reasons,
            },
            "disclaimer": "NON-PROBABILISTIC EVIDENCE INDEX ONLY — NOT A CALIBRATED PROBABILITY OR LEGAL DETERMINATION OF DOCUMENT AUTHENTICITY.",
        }


risk_engine = RiskAggregationEngine()

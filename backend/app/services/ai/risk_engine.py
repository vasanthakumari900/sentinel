from typing import Any, Dict, List


class RiskAggregationEngine:
    """
    Deterministic multi-layer risk aggregation and escalation engine.

    Independent Identity Assurance & Evidence Policy:
        - Pixel forensics (ELA, Noise, Copy-Move) and OCR extraction alone assess file
          manipulation and text legibility; they do not establish legal identity binding.
        - ICAO Doc 9303 MRZ check-digit validation uses non-cryptographic modulo-10 weights
          (7, 3, 1); valid check digits confirm syntactic consistency only and NEVER establish
          document authenticity or ICAO Passive Authentication.
        - Current OpenCV Haar + HOG/grayscale face matching is uncalibrated (no FAR/FRR/EER
          benchmark) and OCR cross-document name/DOB agreement lacks issuer provenance; neither
          signal alone provides conclusive proof of identity.
        - LOW_RISK requires clean forensic/synthetic layers, valid OCR fields, zero contradictions
          or incomplete QR flags, AND at least one validated corroboration source (consistent QR
          identity payload matching OCR without MRZ conflict, calibrated biometric verification,
          provenance-verified cross-document match, or verified Passive Authentication).
        - Confirmed contradictions (INCONSISTENT QR, invalid MRZ check digits, MRZ-to-OCR document
          number discrepancy, Face NO_MATCH, Cross-Doc MISMATCH_DETECTED) cap final_trust_score
          at <= 59.0 (SUSPICIOUS / HIGH_FRAUD_RISK).
        - Uncalibrated heuristic anomalies (ANOMALOUS_TAMPERING_INDICATOR, HIGH_NOISE_INCONSISTENCY,
          copy-move clones, HIGH_SYNTHETIC_RISK) or incomplete/unreadable QR states cap score at
          <= 74.0 (REQUIRES_REVIEW), distinguishing suspicious heuristics from confirmed contradictions.
    """

    @staticmethod
    def calculate_trust_score(
        forensics_results: List[Dict[str, Any]],
        ocr_results: List[Dict[str, Any]],
        face_analysis: Dict[str, Any],
        qr_mrz_analysis: Dict[str, Any],
        cross_doc_analysis: Dict[str, Any],
        synthetic_analysis: Dict[str, Any],
    ) -> Dict[str, Any]:
        """
        Computes transparent Identity Trust Score (0 to 100), pillar statuses
        (VERIFIED, INCONCLUSIVE, NOT_PRESENT, NOT_CONFIGURED, REVIEW, SUSPICIOUS),
        and Categorical Risk Level with deterministic anti-dilution escalation rules.
        """
        pillars: List[Dict[str, Any]] = []
        contributing_factors: List[str] = []
        escalation_reasons: List[str] = []

        has_critical_contradiction = False
        has_incomplete_qr = False
        has_heuristic_review_indicator = False

        # -------------------------------------------------------------
        # 1. DOCUMENT INTEGRITY & FORENSICS (Weight: 25%)
        # -------------------------------------------------------------
        forensic_entries = [
            f
            for f in (forensics_results or [])
            if isinstance(f, dict)
            and any(k in f for k in ("ela_anomaly_detected", "noise_status", "copy_move_clones_found", "ela_score"))
        ]
        has_forensics = len(forensic_entries) > 0
        forensic_score = 100.0
        forensic_evidences: List[str] = []

        if not has_forensics:
            forensic_score = 50.0
            forensic_status = "NOT_CONFIGURED"
            forensic_evidence_text = "Document forensic telemetry unavailable or not configured."
            contributing_factors.append(
                "Document forensics analysis did not run; tampering cannot be ruled out."
            )
            forensic_confidence = 0.0
        else:
            for idx, f in enumerate(forensic_entries):
                ela_status = f.get("ela_anomaly_detected", "NORMAL")
                noise_status = f.get("noise_status", "UNIFORM")
                clones = int(f.get("copy_move_clones_found", 0) or 0)

                if ela_status == "ANOMALOUS_TAMPERING_INDICATOR":
                    forensic_score -= 35.0
                    has_heuristic_review_indicator = True
                    forensic_evidences.append(
                        f"Doc {idx + 1}: Anomalous recompression error variance heuristic (ELA score: {f.get('ela_score')})."
                    )
                    contributing_factors.append(
                        f"Document #{idx + 1} shows localized ELA recompression anomaly (requires review)."
                    )
                    escalation_reasons.append(f"Document #{idx + 1} ELA anomaly indicator requires review.")
                elif ela_status == "SUSPICIOUS_RECOMPRESSION":
                    forensic_score -= 15.0
                    forensic_evidences.append(f"Doc {idx + 1}: Moderate recompression artifacts detected.")

                if noise_status == "HIGH_NOISE_INCONSISTENCY":
                    forensic_score -= 25.0
                    has_heuristic_review_indicator = True
                    forensic_evidences.append(
                        f"Doc {idx + 1}: Inconsistent noise floor across image tiles (variance: {f.get('noise_variance')})."
                    )
                    contributing_factors.append(
                        f"Document #{idx + 1} contains inconsistent background noise floors."
                    )
                    escalation_reasons.append(f"Document #{idx + 1} noise inconsistency indicator requires review.")

                if clones > 0:
                    deduction = min(40.0, clones * 10.0)
                    forensic_score -= deduction
                    has_heuristic_review_indicator = True
                    forensic_evidences.append(f"Doc {idx + 1}: {clones} cloned/duplicated image keypoints detected.")
                    contributing_factors.append(
                        f"Document #{idx + 1} has {clones} copy-move / cloned visual artifacts."
                    )
                    escalation_reasons.append(f"Document #{idx + 1} copy-move artifact indicator requires review.")

            forensic_score = max(0.0, min(100.0, forensic_score))
            forensic_status = "VERIFIED" if forensic_score >= 80 else ("SUSPICIOUS" if forensic_score < 50 else "REVIEW")
            forensic_evidence_text = (
                "; ".join(forensic_evidences)
                if forensic_evidences
                else "No tampering, cloning, or noise discrepancies detected."
            )
            forensic_confidence = 88.0

        pillars.append(
            {
                "name": "DOCUMENT_INTEGRITY",
                "display_name": "Document Forensics & Tampering",
                "weight": 0.25,
                "score": round(forensic_score, 1),
                "status": forensic_status,
                "evidence": forensic_evidence_text,
                "confidence": forensic_confidence,
            }
        )

        # -------------------------------------------------------------
        # 2. BIOMETRIC FACE CONSISTENCY (Weight: 20%)
        # -------------------------------------------------------------
        safe_face = face_analysis if isinstance(face_analysis, dict) else {}
        face_status = safe_face.get("match_status") or "INCONCLUSIVE"
        similarity = safe_face.get("similarity_score")
        face_calibrated = bool(safe_face.get("calibrated", False))

        if face_status == "MATCH":
            if face_calibrated:
                face_score = 95.0
                face_pillar_status = "VERIFIED"
                face_evidence = f"Document photo matched secondary capture on calibrated benchmark ({similarity}% similarity)."
            else:
                face_score = 76.0
                face_pillar_status = "REVIEW"
                face_evidence = (
                    f"Heuristic face similarity met cutoff ({similarity}% similarity); OpenCV HOG/grayscale matching "
                    "is uncalibrated (no FAR/FRR/EER benchmark) and cannot establish identity assurance alone."
                )
        elif face_status == "POSSIBLE_MATCH":
            face_score = 70.0
            face_pillar_status = "REVIEW"
            face_evidence = f"Moderate face similarity ({similarity}%). Secondary review advised."
            contributing_factors.append(f"Facial similarity is borderline ({similarity}%).")
        elif face_status == "NO_MATCH":
            face_score = 20.0
            face_pillar_status = "SUSPICIOUS"
            face_evidence = f"Biometric mismatch between document photo and selfie ({similarity}% similarity)."
            contributing_factors.append(f"High risk: Biometric face mismatch ({similarity}%).")
            has_critical_contradiction = True
            escalation_reasons.append("Critical biometric contradiction: Face NO_MATCH.")
        elif face_status == "SINGLE_FACE_ISOLATED":
            face_score = 75.0
            face_pillar_status = "INCONCLUSIVE"
            face_evidence = "Document face isolated; 1:1 biometric comparison not performed (no secondary capture supplied)."
        elif face_status == "FACE_NOT_DETECTED":
            face_score = 45.0
            face_pillar_status = "REVIEW"
            face_evidence = "No human face could be identified in the uploaded document."
            contributing_factors.append("No face detected in document photo area.")
        elif face_status == "FACE_NOT_DETECTED_IN_SECONDARY":
            face_score = 50.0
            face_pillar_status = "REVIEW"
            face_evidence = safe_face.get("details", "No human face detected in secondary selfie image.")
            contributing_factors.append("No face detected in secondary selfie image for comparison.")
        else:
            face_score = 60.0
            face_pillar_status = "INCONCLUSIVE"
            face_evidence = safe_face.get("details", "Biometric verification inconclusive or unavailable.")

        pillars.append(
            {
                "name": "FACE_CONSISTENCY",
                "display_name": "Biometric Facial Consistency",
                "weight": 0.20,
                "score": round(face_score, 1),
                "status": face_pillar_status,
                "evidence": face_evidence,
                "confidence": safe_face.get("confidence", 70.0),
            }
        )

        # -------------------------------------------------------------
        # 3. OCR & DATA AUTHENTICITY (Weight: 15%)
        # -------------------------------------------------------------
        safe_ocrs = [o for o in (ocr_results or []) if isinstance(o, dict)]
        ocr_scores: List[float] = []
        ocr_evidences: List[str] = []
        has_valid_ocr_identity = False

        for idx, o in enumerate(safe_ocrs):
            conf = float(o.get("ocr_confidence", 0.0) or 0.0)
            fields = o.get("structured_fields", {}) or {}
            has_id = bool(fields.get("document_number"))
            has_name = bool(fields.get("name"))
            if has_id and has_name and conf >= 75.0:
                has_valid_ocr_identity = True

            score = conf * 0.5 + (25.0 if has_id else 0.0) + (25.0 if has_name else 0.0)
            ocr_scores.append(score)
            ocr_evidences.append(
                f"Doc {idx + 1}: {o.get('engine_used', 'NONE')} (Conf: {conf}%, Extracted: ID={has_id}, Name={has_name})."
            )

        if not safe_ocrs:
            avg_ocr = 50.0
            ocr_pillar_status = "NOT_CONFIGURED"
            ocr_evidence_text = "No OCR text or telemetry provided."
            contributing_factors.append("OCR extraction results unavailable.")
        else:
            avg_ocr = max(0.0, min(100.0, float(sum(ocr_scores) / len(ocr_scores))))
            any_extracted_fields = any(
                bool((o.get("structured_fields") or {}).get("document_number"))
                or bool((o.get("structured_fields") or {}).get("name"))
                for o in safe_ocrs
            )
            if avg_ocr >= 75.0 and any_extracted_fields:
                ocr_pillar_status = "VERIFIED"
            elif avg_ocr < 45.0:
                ocr_pillar_status = "SUSPICIOUS"
            else:
                ocr_pillar_status = "REVIEW"
            ocr_evidence_text = "; ".join(ocr_evidences)

        pillars.append(
            {
                "name": "OCR_CONFIDENCE",
                "display_name": "OCR & Field Extraction Integrity",
                "weight": 0.15,
                "score": round(avg_ocr, 1),
                "status": ocr_pillar_status,
                "evidence": ocr_evidence_text,
                "confidence": round(avg_ocr, 1) if safe_ocrs else 0.0,
            }
        )

        # -------------------------------------------------------------
        # 4. QR / MRZ INTEGRITY & CONSISTENCY (Weight: 15%)
        # -------------------------------------------------------------
        safe_qr_mrz = qr_mrz_analysis if isinstance(qr_mrz_analysis, dict) else {}
        qr_block = safe_qr_mrz.get("qr_analysis", {}) or {}
        mrz_block = safe_qr_mrz.get("mrz_analysis", {}) or {}

        qr_status = str(qr_block.get("consistency_status") or "NOT_PRESENT").upper()
        mrz_valid = mrz_block.get("checksum_valid")
        mrz_detected = bool(mrz_block.get("mrz_detected", False))
        mrz_structure_valid = bool(
            mrz_block.get("structure_valid", mrz_detected and mrz_block.get("mrz_format") != "UNKNOWN_MRZ")
        )
        mrz_discrepancies = mrz_block.get("discrepancies_with_ocr") or []
        mrz_ocr_status = str(mrz_block.get("ocr_consistency_status") or "").upper()
        mrz_auth_verified = bool(mrz_block.get("document_authenticity_verified", False))

        qr_mrz_evidences: List[str] = []
        qr_contradiction = False
        qr_unreadable = False
        qr_inconclusive = False
        qr_verified = False

        if qr_status == "CONSISTENT":
            qr_mrz_score = 95.0
            qr_verified = True
            qr_mrz_evidences.append("Embedded QR/Barcode decoded and matched extracted OCR identity fields.")
        elif qr_status == "INCONSISTENT":
            qr_mrz_score = 25.0
            qr_contradiction = True
            has_critical_contradiction = True
            qr_mrz_evidences.append("Decoded QR/Barcode payload contradicts visible OCR text (INCONSISTENT).")
            contributing_factors.append("High risk: QR code data contradicts document text.")
            escalation_reasons.append("Critical identity contradiction: QR payload INCONSISTENT with OCR.")
        elif qr_status in ("INCONCLUSIVE", "INCONCLUSIVE_FORMAT"):
            qr_mrz_score = 55.0
            qr_inconclusive = True
            has_incomplete_qr = True
            qr_mrz_evidences.append(
                "QR payload verification incomplete or unverified (status: INCONCLUSIVE; e.g., masked UID, missing ID, or unsupported container)."
            )
            contributing_factors.append(
                "QR verification inconclusive; complete identity binding could not be established from QR payload."
            )
            escalation_reasons.append(f"Incomplete QR verification ({qr_status}) requires manual review.")
        elif qr_status == "CODE_UNREADABLE":
            qr_mrz_score = 50.0
            qr_unreadable = True
            has_incomplete_qr = True
            qr_mrz_evidences.append(
                "QR code pattern or XML payload was unreadable or malformed (CODE_UNREADABLE) and could not be verified."
            )
            contributing_factors.append(
                "Detected QR code/payload could not be decoded or parsed safely (CODE_UNREADABLE)."
            )
            escalation_reasons.append("Unreadable or malformed QR payload requires manual review.")
        elif qr_status == "NOT_PRESENT":
            qr_mrz_score = 65.0
            qr_mrz_evidences.append("No QR code or barcode present on document surface (NOT_PRESENT).")
        else:
            qr_mrz_score = 55.0
            qr_inconclusive = True
            has_incomplete_qr = True
            qr_mrz_evidences.append(f"Unrecognized QR verification status ({qr_status}); cannot treat as verified.")
            contributing_factors.append("QR verification yielded an unknown status requiring review.")
            escalation_reasons.append(f"Unrecognized QR status ({qr_status}) requires review.")

        mrz_contradiction = False
        mrz_syntax_only = False
        if mrz_detected:
            if mrz_valid is False or not mrz_structure_valid:
                qr_mrz_score = 20.0
                mrz_contradiction = True
                has_critical_contradiction = True
                qr_mrz_evidences.append("ICAO Doc 9303 MRZ check-digit validation or structure failed.")
                contributing_factors.append("High risk: MRZ check-digit validation failed.")
                escalation_reasons.append("Critical integrity contradiction: Invalid MRZ check digit.")
            elif mrz_discrepancies or mrz_ocr_status == "MISMATCH":
                qr_mrz_score = 25.0
                mrz_contradiction = True
                has_critical_contradiction = True
                qr_mrz_evidences.append(
                    "MRZ check-digit syntax passed, but MRZ document number contradicts extracted OCR text."
                )
                contributing_factors.append(
                    "High risk: MRZ document number contradicts visible OCR identifier."
                )
                escalation_reasons.append("Critical identity contradiction: MRZ document number contradicts OCR.")
            elif mrz_valid is True:
                mrz_syntax_only = not mrz_auth_verified
                qr_mrz_evidences.append(
                    "ICAO Doc 9303 check-digit validation passed (non-cryptographic); "
                    "Passive Authentication / document authenticity not established."
                )
                if mrz_ocr_status == "INCONCLUSIVE":
                    qr_mrz_evidences.append(
                        "MRZ-to-OCR document number check is INCONCLUSIVE (missing extracted OCR document number)."
                    )
                if qr_contradiction:
                    qr_mrz_score = min(40.0, qr_mrz_score + 10.0)
                elif qr_unreadable or qr_inconclusive:
                    qr_mrz_score = max(qr_mrz_score, 65.0)
                elif qr_status == "NOT_PRESENT":
                    qr_mrz_score = 72.0 if mrz_ocr_status == "CONSISTENT" else 65.0
        elif qr_status == "NOT_PRESENT":
            qr_mrz_evidences.append("No ICAO MRZ zone detected (NOT_PRESENT).")

        # Explicit QR/MRZ pillar status (non-cryptographic MRZ check digits alone NEVER produce VERIFIED)
        if qr_contradiction or mrz_contradiction:
            qr_mrz_pillar_status = "SUSPICIOUS"
        elif qr_unreadable:
            qr_mrz_pillar_status = "REVIEW"
        elif qr_inconclusive:
            qr_mrz_pillar_status = "INCONCLUSIVE"
        elif qr_verified or mrz_auth_verified:
            qr_mrz_pillar_status = "VERIFIED"
        elif mrz_detected and mrz_valid is True:
            qr_mrz_pillar_status = "INCONCLUSIVE" if mrz_ocr_status == "INCONCLUSIVE" else "REVIEW"
        else:
            qr_mrz_pillar_status = "NOT_PRESENT"

        pillars.append(
            {
                "name": "QR_MRZ_CONSISTENCY",
                "display_name": "QR & MRZ Integrity & Consistency",
                "weight": 0.15,
                "score": round(qr_mrz_score, 1),
                "status": qr_mrz_pillar_status,
                "evidence": "; ".join(qr_mrz_evidences),
                "confidence": 90.0 if (qr_verified or mrz_auth_verified or qr_contradiction or mrz_contradiction) else 50.0,
            }
        )

        # -------------------------------------------------------------
        # 5. CROSS-DOCUMENT RECONCILIATION (Weight: 15%)
        # -------------------------------------------------------------
        safe_cross = cross_doc_analysis if isinstance(cross_doc_analysis, dict) else {}
        cross_status = safe_cross.get("cross_check_status") or "SINGLE_DOCUMENT_ONLY"
        discrepancies = safe_cross.get("discrepancies", []) or []
        cross_provenance_verified = bool(safe_cross.get("provenance_verified", False))

        if cross_status == "CONSISTENT_MATCH":
            if cross_provenance_verified:
                cross_score = 95.0
                cross_pillar_status = "VERIFIED"
                cross_evidence = "Multi-document identity attributes match across provenance-verified uploads."
            else:
                cross_score = 76.0
                cross_pillar_status = "REVIEW"
                cross_evidence = (
                    "OCR identity attributes (Name, DOB) agree across uploaded files without cryptographic "
                    "document provenance; cannot establish identity assurance alone."
                )
        elif cross_status == "PARTIALLY_CONSISTENT":
            cross_score = 70.0
            cross_pillar_status = "REVIEW"
            cross_evidence = safe_cross.get("summary", "Partial match between document fields.")
            contributing_factors.append("Cross-document attributes showed partial match; manual review advised.")
        elif cross_status == "MISMATCH_DETECTED":
            cross_score = 25.0
            cross_pillar_status = "SUSPICIOUS"
            cross_evidence = f"Cross-document mismatch: {'; '.join(discrepancies)}"
            contributing_factors.append(
                f"Identity attributes mismatch across documents: {'; '.join(discrepancies)}"
            )
            has_critical_contradiction = True
            escalation_reasons.append("Critical identity contradiction: Cross-document MISMATCH_DETECTED.")
        elif cross_status == "SINGLE_DOCUMENT_ONLY":
            cross_score = 70.0
            cross_pillar_status = "INCONCLUSIVE"
            cross_evidence = "Single document case; multi-document cross-check not performed."
        else:
            cross_score = 65.0
            cross_pillar_status = "INCONCLUSIVE"
            cross_evidence = "Cross-document reconciliation inconclusive."

        pillars.append(
            {
                "name": "CROSS_DOCUMENT_CONSISTENCY",
                "display_name": "Cross-Document Reconciliation",
                "weight": 0.15,
                "score": round(cross_score, 1),
                "status": cross_pillar_status,
                "evidence": cross_evidence,
                "confidence": 85.0 if cross_status in ("CONSISTENT_MATCH", "MISMATCH_DETECTED") else 55.0,
            }
        )

        # -------------------------------------------------------------
        # 6. SYNTHETIC MEDIA / FFT ANALYSIS (Weight: 10%)
        # -------------------------------------------------------------
        safe_synth = synthetic_analysis if isinstance(synthetic_analysis, dict) else {}
        synth_risk = safe_synth.get("synthetic_risk")
        if synth_risk == "LOW_SYNTHETIC_RISK":
            synth_score = 90.0
            synth_pillar_status = "VERIFIED"
            synth_evidence = "No generative or periodic high-frequency FFT artifacts detected."
        elif synth_risk == "MODERATE_SYNTHETIC_RISK":
            synth_score = 65.0
            synth_pillar_status = "REVIEW"
            synth_evidence = safe_synth.get("explanation", "Moderate frequency power irregularities.")
            contributing_factors.append(
                "Moderate synthetic media indicators detected in high-frequency spectrum."
            )
        elif synth_risk == "HIGH_SYNTHETIC_RISK":
            synth_score = 30.0
            synth_pillar_status = "REVIEW"
            has_heuristic_review_indicator = True
            synth_evidence = safe_synth.get(
                "explanation", "High frequency grid artifacts flagged by FFT heuristic."
            )
            contributing_factors.append(
                "Synthetic media heuristic indicator flagged in FFT spectrum (requires manual review)."
            )
            escalation_reasons.append("High synthetic-media heuristic indicator requires review.")
        elif synth_risk == "UNCONFIGURED" or not synth_risk:
            synth_score = 65.0
            synth_pillar_status = "NOT_CONFIGURED"
            synth_evidence = "Synthetic media analyzer not configured or no target portrait available."
        else:
            synth_score = 65.0
            synth_pillar_status = "INCONCLUSIVE"
            synth_evidence = "Spectral analysis inconclusive."

        pillars.append(
            {
                "name": "SYNTHETIC_MEDIA_INDICATORS",
                "display_name": "Synthetic Media & Deepfake Indicators",
                "weight": 0.10,
                "score": round(synth_score, 1),
                "status": synth_pillar_status,
                "evidence": synth_evidence,
                "confidence": safe_synth.get("confidence", 0.0 if synth_pillar_status == "NOT_CONFIGURED" else 65.0),
            }
        )

        # -------------------------------------------------------------
        # FINAL TRUST SCORE CALCULATION & DETERMINISTIC ESCALATION POLICY
        # -------------------------------------------------------------
        weighted_score = sum(p["score"] * p["weight"] for p in pillars)
        final_trust_score = max(0.0, min(100.0, weighted_score))

        # Policy Rule 1: Confirmed contradictions cannot be diluted above SUSPICIOUS (59.0)
        if has_critical_contradiction:
            final_trust_score = min(final_trust_score, 59.0)

        # Policy Rule 2: Incomplete/unreadable QR or heuristic tampering/synthetic anomaly requires REVIEW (<= 74.0)
        if has_incomplete_qr or has_heuristic_review_indicator:
            final_trust_score = min(final_trust_score, 74.0)

        # Policy Rule 3: Independent Identity Assurance Check
        # Uncalibrated HOG face similarity, unverified OCR cross-doc agreement, and non-cryptographic
        # MRZ check digits alone cannot establish identity assurance without validated issuer/calibrated proof.
        both_qr_mrz_absent = qr_status == "NOT_PRESENT" and not mrz_detected
        has_validated_identity_evidence = (
            qr_verified
            or mrz_auth_verified
            or (face_calibrated and face_status == "MATCH")
            or (cross_provenance_verified and cross_status == "CONSISTENT_MATCH")
        )
        has_sufficient_identity_assurance = (
            has_forensics
            and forensic_score >= 80.0
            and has_valid_ocr_identity
            and synth_risk == "LOW_SYNTHETIC_RISK"
            and has_validated_identity_evidence
        )
        if not has_sufficient_identity_assurance:
            final_trust_score = min(final_trust_score, 78.0)
            if not has_critical_contradiction and not has_incomplete_qr and not has_heuristic_review_indicator:
                msg = (
                    "Independent identity assurance is insufficient for automatic clearance "
                    "(uncalibrated HOG biometrics, OCR name/DOB comparison without provenance, "
                    "and non-cryptographic MRZ check digits cannot independently verify authenticity); "
                    "manual review required."
                )
                if msg not in contributing_factors:
                    contributing_factors.append(msg)
                escalation_reasons.append(
                    "Insufficient independently validated identity assurance; capped at REQUIRES_REVIEW."
                )

        final_trust_score = round(max(0.0, min(100.0, final_trust_score)), 1)

        # Map capped trust score to Risk Level
        if final_trust_score >= 80.0:
            risk_level = "LOW_RISK"
            summary = "Document consistency checks passed across active layers with corroborated evidence."
        elif final_trust_score >= 60.0:
            risk_level = "REQUIRES_REVIEW"
            summary = "Incomplete, non-cryptographic, or heuristic verification signals detected. Manual review required."
        elif final_trust_score >= 40.0:
            risk_level = "SUSPICIOUS"
            summary = "Confirmed identity contradiction or suspicious forensic signal detected."
        else:
            risk_level = "HIGH_FRAUD_RISK"
            summary = "Severe integrity or identity anomalies detected. Elevated probability of fraudulent document."

        if not contributing_factors:
            contributing_factors.append(
                "Consistent visual forensics, valid structured OCR fields, and corroborating verification checks."
            )

        return {
            "final_trust_score": final_trust_score,
            "risk_level": risk_level,
            "summary": summary,
            "pillars": pillars,
            "contributing_factors": contributing_factors,
            "verification_policy": {
                "qr_status": qr_status,
                "mrz_status_details": {
                    "mrz_detected": mrz_detected,
                    "structure_valid": mrz_structure_valid if mrz_detected else False,
                    "check_digits_valid": mrz_valid,
                    "ocr_consistency_status": mrz_ocr_status or ("INCONCLUSIVE" if mrz_detected else "NOT_PRESENT"),
                    "document_authenticity_verified": mrz_auth_verified,
                    "non_cryptographic_syntax_only": mrz_syntax_only,
                },
                "both_qr_mrz_absent": both_qr_mrz_absent,
                "independent_identity_sufficient": bool(has_sufficient_identity_assurance),
                "critical_contradiction": has_critical_contradiction,
                "heuristic_anomaly_review": has_heuristic_review_indicator,
                "incomplete_or_unreadable_qr": has_incomplete_qr,
                "escalation_reasons": escalation_reasons,
            },
            "disclaimer": "AI-ASSISTED RISK ASSESSMENT — HUMAN REVIEW MAY BE REQUIRED. Not a legal determination of authenticity.",
        }


risk_engine = RiskAggregationEngine()

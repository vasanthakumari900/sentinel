from typing import Dict, Any, List


class RiskAggregationEngine:
    @staticmethod
    def calculate_trust_score(
        forensics_results: List[Dict[str, Any]],
        ocr_results: List[Dict[str, Any]],
        face_analysis: Dict[str, Any],
        qr_mrz_analysis: Dict[str, Any],
        cross_doc_analysis: Dict[str, Any],
        synthetic_analysis: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Computes transparent, explainable Identity Trust Score (0 to 100)
        and Categorical Risk Level based entirely on real pipeline outputs.
        """
        pillars = []
        contributing_factors = []

        # -------------------------------------------------------------
        # 1. DOCUMENT INTEGRITY & FORENSICS (Weight: 25%)
        # -------------------------------------------------------------
        forensic_score = 100.0
        forensic_evidences = []
        
        for idx, f in enumerate(forensics_results):
            ela_status = f.get("ela_anomaly_detected", "NORMAL")
            noise_status = f.get("noise_status", "UNIFORM")
            clones = f.get("copy_move_clones_found", 0)

            if ela_status == "ANOMALOUS_TAMPERING_INDICATOR":
                forensic_score -= 35.0
                forensic_evidences.append(f"Doc {idx+1}: Anomalous recompression error variance (ELA score: {f.get('ela_score')}).")
                contributing_factors.append(f"Document #{idx+1} shows high probability of localized image tampering / splicing.")
            elif ela_status == "SUSPICIOUS_RECOMPRESSION":
                forensic_score -= 15.0
                forensic_evidences.append(f"Doc {idx+1}: Moderate recompression artifacts detected.")

            if noise_status == "HIGH_NOISE_INCONSISTENCY":
                forensic_score -= 25.0
                forensic_evidences.append(f"Doc {idx+1}: Inconsistent noise floor across image tiles (variance: {f.get('noise_variance')}).")
                contributing_factors.append(f"Document #{idx+1} contains inconsistent background noise floors.")

            if clones > 0:
                deduction = min(40.0, clones * 10.0)
                forensic_score -= deduction
                forensic_evidences.append(f"Doc {idx+1}: {clones} cloned/duplicated image keypoints detected.")
                contributing_factors.append(f"Document #{idx+1} has {clones} copy-move / cloned visual artifacts.")

        forensic_score = max(0.0, min(100.0, forensic_score))
        pillars.append({
            "name": "DOCUMENT_INTEGRITY",
            "display_name": "Document Forensics & Tampering",
            "weight": 0.25,
            "score": round(forensic_score, 1),
            "status": "VERIFIED" if forensic_score >= 80 else ("SUSPICIOUS" if forensic_score < 50 else "REVIEW"),
            "evidence": "; ".join(forensic_evidences) if forensic_evidences else "No tampering, cloning, or noise discrepancies detected.",
            "confidence": 88.0
        })

        # -------------------------------------------------------------
        # 2. BIOMETRIC FACE CONSISTENCY (Weight: 20%)
        # -------------------------------------------------------------
        face_status = face_analysis.get("match_status", "INCONCLUSIVE")
        similarity = face_analysis.get("similarity_score")
        
        if face_status == "MATCH":
            face_score = 95.0
            face_evidence = f"Document photo matches secondary capture ({similarity}% similarity)."
        elif face_status == "POSSIBLE_MATCH":
            face_score = 70.0
            face_evidence = f"Moderate face similarity ({similarity}%). Secondary review advised."
            contributing_factors.append(f"Facial similarity is borderline ({similarity}%).")
        elif face_status == "NO_MATCH":
            face_score = 20.0
            face_evidence = f"Biometric mismatch between document photo and selfie ({similarity}% similarity)."
            contributing_factors.append(f"High risk: Biometric face mismatch ({similarity}%).")
        elif face_status == "SINGLE_FACE_ISOLATED":
            face_score = 80.0
            face_evidence = "Document photograph isolated and verified. No secondary selfie provided for 1:1 cross-check."
        elif face_status == "FACE_NOT_DETECTED":
            face_score = 45.0
            face_evidence = "No human face could be identified in the uploaded document."
            contributing_factors.append("No face detected in document photo area.")
        else:
            face_score = 60.0
            face_evidence = face_analysis.get("details", "Inconclusive biometric verification.")

        pillars.append({
            "name": "FACE_CONSISTENCY",
            "display_name": "Biometric Facial Consistency",
            "weight": 0.20,
            "score": round(face_score, 1),
            "status": "VERIFIED" if face_score >= 80 else ("SUSPICIOUS" if face_score < 50 else "REVIEW"),
            "evidence": face_evidence,
            "confidence": face_analysis.get("confidence", 70.0)
        })

        # -------------------------------------------------------------
        # 3. OCR & DATA AUTHENTICITY (Weight: 15%)
        # -------------------------------------------------------------
        ocr_scores = []
        ocr_evidences = []
        for idx, o in enumerate(ocr_results):
            conf = o.get("ocr_confidence", 0.0)
            fields = o.get("structured_fields", {})
            has_id = bool(fields.get("document_number"))
            has_name = bool(fields.get("name"))

            score = conf * 0.5 + (25.0 if has_id else 0.0) + (25.0 if has_name else 0.0)
            ocr_scores.append(score)
            ocr_evidences.append(f"Doc {idx+1}: {o.get('engine_used', 'NONE')} (Conf: {conf}%, Extracted: ID={has_id}, Name={has_name}).")

        avg_ocr = float(sum(ocr_scores) / len(ocr_scores)) if ocr_scores else 50.0
        avg_ocr = max(0.0, min(100.0, avg_ocr))
        pillars.append({
            "name": "OCR_CONFIDENCE",
            "display_name": "OCR & Field Extraction Integrity",
            "weight": 0.15,
            "score": round(avg_ocr, 1),
            "status": "VERIFIED" if avg_ocr >= 75 else ("SUSPICIOUS" if avg_ocr < 45 else "REVIEW"),
            "evidence": "; ".join(ocr_evidences) if ocr_evidences else "No OCR text processed.",
            "confidence": round(avg_ocr, 1)
        })

        # -------------------------------------------------------------
        # 4. QR / MRZ CHECKSUM VALIDATION (Weight: 15%)
        # -------------------------------------------------------------
        qr_status = qr_mrz_analysis.get("qr_analysis", {}).get("consistency_status", "NOT_PRESENT")
        mrz_valid = qr_mrz_analysis.get("mrz_analysis", {}).get("checksum_valid")
        mrz_detected = qr_mrz_analysis.get("mrz_analysis", {}).get("mrz_detected", False)

        qr_mrz_score = 80.0  # Base neutral if absent
        qr_mrz_evidences = []

        if qr_status == "CONSISTENT":
            qr_mrz_score = 98.0
            qr_mrz_evidences.append("Embedded QR/Barcode decoded and matched OCR text.")
        elif qr_status == "INCONSISTENT":
            qr_mrz_score = 25.0
            qr_mrz_evidences.append("Decoded QR/Barcode payload contradicts visible OCR text.")
            contributing_factors.append("High risk: QR code data contradicts document text.")
        elif qr_status == "NOT_PRESENT":
            qr_mrz_evidences.append("No QR code detected.")

        if mrz_detected:
            if mrz_valid is True:
                qr_mrz_score = min(100.0, qr_mrz_score + 10.0)
                qr_mrz_evidences.append("ICAO Doc 9303 MRZ checksums cryptographically valid.")
            elif mrz_valid is False:
                qr_mrz_score = 20.0
                qr_mrz_evidences.append("ICAO Doc 9303 MRZ checksum failure.")
                contributing_factors.append("MRZ checksum validation failed.")

        pillars.append({
            "name": "QR_MRZ_CONSISTENCY",
            "display_name": "QR & MRZ Cryptographic Checksums",
            "weight": 0.15,
            "score": round(qr_mrz_score, 1),
            "status": "VERIFIED" if qr_mrz_score >= 80 else ("SUSPICIOUS" if qr_mrz_score < 50 else "REVIEW"),
            "evidence": "; ".join(qr_mrz_evidences) if qr_mrz_evidences else "No barcode or MRZ elements present.",
            "confidence": 90.0 if (qr_status == "CONSISTENT" or mrz_detected) else 65.0
        })

        # -------------------------------------------------------------
        # 5. CROSS-DOCUMENT RECONCILIATION (Weight: 15%)
        # -------------------------------------------------------------
        cross_status = cross_doc_analysis.get("cross_check_status", "SINGLE_DOCUMENT_ONLY")
        discrepancies = cross_doc_analysis.get("discrepancies", [])

        if cross_status == "CONSISTENT_MATCH":
            cross_score = 95.0
            cross_evidence = "Multi-document identity attributes (Name, DOB) match across uploads."
        elif cross_status == "PARTIALLY_CONSISTENT":
            cross_score = 75.0
            cross_evidence = cross_doc_analysis.get("summary", "Partial match between document fields.")
        elif cross_status == "MISMATCH_DETECTED":
            cross_score = 30.0
            cross_evidence = f"Cross-document mismatch: {'; '.join(discrepancies)}"
            contributing_factors.append(f"Identity attributes mismatch across documents: {'; '.join(discrepancies)}")
        else:
            cross_score = 80.0  # Neutral for single document
            cross_evidence = "Single document case. No cross-document comparison required."

        pillars.append({
            "name": "CROSS_DOCUMENT_CONSISTENCY",
            "display_name": "Cross-Document Reconciliation",
            "weight": 0.15,
            "score": round(cross_score, 1),
            "status": "VERIFIED" if cross_score >= 80 else ("SUSPICIOUS" if cross_score < 50 else "REVIEW"),
            "evidence": cross_evidence,
            "confidence": 85.0 if cross_status != "SINGLE_DOCUMENT_ONLY" else 70.0
        })

        # -------------------------------------------------------------
        # 6. SYNTHETIC MEDIA / FFT ANALYSIS (Weight: 10%)
        # -------------------------------------------------------------
        synth_risk = synthetic_analysis.get("synthetic_risk", "LOW_SYNTHETIC_RISK")
        if synth_risk == "LOW_SYNTHETIC_RISK":
            synth_score = 90.0
            synth_evidence = "No generative or periodic high-frequency FFT artifacts detected."
        elif synth_risk == "MODERATE_SYNTHETIC_RISK":
            synth_score = 65.0
            synth_evidence = synthetic_analysis.get("explanation", "Moderate frequency power irregularities.")
            contributing_factors.append("Moderate synthetic media indicators detected in high-frequency spectrum.")
        elif synth_risk == "HIGH_SYNTHETIC_RISK":
            synth_score = 30.0
            synth_evidence = synthetic_analysis.get("explanation", "High frequency grid artifacts consistent with AI generation.")
            contributing_factors.append("High synthetic media risk: High-frequency spectral patterns resemble AI face synthesis.")
        else:
            synth_score = 75.0
            synth_evidence = "Spectral analysis completed."

        pillars.append({
            "name": "SYNTHETIC_MEDIA_INDICATORS",
            "display_name": "Synthetic Media & Deepfake Indicators",
            "weight": 0.10,
            "score": round(synth_score, 1),
            "status": "VERIFIED" if synth_score >= 80 else ("SUSPICIOUS" if synth_score < 50 else "REVIEW"),
            "evidence": synth_evidence,
            "confidence": synthetic_analysis.get("confidence", 75.0)
        })

        # -------------------------------------------------------------
        # FINAL TRUST SCORE CALCULATION (Weighted Sum)
        # -------------------------------------------------------------
        final_trust_score = sum(p["score"] * p["weight"] for p in pillars)
        final_trust_score = round(max(0.0, min(100.0, final_trust_score)), 1)

        # Map to Risk Level
        if final_trust_score >= 80.0:
            risk_level = "LOW_RISK"
            summary = "Document verified with high authenticity confidence across multi-layer analysis."
        elif final_trust_score >= 60.0:
            risk_level = "REQUIRES_REVIEW"
            summary = "Minor inconsistencies or missing validation markers detected. Manual review recommended."
        elif final_trust_score >= 40.0:
            risk_level = "SUSPICIOUS"
            summary = "Suspicious signals detected in document forensics, data consistency, or facial similarity."
        else:
            risk_level = "HIGH_FRAUD_RISK"
            summary = "Severe integrity or identity anomalies detected. Elevated probability of fraudulent document."

        if not contributing_factors:
            contributing_factors.append("Consistent visual forensics, valid structured OCR fields, and expected image quality parameters.")

        return {
            "final_trust_score": final_trust_score,
            "risk_level": risk_level,
            "summary": summary,
            "pillars": pillars,
            "contributing_factors": contributing_factors,
            "disclaimer": "AI-ASSISTED RISK ASSESSMENT — HUMAN REVIEW MAY BE REQUIRED. Not a legal determination of authenticity."
        }


risk_engine = RiskAggregationEngine()

import re
from typing import Any, Dict, List

_MRZ_PASSPORT_RE = re.compile(r"P<[A-Z<]{3}[A-Z0-9<]{5,}")

_STRONG_NON_ID_MARKERS = (
    "MARKSHEET",
    "MARK SHEET",
    "MARKS CARD",
    "STATEMENT OF MARKS",
    "GRADE SHEET",
    "GRADE CARD",
    "ACADEMIC TRANSCRIPT",
    "TRANSCRIPT",
    "PROVISIONAL CERTIFICATE",
    "DEGREE CERTIFICATE",
    "TRANSFER CERTIFICATE",
    "TAX INVOICE",
    "CURRICULUM VITAE",
)

_EDUCATIONAL_MARKSHEET_MARKERS = (
    "MARKSHEET",
    "MARK SHEET",
    "MARKS CARD",
    "STATEMENT OF MARKS",
    "GRADE SHEET",
    "GRADE CARD",
    "ACADEMIC TRANSCRIPT",
    "TRANSCRIPT",
    "SECONDARY SCHOOL",
    "SENIOR SECONDARY",
    "HIGHER SECONDARY",
    "HIGH SCHOOL",
    "BOARD OF SECONDARY",
    "BOARD OF HIGHER SECONDARY",
    "CBSE",
    "ICSE",
    "SSLC",
    "HSC",
    "MARKS OBTAINED",
    "TOTAL MARKS",
    "MAXIMUM MARKS",
    "CGPA",
    "SGPA",
    "SUBJECT CODE",
    "SEMESTER",
    "UNIVERSITY",
    "COLLEGE",
    "REGISTER NUMBER",
    "ROLL NUMBER",
    "ROLL NO",
)

_SUPPORTING_NON_ID_MARKERS = (
    "SECONDARY SCHOOL",
    "SENIOR SECONDARY",
    "HIGHER SECONDARY",
    "HIGH SCHOOL",
    "BOARD OF SECONDARY",
    "BOARD OF HIGHER SECONDARY",
    "CBSE",
    "ICSE",
    "SSLC",
    "HSC",
    "STATE BOARD",
    "REGISTER NUMBER",
    "ROLL NUMBER",
    "ROLL NO",
    "CGPA",
    "SGPA",
    "PERCENTAGE",
    "MAXIMUM MARKS",
    "MARKS OBTAINED",
    "TOTAL MARKS",
    "SUBJECT CODE",
    "SEMESTER",
    "EXAMINATION",
    "UNIVERSITY",
    "RESULT: PASS",
    "INVOICE",
    "BILL TO",
    "SUBTOTAL",
    "RESUME",
)


class DocumentClassifier:
    """
    Multi-signal heuristic document classifier.

    Emits both:
    - `classification_state`: explicit normalized state in
      {PASSPORT, NATIONAL_ID, DRIVING_LICENSE, OTHER_SUPPORTED_ID, NON_ID_UNSUPPORTED, UNKNOWN}
    - `document_type`: backward-compatible pipeline document label
      (e.g. NATIONAL_ID_AADHAAR, TAX_IDENTITY_PAN, PASSPORT, DRIVING_LICENCE,
       OTHER_SUPPORTED_ID, UNKNOWN / REQUIRES REVIEW).

    Never treats generic civic terms alone (e.g. "REPUBLIC OF INDIA" or "SURNAME")
    as proof of a passport, and never establishes document authenticity.
    """

    @staticmethod
    def _state_for_doc_type(doc_type: str) -> str:
        if doc_type == "PASSPORT":
            return "PASSPORT"
        if doc_type in ("NATIONAL_ID_AADHAAR", "TAX_IDENTITY_PAN"):
            return "NATIONAL_ID"
        if doc_type == "DRIVING_LICENCE":
            return "DRIVING_LICENSE"
        if doc_type == "OTHER_SUPPORTED_ID":
            return "OTHER_SUPPORTED_ID"
        return "UNKNOWN"

    @classmethod
    def classify(
        cls,
        extracted_text: str,
        structured_fields: Dict[str, Any],
        aspect_ratio: float = 1.0,
    ) -> Dict[str, Any]:
        # Aspect ratio is strictly a low-weight layout hint — never a standalone signal or authenticity proof.
        safe_ar = None
        try:
            ar_val = float(aspect_ratio)
            if 0.2 <= ar_val <= 5.0:
                safe_ar = ar_val
        except (TypeError, ValueError):
            safe_ar = None
        is_id1_ratio = bool(safe_ar is not None and 1.42 <= safe_ar <= 1.72)

        if not extracted_text or not extracted_text.strip():
            return {
                "document_type": "UNKNOWN / REQUIRES REVIEW",
                "classification_state": "UNKNOWN",
                "confidence": 0.0,
                "signals_count": 0,
                "requires_review": True,
                "authenticity_verified": False,
                "classification_scope": "HEURISTIC_OCR_TEXT_CLASSIFICATION_NOT_AUTHENTICITY_PROOF",
                "reason": "No legible text extracted from document to perform classification.",
                "features_matched": [],
            }

        safe_fields = structured_fields if isinstance(structured_fields, dict) else {}
        text_upper = extracted_text.upper()
        compact_upper = re.sub(r"\s+", "", text_upper)
        hint = str(safe_fields.get("document_type_hint") or "").upper()

        # 0. Non-ID document detection (prevents marksheets/invoices/resumes from becoming PASSPORT)
        strong_non_id_hits = [kw for kw in _STRONG_NON_ID_MARKERS if kw in text_upper]
        supporting_non_id_hits = [kw for kw in _SUPPORTING_NON_ID_MARKERS if kw in text_upper]
        non_id_hits = strong_non_id_hits + supporting_non_id_hits

        has_passport_mrz = bool(_MRZ_PASSPORT_RE.search(compact_upper))
        has_strong_aadhaar = hint == "NATIONAL_ID_AADHAAR" and any(
            kw in text_upper for kw in ("AADHAAR", "UIDAI", "UNIQUE IDENTIFICATION")
        )
        has_strong_pan = hint == "TAX_IDENTITY_PAN" and any(
            kw in text_upper for kw in ("INCOME TAX", "PERMANENT ACCOUNT NUMBER", "INCOMETAX")
        )
        has_strong_passport = has_passport_mrz or (hint == "PASSPORT" and "PASSPORT" in text_upper)
        has_decisive_id = has_strong_aadhaar or has_strong_pan or has_strong_passport

        if not has_decisive_id and (
            len(strong_non_id_hits) >= 1 or len(supporting_non_id_hits) >= 2
        ):
            matched = [f"Non-ID marker: '{kw}'" for kw in non_id_hits[:8]]
            conf = min(95.0, 45.0 + 15.0 * len(strong_non_id_hits) + 10.0 * len(supporting_non_id_hits))
            edu_hits = [kw for kw in _EDUCATIONAL_MARKSHEET_MARKERS if kw in text_upper]
            is_educational = len(edu_hits) >= 1
            detected_category = "EDUCATIONAL_MARKSHEET" if is_educational else "UNSUPPORTED_NON_ID"
            return {
                "document_type": "UNKNOWN / REQUIRES REVIEW",
                "classification_state": "NON_ID_UNSUPPORTED",
                "detected_category": detected_category,
                "confidence": round(conf, 1),
                "signals_count": len(non_id_hits),
                "requires_review": True,
                "authenticity_verified": False,
                "classification_scope": "HEURISTIC_OCR_TEXT_CLASSIFICATION_NOT_AUTHENTICITY_PROOF",
                "alternative_classifications": (
                    [
                        {
                            "document_type": "EDUCATIONAL_MARKSHEET",
                            "confidence": round(conf, 1),
                            "note": "Educational document subtype detected; not a government identity card.",
                        }
                    ]
                    if is_educational
                    else []
                ),
                "reason": (
                    f"Document identified as {detected_category} via {len(non_id_hits)} heuristic markers; "
                    "not a supported government identity card type and requires manual review."
                ),
                "features_matched": matched,
            }

        scores: Dict[str, float] = {
            "NATIONAL_ID_AADHAAR": 0.0,
            "TAX_IDENTITY_PAN": 0.0,
            "PASSPORT": 0.0,
            "DRIVING_LICENCE": 0.0,
            "OTHER_SUPPORTED_ID": 0.0,
        }
        matched_features: Dict[str, List[str]] = {k: [] for k in scores}
        signal_counts: Dict[str, int] = {k: 0 for k in scores}

        # 1. Aadhaar (NATIONAL_ID)
        aadhaar_specific = ["AADHAAR", "UIDAI", "UNIQUE IDENTIFICATION", "MERA AADHAAR", "ENROLMENT"]
        aadhaar_generic = ["GOVERNMENT OF INDIA"]
        for kw in aadhaar_specific:
            if kw in text_upper:
                scores["NATIONAL_ID_AADHAAR"] += 25.0
                signal_counts["NATIONAL_ID_AADHAAR"] += 1
                matched_features["NATIONAL_ID_AADHAAR"].append(f"Keyword: '{kw}'")
        for kw in aadhaar_generic:
            if kw in text_upper and signal_counts["NATIONAL_ID_AADHAAR"] > 0:
                scores["NATIONAL_ID_AADHAAR"] += 10.0
                matched_features["NATIONAL_ID_AADHAAR"].append(f"Context keyword: '{kw}'")
        if hint == "NATIONAL_ID_AADHAAR":
            scores["NATIONAL_ID_AADHAAR"] += 35.0
            signal_counts["NATIONAL_ID_AADHAAR"] += 1
            matched_features["NATIONAL_ID_AADHAAR"].append("12-digit Aadhaar pattern matched")

        # 2. PAN (NATIONAL_ID)
        pan_specific = ["INCOME TAX", "PERMANENT ACCOUNT NUMBER", "INCOMETAX"]
        pan_context = ["GOVT. OF INDIA", "FATHER'S NAME"]
        for kw in pan_specific:
            if kw in text_upper:
                scores["TAX_IDENTITY_PAN"] += 25.0
                signal_counts["TAX_IDENTITY_PAN"] += 1
                matched_features["TAX_IDENTITY_PAN"].append(f"Keyword: '{kw}'")
        for kw in pan_context:
            if kw in text_upper and signal_counts["TAX_IDENTITY_PAN"] > 0:
                scores["TAX_IDENTITY_PAN"] += 10.0
                matched_features["TAX_IDENTITY_PAN"].append(f"Context keyword: '{kw}'")
        if hint == "TAX_IDENTITY_PAN":
            scores["TAX_IDENTITY_PAN"] += 40.0
            signal_counts["TAX_IDENTITY_PAN"] += 1
            matched_features["TAX_IDENTITY_PAN"].append("10-character alphanumeric PAN pattern matched")

        # 3. Passport — require explicit passport marker or MRZ; generic words alone never trigger PASSPORT
        passport_primary = ["PASSPORT", "TYPE P", "CODE IND"]
        passport_secondary = ["REPUBLIC OF INDIA", "NATIONALITY", "SURNAME", "PLACE OF ISSUE", "DATE OF EXPIRY"]
        has_passport_primary = False
        for kw in passport_primary:
            if kw in text_upper:
                scores["PASSPORT"] += 25.0
                signal_counts["PASSPORT"] += 1
                has_passport_primary = True
                matched_features["PASSPORT"].append(f"Keyword: '{kw}'")
        for kw in passport_secondary:
            if kw in text_upper and (has_passport_primary or has_passport_mrz or hint == "PASSPORT"):
                scores["PASSPORT"] += 15.0
                signal_counts["PASSPORT"] += 1
                matched_features["PASSPORT"].append(f"Context keyword: '{kw}'")
        if has_passport_mrz:
            scores["PASSPORT"] += 45.0
            signal_counts["PASSPORT"] += 2
            has_passport_primary = True
            matched_features["PASSPORT"].append("Passport MRZ pattern matched")
        elif hint == "PASSPORT" and has_passport_primary:
            scores["PASSPORT"] += 30.0
            signal_counts["PASSPORT"] += 1
            matched_features["PASSPORT"].append("Passport identifier pattern matched")

        # 4. Driving Licence (DRIVING_LICENSE)
        dl_keywords = [
            "DRIVING LICENCE",
            "DRIVING LICENSE",
            "MOTOR VEHICLES",
            "TRANSPORT DEPARTMENT",
            "DL NO",
            "AUTHORISATION TO DRIVE",
            "AUTHORIZATION TO DRIVE",
        ]
        for kw in dl_keywords:
            if kw in text_upper:
                scores["DRIVING_LICENCE"] += 25.0
                signal_counts["DRIVING_LICENCE"] += 1
                matched_features["DRIVING_LICENCE"].append(f"Keyword: '{kw}'")
        if "UNION OF INDIA" in text_upper and signal_counts["DRIVING_LICENCE"] > 0:
            scores["DRIVING_LICENCE"] += 10.0
            matched_features["DRIVING_LICENCE"].append("Context keyword: 'UNION OF INDIA'")

        # 5. Other supported civic ID (e.g., Voter ID / EPIC)
        other_id_keywords = [
            "ELECTION COMMISSION",
            "ELECTOR'S PHOTO IDENTITY",
            "ELECTORS PHOTO IDENTITY",
            "VOTER ID",
            "EPIC",
        ]
        for kw in other_id_keywords:
            if kw in text_upper:
                scores["OTHER_SUPPORTED_ID"] += 25.0
                signal_counts["OTHER_SUPPORTED_ID"] += 1
                matched_features["OTHER_SUPPORTED_ID"].append(f"Keyword: '{kw}'")

        # Low-weight layout tie-breaker hint ONLY when strong text signals already exist.
        # Never increments `signal_counts`, never overrides NON_ID_UNSUPPORTED, never verifies authenticity.
        if is_id1_ratio:
            for card_cat in ("NATIONAL_ID_AADHAAR", "TAX_IDENTITY_PAN", "DRIVING_LICENCE"):
                if signal_counts[card_cat] >= 1:
                    scores[card_cat] += 5.0
                    matched_features[card_cat].append(
                        f"Layout hint (non-decisive): ID-1-like aspect ratio {safe_ar:.2f}"
                    )

        best_category = max(scores, key=lambda k: scores[k])
        best_score = scores[best_category]
        best_signals = signal_counts[best_category]

        # Detect ambiguous multi-category competition before committing to a single type.
        qualifying = sorted(
            [
                (cat, scores[cat], signal_counts[cat])
                for cat in scores
                if scores[cat] >= 40.0 and signal_counts[cat] >= 2
            ],
            key=lambda item: item[1],
            reverse=True,
        )
        if len(qualifying) >= 2 and (qualifying[0][1] - qualifying[1][1]) <= 15.0:
            return {
                "document_type": "UNKNOWN / REQUIRES REVIEW",
                "classification_state": "AMBIGUOUS",
                "confidence": round(qualifying[0][1], 1),
                "signals_count": qualifying[0][2],
                "requires_review": True,
                "authenticity_verified": False,
                "classification_scope": "HEURISTIC_OCR_TEXT_CLASSIFICATION_NOT_AUTHENTICITY_PROOF",
                "ambiguous_candidates": [
                    {
                        "document_type": cat,
                        "classification_state": cls._state_for_doc_type(cat),
                        "score": round(sc, 1),
                        "signals_count": cnt,
                    }
                    for cat, sc, cnt in qualifying[:3]
                ],
                "reason": (
                    f"Ambiguous classification between {qualifying[0][0]} ({round(qualifying[0][1], 1)}) "
                    f"and {qualifying[1][0]} ({round(qualifying[1][1], 1)}); manual review required."
                ),
                "features_matched": [m for cat, _, _ in qualifying[:2] for m in matched_features[cat]],
            }

        # Multi-signal requirement: score >= 40 AND >= 2 independent signals (prevents single-keyword false positives).
        if best_score >= 40.0 and best_signals >= 2:
            if best_category == "PASSPORT" and not has_passport_primary:
                return {
                    "document_type": "UNKNOWN / REQUIRES REVIEW",
                    "classification_state": "UNKNOWN",
                    "confidence": 0.0,
                    "signals_count": 0,
                    "requires_review": True,
                    "authenticity_verified": False,
                    "classification_scope": "HEURISTIC_OCR_TEXT_CLASSIFICATION_NOT_AUTHENTICITY_PROOF",
                    "reason": "Generic identity terms found without explicit passport markers; manual review required.",
                    "features_matched": [],
                }
            confidence = min(100.0, best_score)
            return {
                "document_type": best_category,
                "classification_state": cls._state_for_doc_type(best_category),
                "confidence": round(confidence, 1),
                "signals_count": best_signals,
                "requires_review": False,
                "authenticity_verified": False,
                "classification_scope": "HEURISTIC_OCR_TEXT_CLASSIFICATION_NOT_AUTHENTICITY_PROOF",
                "reason": (
                    f"Classified via {best_signals} independent document-specific signals "
                    "(heuristic classification only; does not verify authenticity)."
                ),
                "features_matched": matched_features[best_category],
            }

        return {
            "document_type": "UNKNOWN / REQUIRES REVIEW",
            "classification_state": "UNKNOWN",
            "detected_category": "UNKNOWN",
            "confidence": round(best_score, 1),
            "signals_count": best_signals,
            "requires_review": True,
            "authenticity_verified": False,
            "classification_scope": "HEURISTIC_OCR_TEXT_CLASSIFICATION_NOT_AUTHENTICITY_PROOF",
            "alternative_classifications": [
                {
                    "document_type": cat,
                    "confidence": round(sc, 1),
                    "signals_count": signal_counts[cat],
                }
                for cat, sc in sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
                if sc > 0
            ][:3],
            "reason": "Insufficient distinctive multi-signal document markers detected; manual review required.",
            "features_matched": [m for sublist in matched_features.values() for m in sublist],
        }


document_classifier = DocumentClassifier()

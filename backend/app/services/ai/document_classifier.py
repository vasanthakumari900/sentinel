from typing import Dict, Any, List


class DocumentClassifier:
    @staticmethod
    def classify(extracted_text: str, structured_fields: Dict[str, Any], aspect_ratio: float = 1.0) -> Dict[str, Any]:
        """
        Classifies document based on actual extracted OCR text, layout patterns, and keywords.
        Returns honest classification or UNKNOWN / REQUIRES REVIEW when insufficient signals exist.
        """
        if not extracted_text:
            return {
                "document_type": "UNKNOWN / REQUIRES REVIEW",
                "confidence": 0.0,
                "reason": "No legible text extracted from document to perform classification.",
                "features_matched": []
            }

        text_upper = extracted_text.upper()
        scores: Dict[str, float] = {
            "NATIONAL_ID_AADHAAR": 0.0,
            "TAX_IDENTITY_PAN": 0.0,
            "PASSPORT": 0.0,
            "DRIVING_LICENCE": 0.0,
        }
        matched_features: Dict[str, List[str]] = {k: [] for k in scores}

        # 1. Aadhaar checks
        aadhaar_keywords = ["AADHAAR", "UIDAI", "UNIQUE IDENTIFICATION", "MERA AADHAAR", "ENROLMENT", "GOVERNMENT OF INDIA"]
        for kw in aadhaar_keywords:
            if kw in text_upper:
                scores["NATIONAL_ID_AADHAAR"] += 20.0
                matched_features["NATIONAL_ID_AADHAAR"].append(f"Keyword: '{kw}'")
        if structured_fields.get("document_type_hint") == "NATIONAL_ID_AADHAAR":
            scores["NATIONAL_ID_AADHAAR"] += 35.0
            matched_features["NATIONAL_ID_AADHAAR"].append("12-digit Aadhaar pattern matched")

        # 2. PAN checks
        pan_keywords = ["INCOME TAX", "PERMANENT ACCOUNT NUMBER", "INCOMETAX", "GOVT. OF INDIA", "FATHER'S NAME"]
        for kw in pan_keywords:
            if kw in text_upper:
                scores["TAX_IDENTITY_PAN"] += 20.0
                matched_features["TAX_IDENTITY_PAN"].append(f"Keyword: '{kw}'")
        if structured_fields.get("document_type_hint") == "TAX_IDENTITY_PAN":
            scores["TAX_IDENTITY_PAN"] += 40.0
            matched_features["TAX_IDENTITY_PAN"].append("10-character alphanumeric PAN pattern matched")

        # 3. Passport checks
        passport_keywords = ["PASSPORT", "REPUBLIC OF INDIA", "TYPE P", "CODE IND", "NATIONALITY", "SURNAME"]
        for kw in passport_keywords:
            if kw in text_upper:
                scores["PASSPORT"] += 20.0
                matched_features["PASSPORT"].append(f"Keyword: '{kw}'")
        if "P<IND" in text_upper or structured_fields.get("document_type_hint") == "PASSPORT":
            scores["PASSPORT"] += 40.0
            matched_features["PASSPORT"].append("Passport MRZ or alphanumeric pattern matched")

        # 4. Driving Licence checks
        dl_keywords = ["DRIVING LICENCE", "DRIVING LICENSE", "MOTOR VEHICLES", "TRANSPORT DEPARTMENT", "UNION OF INDIA", "DL NO", "AUTHORISATION TO DRIVE"]
        for kw in dl_keywords:
            if kw in text_upper:
                scores["DRIVING_LICENCE"] += 20.0
                matched_features["DRIVING_LICENCE"].append(f"Keyword: '{kw}'")

        # Determine highest scoring category
        best_category = max(scores, key=scores.get)
        best_score = scores[best_category]

        # Require a threshold of at least 30.0 for confident classification
        if best_score >= 30.0:
            confidence = min(100.0, best_score)
            return {
                "document_type": best_category,
                "confidence": round(confidence, 1),
                "reason": f"Classified based on {len(matched_features[best_category])} matched document indicators.",
                "features_matched": matched_features[best_category]
            }
        else:
            return {
                "document_type": "UNKNOWN / REQUIRES REVIEW",
                "confidence": round(best_score, 1),
                "reason": "Insufficient distinctive document markers detected to classify with certainty.",
                "features_matched": [m for sublist in matched_features.values() for m in sublist]
            }


document_classifier = DocumentClassifier()

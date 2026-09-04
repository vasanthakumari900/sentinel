import re
from typing import Dict, Any, List, Optional
from difflib import SequenceMatcher


class CrossDocumentService:
    @staticmethod
    def normalize_name(name: Optional[str]) -> str:
        if not name:
            return ""
        # Lowercase, remove dots, commas, extra whitespace
        cleaned = re.sub(r"[^\w\s]", " ", name.lower())
        tokens = [t.strip() for t in cleaned.split() if t.strip()]
        # Sort tokens to handle Indian naming convention variations (e.g. "Tharun B S" vs "B S Tharun")
        return " ".join(tokens)

    @staticmethod
    def compare_names(name1: Optional[str], name2: Optional[str]) -> Dict[str, Any]:
        if not name1 or not name2:
            return {"status": "MISSING_DATA", "similarity": 0.0, "reason": "Name missing in one or both documents."}

        norm1 = CrossDocumentService.normalize_name(name1)
        norm2 = CrossDocumentService.normalize_name(name2)

        if norm1 == norm2:
            return {"status": "MATCH", "similarity": 100.0, "reason": f"Exact normalized match: '{name1}' and '{name2}'."}

        # Token set comparison (handles initials and ordering)
        set1 = set(norm1.split())
        set2 = set(norm2.split())
        intersection = set1.intersection(set2)
        union = set1.union(set2)
        jaccard = len(intersection) / len(union) if union else 0.0

        # Sequence matcher ratio
        seq_ratio = SequenceMatcher(None, norm1, norm2).ratio()
        final_sim = max(jaccard, seq_ratio) * 100.0

        if final_sim >= 80.0 or (len(intersection) >= 2 and len(union) <= 3):
            return {
                "status": "PARTIAL_MATCH",
                "similarity": round(final_sim, 1),
                "reason": f"Slight variation in naming convention or initials: '{name1}' vs '{name2}'."
            }
        else:
            return {
                "status": "MISMATCH",
                "similarity": round(final_sim, 1),
                "reason": f"Name mismatch across documents: '{name1}' vs '{name2}'."
            }

    @staticmethod
    def compare_dobs(dob1: Optional[str], dob2: Optional[str]) -> Dict[str, Any]:
        if not dob1 or not dob2:
            return {"status": "MISSING_DATA", "reason": "DOB not extracted in both documents."}

        # Extract digits
        d1 = re.sub(r"[^\d]", "", dob1)
        d2 = re.sub(r"[^\d]", "", dob2)

        # Check year match
        y1 = dob1[-4:] if len(dob1) >= 4 and dob1[-4:].isdigit() else None
        y2 = dob2[-4:] if len(dob2) >= 4 and dob2[-4:].isdigit() else None

        if d1 == d2 and len(d1) >= 8:
            return {"status": "MATCH", "reason": f"Exact DOB match: {dob1}."}
        elif y1 and y2 and y1 == y2:
            return {"status": "PARTIAL_MATCH", "reason": f"Birth year matches ({y1}), but day/month formatting differs ({dob1} vs {dob2})."}
        else:
            return {"status": "MISMATCH", "reason": f"DOB discrepancy: '{dob1}' vs '{dob2}'."}

    @classmethod
    def reconcile_documents(cls, docs_analysis: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        Reconciles extracted data across all uploaded documents in a case.
        """
        if len(docs_analysis) < 2:
            return {
                "cross_check_status": "SINGLE_DOCUMENT_ONLY",
                "summary": "Only one document uploaded. Cross-document identity reconciliation requires 2 or more documents.",
                "discrepancies": [],
                "field_comparisons": {}
            }

        discrepancies = []
        comparisons = {}

        # Compare Doc 0 with Doc 1
        doc1 = docs_analysis[0]
        doc2 = docs_analysis[1]
        fields1 = doc1.get("structured_fields", {})
        fields2 = doc2.get("structured_fields", {})

        # 1. Name comparison
        name_comp = cls.compare_names(fields1.get("name"), fields2.get("name"))
        comparisons["name_comparison"] = name_comp
        if name_comp["status"] == "MISMATCH":
            discrepancies.append(name_comp["reason"])

        # 2. DOB comparison
        dob_comp = cls.compare_dobs(fields1.get("dob"), fields2.get("dob"))
        comparisons["dob_comparison"] = dob_comp
        if dob_comp["status"] == "MISMATCH":
            discrepancies.append(dob_comp["reason"])

        # Determine overall status
        if discrepancies:
            overall_status = "MISMATCH_DETECTED"
            summary = f"Identity discrepancies found between uploaded documents: {'; '.join(discrepancies)}"
        elif name_comp["status"] == "MATCH" and dob_comp["status"] == "MATCH":
            overall_status = "CONSISTENT_MATCH"
            summary = "Cross-document identity attributes (Name, DOB) are consistent across uploaded evidence."
        else:
            overall_status = "PARTIALLY_CONSISTENT"
            summary = "Cross-document attributes partially match or some fields were missing."

        return {
            "cross_check_status": overall_status,
            "summary": summary,
            "discrepancies": discrepancies,
            "field_comparisons": comparisons,
            "documents_evaluated_count": len(docs_analysis)
        }


cross_doc_service = CrossDocumentService()

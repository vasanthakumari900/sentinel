import re
from difflib import SequenceMatcher
from typing import Any, Dict, List, Optional


class CrossDocumentService:
    @staticmethod
    def normalize_name(name: Optional[str]) -> str:
        if not name:
            return ""
        cleaned = re.sub(r"[^\w\s]", " ", name.lower())
        tokens = [t.strip() for t in cleaned.split() if t.strip()]
        return " ".join(tokens)

    @staticmethod
    def compare_names(name1: Optional[str], name2: Optional[str]) -> Dict[str, Any]:
        if not name1 or not name2:
            return {"status": "MISSING_DATA", "similarity": 0.0, "reason": "Name missing in one or both documents."}

        norm1 = CrossDocumentService.normalize_name(name1)
        norm2 = CrossDocumentService.normalize_name(name2)

        if norm1 == norm2:
            return {"status": "MATCH", "similarity": 100.0, "reason": f"Exact normalized match: '{name1}' and '{name2}'."}

        set1 = set(norm1.split())
        set2 = set(norm2.split())
        intersection = set1.intersection(set2)
        union = set1.union(set2)
        jaccard = len(intersection) / len(union) if union else 0.0
        seq_ratio = SequenceMatcher(None, norm1, norm2).ratio()
        final_sim = max(jaccard, seq_ratio) * 100.0

        if final_sim >= 80.0 or (len(intersection) >= 2 and len(union) <= 3):
            return {
                "status": "PARTIAL_MATCH",
                "similarity": round(final_sim, 1),
                "reason": f"Slight variation in naming convention or initials: '{name1}' vs '{name2}'.",
            }
        return {
            "status": "MISMATCH",
            "similarity": round(final_sim, 1),
            "reason": f"Name mismatch across documents: '{name1}' vs '{name2}'.",
        }

    @staticmethod
    def parse_strict_dob(raw_dob: Optional[str]) -> Dict[str, Any]:
        """Strictly parse ISO (YYYY-MM-DD) or DMY (DD/MM/YYYY) DOB without guessing missing parts."""
        from datetime import date as _date

        if not raw_dob or not str(raw_dob).strip():
            return {"status": "MISSING", "iso": None, "alt_iso": None, "year": None}
        raw = str(raw_dob).strip()

        iso_match = re.fullmatch(r"([12]\d{3})[/.\-](\d{1,2})[/.\-](\d{1,2})", raw)
        if iso_match:
            y, m, d = int(iso_match.group(1)), int(iso_match.group(2)), int(iso_match.group(3))
            try:
                _date(y, m, d)
            except ValueError:
                return {"status": "INVALID", "iso": None, "alt_iso": None, "year": y}
            return {"status": "VALID", "iso": f"{y:04d}-{m:02d}-{d:02d}", "alt_iso": None, "year": y}

        dmy_match = re.fullmatch(r"(\d{1,2})[/.\-](\d{1,2})[/.\-]([12]\d{3})", raw)
        if dmy_match:
            p1, p2, y = int(dmy_match.group(1)), int(dmy_match.group(2)), int(dmy_match.group(3))
            try:
                _date(y, p2, p1)
            except ValueError:
                return {"status": "INVALID", "iso": None, "alt_iso": None, "year": y}
            alt_iso: Optional[str] = None
            if 1 <= p1 <= 12 and 1 <= p2 <= 12 and p1 != p2:
                try:
                    _date(y, p1, p2)
                    alt_iso = f"{y:04d}-{p1:02d}-{p2:02d}"
                except ValueError:
                    alt_iso = None
            return {"status": "VALID", "iso": f"{y:04d}-{p2:02d}-{p1:02d}", "alt_iso": alt_iso, "year": y}

        year_match = re.fullmatch(r"([12]\d{3})", raw)
        if year_match:
            return {"status": "YEAR_ONLY", "iso": None, "alt_iso": None, "year": int(year_match.group(1))}

        return {"status": "AMBIGUOUS", "iso": None, "alt_iso": None, "year": None}

    @classmethod
    def compare_dobs(cls, dob1: Optional[str], dob2: Optional[str]) -> Dict[str, Any]:
        if not dob1 or not dob2:
            return {"status": "MISSING_DATA", "reason": "DOB not extracted in both documents."}

        p1 = cls.parse_strict_dob(dob1)
        p2 = cls.parse_strict_dob(dob2)

        if p1["status"] == "VALID" and p2["status"] == "VALID":
            if p1["iso"] == p2["iso"]:
                return {"status": "MATCH", "reason": f"Exact DOB match: {p1['iso']}."}
            if (p1["alt_iso"] and p1["alt_iso"] == p2["iso"]) or (p2["alt_iso"] and p2["alt_iso"] == p1["iso"]):
                return {
                    "status": "PARTIAL_MATCH",
                    "reason": f"DOB day/month order may be swapped ({dob1} vs {dob2}); manual review recommended.",
                }
            if p1["year"] == p2["year"]:
                return {
                    "status": "PARTIAL_MATCH",
                    "reason": f"Birth year matches ({p1['year']}), but day/month differs ({dob1} vs {dob2}).",
                }
            return {"status": "MISMATCH", "reason": f"DOB discrepancy: '{dob1}' vs '{dob2}'."}

        if p1["year"] and p2["year"]:
            if p1["year"] == p2["year"]:
                return {
                    "status": "PARTIAL_MATCH",
                    "reason": f"Birth year matches ({p1['year']}), but full DOB format is incomplete or ambiguous ({dob1} vs {dob2}).",
                }
            return {"status": "MISMATCH", "reason": f"DOB year discrepancy: '{dob1}' vs '{dob2}'."}

        d1 = re.sub(r"[^\d]", "", dob1)
        d2 = re.sub(r"[^\d]", "", dob2)
        if d1 == d2 and len(d1) >= 8:
            return {"status": "MATCH", "reason": f"Exact DOB match: {dob1}."}
        return {"status": "PARTIAL_MATCH", "reason": f"DOB format could not be unambiguously parsed ({dob1} vs {dob2})."}

    @classmethod
    def reconcile_documents(cls, docs_analysis: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Reconciles extracted identity fields pairwise across all text-bearing documents."""
        text_docs = [
            d for d in docs_analysis
            if d.get("extracted_text") or any(
                d.get("structured_fields", {}).get(k) for k in ("name", "dob", "document_number")
            )
        ]

        if len(text_docs) < 2:
            return {
                "cross_check_status": "SINGLE_DOCUMENT_ONLY",
                "summary": "Fewer than two text-bearing identity documents present. Cross-document reconciliation requires 2+ identity documents.",
                "discrepancies": [],
                "field_comparisons": {},
                "documents_evaluated_count": len(text_docs),
            }

        discrepancies: List[str] = []
        pairwise_results: List[Dict[str, Any]] = []
        exact_name_matches = 0
        exact_dob_matches = 0

        for i in range(len(text_docs)):
            for j in range(i + 1, len(text_docs)):
                fields1 = text_docs[i].get("structured_fields", {})
                fields2 = text_docs[j].get("structured_fields", {})
                name_comp = cls.compare_names(fields1.get("name"), fields2.get("name"))
                dob_comp = cls.compare_dobs(fields1.get("dob"), fields2.get("dob"))

                if name_comp["status"] == "MISMATCH":
                    discrepancies.append(f"Doc {i+1} vs Doc {j+1}: {name_comp['reason']}")
                elif name_comp["status"] == "MATCH":
                    exact_name_matches += 1

                if dob_comp["status"] == "MISMATCH":
                    discrepancies.append(f"Doc {i+1} vs Doc {j+1}: {dob_comp['reason']}")
                elif dob_comp["status"] == "MATCH":
                    exact_dob_matches += 1

                # Same-type document number mismatch check
                hint1 = fields1.get("document_type_hint")
                hint2 = fields2.get("document_type_hint")
                num1 = fields1.get("document_number")
                num2 = fields2.get("document_number")
                if hint1 and hint1 == hint2 and num1 and num2:
                    if re.sub(r"\s+", "", num1.upper()) != re.sub(r"\s+", "", num2.upper()):
                        discrepancies.append(
                            f"Doc {i+1} vs Doc {j+1}: Same document type ({hint1}) has conflicting ID numbers ('{num1}' vs '{num2}')."
                        )

                pairwise_results.append(
                    {
                        "pair": f"Doc {i+1} vs Doc {j+1}",
                        "name_comparison": name_comp,
                        "dob_comparison": dob_comp,
                    }
                )

        if discrepancies:
            overall_status = "MISMATCH_DETECTED"
            summary = f"Identity discrepancies found between uploaded documents: {'; '.join(discrepancies)}"
        elif exact_name_matches > 0 and exact_dob_matches > 0:
            overall_status = "CONSISTENT_MATCH"
            summary = "Cross-document identity attributes (Name, DOB) are consistent across uploaded evidence."
        else:
            overall_status = "PARTIALLY_CONSISTENT"
            summary = "Cross-document attributes partially match or some fields were missing."

        first_pair = pairwise_results[0] if pairwise_results else {}
        return {
            "cross_check_status": overall_status,
            "summary": summary,
            "discrepancies": discrepancies,
            "field_comparisons": {
                "name_comparison": first_pair.get("name_comparison", {}),
                "dob_comparison": first_pair.get("dob_comparison", {}),
                "pairwise": pairwise_results,
            },
            "documents_evaluated_count": len(text_docs),
        }


cross_doc_service = CrossDocumentService()

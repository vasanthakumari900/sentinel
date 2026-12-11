import re
from typing import Any, Dict, List, Optional, Tuple


class MRZService:
    WEIGHTS = [7, 3, 1]

    @staticmethod
    def _char_to_val(c: str) -> int:
        if c.isdigit():
            return int(c)
        if c.isalpha():
            return ord(c.upper()) - ord("A") + 10
        return 0

    @classmethod
    def compute_check_digit(cls, text: str) -> int:
        total = 0
        for i, ch in enumerate(text):
            total += cls._char_to_val(ch) * cls.WEIGHTS[i % 3]
        return total % 10

    @staticmethod
    def _normalize_doc_number(value: Optional[str]) -> str:
        """Normalizes document identifiers cleanly without substring matching or digit reconstruction."""
        if value is None:
            return ""
        return re.sub(r"[\s<-]+", "", str(value)).upper()

    @classmethod
    def find_and_parse_mrz(cls, full_text: str, ocr_fields: Optional[Dict[str, Any]]) -> Dict[str, Any]:
        """
        Locates and parses ICAO Doc 9303 MRZ lines (TD3 2x44, TD2 2x36, TD1 3x30).

        Note: ICAO check-digit verification uses weighted modulo-10 arithmetic (7, 3, 1),
        which validates syntactic/transcription integrity only and is non-cryptographic.
        """
        safe_ocr = ocr_fields if isinstance(ocr_fields, dict) else {}
        lines = [
            line.strip().replace(" ", "").upper()
            for line in (full_text or "").split("\n")
            if len(line.strip().replace(" ", "")) >= 28
        ]

        mrz_lines: List[str] = [line for line in lines if "<" in line and 28 <= len(line) <= 46]

        if len(mrz_lines) < 2:
            return {
                "mrz_detected": False,
                "mrz_format": None,
                "structure_valid": False,
                "mrz_raw_lines": [],
                "checksum_valid": None,
                "ocr_consistency_status": "NOT_PRESENT",
                "document_authenticity_verified": False,
                "verification_scope": "CHECK_DIGIT_SYNTAX_ONLY_NON_CRYPTOGRAPHIC",
                "parsed_fields": {},
                "discrepancies_with_ocr": [],
                "notes": "No MRZ lines conforming to ICAO Doc 9303 standards detected in document.",
            }

        # TD1: 3 lines x 30 chars
        if len(mrz_lines) >= 3:
            t1, t2, t3 = mrz_lines[-3], mrz_lines[-2], mrz_lines[-1]
            if 28 <= len(t1) <= 32 and 28 <= len(t2) <= 32 and 28 <= len(t3) <= 32:
                return cls._parse_td1(t1[:30].ljust(30, "<"), t2[:30].ljust(30, "<"), t3[:30].ljust(30, "<"), safe_ocr)

        l1, l2 = mrz_lines[-2], mrz_lines[-1]
        # TD3: 2 lines x 44 chars
        if len(l1) >= 42 and len(l2) >= 42:
            return cls._parse_td3(l1[:44].ljust(44, "<"), l2[:44].ljust(44, "<"), safe_ocr)

        # TD2: 2 lines x 36 chars
        if 34 <= len(l1) <= 38 and 34 <= len(l2) <= 38:
            return cls._parse_td2(l1[:36].ljust(36, "<"), l2[:36].ljust(36, "<"), safe_ocr)

        return {
            "mrz_detected": True,
            "mrz_format": "UNKNOWN_MRZ",
            "structure_valid": False,
            "mrz_raw_lines": mrz_lines[:3],
            "checksum_valid": False,
            "ocr_consistency_status": "INCONCLUSIVE",
            "document_authenticity_verified": False,
            "verification_scope": "CHECK_DIGIT_SYNTAX_ONLY_NON_CRYPTOGRAPHIC",
            "parsed_fields": {},
            "discrepancies_with_ocr": [],
            "notes": "Candidate MRZ detected, but line formats deviated from standard TD1/TD2/TD3 specifications.",
        }

    @classmethod
    def _reconcile_doc_num(cls, doc_num: str, ocr_fields: Dict[str, Any]) -> Tuple[List[str], str]:
        """Performs strict normalized full document-number reconciliation against OCR fields."""
        norm_mrz = cls._normalize_doc_number(doc_num)
        norm_ocr = cls._normalize_doc_number(ocr_fields.get("document_number"))
        if not norm_mrz or not norm_ocr:
            return [], "INCONCLUSIVE"
        if norm_mrz == norm_ocr:
            return [], "CONSISTENT"
        return [
            "Document number contradiction between MRZ field and extracted OCR identifier."
        ], "MISMATCH"

    @classmethod
    def _parse_td1(cls, line1: str, line2: str, line3: str, ocr_fields: Dict[str, Any]) -> Dict[str, Any]:
        """Parses ICAO 9303 TD1 format (3 lines x 30 characters, national IDs)."""
        try:
            doc_code = line1[0:2]
            issuing_state = line1[2:5].replace("<", "")
            doc_num_raw = line1[5:14]
            doc_num = doc_num_raw.replace("<", "")
            doc_valid = line1[14] == str(cls.compute_check_digit(doc_num_raw))

            dob = line2[0:6]
            dob_valid = line2[6] == str(cls.compute_check_digit(dob))
            gender = line2[7]
            expiry = line2[8:14]
            exp_valid = line2[14] == str(cls.compute_check_digit(expiry))
            nationality = line2[15:18].replace("<", "")

            name_part = line3.split("<<")
            surname = name_part[0].replace("<", " ").strip() if name_part else ""
            given_names = name_part[1].replace("<", " ").strip() if len(name_part) > 1 else ""
            full_name = f"{given_names} {surname}".strip()

            all_valid = doc_valid and dob_valid and exp_valid
            discrepancies, ocr_consistency_status = cls._reconcile_doc_num(doc_num, ocr_fields)
            return {
                "mrz_detected": True,
                "mrz_format": "ICAO_9303_TD1_ID",
                "structure_valid": True,
                "mrz_raw_lines": [line1, line2, line3],
                "checksum_valid": all_valid,
                "ocr_consistency_status": ocr_consistency_status,
                "document_authenticity_verified": False,
                "verification_scope": "CHECK_DIGIT_SYNTAX_ONLY_NON_CRYPTOGRAPHIC",
                "checksum_details": {"doc_number_valid": doc_valid, "dob_valid": dob_valid, "expiry_valid": exp_valid},
                "parsed_fields": {
                    "document_code": doc_code,
                    "issuing_state": issuing_state,
                    "name": full_name,
                    "document_number": doc_num,
                    "nationality": nationality,
                    "dob_raw": dob,
                    "gender": "MALE" if gender == "M" else ("FEMALE" if gender == "F" else gender),
                    "expiry_raw": expiry,
                },
                "discrepancies_with_ocr": discrepancies,
                "notes": (
                    "ICAO Doc 9303 check-digit validation passed (non-cryptographic); "
                    "this syntactic check does not establish document authenticity or Passive Authentication."
                    if all_valid
                    else "TD1 MRZ check-digit mismatch detected."
                ),
            }
        except Exception as exc:
            return {
                "mrz_detected": True,
                "mrz_format": "ICAO_9303_TD1_ID",
                "structure_valid": False,
                "mrz_raw_lines": [line1, line2, line3],
                "checksum_valid": False,
                "ocr_consistency_status": "INCONCLUSIVE",
                "document_authenticity_verified": False,
                "verification_scope": "CHECK_DIGIT_SYNTAX_ONLY_NON_CRYPTOGRAPHIC",
                "parsed_fields": {},
                "discrepancies_with_ocr": [],
                "notes": f"Error parsing TD1 MRZ structure: {type(exc).__name__}",
            }

    @classmethod
    def _parse_td2(cls, line1: str, line2: str, ocr_fields: Dict[str, Any]) -> Dict[str, Any]:
        """Parses ICAO 9303 TD2 format (2 lines x 36 characters)."""
        try:
            doc_code = line1[0:2]
            issuing_state = line1[2:5].replace("<", "")
            name_part = line1[5:].split("<<")
            surname = name_part[0].replace("<", " ").strip() if name_part else ""
            given_names = name_part[1].replace("<", " ").strip() if len(name_part) > 1 else ""
            full_name = f"{given_names} {surname}".strip()

            doc_num_raw = line2[0:9]
            doc_num = doc_num_raw.replace("<", "")
            doc_valid = line2[9] == str(cls.compute_check_digit(doc_num_raw))
            nationality = line2[10:13].replace("<", "")
            dob = line2[13:19]
            dob_valid = line2[19] == str(cls.compute_check_digit(dob))
            gender = line2[20]
            expiry = line2[21:27]
            exp_valid = line2[27] == str(cls.compute_check_digit(expiry))

            all_valid = doc_valid and dob_valid and exp_valid
            discrepancies, ocr_consistency_status = cls._reconcile_doc_num(doc_num, ocr_fields)
            return {
                "mrz_detected": True,
                "mrz_format": "ICAO_9303_TD2",
                "structure_valid": True,
                "mrz_raw_lines": [line1, line2],
                "checksum_valid": all_valid,
                "ocr_consistency_status": ocr_consistency_status,
                "document_authenticity_verified": False,
                "verification_scope": "CHECK_DIGIT_SYNTAX_ONLY_NON_CRYPTOGRAPHIC",
                "checksum_details": {"doc_number_valid": doc_valid, "dob_valid": dob_valid, "expiry_valid": exp_valid},
                "parsed_fields": {
                    "document_code": doc_code,
                    "issuing_state": issuing_state,
                    "name": full_name,
                    "document_number": doc_num,
                    "nationality": nationality,
                    "dob_raw": dob,
                    "gender": "MALE" if gender == "M" else ("FEMALE" if gender == "F" else gender),
                    "expiry_raw": expiry,
                },
                "discrepancies_with_ocr": discrepancies,
                "notes": (
                    "ICAO Doc 9303 check-digit validation passed (non-cryptographic); "
                    "this syntactic check does not establish document authenticity or Passive Authentication."
                    if all_valid
                    else "TD2 MRZ check-digit mismatch detected."
                ),
            }
        except Exception as exc:
            return {
                "mrz_detected": True,
                "mrz_format": "ICAO_9303_TD2",
                "structure_valid": False,
                "mrz_raw_lines": [line1, line2],
                "checksum_valid": False,
                "ocr_consistency_status": "INCONCLUSIVE",
                "document_authenticity_verified": False,
                "verification_scope": "CHECK_DIGIT_SYNTAX_ONLY_NON_CRYPTOGRAPHIC",
                "parsed_fields": {},
                "discrepancies_with_ocr": [],
                "notes": f"Error parsing TD2 MRZ structure: {type(exc).__name__}",
            }

    @classmethod
    def _parse_td3(cls, line1: str, line2: str, ocr_fields: Dict[str, Any]) -> Dict[str, Any]:
        """Parses standard TD3 passport format (2 lines x 44 characters)."""
        try:
            doc_code = line1[0:2]
            issuing_state = line1[2:5].replace("<", "")
            name_part = line1[5:].split("<<")
            surname = name_part[0].replace("<", " ").strip() if name_part else ""
            given_names = name_part[1].replace("<", " ").strip() if len(name_part) > 1 else ""
            full_name = f"{given_names} {surname}".strip()

            passport_num = line2[0:9].replace("<", "")
            pass_valid = line2[9] == str(cls.compute_check_digit(line2[0:9]))
            nationality = line2[10:13].replace("<", "")
            dob = line2[13:19]
            dob_valid = line2[19] == str(cls.compute_check_digit(dob))
            gender = line2[20]
            expiry = line2[21:27]
            exp_valid = line2[27] == str(cls.compute_check_digit(expiry))

            all_valid = pass_valid and dob_valid and exp_valid
            discrepancies, ocr_consistency_status = cls._reconcile_doc_num(passport_num, ocr_fields)
            return {
                "mrz_detected": True,
                "mrz_format": "ICAO_9303_TD3_PASSPORT",
                "structure_valid": True,
                "mrz_raw_lines": [line1, line2],
                "checksum_valid": all_valid,
                "ocr_consistency_status": ocr_consistency_status,
                "document_authenticity_verified": False,
                "verification_scope": "CHECK_DIGIT_SYNTAX_ONLY_NON_CRYPTOGRAPHIC",
                "checksum_details": {
                    "passport_number_valid": pass_valid,
                    "dob_valid": dob_valid,
                    "expiry_valid": exp_valid,
                },
                "parsed_fields": {
                    "document_code": doc_code,
                    "issuing_state": issuing_state,
                    "name": full_name,
                    "passport_number": passport_num,
                    "nationality": nationality,
                    "dob_raw": dob,
                    "gender": "MALE" if gender == "M" else ("FEMALE" if gender == "F" else gender),
                    "expiry_raw": expiry,
                },
                "discrepancies_with_ocr": discrepancies,
                "notes": (
                    "ICAO Doc 9303 check-digit validation passed (non-cryptographic); "
                    "this syntactic check does not establish document authenticity or Passive Authentication."
                    if all_valid
                    else "TD3 MRZ check-digit mismatch detected; potential tampering with document number or dates."
                ),
            }
        except Exception as exc:
            return {
                "mrz_detected": True,
                "mrz_format": "ICAO_9303_TD3_PASSPORT",
                "structure_valid": False,
                "mrz_raw_lines": [line1, line2],
                "checksum_valid": False,
                "ocr_consistency_status": "INCONCLUSIVE",
                "document_authenticity_verified": False,
                "verification_scope": "CHECK_DIGIT_SYNTAX_ONLY_NON_CRYPTOGRAPHIC",
                "parsed_fields": {},
                "discrepancies_with_ocr": [],
                "notes": f"Error parsing TD3 MRZ structure: {type(exc).__name__}",
            }


mrz_service = MRZService()

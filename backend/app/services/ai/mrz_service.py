from datetime import date
from difflib import SequenceMatcher
import re
from typing import Any, Dict, List, Optional, Tuple
from app.services.security.pii_redactor import sanitize_audit_text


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

    @staticmethod
    def _evaluate_expiry_status(expiry_raw: str) -> Dict[str, Any]:
        """Evaluates MRZ YYMMDD expiry date against today without guessing invalid dates."""
        if not expiry_raw or not re.fullmatch(r"\d{6}", expiry_raw):
            return {"expiry_date_iso": None, "is_expired": None, "expiry_status": "INVALID_DATE"}
        yy, mm, dd = int(expiry_raw[0:2]), int(expiry_raw[2:4]), int(expiry_raw[4:6])
        year = 2000 + yy if yy <= 79 else 1900 + yy
        try:
            exp_date = date(year, mm, dd)
        except ValueError:
            return {"expiry_date_iso": None, "is_expired": None, "expiry_status": "INVALID_DATE"}
        today = date.today()
        is_exp = exp_date < today
        return {
            "expiry_date_iso": exp_date.isoformat(),
            "is_expired": is_exp,
            "expiry_status": "EXPIRED" if is_exp else "VALID_DATE",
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

    @staticmethod
    def _is_valid_mrz_yymmdd(mrz_dob: str) -> bool:
        """Validates 6-digit YYMMDD date structure and calendar day bounds."""
        if not mrz_dob or not re.fullmatch(r"\d{6}", mrz_dob):
            return False
        yy, mm, dd = int(mrz_dob[0:2]), int(mrz_dob[2:4]), int(mrz_dob[4:6])
        for century in (1900, 2000):
            try:
                date(century + yy, mm, dd)
                return True
            except ValueError:
                continue
        return False

    @staticmethod
    def _parse_ocr_dob(dob_value: Any) -> Dict[str, Any]:
        """
        Strictly parses supported OCR DOB formats without guessing missing components.
        Supported unambiguous/day-first formats:
        - YYYY-MM-DD / YYYY/MM/DD / YYYY.MM.DD
        - DD/MM/YYYY / DD-MM-YYYY / DD.MM.YYYY
        """
        if dob_value is None:
            return {"status": "MISSING", "primary": None, "swapped_alt": None}
        raw = str(dob_value).strip()
        if not raw:
            return {"status": "MISSING", "primary": None, "swapped_alt": None}

        iso_match = re.fullmatch(r"([12]\d{3})[/.\-](\d{1,2})[/.\-](\d{1,2})", raw)
        if iso_match:
            y, m, d = int(iso_match.group(1)), int(iso_match.group(2)), int(iso_match.group(3))
            try:
                date(y, m, d)
            except ValueError:
                return {"status": "INVALID", "primary": None, "swapped_alt": None}
            return {
                "status": "VALID",
                "primary": f"{y % 100:02d}{m:02d}{d:02d}",
                "swapped_alt": None,
            }

        dmy_match = re.fullmatch(r"(\d{1,2})[/.\-](\d{1,2})[/.\-]([12]\d{3})", raw)
        if dmy_match:
            p1, p2, y = int(dmy_match.group(1)), int(dmy_match.group(2)), int(dmy_match.group(3))
            try:
                date(y, p2, p1)
            except ValueError:
                # Explicitly reject MM/DD/YYYY (e.g., 08/15/1995) and invalid calendar dates
                return {"status": "INVALID", "primary": None, "swapped_alt": None}

            swapped_alt: Optional[str] = None
            if 1 <= p1 <= 12 and 1 <= p2 <= 12 and p1 != p2:
                try:
                    date(y, p1, p2)
                    swapped_alt = f"{y % 100:02d}{p1:02d}{p2:02d}"
                except ValueError:
                    swapped_alt = None

            return {
                "status": "VALID",
                "primary": f"{y % 100:02d}{p2:02d}{p1:02d}",
                "swapped_alt": swapped_alt,
            }

        # Partial years, month-year strings, delimiterless digits, etc. -> INCONCLUSIVE
        return {"status": "AMBIGUOUS", "primary": None, "swapped_alt": None}

    @classmethod
    def _reconcile_dob(cls, mrz_dob: str, ocr_fields: Dict[str, Any]) -> str:
        """Compares MRZ YYMMDD DOB with strictly validated OCR DOB."""
        raw_ocr_dob = ocr_fields.get("dob")
        parsed = cls._parse_ocr_dob(raw_ocr_dob)
        if parsed["status"] == "MISSING":
            return "MISSING"
        if parsed["status"] in ("INVALID", "AMBIGUOUS"):
            return "INCONCLUSIVE"
        if not cls._is_valid_mrz_yymmdd(mrz_dob):
            return "INCONCLUSIVE"

        if parsed["primary"] == mrz_dob:
            return "MATCH"
        if parsed["swapped_alt"] and parsed["swapped_alt"] == mrz_dob:
            # Ambiguous DD/MM vs MM/DD slash date matching swapped ordering -> INCONCLUSIVE
            return "INCONCLUSIVE"
        return "MISMATCH"

    @staticmethod
    def _tokenize_name(value: Optional[str]) -> List[str]:
        if not value:
            return []
        cleaned = re.sub(r"[^A-Z\s]", " ", str(value).upper())
        return [tok for tok in cleaned.split() if tok]

    @classmethod
    def _reconcile_name(
        cls,
        mrz_surname: str,
        mrz_given: str,
        ocr_fields: Dict[str, Any],
        mrz_name_truncated: bool = False,
    ) -> str:
        """
        Compares MRZ name against OCR holder name handling token reordering, initials,
        and MRZ field-width truncation without accepting single-token overlap.
        """
        raw_ocr_name = ocr_fields.get("name")
        if raw_ocr_name is None or not str(raw_ocr_name).strip():
            return "MISSING"

        ocr_tokens = cls._tokenize_name(raw_ocr_name)
        mrz_surname_tokens = cls._tokenize_name(mrz_surname)
        mrz_given_tokens = cls._tokenize_name(mrz_given)
        mrz_tokens = mrz_given_tokens + mrz_surname_tokens

        if not ocr_tokens or not mrz_tokens:
            return "INCONCLUSIVE"

        ocr_multi = [t for t in ocr_tokens if len(t) >= 2]
        mrz_multi = [t for t in mrz_tokens if len(t) >= 2]

        # Track multiset-like alignment of multi-character tokens (supports reordered tokens & surname confirmation)
        surname_aligned = False
        ocr_remaining = list(ocr_tokens)
        mrz_remaining: List[str] = []
        aligned_full_count = 0

        for idx_tok, tok in enumerate(mrz_tokens):
            is_surname = idx_tok >= len(mrz_given_tokens)
            if len(tok) >= 2 and tok in ocr_remaining:
                ocr_remaining.remove(tok)
                aligned_full_count += 1
                if is_surname:
                    surname_aligned = True
            else:
                mrz_remaining.append(tok)

        # Support MRZ trailing truncation on final given or surname token (>=4 chars prefix match)
        trunc_candidates = set()
        if mrz_name_truncated and mrz_tokens:
            if mrz_given_tokens and len(mrz_given_tokens[-1]) >= 4:
                trunc_candidates.add(mrz_given_tokens[-1])
            if mrz_surname_tokens and len(mrz_surname_tokens[-1]) >= 4:
                trunc_candidates.add(mrz_surname_tokens[-1])

        for cand in list(mrz_remaining):
            if cand in trunc_candidates or (len(cand) >= 5 and mrz_remaining and cand == mrz_remaining[-1]):
                matched_ocr = next(
                    (o for o in ocr_remaining if len(o) > len(cand) and o.startswith(cand)),
                    None,
                )
                if matched_ocr:
                    mrz_remaining.remove(cand)
                    ocr_remaining.remove(matched_ocr)
                    aligned_full_count += 1
                    if cand in mrz_surname_tokens:
                        surname_aligned = True

        # Match remaining single-letter initials against leftover full tokens
        matched_initials = 0
        conflicting_initials = 0
        leftover_mrz_after_init: List[str] = []
        for tok in mrz_remaining:
            if len(tok) == 1:
                init_hit = next((o for o in ocr_remaining if len(o) >= 2 and o.startswith(tok)), None)
                if init_hit:
                    ocr_remaining.remove(init_hit)
                    matched_initials += 1
                else:
                    conflicting_initials += 1
                    leftover_mrz_after_init.append(tok)
            else:
                leftover_mrz_after_init.append(tok)

        leftover_ocr_multi = [t for t in ocr_remaining if len(t) >= 2]
        leftover_ocr_single = [t for t in ocr_remaining if len(t) == 1]
        final_leftover_ocr: List[str] = list(leftover_ocr_multi)
        final_leftover_mrz = [t for t in leftover_mrz_after_init if len(t) >= 2]

        for init_tok in leftover_ocr_single:
            init_hit = next((m for m in final_leftover_mrz if m.startswith(init_tok)), None)
            if init_hit:
                final_leftover_mrz.remove(init_hit)
                matched_initials += 1
            else:
                conflicting_initials += 1
                final_leftover_ocr.append(init_tok)

        # Evaluate overall name verdict strictly
        if conflicting_initials > 0 and aligned_full_count <= 1 and not final_leftover_mrz and not final_leftover_ocr:
            return "MISMATCH"
        if conflicting_initials > 0 and final_leftover_mrz:
            return "MISMATCH"

        # Single overlapping token (or 1 full token + only initial) must NEVER be accepted as MATCH
        if len(ocr_tokens) < 2 or len(mrz_tokens) < 2 or aligned_full_count < 2:
            if aligned_full_count == 0 and matched_initials == 0:
                if not ocr_multi or not mrz_multi:
                    return "INCONCLUSIVE"
                sim = SequenceMatcher(None, " ".join(sorted(ocr_multi)), " ".join(sorted(mrz_multi))).ratio()
                return "INCONCLUSIVE" if sim >= 0.72 else "MISMATCH"
            if (final_leftover_ocr and final_leftover_mrz) or conflicting_initials > 0:
                # E.g. "JOHN DOE" vs "JOHN SMITH" (1 shared given name, conflicting surnames)
                sim = SequenceMatcher(
                    None,
                    " ".join(sorted(final_leftover_ocr or ocr_multi)),
                    " ".join(sorted(final_leftover_mrz or mrz_multi)),
                ).ratio()
                return "INCONCLUSIVE" if sim >= 0.72 else "MISMATCH"
            # Partial 1-token overlap or single-surname + initial without contradiction -> ambiguous
            return "INCONCLUSIVE"

        # Require surname confirmation when MRZ provides a multi-character surname
        if any(len(t) >= 2 for t in mrz_surname_tokens) and not surname_aligned:
            if final_leftover_ocr and final_leftover_mrz:
                sim = SequenceMatcher(
                    None,
                    " ".join(sorted(final_leftover_ocr)),
                    " ".join(sorted(final_leftover_mrz)),
                ).ratio()
                return "INCONCLUSIVE" if sim >= 0.72 else "MISMATCH"
            return "INCONCLUSIVE"

        # At least 2 full tokens aligned including surname
        if not final_leftover_ocr and not final_leftover_mrz and conflicting_initials == 0:
            return "MATCH"

        # Extra unaligned tokens only on one side (e.g., middle name omitted on ID card) with >=2 aligned full tokens
        if (not final_leftover_ocr or not final_leftover_mrz) and conflicting_initials == 0:
            return "MATCH"

        # Both sides have distinct unaligned tokens -> compare similarity for OCR noise vs contradiction
        sim = SequenceMatcher(
            None,
            " ".join(sorted(final_leftover_ocr)),
            " ".join(sorted(final_leftover_mrz)),
        ).ratio()
        return "INCONCLUSIVE" if sim >= 0.72 else "MISMATCH"

    @classmethod
    def _reconcile_with_ocr(
        cls,
        doc_num: str,
        mrz_surname: str,
        mrz_given: str,
        mrz_dob_yymmdd: str,
        ocr_fields: Dict[str, Any],
        mrz_name_truncated: bool = False,
    ) -> Tuple[List[str], str, Dict[str, str]]:
        """Reconciles MRZ document number, DOB, and holder name against OCR fields with strict PII privacy."""
        doc_disc, doc_consistency = cls._reconcile_doc_num(doc_num, ocr_fields)
        doc_status = "MATCH" if doc_consistency == "CONSISTENT" else ("MISMATCH" if doc_consistency == "MISMATCH" else "INCONCLUSIVE")
        dob_status = cls._reconcile_dob(mrz_dob_yymmdd, ocr_fields)
        name_status = cls._reconcile_name(
            mrz_surname, mrz_given, ocr_fields, mrz_name_truncated=mrz_name_truncated
        )

        discrepancies: List[str] = list(doc_disc)
        if dob_status == "MISMATCH":
            discrepancies.append("Date of birth contradiction between MRZ field and extracted OCR record.")
        if name_status == "MISMATCH":
            discrepancies.append("Holder name contradiction between MRZ field and extracted OCR record.")

        field_comparisons = {
            "document_number": doc_status,
            "dob": dob_status,
            "name": name_status,
        }

        if discrepancies:
            return [sanitize_audit_text(d, max_len=240) or d for d in discrepancies], "MISMATCH", field_comparisons

        # Extracted-but-ambiguous name/DOB keeps overall reconciliation INCONCLUSIVE
        if dob_status == "INCONCLUSIVE" or name_status == "INCONCLUSIVE":
            return [], "INCONCLUSIVE", field_comparisons

        if doc_status == "MATCH":
            return [], "CONSISTENT", field_comparisons

        return [], "INCONCLUSIVE", field_comparisons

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
            expiry_meta = cls._evaluate_expiry_status(expiry)
            name_truncated = len(line3.rstrip("<")) >= 28
            discrepancies, ocr_consistency_status, field_comparisons = cls._reconcile_with_ocr(
                doc_num,
                surname,
                given_names,
                dob,
                ocr_fields,
                mrz_name_truncated=name_truncated,
            )
            return {
                "mrz_detected": True,
                "mrz_format": "ICAO_9303_TD1_ID",
                "structure_valid": True,
                "mrz_raw_lines": [line1, line2, line3],
                "checksum_valid": all_valid,
                "ocr_consistency_status": ocr_consistency_status,
                "field_comparisons": field_comparisons,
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
                    **expiry_meta,
                },
                "expiry_status": expiry_meta["expiry_status"],
                "discrepancies_with_ocr": discrepancies,
                "notes": (
                    (
                        "ICAO Doc 9303 check-digit validation passed (non-cryptographic); "
                        "this syntactic check does not establish document authenticity or Passive Authentication."
                        + (" Document expiry date has passed." if expiry_meta["is_expired"] is True else "")
                    )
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
            expiry_meta = cls._evaluate_expiry_status(expiry)
            name_truncated = len(line1[5:].rstrip("<")) >= 29
            discrepancies, ocr_consistency_status, field_comparisons = cls._reconcile_with_ocr(
                doc_num,
                surname,
                given_names,
                dob,
                ocr_fields,
                mrz_name_truncated=name_truncated,
            )
            return {
                "mrz_detected": True,
                "mrz_format": "ICAO_9303_TD2",
                "structure_valid": True,
                "mrz_raw_lines": [line1, line2],
                "checksum_valid": all_valid,
                "ocr_consistency_status": ocr_consistency_status,
                "field_comparisons": field_comparisons,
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
                    **expiry_meta,
                },
                "expiry_status": expiry_meta["expiry_status"],
                "discrepancies_with_ocr": discrepancies,
                "notes": (
                    (
                        "ICAO Doc 9303 check-digit validation passed (non-cryptographic); "
                        "this syntactic check does not establish document authenticity or Passive Authentication."
                        + (" Document expiry date has passed." if expiry_meta["is_expired"] is True else "")
                    )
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
            expiry_meta = cls._evaluate_expiry_status(expiry)
            name_truncated = len(line1[5:].rstrip("<")) >= 37
            discrepancies, ocr_consistency_status, field_comparisons = cls._reconcile_with_ocr(
                passport_num,
                surname,
                given_names,
                dob,
                ocr_fields,
                mrz_name_truncated=name_truncated,
            )
            return {
                "mrz_detected": True,
                "mrz_format": "ICAO_9303_TD3_PASSPORT",
                "structure_valid": True,
                "mrz_raw_lines": [line1, line2],
                "checksum_valid": all_valid,
                "ocr_consistency_status": ocr_consistency_status,
                "field_comparisons": field_comparisons,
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
                    **expiry_meta,
                },
                "expiry_status": expiry_meta["expiry_status"],
                "discrepancies_with_ocr": discrepancies,
                "notes": (
                    (
                        "ICAO Doc 9303 check-digit validation passed (non-cryptographic); "
                        "this syntactic check does not establish document authenticity or Passive Authentication."
                        + (" Document expiry date has passed." if expiry_meta["is_expired"] is True else "")
                    )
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

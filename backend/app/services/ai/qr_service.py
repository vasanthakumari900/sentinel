import logging
import re
import xml.etree.ElementTree as ET
from typing import Any, Dict, List
import cv2
import numpy as np

logger = logging.getLogger("sentinel.qr")


class QRBarcodeService:
    def __init__(self):
        self.qr_detector = cv2.QRCodeDetector()
        try:
            self.barcode_detector = cv2.barcode.BarcodeDetector()
        except Exception:
            self.barcode_detector = None

    def _try_decode_qr(self, image_bgr: np.ndarray) -> str:
        gray = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY) if len(image_bgr.shape) == 3 else image_bgr
        clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(gray)
        candidates = [
            image_bgr,
            gray,
            clahe,
            cv2.resize(gray, None, fx=2.0, fy=2.0, interpolation=cv2.INTER_CUBIC),
        ]
        for candidate in candidates:
            try:
                val, _, _ = self.qr_detector.detectAndDecode(candidate)
                if val and val.strip():
                    return val.strip()
            except Exception as exc:
                logger.debug("QR decode pass error: %s", exc)
        return ""

    @staticmethod
    def _parse_aadhaar_xml(decoded_text: str) -> Dict[str, str]:
        parsed: Dict[str, str] = {}
        if "<PrintLetterBarcodeData" in decoded_text:
            try:
                root = ET.fromstring(decoded_text)
                for attr in ("uid", "name", "dob", "yob", "gender"):
                    val = root.attrib.get(attr)
                    if val:
                        parsed[attr] = val.strip()
            except ET.ParseError:
                pass
        return parsed

    def decode_and_validate(self, image_bgr: np.ndarray, ocr_fields: Dict[str, Any]) -> Dict[str, Any]:
        """Detects QR/Barcodes and performs cross-validation including mismatch detection."""
        decoded_text = self._try_decode_qr(image_bgr)
        qr_found = bool(decoded_text)

        barcode_found = False
        if not qr_found and self.barcode_detector is not None:
            try:
                ok, decoded_info, _, _ = self.barcode_detector.detectAndDecode(image_bgr)
                if ok and decoded_info and len(decoded_info[0]) > 0:
                    barcode_found = True
                    decoded_text = decoded_info[0].strip()
            except Exception as exc:
                logger.debug("Barcode decode error: %s", exc)

        if not qr_found and not barcode_found:
            return {
                "detected": False,
                "code_type": "NONE",
                "decoded_text": None,
                "consistency_status": "NOT_PRESENT",
                "matched_fields": [],
                "mismatched_fields": [],
                "notes": "No QR code or Barcode detected on document surface.",
            }

        code_type = "QR_CODE" if qr_found else "BARCODE"
        matched: List[str] = []
        mismatched: List[str] = []

        qr_xml = self._parse_aadhaar_xml(decoded_text)
        doc_num = ocr_fields.get("document_number")
        name = ocr_fields.get("name")
        dob = ocr_fields.get("dob")

        # 1. Check Document Number
        if doc_num:
            clean_doc = re.sub(r"\s+", "", str(doc_num)).upper()
            clean_qr = re.sub(r"\s+", "", decoded_text).upper()
            if qr_xml.get("uid"):
                qr_uid = re.sub(r"\s+", "", qr_xml["uid"]).upper()
                if qr_uid == clean_doc or (len(clean_doc) == 12 and qr_uid.endswith(clean_doc[-4:])):
                    matched.append(f"Document Number: {doc_num}")
                else:
                    mismatched.append(f"Document Number mismatch: QR has '{qr_uid}' vs OCR '{doc_num}'")
            elif clean_doc in clean_qr:
                matched.append(f"Document Number: {doc_num}")
            elif len(clean_doc) == 12 and clean_doc[-4:] in clean_qr:
                matched.append(f"Document Number (Last 4): {clean_doc[-4:]}")
            else:
                # Look for conflicting PAN or 12-digit ID inside QR text
                qr_pan = re.search(r"\b[A-Z]{5}[0-9]{4}[A-Z]\b", decoded_text.upper())
                qr_12 = re.search(r"\b\d{12}\b", clean_qr)
                if qr_pan and qr_pan.group(0) != clean_doc:
                    mismatched.append(f"PAN mismatch: QR has '{qr_pan.group(0)}' vs OCR '{clean_doc}'")
                elif qr_12 and qr_12.group(0) != clean_doc:
                    mismatched.append(f"ID number mismatch: QR has '{qr_12.group(0)}' vs OCR '{clean_doc}'")

        # 2. Check Name
        if name:
            clean_name = re.sub(r"[^A-Za-z]", "", str(name)).upper()
            if qr_xml.get("name"):
                qr_name = re.sub(r"[^A-Za-z]", "", qr_xml["name"]).upper()
                if clean_name and (clean_name in qr_name or qr_name in clean_name):
                    matched.append(f"Name: {name}")
                else:
                    mismatched.append(f"Name mismatch: QR has '{qr_xml['name']}' vs OCR '{name}'")
            else:
                clean_qr_alpha = re.sub(r"[^A-Za-z]", "", decoded_text).upper()
                if len(clean_name) >= 4 and clean_name in clean_qr_alpha:
                    matched.append(f"Name: {name}")

        # 3. Check DOB (when XML attributes exist)
        if dob and qr_xml.get("dob"):
            d_ocr = re.sub(r"[^\d]", "", str(dob))
            d_qr = re.sub(r"[^\d]", "", qr_xml["dob"])
            if d_ocr and d_qr and d_ocr == d_qr:
                matched.append(f"DOB: {dob}")
            elif d_ocr and d_qr:
                mismatched.append(f"DOB mismatch: QR has '{qr_xml['dob']}' vs OCR '{dob}'")

        if mismatched:
            consistency_status = "INCONSISTENT"
            notes = f"QR/Barcode contradicts OCR fields: {'; '.join(mismatched)}"
        elif matched:
            consistency_status = "CONSISTENT"
            notes = f"Decoded payload matches {len(matched)} extracted OCR field(s)."
        elif len(decoded_text) > 10:
            consistency_status = "INCONCLUSIVE_FORMAT"
            notes = f"Code decoded ({len(decoded_text)} chars), but no direct key-value match against OCR tokens."
        else:
            consistency_status = "CODE_UNREADABLE"
            notes = "Decoded payload is incomplete or too short for verification."

        return {
            "detected": True,
            "code_type": code_type,
            "decoded_text": decoded_text[:300] + ("..." if len(decoded_text) > 300 else ""),
            "consistency_status": consistency_status,
            "matched_fields": matched,
            "mismatched_fields": mismatched,
            "notes": notes,
            "disclaimer": "Local consistency validation only. Does not query official government servers without authorized integration.",
        }


qr_service = QRBarcodeService()

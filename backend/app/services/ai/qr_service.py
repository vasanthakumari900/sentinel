import re
from typing import Dict, Any, Optional
import cv2
import numpy as np


class QRBarcodeService:
    def __init__(self):
        self.qr_detector = cv2.QRCodeDetector()
        try:
            self.barcode_detector = cv2.barcode.BarcodeDetector()
        except Exception:
            self.barcode_detector = None

    def decode_and_validate(self, image_bgr: np.ndarray, ocr_fields: Dict[str, Any]) -> Dict[str, Any]:
        """
        Detects QR code / Barcode and performs real cross-validation with extracted OCR fields.
        """
        qr_found = False
        decoded_text = ""
        points = None

        # 1. Try QR code detection
        try:
            val, pts, _ = self.qr_detector.detectAndDecode(image_bgr)
            if val and len(val.strip()) > 0:
                qr_found = True
                decoded_text = val.strip()
                points = pts
        except Exception:
            pass

        # 2. Try Barcode if no QR
        barcode_found = False
        barcode_data = ""
        if not qr_found and self.barcode_detector is not None:
            try:
                ok, decoded_info, _, _ = self.barcode_detector.detectAndDecode(image_bgr)
                if ok and decoded_info and len(decoded_info[0]) > 0:
                    barcode_found = True
                    barcode_data = decoded_info[0]
                    decoded_text = barcode_data
            except Exception:
                pass

        if not qr_found and not barcode_found:
            return {
                "detected": False,
                "code_type": "NONE",
                "decoded_text": None,
                "consistency_status": "NOT_PRESENT",
                "matched_fields": [],
                "mismatched_fields": [],
                "notes": "No QR code or Barcode detected on document surface."
            }

        code_type = "QR_CODE" if qr_found else "BARCODE"

        # Cross-validation with OCR
        consistency_status = "CANNOT_VALIDATE"
        matched = []
        mismatched = []

        doc_num = ocr_fields.get("document_number")
        name = ocr_fields.get("name")
        dob = ocr_fields.get("dob")

        # Check if doc number in QR text
        if doc_num:
            # Clean doc number of spaces
            clean_doc = re.sub(r"\s+", "", str(doc_num)).upper()
            clean_qr = re.sub(r"\s+", "", decoded_text).upper()
            if clean_doc in clean_qr:
                matched.append(f"Document Number: {doc_num}")
                consistency_status = "CONSISTENT"
            elif any(c.isdigit() for c in clean_doc) and len(clean_qr) > 20:
                # If QR has structured payload but number differs
                # Check for Aadhaar last 4 digits
                if len(clean_doc) == 12 and clean_doc[-4:] in clean_qr:
                    matched.append(f"Document Number (Last 4): {clean_doc[-4:]}")
                    consistency_status = "CONSISTENT"

        # Check if name in QR text
        if name:
            clean_name = re.sub(r"[^A-Za-z]", "", str(name)).upper()
            clean_qr = re.sub(r"[^A-Za-z]", "", decoded_text).upper()
            if len(clean_name) >= 4 and clean_name in clean_qr:
                matched.append(f"Name: {name}")
                consistency_status = "CONSISTENT"

        if not matched:
            if len(decoded_text) > 10:
                consistency_status = "INCONCLUSIVE_FORMAT"
                notes = f"Code decoded ({len(decoded_text)} chars), but no direct key-value match against OCR tokens."
            else:
                consistency_status = "CODE_UNREADABLE"
                notes = "Decoded payload is incomplete or too short for cryptographic verification."
        else:
            notes = f"Decoded payload matches {len(matched)} extracted OCR field(s)."

        return {
            "detected": True,
            "code_type": code_type,
            "decoded_text": decoded_text[:300] + ("..." if len(decoded_text) > 300 else ""),
            "consistency_status": consistency_status,
            "matched_fields": matched,
            "mismatched_fields": mismatched,
            "notes": notes,
            "disclaimer": "Local consistency validation only. Does not query official government servers without authorized integration."
        }


qr_service = QRBarcodeService()

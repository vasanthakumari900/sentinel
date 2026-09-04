import io
import re
from typing import Dict, Any, List, Optional
import numpy as np
from PIL import Image
from pypdf import PdfReader

# Try importing EasyOCR
try:
    import easyocr
    _HAS_EASYOCR = True
except Exception:
    _HAS_EASYOCR = False

# Try importing pytesseract
try:
    import pytesseract
    _HAS_PYTESSERACT = True
except Exception:
    _HAS_PYTESSERACT = False


class OCRService:
    def __init__(self):
        self.easyocr_reader = None

    def _get_easyocr_reader(self):
        if not _HAS_EASYOCR:
            return None
        if self.easyocr_reader is None:
            try:
                self.easyocr_reader = easyocr.Reader(['en'], gpu=False, verbose=False)
            except Exception:
                self.easyocr_reader = None
        return self.easyocr_reader

    def extract_text(self, image_np: np.ndarray, file_bytes: Optional[bytes] = None, is_pdf: bool = False) -> Dict[str, Any]:
        """
        Runs real OCR and structured text extraction.
        Zero mock data. Returns structured fields and confidence.
        """
        extracted_text = ""
        confidences: List[float] = []
        engine_used = "NONE"
        boxes: List[Dict[str, Any]] = []

        # 1. If PDF, extract direct embedded text stream first
        if is_pdf and file_bytes:
            try:
                reader = PdfReader(io.BytesIO(file_bytes))
                pdf_text_parts = []
                for p in reader.pages:
                    t = p.extract_text()
                    if t:
                        pdf_text_parts.append(t)
                if pdf_text_parts:
                    extracted_text = "\n".join(pdf_text_parts).strip()
                    engine_used = "PYPDF_NATIVE_STREAM"
                    confidences.append(100.0)
            except Exception:
                pass

        # 2. If no text extracted from PDF or it's an image, run EasyOCR
        if not extracted_text and _HAS_EASYOCR:
            reader = self._get_easyocr_reader()
            if reader:
                try:
                    # EasyOCR expects RGB
                    rgb_img = image_np[:, :, ::-1] if len(image_np.shape) == 3 else image_np
                    results = reader.readtext(rgb_img)
                    text_parts = []
                    for bbox, text, prob in results:
                        text_parts.append(text)
                        confidences.append(float(prob) * 100.0)
                        # Save normalized box coordinates
                        boxes.append({
                            "text": text,
                            "confidence": round(float(prob) * 100.0, 1),
                            "box": [[int(pt[0]), int(pt[1])] for pt in bbox]
                        })
                    if text_parts:
                        extracted_text = "\n".join(text_parts).strip()
                        engine_used = "EASYOCR_DEEP_NEURAL"
                except Exception:
                    pass

        # 3. Fallback to pytesseract if EasyOCR unavailable or produced no output
        if not extracted_text and _HAS_PYTESSERACT:
            try:
                pil_img = Image.fromarray(image_np[:, :, ::-1] if len(image_np.shape) == 3 else image_np)
                data = pytesseract.image_to_data(pil_img, output_type=pytesseract.Output.DICT)
                n_boxes = len(data['text'])
                text_parts = []
                for i in range(n_boxes):
                    t = data['text'][i].strip()
                    c = float(data['conf'][i])
                    if t and c > 0:
                        text_parts.append(t)
                        confidences.append(c)
                if text_parts:
                    extracted_text = " ".join(text_parts).strip()
                    engine_used = "TESSERACT_OCR"
            except Exception:
                pass

        avg_confidence = float(np.mean(confidences)) if confidences else 0.0

        # Structured fields parsing
        structured_fields = self._parse_structured_fields(extracted_text)

        available = bool(extracted_text) or engine_used != "NONE"
        
        status_note = "OCR executed successfully."
        if not extracted_text:
            if not _HAS_EASYOCR and not _HAS_PYTESSERACT:
                status_note = "OCR engine not available. Install EasyOCR or Tesseract OCR for image text extraction."
            else:
                status_note = "OCR executed on file, but no legible text was detected in the document."

        return {
            "available": available,
            "engine_used": engine_used,
            "extracted_text": extracted_text,
            "ocr_confidence": round(avg_confidence, 2),
            "structured_fields": structured_fields,
            "character_count": len(extracted_text),
            "bounding_boxes": boxes[:30],  # top 30 boxes
            "status_note": status_note
        }

    def _parse_structured_fields(self, text: str) -> Dict[str, Any]:
        """
        Applies document pattern matchers to extract identity fields.
        """
        fields: Dict[str, Any] = {
            "name": None,
            "dob": None,
            "document_number": None,
            "document_type_hint": None,
            "gender": None,
            "expiry_date": None,
            "issue_date": None,
            "raw_matches": []
        }
        if not text:
            return fields

        lines = [line.strip() for line in text.split("\n") if line.strip()]

        # 1. Match PAN format: 5 letters, 4 numbers, 1 letter (e.g. ABCDE1234F)
        pan_match = re.search(r"\b[A-Z]{5}[0-9]{4}[A-Z]\b", text.upper())
        if pan_match:
            fields["document_number"] = pan_match.group(0)
            fields["document_type_hint"] = "TAX_IDENTITY_PAN"
            fields["raw_matches"].append({"field": "PAN Number", "value": pan_match.group(0)})

        # 2. Match Aadhaar format: 12 digits (often 4 4 4)
        aadhaar_match = re.search(r"\b\d{4}\s\d{4}\s\d{4}\b", text)
        if not aadhaar_match:
            aadhaar_match = re.search(r"\b\d{12}\b", text)
        if aadhaar_match:
            fields["document_number"] = aadhaar_match.group(0)
            fields["document_type_hint"] = "NATIONAL_ID_AADHAAR"
            fields["raw_matches"].append({"field": "Aadhaar Number", "value": aadhaar_match.group(0)})

        # 3. Match Passport format: Letter followed by 7 digits
        passport_match = re.search(r"\b[A-Z][0-9]{7,8}\b", text.upper())
        if passport_match and not pan_match:
            fields["document_number"] = passport_match.group(0)
            fields["document_type_hint"] = "PASSPORT"
            fields["raw_matches"].append({"field": "Passport Number", "value": passport_match.group(0)})

        # 4. Match Date of Birth (DOB)
        dob_patterns = [
            r"(?:DOB|Date of Birth|Birth Date)[:\s]*([0-3]?[0-9][/-][0-1]?[0-9][/-][1-2][0-9]{3})",
            r"\b([0-3][0-9][/-][0-1][0-9][/-][1-2][0-9]{3})\b",
            r"\b([1-2][0-9]{3}[/-][0-1][0-9][/-][0-3][0-9])\b"
        ]
        for pat in dob_patterns:
            dob_match = re.search(pat, text, re.IGNORECASE)
            if dob_match:
                fields["dob"] = dob_match.group(1)
                fields["raw_matches"].append({"field": "DOB", "value": dob_match.group(1)})
                break

        # 5. Match Gender
        gender_match = re.search(r"\b(FEMALE|MALE|TRANSGENDER)\b", text.upper())
        if gender_match:
            fields["gender"] = gender_match.group(1)
            fields["raw_matches"].append({"field": "Gender", "value": gender_match.group(1)})

        # 6. Extract candidate Name
        # Heuristic: line following 'NAME' or capitalized multi-word token before DOB
        for idx, line in enumerate(lines):
            line_upper = line.upper()
            if "NAME" in line_upper and not any(k in line_upper for k in ["FATHER", "HUSBAND", "GOVT", "INDIA"]):
                # Often the name is right on this line or next
                name_candidate = re.sub(r"(?i)name[:\s]*", "", line).strip()
                if len(name_candidate) >= 3 and not any(c.isdigit() for c in name_candidate):
                    fields["name"] = name_candidate
                    break
                elif idx + 1 < len(lines) and len(lines[idx + 1]) >= 3:
                    next_line = lines[idx + 1].strip()
                    if not any(c.isdigit() for c in next_line):
                        fields["name"] = next_line
                        break

        # Fallback candidate name if still None: First capitalized 2-4 word sequence not matching headers
        if not fields["name"]:
            for line in lines:
                cleaned = re.sub(r"[^A-Za-z\s]", "", line).strip()
                words = cleaned.split()
                if 2 <= len(words) <= 4:
                    if not any(w.upper() in ["GOVERNMENT", "INDIA", "INCOME", "TAX", "DEPARTMENT", "REPUBLIC", "PASSPORT", "DRIVING", "LICENCE"] for w in words):
                        fields["name"] = cleaned
                        break

        return fields


ocr_service = OCRService()

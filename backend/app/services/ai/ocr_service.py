import io
import logging
import os
import re
import shutil
import tempfile
import threading
from typing import Any, Dict, List, Optional
import numpy as np
from PIL import Image
from pypdf import PdfReader
from app.core.config import settings

logger = logging.getLogger("sentinel.ocr")

try:
    import easyocr
    _HAS_EASYOCR = True
except Exception:
    _HAS_EASYOCR = False

try:
    import pytesseract
    if settings.TESSERACT_CMD:
        pytesseract.pytesseract.tesseract_cmd = settings.TESSERACT_CMD
    _HAS_PYTESSERACT = True
except Exception:
    _HAS_PYTESSERACT = False

try:
    import pymupdf
    _HAS_PYMUPDF = True
except Exception:
    _HAS_PYMUPDF = False


class OCRService:
    def __init__(self):
        self.easyocr_reader = None
        self._reader_lock = threading.Lock()
        self._last_init_error: Optional[str] = None

    def _get_easyocr_model_dir(self) -> Optional[str]:
        configured = (settings.EASYOCR_MODEL_DIR or os.getenv("EASYOCR_MODULE_PATH") or "").strip()
        if configured:
            return configured
        default_dir = os.path.join(os.path.expanduser("~"), ".EasyOCR", "model")
        return default_dir if os.path.isdir(default_dir) else None

    def get_runtime_status(self) -> Dict[str, Any]:
        """Report honest local OCR binary/model readiness without leaking host secrets."""
        tesseract_cmd = settings.TESSERACT_CMD or "tesseract"
        tesseract_bin = shutil.which(tesseract_cmd) if os.path.sep not in tesseract_cmd else (
            tesseract_cmd if os.path.isfile(tesseract_cmd) else None
        )
        easyocr_dir = self._get_easyocr_model_dir()
        easyocr_weights_present = False
        easyocr_weights_readable = False
        if easyocr_dir and os.path.isdir(easyocr_dir):
            try:
                weights = [f for f in os.listdir(easyocr_dir) if f.endswith(".pth")]
                easyocr_weights_present = len(weights) > 0
                for fname in weights:
                    fpath = os.path.join(easyocr_dir, fname)
                    try:
                        with open(fpath, "rb") as fh:
                            if fh.read(1):
                                easyocr_weights_readable = True
                                break
                    except OSError:
                        continue
            except OSError:
                easyocr_weights_present = False
        easyocr_ready = bool(
            _HAS_EASYOCR
            and settings.USE_EASYOCR
            and easyocr_weights_readable
            and self._last_init_error is None
        )
        return {
            "pypdf_available": True,
            "pymupdf_available": _HAS_PYMUPDF,
            "pytesseract_installed": _HAS_PYTESSERACT,
            "tesseract_binary_found": bool(tesseract_bin),
            "easyocr_installed": _HAS_EASYOCR,
            "easyocr_enabled": bool(settings.USE_EASYOCR),
            "easyocr_download_enabled": bool(settings.EASYOCR_DOWNLOAD_ENABLED),
            "easyocr_model_dir_configured": bool(settings.EASYOCR_MODEL_DIR or os.getenv("EASYOCR_MODULE_PATH")),
            "easyocr_weights_present": easyocr_weights_present,
            "easyocr_weights_readable": easyocr_weights_readable,
            "easyocr_last_init_error": self._last_init_error,
            "image_ocr_ready": bool((_HAS_PYTESSERACT and tesseract_bin) or easyocr_ready),
            "pdf_native_extraction_ready": True,
        }

    def _get_easyocr_reader(self):
        if not _HAS_EASYOCR or not settings.USE_EASYOCR:
            return None
        if self.easyocr_reader is None:
            with self._reader_lock:
                if self.easyocr_reader is None:
                    try:
                        reader_kwargs: Dict[str, Any] = {
                            "gpu": False,
                            "verbose": False,
                            "download_enabled": bool(settings.EASYOCR_DOWNLOAD_ENABLED),
                        }
                        if settings.EASYOCR_MODEL_DIR:
                            reader_kwargs["model_storage_directory"] = settings.EASYOCR_MODEL_DIR
                            reader_kwargs["user_network_directory"] = (
                                os.path.join(settings.EASYOCR_MODEL_DIR, "user_network")
                                if settings.EASYOCR_DOWNLOAD_ENABLED
                                else os.path.join(tempfile.gettempdir(), "sentinel_easyocr_user_network")
                            )
                        self.easyocr_reader = easyocr.Reader(["en"], **reader_kwargs)
                        self._last_init_error = None
                    except Exception as exc:
                        self._last_init_error = type(exc).__name__
                        logger.error("Failed to initialize EasyOCR reader: %s", self._last_init_error)
                        self.easyocr_reader = None
        return self.easyocr_reader

    def _run_easyocr(self, image_np: np.ndarray, boxes: List[Dict[str, Any]], confidences: List[float]) -> Optional[str]:
        reader = self._get_easyocr_reader()
        if not reader:
            return None
        rgb_img = image_np[:, :, ::-1] if len(image_np.shape) == 3 else image_np
        # Bound max edge on CPU OCR so large smartphone photos complete promptly instead of timing out.
        h, w = rgb_img.shape[:2]
        max_edge = 1600
        scale = 1.0
        if max(h, w) > max_edge:
            import cv2
            scale = max_edge / float(max(h, w))
            rgb_img = cv2.resize(
                rgb_img,
                (max(1, int(round(w * scale))), max(1, int(round(h * scale)))),
                interpolation=cv2.INTER_AREA,
            )
        inv_scale = 1.0 / scale
        results = reader.readtext(rgb_img)
        text_parts = []
        for bbox, text, prob in results:
            text_parts.append(text)
            confidences.append(float(prob) * 100.0)
            boxes.append(
                {
                    "text": text,
                    "confidence": round(float(prob) * 100.0, 1),
                    "box": [[int(round(pt[0] * inv_scale)), int(round(pt[1] * inv_scale))] for pt in bbox],
                }
            )
        return "\n".join(text_parts).strip() if text_parts else None

    @staticmethod
    def _run_tesseract(image_np: np.ndarray, confidences: List[float]) -> Optional[str]:
        if not _HAS_PYTESSERACT:
            return None
        pil_img = Image.fromarray(image_np[:, :, ::-1] if len(image_np.shape) == 3 else image_np)
        data = pytesseract.image_to_data(pil_img, output_type=pytesseract.Output.DICT)
        grouped_lines: Dict[tuple, List[str]] = {}
        line_order: List[tuple] = []
        block_nums = data.get("block_num") or []
        par_nums = data.get("par_num") or []
        line_nums = data.get("line_num") or []
        for i, raw_text in enumerate(data["text"]):
            t = raw_text.strip()
            c = float(data["conf"][i])
            if t and c > 0:
                key = (
                    block_nums[i] if i < len(block_nums) else 0,
                    par_nums[i] if i < len(par_nums) else 0,
                    line_nums[i] if i < len(line_nums) else i,
                )
                if key not in grouped_lines:
                    grouped_lines[key] = []
                    line_order.append(key)
                grouped_lines[key].append(t)
                confidences.append(c)
        if not line_order:
            return None
        return "\n".join(" ".join(grouped_lines[k]) for k in line_order).strip() or None

    def extract_text(
        self,
        image_np: np.ndarray,
        file_bytes: Optional[bytes] = None,
        is_pdf: bool = False,
        preferred_engine: str = "AUTO_SELECT",
    ) -> Dict[str, Any]:
        """Runs deterministic OCR and structured text extraction with explicit error tracking."""
        extracted_text = ""
        confidences: List[float] = []
        engine_used = "NONE"
        boxes: List[Dict[str, Any]] = []
        errors: List[str] = []

        # 1. Native PDF stream extraction first
        if is_pdf and file_bytes:
            try:
                reader = PdfReader(io.BytesIO(file_bytes))
                pdf_text_parts = [p.extract_text() for p in reader.pages if p.extract_text()]
                if pdf_text_parts:
                    extracted_text = "\n".join(pdf_text_parts).strip()
                    engine_used = "PYPDF_NATIVE_STREAM"
                    confidences.append(100.0)
            except Exception as exc:
                logger.warning("PyPDF native stream extraction failed: %s", exc)
                errors.append(f"PyPDF: {type(exc).__name__}")

            if not extracted_text and _HAS_PYMUPDF:
                try:
                    with pymupdf.open(stream=file_bytes, filetype="pdf") as doc:
                        mu_parts = [page.get_text("text") for page in doc if page.get_text("text").strip()]
                    if mu_parts:
                        extracted_text = "\n".join(mu_parts).strip()
                        engine_used = "PYMUPDF_NATIVE_STREAM"
                        confidences.append(99.0)
                except Exception as exc:
                    logger.warning("PyMuPDF stream extraction failed: %s", exc)
                    errors.append(f"PyMuPDF: {type(exc).__name__}")

        # 2. Image OCR order based on operator preference
        engine_order = (
            ["TESSERACT", "EASYOCR"]
            if preferred_engine == "TESSERACT_OCR"
            else ["EASYOCR", "TESSERACT"]
        )

        for candidate in engine_order:
            if extracted_text:
                break
            if candidate == "EASYOCR" and _HAS_EASYOCR:
                try:
                    out = self._run_easyocr(image_np, boxes, confidences)
                    if out:
                        extracted_text = out
                        engine_used = "EASYOCR_DEEP_NEURAL"
                    elif self._last_init_error:
                        errors.append(f"EasyOCR: {self._last_init_error}")
                except Exception as exc:
                    logger.error("EasyOCR execution error: %s", exc)
                    errors.append(f"EasyOCR: {type(exc).__name__}")
            elif candidate == "TESSERACT" and _HAS_PYTESSERACT:
                try:
                    out = self._run_tesseract(image_np, confidences)
                    if out:
                        extracted_text = out
                        engine_used = "TESSERACT_OCR"
                except Exception as exc:
                    logger.error("Tesseract execution error: %s", exc)
                    errors.append(f"Tesseract: {type(exc).__name__}")

        avg_confidence = float(np.mean(confidences)) if confidences else 0.0
        runtime_ready = bool(self.get_runtime_status().get("image_ocr_ready")) if not extracted_text else True
        available = bool(extracted_text) or runtime_ready
        is_native_pdf_stream = engine_used in ("PYPDF_NATIVE_STREAM", "PYMUPDF_NATIVE_STREAM")

        if extracted_text and is_native_pdf_stream:
            confidence_type = "NATIVE_PDF_STREAM_READABILITY"
            analysis_state = "EXECUTED"
            status_note = (
                "Native PDF text stream extracted (stream readability metric only; "
                "does NOT prove identity or document authenticity)."
            )
        elif extracted_text:
            confidence_type = "OCR_ENGINE_TOKEN_SCORE_UNCALIBRATED"
            analysis_state = "EXECUTED"
            status_note = "OCR text extraction executed (token readability indicator only; uncalibrated)."
        elif not _HAS_EASYOCR and not _HAS_PYTESSERACT:
            confidence_type = "NONE"
            analysis_state = "NOT_CONFIGURED"
            status_note = "OCR engine not available. Install EasyOCR or Tesseract OCR for image text extraction."
        elif errors:
            confidence_type = "NONE"
            analysis_state = "EXECUTION_ERROR"
            status_note = f"OCR engine error encountered ({'; '.join(errors)})."
        else:
            confidence_type = "NONE"
            analysis_state = "EXECUTED_NO_TEXT"
            status_note = "OCR executed on file, but no legible text was detected in the document."
        structured_fields = self._parse_structured_fields(extracted_text, analysis_state=analysis_state)

        return {
            "available": available,
            "engine_used": engine_used,
            "analysis_state": analysis_state,
            "extracted_text": extracted_text,
            "ocr_confidence": round(avg_confidence, 2),
            "extraction_confidence": round(avg_confidence, 2),
            "confidence_type": confidence_type,
            "calibrated_probability": False,
            "authenticity_verified": False,
            "pdf_stream_extracted": is_native_pdf_stream,
            "extraction_scope": "TEXT_EXTRACTION_ONLY_NOT_AUTHENTICITY_PROOF",
            "structured_fields": structured_fields,
            "character_count": len(extracted_text),
            "bounding_boxes": boxes[:30],
            "errors": errors,
            "status_note": status_note,
        }

    def extract_pdf_multipage(
        self,
        pdf_pages: List[Dict[str, Any]],
        *,
        total_pages: int,
        truncated: bool = False,
        truncation_warning: Optional[str] = None,
        preferred_engine: str = "AUTO_SELECT",
        per_page_timeout_sec: Optional[float] = None,
        total_timeout_sec: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Extracts text across bounded PDF pages independently, native-text first with OCR fallback.

        Preserves per-page provenance so one failing page never discards valid pages.
        """
        import time

        per_page_cap = max(
            1.0,
            float(per_page_timeout_sec if per_page_timeout_sec is not None else settings.PDF_PER_PAGE_OCR_TIMEOUT_SEC),
        )
        total_cap = max(
            per_page_cap,
            float(total_timeout_sec if total_timeout_sec is not None else settings.PDF_TOTAL_OCR_TIMEOUT_SEC),
        )
        started = time.monotonic()

        page_results: List[Dict[str, Any]] = []
        merged_parts: List[str] = []
        all_confidences: List[float] = []
        all_errors: List[str] = []
        all_boxes: List[Dict[str, Any]] = []
        engines_used: List[str] = []
        any_native = False
        any_ocr = False

        for entry in pdf_pages:
            page_num = int(entry.get("page_number") or (len(page_results) + 1))
            if entry.get("error"):
                err_msg = str(entry["error"])
                all_errors.append(err_msg)
                page_results.append(
                    {
                        "page_number": page_num,
                        "source": "ERROR",
                        "engine_used": "NONE",
                        "character_count": 0,
                        "ocr_confidence": None,
                        "error": err_msg,
                    }
                )
                continue

            native_txt = str(entry.get("native_text") or "").strip()
            if native_txt:
                any_native = True
                engines_used.append("NATIVE_PDF_STREAM")
                all_confidences.append(100.0)
                merged_parts.append(f"--- PAGE {page_num} ---\n{native_txt}")
                page_results.append(
                    {
                        "page_number": page_num,
                        "source": "NATIVE_PDF_STREAM",
                        "engine_used": "PYMUPDF_OR_PYPDF_NATIVE_STREAM",
                        "character_count": len(native_txt),
                        "ocr_confidence": 100.0,
                        "error": None,
                    }
                )
                continue

            # Image-based page -> OCR fallback bounded by total & per-page time budgets
            elapsed = time.monotonic() - started
            if elapsed >= total_cap:
                warn = f"Page {page_num} OCR skipped: total PDF OCR budget ({total_cap:.1f}s) exhausted."
                all_errors.append(warn)
                page_results.append(
                    {
                        "page_number": page_num,
                        "source": "SKIPPED_BUDGET",
                        "engine_used": "NONE",
                        "character_count": 0,
                        "ocr_confidence": None,
                        "error": warn,
                    }
                )
                continue

            img_bgr = entry.get("image_bgr")
            if img_bgr is None or not isinstance(img_bgr, np.ndarray):
                page_results.append(
                    {
                        "page_number": page_num,
                        "source": "EMPTY_PAGE",
                        "engine_used": "NONE",
                        "character_count": 0,
                        "ocr_confidence": None,
                        "error": None,
                    }
                )
                continue

            page_start = time.monotonic()
            try:
                p_ocr = self.extract_text(
                    img_bgr,
                    file_bytes=None,
                    is_pdf=False,
                    preferred_engine=preferred_engine,
                )
                page_elapsed = time.monotonic() - page_start
                if page_elapsed > per_page_cap:
                    all_errors.append(f"Page {page_num} OCR exceeded per-page budget ({per_page_cap:.1f}s).")
                p_txt = str(p_ocr.get("extracted_text") or "").strip()
                if p_txt:
                    any_ocr = True
                    eng = str(p_ocr.get("engine_used") or "OCR")
                    engines_used.append(eng)
                    p_conf = p_ocr.get("ocr_confidence")
                    if p_conf is not None:
                        all_confidences.append(float(p_conf))
                    merged_parts.append(f"--- PAGE {page_num} ---\n{p_txt}")
                    all_boxes.extend(p_ocr.get("bounding_boxes") or [])
                if p_ocr.get("errors"):
                    all_errors.extend([f"Page {page_num}: {e}" for e in p_ocr["errors"]])
                page_results.append(
                    {
                        "page_number": page_num,
                        "source": "OCR_FALLBACK" if p_txt else "EXECUTED_NO_TEXT",
                        "engine_used": str(p_ocr.get("engine_used") or "NONE"),
                        "character_count": len(p_txt),
                        "ocr_confidence": p_ocr.get("ocr_confidence"),
                        "error": "; ".join(p_ocr.get("errors") or []) or None,
                    }
                )
            except Exception as exc:
                err_msg = f"Page {page_num} OCR error ({type(exc).__name__})"
                all_errors.append(err_msg)
                page_results.append(
                    {
                        "page_number": page_num,
                        "source": "ERROR",
                        "engine_used": "NONE",
                        "character_count": 0,
                        "ocr_confidence": None,
                        "error": err_msg,
                    }
                )

        if truncation_warning:
            all_errors.append(truncation_warning)

        merged_text = "\n\n".join(merged_parts).strip()
        structured_fields = self._parse_structured_fields(merged_text)
        avg_conf = float(np.mean(all_confidences)) if all_confidences else 0.0
        unique_engines = list(dict.fromkeys(engines_used))
        if any_native and any_ocr:
            engine_label = "MULTIPAGE_HYBRID_NATIVE_AND_OCR"
            conf_type = "MIXED_PDF_STREAM_AND_OCR_UNCALIBRATED"
        elif any_native:
            engine_label = "MULTIPAGE_NATIVE_PDF_STREAM"
            conf_type = "NATIVE_PDF_STREAM_READABILITY"
        elif any_ocr:
            engine_label = unique_engines[0] if unique_engines else "MULTIPAGE_OCR"
            conf_type = "OCR_ENGINE_TOKEN_SCORE_UNCALIBRATED"
        else:
            engine_label = "NONE"
            conf_type = "NONE"

        if merged_text:
            analysis_state = "EXECUTED"
            status_note = (
                f"Processed {len(pdf_pages)} of {total_pages} PDF page(s) "
                f"({len(unique_engines)} engine mode(s)). "
                + (truncation_warning if truncated and truncation_warning else "Text extraction only — not authenticity proof.")
            )
        elif all_errors:
            analysis_state = "EXECUTION_ERROR"
            status_note = f"PDF multi-page extraction errors: {'; '.join(all_errors[:3])}."
        else:
            analysis_state = "EXECUTED_NO_TEXT"
            status_note = "PDF pages processed, but no legible text was detected."

        return {
            "available": bool(merged_text) or bool(self.get_runtime_status().get("image_ocr_ready")),
            "engine_used": engine_label,
            "analysis_state": analysis_state,
            "extracted_text": merged_text,
            "ocr_confidence": round(avg_conf, 2),
            "extraction_confidence": round(avg_conf, 2),
            "confidence_type": conf_type,
            "calibrated_probability": False,
            "authenticity_verified": False,
            "pdf_stream_extracted": any_native,
            "extraction_scope": "TEXT_EXTRACTION_ONLY_NOT_AUTHENTICITY_PROOF",
            "structured_fields": structured_fields,
            "character_count": len(merged_text),
            "bounding_boxes": all_boxes[:30],
            "errors": all_errors,
            "status_note": status_note,
            "pdf_pages_meta": {
                "total_pages": total_pages,
                "processed_pages": len(pdf_pages),
                "truncated": bool(truncated),
                "truncation_warning": truncation_warning,
                "pages": page_results,
            },
        }

    def _parse_structured_fields(self, text: str, analysis_state: Optional[str] = None) -> Dict[str, Any]:
        """Applies document pattern matchers to extract structured identity fields."""
        fields: Dict[str, Any] = {
            "name": None,
            "dob": None,
            "document_number": None,
            "document_type_hint": None,
            "gender": None,
            "expiry_date": None,
            "issue_date": None,
            "raw_matches": [],
        }
        if not text or not text.strip():
            empty_status = (
                "NOT_CONFIGURED"
                if analysis_state == "NOT_CONFIGURED"
                else ("NOT_DETECTED" if analysis_state == "EXECUTED_NO_TEXT" else "OCR_FAILED")
            )
            fields["normalized_fields"] = {"name": None, "dob": None, "document_number": None}
            fields["field_confidence"] = {"name": 0.0, "dob": 0.0, "document_number": 0.0}
            fields["field_status"] = {
                "name": empty_status,
                "dob": empty_status,
                "document_number": empty_status,
            }
            fields["field_confidence_scope"] = "HEURISTIC_PATTERN_PRESENCE_NOT_AUTHENTICITY_PROOF"
            return fields

        lines = [line.strip() for line in text.split("\n") if line.strip()]

        text_upper = text.upper()

        _ACADEMIC_CONTEXT_MARKERS = (
            "MARKSHEET", "MARK SHEET", "MARKS CARD", "STATEMENT OF MARKS",
            "GRADE SHEET", "GRADE CARD", "ACADEMIC TRANSCRIPT", "TRANSCRIPT",
            "REGISTER NUMBER", "ROLL NUMBER", "ROLL NO", "SEMESTER",
            "CGPA", "SGPA", "MAXIMUM MARKS", "MARKS OBTAINED", "TOTAL MARKS",
            "SUBJECT CODE", "EXAMINATION", "UNIVERSITY", "COLLEGE",
            "BOARD OF SECONDARY", "BOARD OF HIGHER SECONDARY", "HIGHER SECONDARY",
            "SENIOR SECONDARY", "SECONDARY SCHOOL", "SCHOOL CERTIFICATE",
            "CBSE", "ICSE", "SSLC", "HSC", "STATE BOARD",
        )
        _OTHER_NON_ID_MARKERS = (
            "TAX INVOICE", "CURRICULUM VITAE", "BILL TO", "SUBTOTAL", "RESUME",
        )
        _DL_CONTEXT_MARKERS = (
            "DRIVING LICENCE", "DRIVING LICENSE", "DL NO", "MOTOR VEHICLES",
            "TRANSPORT DEPARTMENT", "AUTHORISATION TO DRIVE", "AUTHORIZATION TO DRIVE",
        )
        _EPIC_CONTEXT_MARKERS = (
            "ELECTION COMMISSION", "ELECTOR'S PHOTO IDENTITY",
            "ELECTORS PHOTO IDENTITY", "VOTER ID", "EPIC",
        )
        is_academic_context = any(kw in text_upper for kw in _ACADEMIC_CONTEXT_MARKERS)
        is_non_id_context = is_academic_context or any(kw in text_upper for kw in _OTHER_NON_ID_MARKERS)
        is_dl_context = any(kw in text_upper for kw in _DL_CONTEXT_MARKERS)
        is_epic_context = any(kw in text_upper for kw in _EPIC_CONTEXT_MARKERS)

        pan_match = re.search(r"\b[A-Z]{5}[0-9]{4}[A-Z]\b", text_upper)
        if pan_match and not is_non_id_context:
            fields["document_number"] = pan_match.group(0)
            fields["document_type_hint"] = "TAX_IDENTITY_PAN"
            fields["raw_matches"].append({"field": "PAN Number", "value": pan_match.group(0)})

        aadhaar_match = re.search(r"\b\d{4}\s\d{4}\s\d{4}\b", text)
        if not aadhaar_match:
            aadhaar_match = re.search(r"\b\d{12}\b", text)
        if aadhaar_match and not is_non_id_context and not is_epic_context and not (pan_match and not is_non_id_context):
            fields["document_number"] = aadhaar_match.group(0)
            fields["document_type_hint"] = "NATIONAL_ID_AADHAAR"
            fields["raw_matches"].append({"field": "Aadhaar Number", "value": aadhaar_match.group(0)})

        dl_match = None
        if (
            is_dl_context
            and not is_non_id_context
            and not is_epic_context
            and not fields["document_number"]
        ):
            dl_match = re.search(
                r"\b([A-Z]{2}[\s-]?\d{2}[\s-]?(?:19|20)\d{2}[\s-]?\d{7})\b",
                text_upper,
            )
            if not dl_match:
                dl_match = re.search(
                    r"(?:DL\s*(?:NO|NUMBER)|LICEN[CS]E\s*(?:NO|NUMBER))[:.\-\s]*([A-Z0-9-]{8,20})\b",
                    text_upper,
                )
            if dl_match:
                dl_num = re.sub(r"\s+", "", dl_match.group(1))
                fields["document_number"] = dl_num
                fields["document_type_hint"] = "DRIVING_LICENCE"
                fields["raw_matches"].append({"field": "Driving Licence Number", "value": dl_num})

        epic_match = None
        if is_epic_context and not is_non_id_context and not fields["document_number"]:
            epic_match = re.search(r"\b([A-Z]{3}[0-9]{7})\b", text_upper)
            if not epic_match:
                epic_match = re.search(r"\b([A-Z]{2}/[0-9]{2}/[0-9]{3}/[0-9]{6})\b", text_upper)
            if epic_match:
                epic_num = epic_match.group(1)
                fields["document_number"] = epic_num
                fields["document_type_hint"] = "OTHER_SUPPORTED_ID"
                fields["raw_matches"].append({"field": "Voter ID / EPIC Number", "value": epic_num})

        passport_match = re.search(r"\b[A-Z][0-9]{7,8}\b", text_upper)
        if (
            passport_match
            and not fields["document_number"]
            and not is_non_id_context
            and not is_dl_context
            and not is_epic_context
            and not dl_match
            and not epic_match
        ):
            fields["document_number"] = passport_match.group(0)
            fields["document_type_hint"] = "PASSPORT"
            fields["raw_matches"].append({"field": "Passport Number", "value": passport_match.group(0)})

        if is_academic_context:
            academic: Dict[str, Any] = {
                "institution_detected": any(
                    kw in text_upper for kw in ("UNIVERSITY", "COLLEGE", "BOARD OF SECONDARY", "INSTITUTE")
                ),
                "semester_detected": "SEMESTER" in text_upper or "EXAMINATION" in text_upper,
                "marks_detected": any(
                    kw in text_upper for kw in ("MARKS OBTAINED", "TOTAL MARKS", "MAXIMUM MARKS", "CGPA", "SGPA")
                ),
                "authenticity_verified": False,
                "verification_scope": "LOCAL_EXTRACTION_ONLY_UNIVERSITY_API_NOT_CONFIGURED",
            }
            reg_match = re.search(
                r"(?:REGISTER\s*(?:NO|NUMBER)|ROLL\s*(?:NO|NUMBER)|REG\.?\s*NO)[:.\-\s]*([A-Z0-9/-]{5,20})",
                text_upper,
            )
            if reg_match:
                academic["register_number"] = reg_match.group(1)

            exam_no_match = re.search(
                r"(?:EXAM(?:INATION)?\s*(?:NO|NUMBER))[:.\-\s]*([A-Z0-9/-]{4,20})",
                text_upper,
            )
            if exam_no_match:
                academic["examination_number"] = exam_no_match.group(1)

            for ln in lines:
                lu = ln.upper()
                if "board_name" not in academic and any(
                    k in lu
                    for k in (
                        "BOARD OF HIGHER SECONDARY",
                        "BOARD OF SECONDARY",
                        "CENTRAL BOARD",
                        "STATE BOARD",
                        "CBSE",
                        "ICSE",
                        "COUNCIL FOR THE INDIAN SCHOOL",
                        "DIRECTORATE OF GOVERNMENT EXAMINATIONS",
                    )
                ):
                    academic["board_name"] = ln.strip()
                if "university_name" not in academic and any(
                    k in lu for k in ("UNIVERSITY", "BOARD OF SECONDARY", "BOARD OF HIGHER SECONDARY")
                ):
                    academic["university_name"] = ln.strip()
                elif "college_name" not in academic and any(
                    k in lu for k in ("COLLEGE", "INSTITUTE OF TECHNOLOGY", "INSTITUTE OF ENGINEERING")
                ):
                    academic["college_name"] = ln.strip()
                if "school_name" not in academic and any(
                    k in lu
                    for k in (
                        "HIGHER SECONDARY SCHOOL",
                        "SENIOR SECONDARY SCHOOL",
                        "SECONDARY SCHOOL",
                        "HIGH SCHOOL",
                        "VIDYALAYA",
                        "MATRICULATION",
                        "PUBLIC SCHOOL",
                        "SCHOOL",
                    )
                ) and "SCHOOL CERTIFICATE" not in lu and "STATEMENT OF MARKS" not in lu:
                    academic["school_name"] = ln.strip()

            issue_match = re.search(
                r"(?:DATE\s+OF\s+ISSUE|ISSUED\s+ON|ISSUE\s+DATE)[:.\-\s]*([0-3]?[0-9][/-][0-1]?[0-9][/-][1-2][0-9]{3}|[0-3]?[0-9]\s+[A-Z]{3,9}\s+(?:19|20)\d{2})",
                text_upper,
            )
            if issue_match:
                academic["date_of_issue"] = issue_match.group(1).strip()

            deg_match = re.search(
                r"(?:DEGREE|COURSE|PROGRAMME|BRANCH)[:.\-\s]*([A-Za-z][A-Za-z0-9.&()\s/-]{2,60})",
                text,
                re.IGNORECASE,
            )
            if deg_match:
                academic["degree_course"] = deg_match.group(1).strip()
            else:
                short_deg = re.search(
                    r"\b(B\.?\s*E\.?|B\.?\s*TECH\.?|B\.?\s*SC\.?|B\.?\s*COM\.?|B\.?\s*A\.?|M\.?\s*E\.?|M\.?\s*TECH\.?|M\.?\s*SC\.?|MCA|MBA|BCA|BBA)\b",
                    text_upper,
                )
                if short_deg:
                    academic["degree_course"] = short_deg.group(1).strip()

            sem_match = re.search(
                r"\bSEMESTER[:.\-\s]*([IVX]{1,4}|[1-8])\b|\b([IVX]{1,4}|[1-8])(?:ST|ND|RD|TH)?\s+SEMESTER\b",
                text_upper,
            )
            if sem_match:
                academic["semester"] = sem_match.group(1) or sem_match.group(2)

            exam_match = re.search(
                r"\b((?:JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|SEPT|OCT|NOV|DEC)[A-Z]*(?:\s*[/&-]\s*(?:JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|SEPT|OCT|NOV|DEC)[A-Z]*)?\s+(?:19|20)\d{2})\b",
                text_upper,
            )
            if exam_match:
                academic["exam_month_year"] = exam_match.group(1).strip()
                yr = re.search(r"((?:19|20)\d{2})", academic["exam_month_year"])
                if yr:
                    academic["exam_year"] = yr.group(1)
            else:
                yr_match = re.search(
                    r"(?:YEAR\s+OF\s+EXAM(?:INATION)?|EXAM\s+YEAR)[:.\-\s]*((?:19|20)\d{2})\b",
                    text_upper,
                )
                if yr_match:
                    academic["exam_year"] = yr_match.group(1)

            # Subject row extraction: conservative pattern requiring subject code + numeric marks
            subjects: List[Dict[str, Any]] = []
            seen_codes: Dict[str, int] = {}
            subj_re = re.compile(
                r"^\s*([A-Z]{2,5}\d{3,4}[A-Z]?)\s+([A-Za-z][A-Za-z0-9&(),.\-\s]{2,55}?)\s+(\d{1,3})\s+(\d{2,3})(?:\s+(PASS|FAIL|RA|AB|P|F))?\s*$",
                re.IGNORECASE,
            )
            for ln in lines:
                sm = subj_re.match(ln)
                if sm:
                    code = sm.group(1).upper()
                    obt = int(sm.group(3))
                    mx = int(sm.group(4))
                    if mx > 0 and obt <= mx:
                        seen_codes[code] = seen_codes.get(code, 0) + 1
                        entry: Dict[str, Any] = {
                            "subject_code": code,
                            "subject_name": sm.group(2).strip(),
                            "marks_obtained": obt,
                            "max_marks": mx,
                        }
                        if sm.group(5):
                            entry["result"] = sm.group(5).upper()
                        subjects.append(entry)
            if subjects:
                academic["subjects"] = subjects
                dup_codes = sorted([c for c, cnt in seen_codes.items() if cnt > 1])
                if dup_codes:
                    academic["duplicate_subject_codes"] = dup_codes

            # Explicit total marks line only (never invent missing totals)
            tot_pair = re.search(
                r"(?:GRAND\s+TOTAL|TOTAL\s+MARKS|TOTAL)[:.\-\s]*(\d{1,4})\s*(?:/|OF)\s*(\d{2,4})",
                text_upper,
            )
            if tot_pair:
                academic["total_marks_obtained"] = int(tot_pair.group(1))
                academic["total_max_marks"] = int(tot_pair.group(2))
            else:
                tot_obt = re.search(r"(?:GRAND\s+TOTAL|TOTAL\s+MARKS)[:.\-\s]*(\d{1,4})\b", text_upper)
                tot_max = re.search(r"MAXIMUM\s+MARKS[:.\-\s]*(\d{2,4})\b", text_upper)
                if tot_obt:
                    academic["total_marks_obtained"] = int(tot_obt.group(1))
                if tot_max:
                    academic["total_max_marks"] = int(tot_max.group(1))

            # Arithmetic consistency check ONLY when both subject rows and explicit total exist
            if subjects and "total_marks_obtained" in academic:
                computed_sum = sum(s["marks_obtained"] for s in subjects)
                computed_max = sum(s["max_marks"] for s in subjects)
                academic["computed_subject_sum"] = computed_sum
                academic["computed_subject_max_sum"] = computed_max
                if computed_sum == academic["total_marks_obtained"] and (
                    "total_max_marks" not in academic or computed_max == academic["total_max_marks"]
                ):
                    academic["total_arithmetic_check"] = "MATCH"
                else:
                    academic["total_arithmetic_check"] = "MISMATCH"
            else:
                academic["total_arithmetic_check"] = "NOT_AVAILABLE"

            res_match = re.search(
                r"RESULT[:.\-\s]*(PASS|FAIL|FIRST\s+CLASS\s+WITH\s+DISTINCTION|FIRST\s+CLASS|SECOND\s+CLASS|DISTINCTION|WITHHELD)",
                text_upper,
            )
            if res_match:
                academic["result_status"] = re.sub(r"\s+", " ", res_match.group(1)).strip()

            cgpa_match = re.search(r"\bCGPA[:.\-\s]*(\d{1,2}(?:\.\d{1,2})?)\b", text_upper)
            if cgpa_match:
                val = float(cgpa_match.group(1))
                if 0.0 <= val <= 10.0:
                    academic["cgpa"] = val
            sgpa_match = re.search(r"\bSGPA[:.\-\s]*(\d{1,2}(?:\.\d{1,2})?)\b", text_upper)
            if sgpa_match:
                val = float(sgpa_match.group(1))
                if 0.0 <= val <= 10.0:
                    academic["sgpa"] = val
            grade_match = re.search(r"\bGRADE[:.\-\s]*(O|A\+|A|B\+|B|C|D|E|F|U|S)(?![A-Za-z0-9+])", text_upper)
            if grade_match:
                academic["grade"] = grade_match.group(1)

            fields["academic_metadata"] = academic

        dob_patterns = [
            r"(?:DOB|Date of Birth|Birth Date)[:\s]*([0-3]?[0-9][/-][0-1]?[0-9][/-][1-2][0-9]{3})",
            r"\b([0-3][0-9][/-][0-1][0-9][/-][1-2][0-9]{3})\b",
            r"\b([1-2][0-9]{3}[/-][0-1][0-9][/-][0-3][0-9])\b",
        ]
        for pat in dob_patterns:
            dob_match = re.search(pat, text, re.IGNORECASE)
            if dob_match:
                fields["dob"] = dob_match.group(1)
                fields["raw_matches"].append({"field": "DOB", "value": dob_match.group(1)})
                break

        gender_match = re.search(r"\b(FEMALE|MALE|TRANSGENDER)\b", text_upper)
        if gender_match:
            fields["gender"] = gender_match.group(1)
            fields["raw_matches"].append({"field": "Gender", "value": gender_match.group(1)})

        for idx, line in enumerate(lines):
            line_upper = line.upper()
            if "NAME" in line_upper and not any(k in line_upper for k in ["FATHER", "HUSBAND", "GOVT", "INDIA"]):
                name_candidate = re.sub(r"(?i)(?:student|candidate)?\s*name[:\s]*", "", line).strip()
                if len(name_candidate) >= 3 and not any(c.isdigit() for c in name_candidate):
                    fields["name"] = name_candidate
                    break
                if idx + 1 < len(lines) and len(lines[idx + 1]) >= 3:
                    next_line = lines[idx + 1].strip()
                    if not any(c.isdigit() for c in next_line):
                        fields["name"] = next_line
                        break

        if not fields["name"]:
            skip_words = {
                "GOVERNMENT", "INDIA", "INCOME", "TAX", "DEPARTMENT",
                "REPUBLIC", "PASSPORT", "DRIVING", "LICENCE", "LICENSE",
                "ELECTION", "COMMISSION", "ELECTOR", "ELECTORS", "VOTER", "EPIC",
                "INVOICE", "SUBTOTAL", "BILL", "RECEIPT",
                "UNREADABLE", "ILLEGIBLE", "BLURRED", "UNKNOWN", "ERROR",
                "SAMPLE", "TEST", "TEXT", "MARKSHEET", "STATEMENT", "MARKS",
                "UNIVERSITY", "SEMESTER", "EXAMINATION", "TRANSPORT",
                "BOARD", "HIGHER", "SECONDARY", "SCHOOL", "COLLEGE",
                "CERTIFICATE", "RESULT", "PASS", "FAIL", "GRADE", "SHEET",
                "CARD", "TOTAL", "MAXIMUM", "OBTAINED", "DISTINCTION",
                "WITHHELD", "SUBJECT", "REGISTER", "NUMBER", "DATE", "ISSUE",
            }
            for line in lines:
                cleaned = re.sub(r"[^A-Za-z\s]", "", line).strip()
                words = cleaned.split()
                if 2 <= len(words) <= 4 and not any(w.upper() in skip_words for w in words):
                    fields["name"] = cleaned
                    break

        # Normalized comparison values, heuristic field confidence, and missing vs OCR-failed flags
        # (never mutates original extracted_text or raw field strings).
        def _norm_str(val: Any) -> Optional[str]:
            if val is None or not str(val).strip():
                return None
            return re.sub(r"\s+", " ", str(val)).strip().upper()

        ocr_empty = len(text.strip()) == 0
        normalized_fields: Dict[str, Optional[str]] = {
            "name": _norm_str(fields.get("name")),
            "dob": _norm_str(fields.get("dob")),
            "document_number": _norm_str(fields.get("document_number")),
        }
        field_confidence: Dict[str, float] = {}
        field_status: Dict[str, str] = {}
        for fk in ("name", "dob", "document_number"):
            present = bool(fields.get(fk))
            field_status[fk] = "EXTRACTED" if present else ("OCR_FAILED" if ocr_empty else "MISSING_NOT_FOUND")
            field_confidence[fk] = 0.75 if (present and fk == "document_number") else (0.65 if present else 0.0)

        acad_meta = fields.get("academic_metadata") if isinstance(fields.get("academic_metadata"), dict) else None
        if acad_meta is not None:
            for ak in (
                "register_number",
                "examination_number",
                "school_name",
                "board_name",
                "exam_year",
                "date_of_issue",
                "result_status",
            ):
                aval = acad_meta.get(ak)
                normalized_fields[ak] = _norm_str(aval)
                field_status[ak] = (
                    "EXTRACTED"
                    if (aval is not None and str(aval).strip())
                    else ("OCR_FAILED" if ocr_empty else "MISSING_NOT_FOUND")
                )
                field_confidence[ak] = 0.70 if (aval is not None and str(aval).strip()) else 0.0
            has_subjects = bool(acad_meta.get("subjects"))
            field_status["subjects"] = "EXTRACTED" if has_subjects else ("OCR_FAILED" if ocr_empty else "MISSING_NOT_FOUND")
            field_confidence["subjects"] = 0.70 if has_subjects else 0.0
            has_total = "total_marks_obtained" in acad_meta
            field_status["total_marks"] = "EXTRACTED" if has_total else ("OCR_FAILED" if ocr_empty else "MISSING_NOT_FOUND")
            field_confidence["total_marks"] = 0.75 if has_total else 0.0

        fields["normalized_fields"] = normalized_fields
        fields["field_confidence"] = field_confidence
        fields["field_status"] = field_status
        fields["field_confidence_scope"] = "HEURISTIC_PATTERN_PRESENCE_NOT_AUTHENTICITY_PROOF"

        return fields


ocr_service = OCRService()

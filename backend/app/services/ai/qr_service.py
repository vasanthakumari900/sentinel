import logging
import re
import time
import xml.etree.ElementTree as ET
import zlib
from typing import Any, Dict, List, Optional, Tuple
import cv2
import numpy as np

logger = logging.getLogger("sentinel.qr")

# Bounded resource and cascade safeguards
MAX_INPUT_DIMENSION = 2400
MAX_WORKING_DIMENSION = 1600
MAX_SCALED_DIMENSION = 2400
MIN_IMAGE_DIMENSION = 16
MAX_PREPROCESSING_ATTEMPTS = 14
MAX_ROI_CANDIDATES = 4
MAX_TOTAL_ATTEMPTS = 24
MAX_DECODE_BUDGET_SEC = 1.5
MAX_DECODED_PREVIEW_LEN = 300
MAX_SECURE_QR_DIGITS = 8192
MAX_ZLIB_DECOMPRESSED_BYTES = 65536

_AADHAAR_FULL_RE = re.compile(r"^\d{12}$")
_AADHAAR_MASKED_RE = re.compile(r"^(?:[X*]{4}[\s-]?[X*]{4}|[X*]{4,8})[\s-]?(\d{4})$", re.IGNORECASE)
_PAN_RE = re.compile(r"^[A-Z]{5}[0-9]{4}[A-Z]$")
_PASSPORT_RE = re.compile(r"^[A-Z][0-9]{7,8}$")
_GENERIC_ALNUM_ID_RE = re.compile(r"^[A-Z0-9]{5,20}$")


def _mask_identifier_for_output(value: str) -> str:
    """Masks sensitive identifiers while leaving at most the trailing characters for diagnostics."""
    compact = re.sub(r"\s+", "", str(value)).upper()
    if len(compact) <= 4:
        return "****"
    return "*" * (len(compact) - 4) + compact[-4:]


def _redact_payload_preview(text: str) -> str:
    """Redacts potential PII tokens before placing decoded payload snippets into API responses."""
    if not text:
        return ""
    redacted = re.sub(
        r"\b(\d{4})[\s-]?(\d{4})[\s-]?(\d{4})\b",
        lambda m: f"XXXX-XXXX-{m.group(3)}",
        text,
    )
    redacted = re.sub(
        r"\b([A-Z]{5})([0-9]{4})([A-Z])\b",
        lambda m: f"*****{m.group(2)}{m.group(3)}",
        redacted,
        flags=re.IGNORECASE,
    )
    redacted = re.sub(
        r'\b(uid|name|dob|yob)\s*=\s*"([^"]*)"',
        lambda m: (
            f'{m.group(1)}="{_mask_identifier_for_output(m.group(2))}"'
            if m.group(1).lower() == "uid"
            else f'{m.group(1)}="[REDACTED]"'
        ),
        redacted,
        flags=re.IGNORECASE,
    )
    redacted = re.sub(
        r"(?i)\b(NAME|DOB|YOB|FATHER|ADDRESS)\s*[:=]\s*([^;|\r\n]+)",
        lambda m: f"{m.group(1).upper()}:[REDACTED]",
        redacted,
    )
    redacted = re.sub(
        r"(?i)\b(UID|ID|DOC|DOCUMENT_NUMBER|PAN|PASSPORT)\s*[:=]\s*([^;|\r\n]+)",
        lambda m: f"{m.group(1).upper()}:{_mask_identifier_for_output(m.group(2))}",
        redacted,
    )
    if len(redacted) > MAX_DECODED_PREVIEW_LEN:
        return redacted[:MAX_DECODED_PREVIEW_LEN] + "..."
    return redacted


class QRBarcodeService:
    def __init__(self):
        self.qr_detector = cv2.QRCodeDetector()
        try:
            self.barcode_detector = cv2.barcode.BarcodeDetector()
        except Exception:
            self.barcode_detector = None

    @staticmethod
    def _sanitize_input_image(image_bgr: Any) -> Tuple[Optional[np.ndarray], Optional[str]]:
        """Validates image buffer and bounds resolution to protect memory and CPU time."""
        if image_bgr is None or not isinstance(image_bgr, np.ndarray):
            return None, "Invalid or empty image buffer."
        if image_bgr.size == 0 or image_bgr.ndim not in (2, 3):
            return None, "Malformed image dimensions."

        h, w = image_bgr.shape[:2]
        if h < MIN_IMAGE_DIMENSION or w < MIN_IMAGE_DIMENSION:
            return None, "Image resolution below minimum QR detection threshold."
        if image_bgr.ndim == 3 and image_bgr.shape[2] not in (1, 3, 4):
            return None, "Unsupported image channel layout."

        working = image_bgr
        if working.dtype != np.uint8:
            working = np.clip(working, 0, 255).astype(np.uint8)
        if working.ndim == 3 and working.shape[2] == 4:
            working = cv2.cvtColor(working, cv2.COLOR_BGRA2BGR)
        elif working.ndim == 3 and working.shape[2] == 1:
            working = working[:, :, 0]

        max_dim = max(h, w)
        if max_dim > MAX_INPUT_DIMENSION or max_dim > MAX_WORKING_DIMENSION:
            target = MAX_WORKING_DIMENSION
            scale = target / float(max_dim)
            new_w = max(MIN_IMAGE_DIMENSION, int(round(w * scale)))
            new_h = max(MIN_IMAGE_DIMENSION, int(round(h * scale)))
            working = cv2.resize(working, (new_w, new_h), interpolation=cv2.INTER_AREA)

        return working, None

    @staticmethod
    def _add_quiet_zone(image: np.ndarray, pad: int = 16) -> np.ndarray:
        """Adds white quiet-zone padding around images or tightly cropped QR patches."""
        border_val: Any = (255, 255, 255) if image.ndim == 3 else 255
        return cv2.copyMakeBorder(image, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=border_val)

    @staticmethod
    def _unsharp_mask(gray: np.ndarray) -> np.ndarray:
        blurred = cv2.GaussianBlur(gray, (0, 0), sigmaX=1.2)
        return cv2.addWeighted(gray, 1.5, blurred, -0.5, 0)

    @staticmethod
    def _is_plausible_qr_quad(pts: Any) -> bool:
        """Validates that detected QR corner points form a convex, non-degenerate square-like quad."""
        if pts is None:
            return False
        arr = np.asarray(pts, dtype=np.float32).reshape(-1, 2)
        if arr.shape != (4, 2):
            return False
        if not cv2.isContourConvex(arr.astype(np.int32)):
            return False
        area = float(cv2.contourArea(arr))
        if area < 600.0:
            return False
        edges = [float(np.linalg.norm(arr[(i + 1) % 4] - arr[i])) for i in range(4)]
        min_e, max_e = min(edges), max(edges)
        if min_e < 24.0 or (max_e / max(min_e, 1e-5)) > 2.2:
            return False
        return True

    def _decode_single_candidate(
        self, candidate: np.ndarray, track_geometry: bool = True
    ) -> Tuple[str, bool]:
        """Runs OpenCV single and multi-QR detectors on one preprocessed array."""
        geometry_seen = False
        try:
            val, pts, _ = self.qr_detector.detectAndDecode(candidate)
            if track_geometry and self._is_plausible_qr_quad(pts):
                geometry_seen = True
            if val and val.strip():
                return val.strip(), True
        except Exception as exc:
            logger.debug("QR single-detect failed: %s", type(exc).__name__)

        try:
            ok, vals, m_pts, _ = self.qr_detector.detectAndDecodeMulti(candidate)
            if ok and vals:
                for item in vals:
                    if item and item.strip():
                        return item.strip(), True
            if track_geometry and ok and m_pts is not None:
                for quad in m_pts:
                    if self._is_plausible_qr_quad(quad):
                        geometry_seen = True
                        break
        except Exception as exc:
            logger.debug("QR multi-detect failed: %s", type(exc).__name__)

        return "", geometry_seen

    @staticmethod
    def _propose_roi_candidates(gray: np.ndarray) -> List[np.ndarray]:
        """Extracts up to MAX_ROI_CANDIDATES likely square QR patches from a document surface."""
        h, w = gray.shape[:2]
        img_area = float(h * w)
        if img_area <= 0:
            return []

        proposals: List[Tuple[float, Tuple[int, int, int, int]]] = []
        seen_boxes: List[Tuple[int, int, int, int]] = []

        # Combine Otsu and morphological gradient contours to locate dense square QR regions
        blurred = cv2.GaussianBlur(gray, (5, 5), 0)
        grad_x = cv2.Sobel(blurred, cv2.CV_32F, 1, 0, ksize=3)
        grad_y = cv2.Sobel(blurred, cv2.CV_32F, 0, 1, ksize=3)
        grad_mag = cv2.convertScaleAbs(cv2.magnitude(grad_x, grad_y))
        _, edges = cv2.threshold(grad_mag, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (11, 11))
        closed = cv2.morphologyEx(edges, cv2.MORPH_CLOSE, kernel)

        contours, _ = cv2.findContours(closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        for cnt in contours:
            x, y, bw, bh = cv2.boundingRect(cnt)
            if bw < 28 or bh < 28:
                continue
            box_area = float(bw * bh)
            area_ratio = box_area / img_area
            if area_ratio < 0.008 or area_ratio > 0.85:
                continue
            aspect = bw / float(bh)
            if not (0.65 <= aspect <= 1.55):
                continue
            # Prefer near-square regions with solid area
            score = box_area * (1.0 - min(0.5, abs(1.0 - aspect)))
            proposals.append((score, (x, y, bw, bh)))

        proposals.sort(key=lambda item: item[0], reverse=True)
        rois: List[np.ndarray] = []
        for _, (x, y, bw, bh) in proposals:
            # Skip near-duplicate overlapping boxes
            duplicate = False
            for sx, sy, sbw, sbh in seen_boxes:
                if abs(x - sx) < 20 and abs(y - sy) < 20 and abs(bw - sbw) < 30:
                    duplicate = True
                    break
            if duplicate:
                continue
            seen_boxes.append((x, y, bw, bh))
            pad = max(12, int(max(bw, bh) * 0.12))
            x0, y0 = max(0, x - pad), max(0, y - pad)
            x1, y1 = min(w, x + bw + pad), min(h, y + bh + pad)
            crop = gray[y0:y1, x0:x1]
            if crop.size > 0:
                rois.append(crop)
            if len(rois) >= MAX_ROI_CANDIDATES:
                break
        return rois

    def _try_decode_qr(self, working_bgr: np.ndarray) -> Tuple[str, bool, Dict[str, Any]]:
        """Runs a strictly bounded multi-stage decoding cascade with resource limits."""
        t_start = time.perf_counter()
        attempts = 0
        preprocessing_attempts = 0
        geometry_seen = False

        gray = cv2.cvtColor(working_bgr, cv2.COLOR_BGR2GRAY) if working_bgr.ndim == 3 else working_bgr
        h, w = gray.shape[:2]
        max_dim = max(h, w)

        def _within_budget(is_preproc: bool = True) -> bool:
            if attempts >= MAX_TOTAL_ATTEMPTS:
                return False
            if is_preproc and preprocessing_attempts >= MAX_PREPROCESSING_ATTEMPTS:
                return False
            return (time.perf_counter() - t_start) < MAX_DECODE_BUDGET_SEC

        def _attempt(
            img: np.ndarray, stage: str, is_preproc: bool = True, track_geometry: bool = True
        ) -> Optional[str]:
            nonlocal attempts, preprocessing_attempts, geometry_seen
            if not _within_budget(is_preproc):
                return None
            attempts += 1
            if is_preproc:
                preprocessing_attempts += 1
            val, geom = self._decode_single_candidate(img, track_geometry=track_geometry)
            geometry_seen = geometry_seen or geom
            if val:
                return val
            return None

        # Stage 1: Fast baseline + contrast + quiet-zone padding
        clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(gray)
        for img_cand, is_prep in (
            (working_bgr, False),
            (gray, False),
            (self._add_quiet_zone(gray, 16), True),
            (clahe, True),
        ):
            decoded = _attempt(img_cand, "stage1", is_preproc=is_prep)
            if decoded:
                return decoded, True, {"attempts": attempts, "stage": "baseline"}

        # Stage 2: Bounded multi-resolution rescaling (downscale large images, upscale small/scaled QRs)
        scale_candidates: List[np.ndarray] = []
        if max_dim > 1000:
            s_down = 800.0 / float(max_dim)
            scale_candidates.append(cv2.resize(gray, None, fx=s_down, fy=s_down, interpolation=cv2.INTER_AREA))
        for factor, interp in ((1.5, cv2.INTER_LINEAR), (2.0, cv2.INTER_CUBIC), (3.0, cv2.INTER_CUBIC)):
            if int(max_dim * factor) <= MAX_SCALED_DIMENSION:
                scale_candidates.append(cv2.resize(gray, None, fx=factor, fy=factor, interpolation=interp))

        for sc_img in scale_candidates:
            decoded = _attempt(sc_img, "stage2_scale", is_preproc=True)
            if decoded:
                return decoded, True, {"attempts": attempts, "stage": "rescaled"}

        # Stage 3: Compression sharpening, binarization, noise smoothing, inversion
        sharpened = self._unsharp_mask(gray)
        up2 = (
            cv2.resize(gray, None, fx=2.0, fy=2.0, interpolation=cv2.INTER_CUBIC)
            if int(max_dim * 2.0) <= MAX_SCALED_DIMENSION
            else gray
        )
        up2_sharp = self._unsharp_mask(up2)
        _, up2_otsu = cv2.threshold(up2_sharp, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        up2_adapt = cv2.adaptiveThreshold(up2, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 31, 5)
        denoised_otsu = cv2.threshold(
            cv2.medianBlur(up2, 3), 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU
        )[1]
        inverted = cv2.bitwise_not(gray)

        for prep_img, track_geom in (
            (sharpened, False),
            (up2_otsu, False),
            (up2_adapt, False),
            (denoised_otsu, False),
            (inverted, False),
        ):
            decoded = _attempt(prep_img, "stage3_filter", is_preproc=True, track_geometry=track_geom)
            if decoded:
                return decoded, True, {"attempts": attempts, "stage": "enhanced"}

        # Stage 4: Bounded localized ROI cropping + rotation/curved fallbacks
        for roi in self._propose_roi_candidates(gray):
            if not _within_budget(is_preproc=False):
                break
            rh, rw = roi.shape[:2]
            roi_proc = roi
            if max(rh, rw) < 300:
                scale_up = min(3.0, 320.0 / float(max(rh, rw)))
                roi_proc = cv2.resize(roi, None, fx=scale_up, fy=scale_up, interpolation=cv2.INTER_CUBIC)
            roi_pad = self._add_quiet_zone(roi_proc, 16)
            _, roi_otsu = cv2.threshold(self._unsharp_mask(roi_pad), 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
            for cand in (roi_pad, roi_otsu):
                decoded = _attempt(cand, "stage4_roi", is_preproc=False, track_geometry=False)
                if decoded:
                    return decoded, True, {"attempts": attempts, "stage": "roi"}

        if (time.perf_counter() - t_start) < MAX_DECODE_BUDGET_SEC and attempts < MAX_TOTAL_ATTEMPTS:
            for rot_code in (cv2.ROTATE_90_CLOCKWISE, cv2.ROTATE_180, cv2.ROTATE_90_COUNTERCLOCKWISE):
                if attempts >= MAX_TOTAL_ATTEMPTS or (time.perf_counter() - t_start) >= MAX_DECODE_BUDGET_SEC:
                    break
                rot_img = cv2.rotate(gray, rot_code)
                decoded = _attempt(rot_img, "stage4_rotate", is_preproc=False, track_geometry=False)
                if decoded:
                    return decoded, True, {"attempts": attempts, "stage": "rotated"}

        if hasattr(self.qr_detector, "detectAndDecodeCurved") and attempts < MAX_TOTAL_ATTEMPTS:
            if (time.perf_counter() - t_start) < MAX_DECODE_BUDGET_SEC:
                try:
                    attempts += 1
                    val, _, _ = self.qr_detector.detectAndDecodeCurved(gray)
                    if val and val.strip():
                        return val.strip(), True, {"attempts": attempts, "stage": "curved"}
                except Exception as exc:
                    logger.debug("Curved QR fallback failed: %s", type(exc).__name__)

        return "", geometry_seen, {"attempts": attempts, "stage": "exhausted"}

    @staticmethod
    def _inspect_aadhaar_secure_numeric(decoded_text: str) -> Tuple[str, bool, str]:
        """
        Safely checks whether a large numeric payload matches a zlib-compressed delimiter container.
        Never uses numeric length alone to claim Aadhaar Secure QR identity or signature validity.
        """
        if len(decoded_text) > MAX_SECURE_QR_DIGITS:
            return "UNSUPPORTED_NUMERIC_PAYLOAD", False, "NOT_APPLICABLE"

        try:
            payload_int = int(decoded_text)
            if payload_int <= 0:
                return "UNSUPPORTED_NUMERIC_PAYLOAD", False, "NOT_APPLICABLE"
            byte_len = max(1, (payload_int.bit_length() + 7) // 8)
            raw_bytes = payload_int.to_bytes(byte_len, byteorder="big")
            decomp = zlib.decompressobj()
            inflated = decomp.decompress(raw_bytes, MAX_ZLIB_DECOMPRESSED_BYTES + 1)
            if len(inflated) > MAX_ZLIB_DECOMPRESSED_BYTES or not decomp.eof:
                return "UNSUPPORTED_NUMERIC_PAYLOAD", False, "NOT_APPLICABLE"
        except Exception:
            return "UNSUPPORTED_NUMERIC_PAYLOAD", False, "NOT_APPLICABLE"

        # Verify UIDAI Secure QR byte-delimiter container layout (typically >= 3 0xFF delimiters + V-prefix/fields)
        if inflated.count(b"\xff") >= 3 and len(inflated) >= 20:
            return "SECURE_QR_UNVERIFIED_CONTAINER", True, "NOT_SUPPORTED_UNVERIFIED_SIGNATURE"
        return "UNSUPPORTED_NUMERIC_PAYLOAD", False, "NOT_APPLICABLE"

    @staticmethod
    def _parse_key_value_payload(decoded_text: str) -> Dict[str, str]:
        """Extracts normalized fields from delimited KEY:VALUE or KEY=VALUE QR payloads."""
        parsed: Dict[str, str] = {}
        key_aliases = {
            "uid": "uid",
            "aadhaar": "uid",
            "id": "doc_id",
            "id_no": "doc_id",
            "idno": "doc_id",
            "doc": "doc_id",
            "doc_no": "doc_id",
            "document_number": "doc_id",
            "pan": "doc_id",
            "passport": "doc_id",
            "passport_no": "doc_id",
            "name": "name",
            "dob": "dob",
            "yob": "yob",
            "gender": "gender",
        }
        segments = re.split(r"[;\r\n|]+", decoded_text)
        for seg in segments:
            seg = seg.strip()
            if not seg:
                continue
            match = re.match(r"^([A-Za-z_ ]{2,24})\s*[:=]\s*(.+)$", seg)
            if not match:
                continue
            raw_key = re.sub(r"\s+", "_", match.group(1).strip().lower())
            canon_key = key_aliases.get(raw_key)
            val = match.group(2).strip()
            if canon_key and val:
                parsed[canon_key] = val
        return parsed

    def _inspect_payload(self, decoded_text: str) -> Dict[str, Any]:
        """Classifies payload format, syntactic validity, cryptographic state, and extracted tokens."""
        stripped = decoded_text.strip()
        if len(stripped) <= 10 or not any(ch.isalnum() for ch in stripped):
            return {
                "payload_format": "UNREADABLE_OR_EMPTY",
                "structure_valid": False,
                "cryptographic_verification": "NOT_APPLICABLE",
                "fields": {},
            }

        lowered = stripped.lower()
        looks_like_aadhaar_xml = "<printletterbarcodedata" in lowered or (
            stripped.startswith("<") and "printletterbarcodedata" in lowered
        )
        if looks_like_aadhaar_xml:
            if "<!doctype" in lowered or "<!entity" in lowered:
                return {
                    "payload_format": "AADHAAR_XML_MALFORMED",
                    "structure_valid": False,
                    "cryptographic_verification": "NOT_APPLICABLE",
                    "fields": {},
                }
            try:
                root = ET.fromstring(stripped)
            except ET.ParseError:
                return {
                    "payload_format": "AADHAAR_XML_MALFORMED",
                    "structure_valid": False,
                    "cryptographic_verification": "NOT_APPLICABLE",
                    "fields": {},
                }

            if root.tag.split("}")[-1] != "PrintLetterBarcodeData":
                return {
                    "payload_format": "AADHAAR_XML_MALFORMED",
                    "structure_valid": False,
                    "cryptographic_verification": "NOT_APPLICABLE",
                    "fields": {},
                }

            xml_fields: Dict[str, str] = {}
            for attr in ("uid", "name", "dob", "yob", "gender"):
                val = root.attrib.get(attr)
                if val and val.strip():
                    xml_fields[attr] = val.strip()
            return {
                "payload_format": "AADHAAR_XML_PLAIN",
                "structure_valid": bool(xml_fields),
                "cryptographic_verification": "NOT_SUPPORTED_PLAIN_PAYLOAD",
                "fields": xml_fields,
            }

        if stripped.isdigit() and len(stripped) >= 40:
            fmt, struct_ok, crypto_state = self._inspect_aadhaar_secure_numeric(stripped)
            return {
                "payload_format": fmt,
                "structure_valid": struct_ok,
                "cryptographic_verification": crypto_state,
                "fields": {},
            }

        kv_fields = self._parse_key_value_payload(stripped)
        if len(kv_fields) >= 2 or (len(kv_fields) == 1 and any(k in kv_fields for k in ("uid", "doc_id"))):
            return {
                "payload_format": "KEY_VALUE_STRUCTURED",
                "structure_valid": True,
                "cryptographic_verification": "NOT_SUPPORTED_PLAIN_PAYLOAD",
                "fields": kv_fields,
            }

        return {
            "payload_format": "PLAIN_TEXT",
            "structure_valid": True,
            "cryptographic_verification": "NOT_SUPPORTED_PLAIN_PAYLOAD",
            "fields": {},
        }

    @staticmethod
    def _classify_identifier(raw_value: Optional[str], doc_type_hint: Optional[str] = None) -> Dict[str, Any]:
        """Classifies document identifiers cleanly by scheme without enforcing Aadhaar rules on non-UID docs."""
        if raw_value is None or not str(raw_value).strip():
            return {"kind": "MISSING", "normalized": "", "last4": ""}

        raw_str = str(raw_value).strip()
        compact = re.sub(r"[\s-]+", "", raw_str).upper()
        if not compact:
            return {"kind": "MISSING", "normalized": "", "last4": ""}

        # Identify PAN and Passport unambiguously first so UID masking logic is never applied to them
        if _PAN_RE.match(compact):
            return {"kind": "PAN", "normalized": compact, "last4": compact[-4:]}
        if doc_type_hint == "TAX_IDENTITY_PAN":
            return {"kind": "MALFORMED_PAN", "normalized": compact, "last4": ""}

        if _PASSPORT_RE.match(compact) or (doc_type_hint == "PASSPORT" and _GENERIC_ALNUM_ID_RE.match(compact)):
            return {"kind": "PASSPORT", "normalized": compact, "last4": compact[-4:]}
        if doc_type_hint == "PASSPORT":
            return {"kind": "MALFORMED_PASSPORT", "normalized": compact, "last4": ""}

        # Aadhaar masked format allowed ONLY when not non-Aadhaar doc type
        masked_match = _AADHAAR_MASKED_RE.match(raw_str)
        if masked_match and doc_type_hint in (None, "NATIONAL_ID_AADHAAR"):
            last4 = masked_match.group(1)
            return {"kind": "AADHAAR_MASKED", "normalized": f"XXXX{last4}", "last4": last4}

        if _AADHAAR_FULL_RE.match(compact) and doc_type_hint in (None, "NATIONAL_ID_AADHAAR"):
            return {"kind": "AADHAAR_FULL", "normalized": compact, "last4": compact[-4:]}

        if doc_type_hint == "NATIONAL_ID_AADHAAR":
            return {"kind": "MALFORMED_UID", "normalized": compact, "last4": ""}

        if _GENERIC_ALNUM_ID_RE.match(compact) and any(ch.isdigit() for ch in compact):
            return {"kind": "GENERIC_ID", "normalized": compact, "last4": compact[-4:]}

        return {"kind": "MALFORMED_ID", "normalized": compact, "last4": ""}

    def _extract_plain_text_identifier(self, decoded_text: str, ocr_kind: str) -> Dict[str, Any]:
        """Searches decoded unstructured text for discrete identifier tokens (never bare substring checks)."""
        upper = decoded_text.upper()
        # Look for masked Aadhaar only if checking Aadhaar
        if ocr_kind in ("AADHAAR_FULL", "AADHAAR_MASKED", "MALFORMED_UID"):
            m_mask = re.search(r"(?<![A-Z0-9])([X*]{4}[\s-]?[X*]{4}|[X*]{4,8})[\s-]?(\d{4})(?![A-Z0-9])", upper)
            if m_mask:
                return {"kind": "AADHAAR_MASKED", "normalized": f"XXXX{m_mask.group(2)}", "last4": m_mask.group(2)}
            m_uid = re.search(r"(?<!\d)(\d{4}[\s-]?\d{4}[\s-]?\d{4})(?!\d)", upper)
            if m_uid:
                digits = re.sub(r"[\s-]+", "", m_uid.group(1))
                return {"kind": "AADHAAR_FULL", "normalized": digits, "last4": digits[-4:]}

        m_pan = re.search(r"(?<![A-Z0-9])([A-Z]{5}[0-9]{4}[A-Z])(?![A-Z0-9])", upper)
        if m_pan:
            return {"kind": "PAN", "normalized": m_pan.group(1), "last4": m_pan.group(1)[-4:]}

        m_pass = re.search(r"(?<![A-Z0-9])([A-Z][0-9]{7,8})(?![A-Z0-9])", upper)
        if m_pass:
            return {"kind": "PASSPORT", "normalized": m_pass.group(1), "last4": m_pass.group(1)[-4:]}

        # Check explicit 12-digit conflicts even if OCR expects PAN/Passport or vice-versa
        m_12 = re.search(r"(?<!\d)(\d{12})(?!\d)", re.sub(r"\s+", "", upper))
        if m_12:
            val = m_12.group(1)
            return {"kind": "AADHAAR_FULL", "normalized": val, "last4": val[-4:]}

        return {"kind": "MISSING", "normalized": "", "last4": ""}

    def _compare_identifiers(
        self,
        ocr_doc_num: Optional[str],
        doc_type_hint: Optional[str],
        payload_info: Dict[str, Any],
        decoded_text: str,
        matched: List[str],
        mismatched: List[str],
    ) -> str:
        """Performs strict identifier verification returning a discrete uid/id status."""
        ocr_id = self._classify_identifier(ocr_doc_num, doc_type_hint)
        fields = payload_info["fields"]

        raw_qr_id = fields.get("uid") or fields.get("doc_id")
        qr_hint = "NATIONAL_ID_AADHAAR" if fields.get("uid") else doc_type_hint
        if raw_qr_id is not None:
            qr_id = self._classify_identifier(raw_qr_id, qr_hint)
        elif payload_info["payload_format"] in ("PLAIN_TEXT", "KEY_VALUE_STRUCTURED"):
            qr_id = self._extract_plain_text_identifier(decoded_text, ocr_id["kind"])
            if qr_id["kind"] == "MISSING" and ocr_id["kind"] == "GENERIC_ID":
                tok_re = rf"(?<![A-Z0-9]){re.escape(ocr_id['normalized'])}(?![A-Z0-9])"
                if re.search(tok_re, re.sub(r"[\s-]+", "", decoded_text).upper()):
                    qr_id = {"kind": "GENERIC_ID", "normalized": ocr_id["normalized"], "last4": ocr_id["last4"]}
        else:
            qr_id = {"kind": "MISSING", "normalized": "", "last4": ""}

        # No document number present on either side
        if ocr_id["kind"] == "MISSING" and qr_id["kind"] == "MISSING":
            return "NOT_APPLICABLE"

        # Malformed identifiers
        if str(ocr_id["kind"]).startswith("MALFORMED") or str(qr_id["kind"]).startswith("MALFORMED"):
            if (
                ocr_id["normalized"]
                and qr_id["normalized"]
                and ocr_id["normalized"] != qr_id["normalized"]
                and not (ocr_id["kind"] == "AADHAAR_MASKED" or qr_id["kind"] == "AADHAAR_MASKED")
            ):
                mismatched.append(
                    f"Document Number mismatch (QR {_mask_identifier_for_output(qr_id['normalized'])} "
                    f"vs OCR {_mask_identifier_for_output(ocr_id['normalized'])})"
                )
                return "MISMATCH"
            return "MALFORMED_IDENTIFIER"

        # Missing identifier on one side
        if ocr_id["kind"] == "MISSING" or qr_id["kind"] == "MISSING":
            return "MISSING_IDENTIFIER"

        # Explicit Aadhaar Masked vs Full / Masked vs Masked rule
        if "AADHAAR_MASKED" in (ocr_id["kind"], qr_id["kind"]):
            other_kind = qr_id["kind"] if ocr_id["kind"] == "AADHAAR_MASKED" else ocr_id["kind"]
            if other_kind not in ("AADHAAR_FULL", "AADHAAR_MASKED"):
                mismatched.append("Document Number type conflict between masked UID and non-UID identifier.")
                return "MISMATCH"
            if ocr_id["last4"] != qr_id["last4"]:
                mismatched.append(
                    f"Document Number mismatch (visible trailing digits ****{qr_id['last4']} "
                    f"vs ****{ocr_id['last4']})"
                )
                return "MISMATCH"
            return "MASKED_PARTIAL_MATCH"

        # Cross-scheme or strict full-value check (Full Aadhaar, PAN, Passport, Generic)
        if qr_id["normalized"] == ocr_id["normalized"] and qr_id["kind"] == ocr_id["kind"]:
            matched.append(f"Document Number ({qr_id['kind']}: {_mask_identifier_for_output(qr_id['normalized'])})")
            return "EXACT_MATCH"

        # Full mismatch (including same-last-4 different prefix Aadhaar UID!)
        suffix_note = (
            f" (both end in ****{ocr_id['last4']}, full prefix differs)"
            if (
                ocr_id["kind"] == "AADHAAR_FULL"
                and qr_id["kind"] == "AADHAAR_FULL"
                and ocr_id["last4"] == qr_id["last4"]
            )
            else ""
        )
        mismatched.append(
            f"Document Number mismatch{suffix_note}: QR {_mask_identifier_for_output(qr_id['normalized'])} "
            f"vs OCR {_mask_identifier_for_output(ocr_id['normalized'])}"
        )
        return "MISMATCH"

    @staticmethod
    def _compare_name(ocr_name: Optional[str], payload_info: Dict[str, Any], decoded_text: str) -> str:
        if not ocr_name or not str(ocr_name).strip():
            return "NOT_APPLICABLE"
        clean_ocr_tokens = [t for t in re.sub(r"[^A-Za-z\s]", " ", str(ocr_name)).upper().split() if t]
        if not clean_ocr_tokens:
            return "NOT_APPLICABLE"

        qr_name_raw = payload_info["fields"].get("name")
        if qr_name_raw:
            clean_qr_tokens = [t for t in re.sub(r"[^A-Za-z\s]", " ", qr_name_raw).upper().split() if t]
            if not clean_qr_tokens:
                return "MISSING"
            if clean_ocr_tokens == clean_qr_tokens:
                return "MATCH"
            ocr_set, qr_set = set(clean_ocr_tokens), set(clean_qr_tokens)
            # Allow subset match only when multi-token full name is cleanly contained with >=2 tokens
            if len(ocr_set) >= 2 and len(qr_set) >= 2 and (ocr_set.issubset(qr_set) or qr_set.issubset(ocr_set)):
                return "MATCH"
            return "MISMATCH"

        if payload_info["payload_format"] == "PLAIN_TEXT":
            ocr_joined = " ".join(clean_ocr_tokens)
            qr_alpha = re.sub(r"[^A-Za-z\s]", " ", decoded_text).upper()
            qr_norm = re.sub(r"\s+", " ", qr_alpha).strip()
            if len(ocr_joined) >= 6 and re.search(rf"(?<![A-Z]){re.escape(ocr_joined)}(?![A-Z])", qr_norm):
                return "MATCH"
        return "NOT_APPLICABLE"

    @staticmethod
    def _compare_dob(ocr_dob: Optional[str], payload_info: Dict[str, Any]) -> str:
        from app.services.ai.cross_document_service import CrossDocumentService

        if not ocr_dob or not str(ocr_dob).strip():
            return "NOT_APPLICABLE"
        d_ocr = re.sub(r"[^\d]", "", str(ocr_dob))
        if len(d_ocr) < 4:
            return "NOT_APPLICABLE"

        p_ocr = CrossDocumentService.parse_strict_dob(str(ocr_dob))
        qr_dob_raw = payload_info["fields"].get("dob")
        if qr_dob_raw:
            d_qr = re.sub(r"[^\d]", "", qr_dob_raw)
            if not d_qr:
                return "MISSING"
            p_qr = CrossDocumentService.parse_strict_dob(str(qr_dob_raw))
            if p_ocr["status"] == "VALID" and p_qr["status"] == "VALID":
                if p_ocr["iso"] == p_qr["iso"]:
                    return "MATCH"
                if (p_ocr["alt_iso"] and p_ocr["alt_iso"] == p_qr["iso"]) or (
                    p_qr["alt_iso"] and p_qr["alt_iso"] == p_ocr["iso"]
                ):
                    return "INCONCLUSIVE"
                return "MISMATCH"
            return "MATCH" if d_ocr == d_qr else "MISMATCH"

        qr_yob_raw = payload_info["fields"].get("yob")
        if qr_yob_raw and len(d_ocr) >= 4:
            y_qr = re.sub(r"[^\d]", "", qr_yob_raw)
            if y_qr and len(y_qr) == 4:
                if p_ocr["year"] is not None:
                    return "MATCH" if str(p_ocr["year"]) == y_qr else "MISMATCH"
                return "MATCH" if d_ocr.endswith(y_qr) or d_ocr.startswith(y_qr) else "MISMATCH"

        return "NOT_APPLICABLE"

    @staticmethod
    def _compare_gender(ocr_gender: Optional[str], payload_info: Dict[str, Any]) -> str:
        if not ocr_gender or not str(ocr_gender).strip():
            return "NOT_APPLICABLE"
        qr_gender = payload_info["fields"].get("gender")
        if not qr_gender:
            return "NOT_APPLICABLE"
        norm = {"M": "MALE", "MALE": "MALE", "F": "FEMALE", "FEMALE": "FEMALE", "T": "TRANSGENDER"}
        g_ocr = norm.get(str(ocr_gender).strip().upper(), str(ocr_gender).strip().upper())
        g_qr = norm.get(str(qr_gender).strip().upper(), str(qr_gender).strip().upper())
        return "MATCH" if g_ocr == g_qr else "MISMATCH"

    def decode_and_validate(self, image_bgr: Any, ocr_fields: Optional[Dict[str, Any]]) -> Dict[str, Any]:
        """Detects QR/Barcodes and performs strict cross-validation with bounded decoding."""
        safe_ocr = ocr_fields if isinstance(ocr_fields, dict) else {}
        working_bgr, err_msg = self._sanitize_input_image(image_bgr)
        if working_bgr is None:
            return {
                "detected": False,
                "payload_decoded": False,
                "code_type": "NONE",
                "payload_format": "NONE",
                "structure_valid": False,
                "cryptographic_verification": "NOT_APPLICABLE",
                "decoded_text": None,
                "payload_preview_redacted": True,
                "consistency_status": "NOT_PRESENT",
                "matched_fields": [],
                "mismatched_fields": [],
                "verification_details": {"uid_status": "NOT_APPLICABLE", "decode_stage": "input_rejected"},
                "notes": err_msg or "No QR code or Barcode detected on document surface.",
                "disclaimer": "Local consistency validation only. Parsing XML or barcode payloads does not establish cryptographic authenticity.",
            }

        decoded_text, qr_geom_seen, decode_meta = self._try_decode_qr(working_bgr)
        qr_found = bool(decoded_text)

        barcode_found = False
        if not qr_found and self.barcode_detector is not None:
            try:
                ok, decoded_info, _, _ = self.barcode_detector.detectAndDecode(working_bgr)
                if ok and decoded_info and len(decoded_info[0].strip()) > 0:
                    barcode_found = True
                    decoded_text = decoded_info[0].strip()
            except Exception as exc:
                logger.debug("Barcode decode failed: %s", type(exc).__name__)

        if not qr_found and not barcode_found:
            status = "CODE_UNREADABLE" if qr_geom_seen else "NOT_PRESENT"
            note = (
                "QR finder pattern detected, but payload remained unreadable after bounded preprocessing."
                if qr_geom_seen
                else "No QR code or Barcode detected on document surface."
            )
            return {
                "detected": bool(qr_geom_seen),
                "payload_decoded": False,
                "code_type": "QR_CODE" if qr_geom_seen else "NONE",
                "payload_format": "UNREADABLE_OR_EMPTY" if qr_geom_seen else "NONE",
                "structure_valid": False,
                "cryptographic_verification": "NOT_APPLICABLE",
                "decoded_text": None,
                "payload_preview_redacted": True,
                "consistency_status": status,
                "matched_fields": [],
                "mismatched_fields": [],
                "verification_details": {
                    "uid_status": "NOT_APPLICABLE",
                    "decode_stage": decode_meta.get("stage"),
                    "attempts": decode_meta.get("attempts"),
                },
                "notes": note,
                "disclaimer": "Local consistency validation only. Parsing XML or barcode payloads does not establish cryptographic authenticity.",
            }

        code_type = "QR_CODE" if qr_found else "BARCODE"
        payload_info = self._inspect_payload(decoded_text)
        payload_format = payload_info["payload_format"]
        structure_valid = bool(payload_info["structure_valid"])
        crypto_state = payload_info["cryptographic_verification"]
        redacted_preview = _redact_payload_preview(decoded_text)

        base_details: Dict[str, Any] = {
            "decode_stage": decode_meta.get("stage", "barcode" if barcode_found else "unknown"),
            "attempts": decode_meta.get("attempts", 1),
        }

        if payload_format in ("UNREADABLE_OR_EMPTY", "AADHAAR_XML_MALFORMED"):
            return {
                "detected": True,
                "payload_decoded": True,
                "code_type": code_type,
                "payload_format": payload_format,
                "structure_valid": False,
                "cryptographic_verification": crypto_state,
                "decoded_text": redacted_preview,
                "payload_preview_redacted": True,
                "consistency_status": "CODE_UNREADABLE",
                "matched_fields": [],
                "mismatched_fields": [],
                "verification_details": {**base_details, "uid_status": "UNVERIFIABLE_PAYLOAD"},
                "notes": (
                    "Decoded payload contains malformed or unsafe Aadhaar XML structure."
                    if payload_format == "AADHAAR_XML_MALFORMED"
                    else "Decoded payload is incomplete or unreadable for verification."
                ),
                "disclaimer": "Local consistency validation only. Parsing XML or barcode payloads does not establish cryptographic authenticity.",
            }

        if payload_format in ("SECURE_QR_UNVERIFIED_CONTAINER", "UNSUPPORTED_NUMERIC_PAYLOAD"):
            return {
                "detected": True,
                "payload_decoded": True,
                "code_type": code_type,
                "payload_format": payload_format,
                "structure_valid": structure_valid,
                "cryptographic_verification": crypto_state,
                "decoded_text": "[NUMERIC_CONTAINER_REDACTED]",
                "payload_preview_redacted": True,
                "consistency_status": "INCONCLUSIVE",
                "matched_fields": [],
                "mismatched_fields": [],
                "verification_details": {**base_details, "uid_status": "UNVERIFIED_CONTAINER"},
                "notes": (
                    "Compressed binary QR container recognized, but offline cryptographic signature "
                    "verification is unsupported without verified issuer public keys."
                    if payload_format == "SECURE_QR_UNVERIFIED_CONTAINER"
                    else "Decoded large numeric payload is unsupported and could not be verified."
                ),
                "disclaimer": "Local consistency validation only. Aadhaar Secure QR cryptographic signatures are NOT verified offline.",
            }

        matched: List[str] = []
        mismatched: List[str] = []

        uid_status = self._compare_identifiers(
            safe_ocr.get("document_number"),
            safe_ocr.get("document_type_hint"),
            payload_info,
            decoded_text,
            matched,
            mismatched,
        )
        name_status = self._compare_name(safe_ocr.get("name"), payload_info, decoded_text)
        if name_status == "MATCH":
            matched.append("Name matched")
        elif name_status == "MISMATCH":
            mismatched.append("Name mismatch between QR payload and OCR text")

        dob_status = self._compare_dob(safe_ocr.get("dob"), payload_info)
        if dob_status == "MATCH":
            matched.append("DOB matched")
        elif dob_status == "MISMATCH":
            mismatched.append("DOB mismatch between QR payload and OCR text")

        gender_status = self._compare_gender(safe_ocr.get("gender"), payload_info)
        if gender_status == "MATCH":
            matched.append("Gender matched")
        elif gender_status == "MISMATCH":
            mismatched.append("Gender mismatch between QR payload and OCR text")

        verification_details = {
            **base_details,
            "uid_status": uid_status,
            "name_status": name_status,
            "dob_status": dob_status,
            "gender_status": gender_status,
        }

        if mismatched:
            consistency_status = "INCONSISTENT"
            notes = f"QR/Barcode contradicts OCR fields: {'; '.join(mismatched)}"
        elif uid_status == "MASKED_PARTIAL_MATCH":
            consistency_status = "INCONCLUSIVE"
            notes = (
                "Masked UID trailing 4 digits agree with document record, but full UID verification "
                "is impossible without unmasked issuer verification."
            )
        elif uid_status in ("MISSING_IDENTIFIER", "MALFORMED_IDENTIFIER"):
            consistency_status = "INCONCLUSIVE"
            notes = (
                "QR payload decoded without sufficient verifiable identifier fields; "
                "cannot confirm full document equivalence."
            )
        elif uid_status == "EXACT_MATCH":
            consistency_status = "CONSISTENT"
            notes = f"Decoded payload structure valid and matches {len(matched)} extracted OCR field(s)."
        elif uid_status == "NOT_APPLICABLE" and name_status == "MATCH" and dob_status == "MATCH":
            consistency_status = "CONSISTENT"
            notes = "Decoded payload matches extracted Name and DOB fields (no document ID compared)."
        else:
            consistency_status = "INCONCLUSIVE"
            notes = "Code decoded, but available fields are insufficient to verify consistency."

        logger.info(
            "QR validation completed: status=%s format=%s uid_status=%s",
            consistency_status,
            payload_format,
            uid_status,
        )

        return {
            "detected": True,
            "payload_decoded": True,
            "code_type": code_type,
            "payload_format": payload_format,
            "structure_valid": structure_valid,
            "cryptographic_verification": crypto_state,
            "decoded_text": redacted_preview,
            "payload_preview_redacted": True,
            "consistency_status": consistency_status,
            "matched_fields": matched,
            "mismatched_fields": mismatched,
            "verification_details": verification_details,
            "notes": notes,
            "disclaimer": "Local consistency validation only. Parsing XML or barcode payloads does not establish cryptographic authenticity.",
        }


qr_service = QRBarcodeService()

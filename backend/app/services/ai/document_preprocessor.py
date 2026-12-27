import io
import logging
import os
from typing import Any, Dict, List, Optional, Tuple
import cv2
import numpy as np
from PIL import Image
from pypdf import PdfReader
from app.core.config import settings

logger = logging.getLogger("sentinel.preprocessor")
Image.MAX_IMAGE_PIXELS = settings.MAX_IMAGE_PIXELS

try:
    import pymupdf
    _HAS_PYMUPDF = True
except Exception:
    _HAS_PYMUPDF = False

_MIN_SHORT_EDGE = 400
_MIN_WARP_DIM = 100
_MAX_DETECTION_EDGE = 1200
_BOUNDARY_WARP_CONFIDENCE_THRESHOLD = 0.45
_MAX_DESKEW_ANGLE_DEG = 35.0
_MIN_DESKEW_ANGLE_DEG = 0.8


def _order_quad_points(pts: np.ndarray) -> np.ndarray:
    """Orders 4 corner coordinates deterministically: [top-left, top-right, bottom-right, bottom-left]."""
    rect = np.zeros((4, 2), dtype=np.float32)
    arr = np.asarray(pts, dtype=np.float32).reshape(4, 2)
    s = arr.sum(axis=1)
    diff = np.diff(arr, axis=1).reshape(4)
    rect[0] = arr[int(np.argmin(s))]
    rect[2] = arr[int(np.argmax(s))]
    rect[1] = arr[int(np.argmin(diff))]
    rect[3] = arr[int(np.argmax(diff))]
    return rect


def _corner_angles_valid(ordered: np.ndarray, min_deg: float = 45.0, max_deg: float = 135.0) -> Tuple[bool, float]:
    """Checks internal corner angles of a quadrilateral and returns (valid, orthogonality_score)."""
    angles: List[float] = []
    for i in range(4):
        p_prev = ordered[(i - 1) % 4]
        p_curr = ordered[i]
        p_next = ordered[(i + 1) % 4]
        v1 = p_prev - p_curr
        v2 = p_next - p_curr
        denom = float(np.linalg.norm(v1) * np.linalg.norm(v2))
        if denom < 1e-6:
            return False, 0.0
        cos_theta = float(np.clip(np.dot(v1, v2) / denom, -1.0, 1.0))
        angle = float(np.degrees(np.arccos(cos_theta)))
        if angle < min_deg or angle > max_deg:
            return False, 0.0
        angles.append(angle)
    mean_dev = sum(abs(a - 90.0) for a in angles) / 4.0
    ortho_score = max(0.0, 1.0 - (mean_dev / 45.0))
    return True, ortho_score


class DocumentPreprocessor:
    @staticmethod
    def load_image_from_bytes_or_path(
        input_data: Any, mime_type: Optional[str] = None
    ) -> Tuple[np.ndarray, Dict[str, Any]]:
        """
        Loads an image from bytes or file path. If PDF, rasterizes page 1 via PyMuPDF
        or extracts the largest embedded raster image via PyPDF.
        """
        metadata: Dict[str, Any] = {
            "source_type": "image",
            "is_pdf": False,
            "page_count": 1,
            "original_resolution": None,
        }

        if isinstance(input_data, str):
            if not os.path.exists(input_data):
                raise FileNotFoundError(f"File not found: {input_data}")
            with open(input_data, "rb") as f:
                content = f.read()
        elif isinstance(input_data, bytes):
            content = input_data
        else:
            raise ValueError("Input data must be bytes or filepath string.")

        if content.startswith(b"%PDF-") or (mime_type and "pdf" in mime_type):
            metadata["is_pdf"] = True
            metadata["source_type"] = "pdf"
            image_np = DocumentPreprocessor._extract_image_from_pdf(content, metadata)
        else:
            nparr = np.frombuffer(content, np.uint8)
            image_np = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
            if image_np is None:
                pil_img = Image.open(io.BytesIO(content)).convert("RGB")
                image_np = cv2.cvtColor(np.array(pil_img), cv2.COLOR_RGB2BGR)

        if image_np is None:
            raise ValueError("Failed to decode image data.")

        h, w = image_np.shape[:2]
        if w > settings.MAX_IMAGE_DIMENSION or h > settings.MAX_IMAGE_DIMENSION:
            scale = min(settings.MAX_IMAGE_DIMENSION / w, settings.MAX_IMAGE_DIMENSION / h)
            image_np = cv2.resize(
                image_np,
                (max(1, int(w * scale)), max(1, int(h * scale))),
                interpolation=cv2.INTER_AREA,
            )
            h, w = image_np.shape[:2]

        metadata["original_resolution"] = {
            "width": w,
            "height": h,
            "channels": image_np.shape[2] if len(image_np.shape) > 2 else 1,
        }
        return image_np, metadata

    @staticmethod
    def _extract_image_from_pdf(pdf_bytes: bytes, metadata: Dict[str, Any]) -> np.ndarray:
        """Rasterizes first PDF page with PyMuPDF, or extracts embedded raster image."""
        if _HAS_PYMUPDF:
            try:
                with pymupdf.open(stream=pdf_bytes, filetype="pdf") as doc:
                    metadata["page_count"] = len(doc)
                    if len(doc) == 0:
                        raise ValueError("PDF has no pages.")
                    page = doc[0]
                    pix = page.get_pixmap(dpi=200, alpha=False)
                    img_array = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
                    return cv2.cvtColor(img_array, cv2.COLOR_RGB2BGR)
            except Exception as exc:
                logger.warning("PyMuPDF PDF rasterization failed, falling back to PyPDF image extraction: %s", exc)

        reader = PdfReader(io.BytesIO(pdf_bytes))
        metadata["page_count"] = len(reader.pages)
        if len(reader.pages) == 0:
            raise ValueError("PDF has no pages.")

        page = reader.pages[0]
        extracted_images = page.images
        if extracted_images and len(extracted_images) > 0:
            largest_img = max(extracted_images, key=lambda img: len(img.data))
            pil_img = Image.open(io.BytesIO(largest_img.data)).convert("RGB")
            return cv2.cvtColor(np.array(pil_img), cv2.COLOR_RGB2BGR)

        raise ValueError(
            "PDF contains no embedded raster images and vector rasterizer (PyMuPDF) could not render it."
        )

    @staticmethod
    def inspect_and_load_pdf_pages(
        pdf_bytes: bytes,
        *,
        max_pages: Optional[int] = None,
        max_pixels: Optional[int] = None,
        max_decompressed_bytes: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Safely extracts native text and bounded raster images for pages 1..MAX_PDF_PAGES.

        Enforces page count, per-page pixel ceiling, decompressed stream byte cap,
        and encrypted/corrupt PDF fail-closed errors without altering original bytes.
        """
        cap_pages = max(1, int(max_pages if max_pages is not None else settings.MAX_PDF_PAGES))
        cap_pixels = max(100_000, int(max_pixels if max_pixels is not None else settings.MAX_PDF_RENDER_PIXELS))
        cap_bytes = max(1024 * 1024, int(max_decompressed_bytes if max_decompressed_bytes is not None else settings.MAX_PDF_DECOMPRESSED_BYTES))

        if not pdf_bytes or not pdf_bytes.startswith(b"%PDF-"):
            raise ValueError("Invalid PDF header; file is not a valid PDF document.")

        pages_out: List[Dict[str, Any]] = []
        total_pages = 0
        cumulative_bytes = 0

        if _HAS_PYMUPDF:
            try:
                with pymupdf.open(stream=pdf_bytes, filetype="pdf") as doc:
                    if getattr(doc, "needs_pass", False) or getattr(doc, "is_encrypted", False):
                        raise ValueError("PDF is encrypted or password-protected and cannot be screened.")
                    total_pages = len(doc)
                    if total_pages == 0:
                        raise ValueError("PDF contains zero pages.")
                    to_process = min(total_pages, cap_pages)
                    for idx in range(to_process):
                        page_num = idx + 1
                        try:
                            page = doc[idx]
                            native_txt = (page.get_text("text") or "").strip()
                            cumulative_bytes += len(native_txt.encode("utf-8", errors="ignore"))
                            if cumulative_bytes > cap_bytes:
                                raise ValueError("PDF decompressed text stream exceeded configured safety limit.")

                            rect = page.rect
                            base_w = max(1.0, float(rect.width))
                            base_h = max(1.0, float(rect.height))
                            # Pick bounded DPI so width * height <= cap_pixels and max dim <= settings.MAX_IMAGE_DIMENSION
                            dpi = 200.0
                            est_w = (base_w / 72.0) * dpi
                            est_h = (base_h / 72.0) * dpi
                            if est_w * est_h > cap_pixels:
                                scale = (cap_pixels / (est_w * est_h)) ** 0.5
                                dpi = max(72.0, dpi * scale)
                            if max(est_w, est_h) > settings.MAX_IMAGE_DIMENSION:
                                scale_dim = settings.MAX_IMAGE_DIMENSION / max(est_w, est_h)
                                dpi = max(72.0, dpi * scale_dim)

                            pix = page.get_pixmap(dpi=int(dpi), alpha=False)
                            if pix.width * pix.height > cap_pixels:
                                raise ValueError(f"Page {page_num} exceeds maximum rendered pixel ceiling.")
                            byte_len = len(pix.samples)
                            cumulative_bytes += byte_len
                            if cumulative_bytes > cap_bytes:
                                raise ValueError("PDF cumulative decompressed image memory exceeded safety limit.")
                            img_array = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
                            img_bgr = cv2.cvtColor(img_array, cv2.COLOR_RGB2BGR)
                            pages_out.append(
                                {
                                    "page_number": page_num,
                                    "native_text": native_txt,
                                    "image_bgr": img_bgr,
                                    "resolution": {"width": pix.width, "height": pix.height},
                                    "error": None,
                                }
                            )
                        except ValueError:
                            raise
                        except Exception as page_exc:
                            pages_out.append(
                                {
                                    "page_number": page_num,
                                    "native_text": "",
                                    "image_bgr": None,
                                    "resolution": None,
                                    "error": f"Page {page_num} extraction failed ({type(page_exc).__name__})",
                                }
                            )
            except ValueError:
                raise
            except Exception as exc:
                logger.warning("PyMuPDF multi-page load failed (%s); falling back to PyPDF.", type(exc).__name__)
                pages_out = []

        if not pages_out:
            reader = PdfReader(io.BytesIO(pdf_bytes))
            if getattr(reader, "is_encrypted", False):
                raise ValueError("PDF is encrypted or password-protected and cannot be screened.")
            total_pages = len(reader.pages)
            if total_pages == 0:
                raise ValueError("PDF contains zero pages.")
            to_process = min(total_pages, cap_pages)
            for idx in range(to_process):
                page_num = idx + 1
                try:
                    page = reader.pages[idx]
                    native_txt = (page.extract_text() or "").strip()
                    cumulative_bytes += len(native_txt.encode("utf-8", errors="ignore"))
                    if cumulative_bytes > cap_bytes:
                        raise ValueError("PDF decompressed text stream exceeded configured safety limit.")
                    img_bgr = None
                    res_meta = None
                    extracted_images = list(page.images or [])
                    if extracted_images:
                        largest = max(extracted_images, key=lambda im: len(im.data))
                        cumulative_bytes += len(largest.data)
                        if cumulative_bytes > cap_bytes:
                            raise ValueError("PDF embedded image stream exceeded safety limit.")
                        pil_img = Image.open(io.BytesIO(largest.data)).convert("RGB")
                        if pil_img.width * pil_img.height > cap_pixels:
                            raise ValueError(f"Page {page_num} embedded image exceeds pixel limit.")
                        img_bgr = cv2.cvtColor(np.array(pil_img), cv2.COLOR_RGB2BGR)
                        res_meta = {"width": pil_img.width, "height": pil_img.height}
                    pages_out.append(
                        {
                            "page_number": page_num,
                            "native_text": native_txt,
                            "image_bgr": img_bgr,
                            "resolution": res_meta,
                            "error": None,
                        }
                    )
                except ValueError:
                    raise
                except Exception as page_exc:
                    pages_out.append(
                        {
                            "page_number": page_num,
                            "native_text": "",
                            "image_bgr": None,
                            "resolution": None,
                            "error": f"Page {page_num} extraction failed ({type(page_exc).__name__})",
                        }
                    )

        truncated = total_pages > cap_pages
        truncation_warning = (
            f"PDF contains {total_pages} pages; only the first {cap_pages} page(s) were processed "
            f"(MAX_PDF_PAGES={cap_pages}). Review remaining pages manually."
            if truncated
            else None
        )
        return {
            "total_pages": total_pages,
            "processed_pages": len(pages_out),
            "max_pdf_pages": cap_pages,
            "truncated": truncated,
            "truncation_warning": truncation_warning,
            "pages": pages_out,
        }

    @staticmethod
    def analyze_quality(image: np.ndarray) -> Dict[str, Any]:
        """Performs OpenCV-based blur, contrast, brightness, glare, noise, and resolution assessment."""
        if image is None or not isinstance(image, np.ndarray) or image.size == 0:
            return {
                "laplacian_blur_score": 0.0,
                "is_blurry": True,
                "brightness": 0.0,
                "contrast": 0.0,
                "estimated_noise_var": 0.0,
                "resolution": {"width": 0, "height": 0},
                "low_resolution": True,
                "overexposed_ratio": 0.0,
                "underexposed_ratio": 0.0,
                "has_glare_risk": False,
                "is_underexposed": True,
                "is_blank_or_uniform": True,
                "quality_status": "INVALID_EMPTY_IMAGE",
            }

        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if len(image.shape) == 3 else image
        h, w = gray.shape[:2]

        laplacian_var = float(cv2.Laplacian(gray, cv2.CV_64F).var())
        is_blurry = laplacian_var < 100.0

        brightness = float(np.mean(gray))
        contrast = float(np.std(gray))
        overexposed_ratio = float(np.mean(gray >= 245))
        underexposed_ratio = float(np.mean(gray <= 15))
        low_resolution = min(w, h) < _MIN_SHORT_EDGE or (w * h) < (_MIN_SHORT_EDGE * 600)
        has_glare_risk = overexposed_ratio > 0.15
        is_underexposed = brightness < 45.0 or underexposed_ratio > 0.35
        is_blank_or_uniform = contrast < 8.0 and laplacian_var < 10.0

        blurred = cv2.GaussianBlur(gray, (5, 5), 0)
        noise_diff = cv2.absdiff(gray, blurred)
        noise_variance = float(np.var(noise_diff))

        if is_blank_or_uniform:
            quality_status = "BLANK_OR_UNIFORM"
        elif low_resolution:
            quality_status = "LOW_RESOLUTION"
        elif laplacian_var < 50.0:
            quality_status = "POOR_BLURRY"
        elif contrast < 20.0:
            quality_status = "LOW_CONTRAST"
        elif has_glare_risk:
            quality_status = "OVEREXPOSED_GLARE"
        elif is_underexposed:
            quality_status = "UNDEREXPOSED"
        elif noise_variance > 100.0:
            quality_status = "HIGH_NOISE"
        else:
            quality_status = "GOOD"

        return {
            "laplacian_blur_score": round(laplacian_var, 2),
            "is_blurry": is_blurry,
            "brightness": round(brightness, 2),
            "contrast": round(contrast, 2),
            "estimated_noise_var": round(noise_variance, 2),
            "resolution": {"width": int(w), "height": int(h)},
            "low_resolution": low_resolution,
            "overexposed_ratio": round(overexposed_ratio, 4),
            "underexposed_ratio": round(underexposed_ratio, 4),
            "has_glare_risk": has_glare_risk,
            "is_underexposed": is_underexposed,
            "is_blank_or_uniform": is_blank_or_uniform,
            "quality_status": quality_status,
        }

    @staticmethod
    def detect_document_boundary(image: np.ndarray) -> Dict[str, Any]:
        """Multi-pass OpenCV document boundary and four-corner detector (heuristic, uncalibrated)."""
        if image is None or not isinstance(image, np.ndarray) or image.size == 0:
            return {
                "boundary_detected": False,
                "polygon_points": [],
                "ordered_corners": [],
                "bounding_box_area_ratio": 0.0,
                "confidence": 0.0,
                "boundary_confidence_type": "GEOMETRIC_HEURISTIC_UNCALIBRATED",
                "method": "NONE",
                "aspect_ratio": None,
                "notes": "Empty or invalid image provided for boundary detection.",
            }

        orig_h, orig_w = image.shape[:2]
        if orig_h < 32 or orig_w < 32:
            return {
                "boundary_detected": False,
                "polygon_points": [],
                "ordered_corners": [],
                "bounding_box_area_ratio": 0.0,
                "confidence": 0.0,
                "boundary_confidence_type": "GEOMETRIC_HEURISTIC_UNCALIBRATED",
                "method": "NONE",
                "aspect_ratio": round(orig_w / float(orig_h), 3) if orig_h else None,
                "notes": "Image dimensions too small for document boundary detection.",
            }

        max_dim = max(orig_h, orig_w)
        scale = 1.0
        work = image
        if max_dim > _MAX_DETECTION_EDGE:
            scale = _MAX_DETECTION_EDGE / float(max_dim)
            work = cv2.resize(
                image,
                (max(1, int(round(orig_w * scale))), max(1, int(round(orig_h * scale)))),
                interpolation=cv2.INTER_AREA,
            )

        gray = cv2.cvtColor(work, cv2.COLOR_BGR2GRAY) if len(work.shape) == 3 else work
        work_h, work_w = gray.shape[:2]
        work_area = float(work_h * work_w)
        blurred = cv2.GaussianBlur(gray, (5, 5), 0)
        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (5, 5))

        # Pass 1: Standard Canny + morph close; Pass 2: Otsu threshold; Pass 3: Wide Canny + dilate
        edges_std = cv2.morphologyEx(cv2.Canny(blurred, 50, 150), cv2.MORPH_CLOSE, kernel)
        _, thresh_otsu = cv2.threshold(blurred, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        otsu_closed = cv2.morphologyEx(thresh_otsu, cv2.MORPH_CLOSE, kernel)
        edges_wide = cv2.dilate(cv2.Canny(blurred, 30, 100), kernel, iterations=1)

        best_candidate: Optional[Dict[str, Any]] = None

        for method_name, mask in (
            ("CANNY_QUAD", edges_std),
            ("OTSU_QUAD", otsu_closed),
            ("WIDE_CANNY_QUAD", edges_wide),
        ):
            contours, _ = cv2.findContours(mask, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
            if not contours:
                continue
            for contour in sorted(contours, key=cv2.contourArea, reverse=True)[:8]:
                area = float(cv2.contourArea(contour))
                area_ratio = area / work_area
                if area_ratio < 0.15 or area_ratio > 0.98:
                    continue
                peri = cv2.arcLength(contour, True)
                if peri <= 0:
                    continue
                approx = cv2.approxPolyDP(contour, 0.02 * peri, True)
                if len(approx) != 4 or not cv2.isContourConvex(approx):
                    continue

                ordered_work = _order_quad_points(approx)
                angles_ok, ortho_score = _corner_angles_valid(ordered_work)
                if not angles_ok:
                    continue

                top_w = float(np.linalg.norm(ordered_work[1] - ordered_work[0]))
                bot_w = float(np.linalg.norm(ordered_work[2] - ordered_work[3]))
                right_h = float(np.linalg.norm(ordered_work[2] - ordered_work[1]))
                left_h = float(np.linalg.norm(ordered_work[3] - ordered_work[0]))
                avg_w = (top_w + bot_w) / 2.0
                avg_h = (right_h + left_h) / 2.0
                if min(avg_w, avg_h) < 30.0:
                    continue
                aspect_ratio = max(avg_w, avg_h) / max(1.0, min(avg_w, avg_h))
                if aspect_ratio > 2.8:
                    continue

                # Prefer clear rectangular cards filling 30%–90% of the frame with orthogonal corners.
                if area_ratio >= 0.30 and area_ratio <= 0.90:
                    area_score = 1.0
                elif area_ratio < 0.30:
                    area_score = area_ratio / 0.30
                else:
                    area_score = max(0.3, (1.0 - area_ratio) / 0.10)

                rect_area = max(1.0, avg_w * avg_h)
                fill_ratio = min(1.0, area / rect_area)
                method_bonus = 0.08 if method_name == "CANNY_QUAD" else (0.04 if method_name == "OTSU_QUAD" else 0.0)
                confidence = min(1.0, round(0.45 * ortho_score + 0.35 * area_score + 0.12 * fill_ratio + method_bonus, 3))

                inv_scale = 1.0 / scale
                ordered_orig = np.round(ordered_work * inv_scale).astype(int)
                ordered_orig[:, 0] = np.clip(ordered_orig[:, 0], 0, orig_w - 1)
                ordered_orig[:, 1] = np.clip(ordered_orig[:, 1], 0, orig_h - 1)
                corners_list = ordered_orig.tolist()

                candidate = {
                    "boundary_detected": True,
                    "polygon_points": corners_list,
                    "ordered_corners": corners_list,
                    "bounding_box_area_ratio": round(area_ratio, 3),
                    "confidence": confidence,
                    "boundary_confidence_type": "GEOMETRIC_HEURISTIC_UNCALIBRATED",
                    "method": method_name,
                    "aspect_ratio": round(aspect_ratio, 3),
                    "notes": f"Four-corner document boundary detected via {method_name} (area ratio {area_ratio:.2f}).",
                }
                if best_candidate is None or candidate["confidence"] > best_candidate["confidence"]:
                    best_candidate = candidate

        if best_candidate is not None:
            return best_candidate

        return {
            "boundary_detected": False,
            "polygon_points": [],
            "ordered_corners": [],
            "bounding_box_area_ratio": 0.0,
            "confidence": 0.0,
            "boundary_confidence_type": "GEOMETRIC_HEURISTIC_UNCALIBRATED",
            "method": "NONE",
            "aspect_ratio": round(max(orig_w, orig_h) / max(1.0, float(min(orig_w, orig_h))), 3),
            "notes": "No clear quadrilateral document boundary found.",
        }

    @staticmethod
    def apply_perspective_transform(
        image: np.ndarray,
        corners: Any,
    ) -> Tuple[np.ndarray, Dict[str, Any]]:
        """Applies a 4-point perspective transform to crop and rectify a detected document."""
        if image is None or not isinstance(image, np.ndarray) or image.size == 0:
            raise ValueError("Cannot apply perspective transform to empty image.")
        ordered = _order_quad_points(np.asarray(corners, dtype=np.float32))
        tl, tr, br, bl = ordered

        width_top = float(np.linalg.norm(tr - tl))
        width_bottom = float(np.linalg.norm(br - bl))
        height_right = float(np.linalg.norm(br - tr))
        height_left = float(np.linalg.norm(bl - tl))

        dst_w = int(round(max(width_top, width_bottom)))
        dst_h = int(round(max(height_right, height_left)))
        if dst_w < _MIN_WARP_DIM or dst_h < _MIN_WARP_DIM:
            return image.copy(), {
                "applied": False,
                "status": "SKIPPED_DEGENERATE",
                "output_resolution": {"width": int(image.shape[1]), "height": int(image.shape[0])},
                "reason": f"Detected boundary too small ({dst_w}x{dst_h}) for perspective warp.",
            }

        # Cap warped dimensions to configured maximum to bound memory.
        max_dim = settings.MAX_IMAGE_DIMENSION
        if dst_w > max_dim or dst_h > max_dim:
            scale = min(max_dim / float(dst_w), max_dim / float(dst_h))
            dst_w = max(_MIN_WARP_DIM, int(round(dst_w * scale)))
            dst_h = max(_MIN_WARP_DIM, int(round(dst_h * scale)))

        dst_pts = np.array(
            [[0, 0], [dst_w - 1, 0], [dst_w - 1, dst_h - 1], [0, dst_h - 1]],
            dtype=np.float32,
        )
        matrix = cv2.getPerspectiveTransform(ordered, dst_pts)
        warped = cv2.warpPerspective(
            image,
            matrix,
            (dst_w, dst_h),
            flags=cv2.INTER_CUBIC,
            borderMode=cv2.BORDER_REPLICATE,
        )
        return warped, {
            "applied": True,
            "status": "APPLIED",
            "output_resolution": {"width": int(dst_w), "height": int(dst_h)},
            "reason": "Four-corner perspective transform applied.",
        }

    @staticmethod
    def estimate_and_correct_skew(image: np.ndarray) -> Tuple[np.ndarray, Dict[str, Any]]:
        """Estimates residual text/page skew via Hough lines (with minAreaRect fallback) and deskews."""
        if image is None or not isinstance(image, np.ndarray) or image.size == 0:
            return image, {
                "deskew_applied": False,
                "deskew_angle_deg": 0.0,
                "method": "NONE",
                "reason": "Empty image; deskew skipped.",
            }

        orig_h, orig_w = image.shape[:2]
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if len(image.shape) == 3 else image
        if float(np.std(gray)) < 8.0:
            return image.copy(), {
                "deskew_applied": False,
                "deskew_angle_deg": 0.0,
                "method": "NONE",
                "reason": "Uniform/blank image; deskew skipped.",
            }

        # Work on bounded resolution for stable skew estimation.
        max_edge = max(orig_h, orig_w)
        work_gray = gray
        if max_edge > 1200:
            s = 1200.0 / float(max_edge)
            work_gray = cv2.resize(
                gray,
                (max(1, int(round(orig_w * s))), max(1, int(round(orig_h * s)))),
                interpolation=cv2.INTER_AREA,
            )

        edges = cv2.Canny(cv2.GaussianBlur(work_gray, (5, 5), 0), 50, 150)
        min_line_len = max(40, int(min(work_gray.shape[:2]) * 0.18))
        lines = cv2.HoughLinesP(edges, 1, np.pi / 180.0, threshold=60, minLineLength=min_line_len, maxLineGap=15)

        angle_deg = 0.0
        method = "NONE"
        candidate_angles: List[float] = []
        if lines is not None:
            for line in np.asarray(lines).reshape(-1, 4):
                x1, y1, x2, y2 = line
                dx = float(x2 - x1)
                dy = float(y2 - y1)
                if abs(dx) < 1e-3:
                    continue
                deg = float(np.degrees(np.arctan2(dy, dx)))
                if -_MAX_DESKEW_ANGLE_DEG <= deg <= _MAX_DESKEW_ANGLE_DEG:
                    candidate_angles.append(deg)

        if len(candidate_angles) >= 3:
            spread = float(np.std(candidate_angles))
            if spread <= 12.0:
                angle_deg = float(np.median(candidate_angles))
                method = "HOUGH_LINES"

        if method == "NONE":
            # Fallback to text-block minAreaRect only on high-contrast foreground masks.
            _, inv = cv2.threshold(work_gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
            fg_ratio = float(np.mean(inv > 0))
            if 0.01 <= fg_ratio <= 0.65:
                horiz_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (15, 3))
                dilated = cv2.dilate(inv, horiz_kernel, iterations=1)
                coords = np.column_stack(np.where(dilated > 0))
                if len(coords) >= 200:
                    # np.where returns (row=y, col=x); swap to (x, y) for minAreaRect.
                    pts_xy = coords[:, ::-1].astype(np.float32)
                    rect_angle = float(cv2.minAreaRect(pts_xy)[-1])
                    if rect_angle > 45.0:
                        rect_angle -= 90.0
                    elif rect_angle < -45.0:
                        rect_angle += 90.0
                    if -_MAX_DESKEW_ANGLE_DEG <= rect_angle <= _MAX_DESKEW_ANGLE_DEG:
                        angle_deg = rect_angle
                        method = "MIN_AREA_RECT"

        if method == "NONE" or abs(angle_deg) < _MIN_DESKEW_ANGLE_DEG:
            return image.copy(), {
                "deskew_applied": False,
                "deskew_angle_deg": round(angle_deg, 2),
                "method": method,
                "reason": "Residual skew below correction threshold or no dominant alignment angle.",
            }

        center = (orig_w / 2.0, orig_h / 2.0)
        rot_mat = cv2.getRotationMatrix2D(center, angle_deg, 1.0)
        abs_cos = abs(rot_mat[0, 0])
        abs_sin = abs(rot_mat[0, 1])
        new_w = int(round(orig_h * abs_sin + orig_w * abs_cos))
        new_h = int(round(orig_h * abs_cos + orig_w * abs_sin))

        # Bound expanded canvas size to configured dimension cap.
        max_dim = settings.MAX_IMAGE_DIMENSION
        rot_mat[0, 2] += (new_w / 2.0) - center[0]
        rot_mat[1, 2] += (new_h / 2.0) - center[1]
        rotated = cv2.warpAffine(
            image,
            rot_mat,
            (new_w, new_h),
            flags=cv2.INTER_CUBIC,
            borderMode=cv2.BORDER_REPLICATE,
        )
        if max(rotated.shape[:2]) > max_dim:
            scale = max_dim / float(max(rotated.shape[:2]))
            rotated = cv2.resize(
                rotated,
                (max(1, int(round(rotated.shape[1] * scale))), max(1, int(round(rotated.shape[0] * scale)))),
                interpolation=cv2.INTER_AREA,
            )

        return rotated, {
            "deskew_applied": True,
            "deskew_angle_deg": round(angle_deg, 2),
            "method": method,
            "reason": f"Applied {angle_deg:.2f}-degree deskew correction via {method}.",
        }

    @classmethod
    def preprocess_document(
        cls,
        image_bgr: np.ndarray,
        *,
        allow_transform: bool = True,
    ) -> Tuple[np.ndarray, Dict[str, Any]]:
        """
        Executes non-destructive document preprocessing (quality check, boundary detection,
        perspective correction, residual deskew) without altering original uploaded bytes.
        """
        warnings: List[str] = []
        quality_original = cls.analyze_quality(image_bgr)
        if quality_original.get("quality_status") == "INVALID_EMPTY_IMAGE":
            raise ValueError("Cannot preprocess empty or invalid document image.")

        orig_res = quality_original["resolution"]
        if quality_original.get("is_blank_or_uniform"):
            warnings.append("Image appears blank or uniform; text extraction and verification may fail.")
        if quality_original.get("low_resolution"):
            warnings.append(
                f"Low resolution ({orig_res['width']}x{orig_res['height']}px); recommend at least 600x400px."
            )
        if quality_original.get("is_blurry"):
            warnings.append(
                f"Image blur detected (Laplacian variance {quality_original['laplacian_blur_score']})."
            )
        if quality_original.get("has_glare_risk"):
            warnings.append("Overexposure or glare detected; fields or barcodes may be unreadable.")
        if quality_original.get("is_underexposed"):
            warnings.append("Image appears underexposed or dark; OCR reliability may be degraded.")

        boundary = cls.detect_document_boundary(image_bgr)
        working = image_bgr.copy()
        perspective_applied = False
        perspective_status = "NOT_DETECTED"

        if not allow_transform:
            perspective_status = "SKIPPED_DISABLED"
        elif quality_original.get("is_blank_or_uniform"):
            perspective_status = "SKIPPED_BLANK_IMAGE"
        elif boundary.get("boundary_detected"):
            area_ratio = float(boundary.get("bounding_box_area_ratio") or 0.0)
            conf = float(boundary.get("confidence") or 0.0)
            if area_ratio >= 0.96:
                perspective_status = "NOT_NEEDED_FULL_FRAME"
            elif conf < _BOUNDARY_WARP_CONFIDENCE_THRESHOLD:
                perspective_status = "SKIPPED_LOW_CONFIDENCE"
                warnings.append(
                    f"Document boundary detected with low geometric confidence ({conf:.2f}); perspective warp skipped."
                )
            else:
                warped, warp_meta = cls.apply_perspective_transform(working, boundary["ordered_corners"])
                perspective_applied = bool(warp_meta.get("applied"))
                perspective_status = str(warp_meta.get("status") or "SKIPPED_DEGENERATE")
                if perspective_applied:
                    working = warped
                elif warp_meta.get("reason"):
                    warnings.append(str(warp_meta["reason"]))
        else:
            warnings.append("No clear 4-corner document boundary detected; using full frame.")

        deskew_applied = False
        deskew_angle = 0.0
        deskew_method = "NONE"
        if allow_transform and not quality_original.get("is_blank_or_uniform"):
            working, deskew_meta = cls.estimate_and_correct_skew(working)
            deskew_applied = bool(deskew_meta.get("deskew_applied"))
            deskew_angle = float(deskew_meta.get("deskew_angle_deg") or 0.0)
            deskew_method = str(deskew_meta.get("method") or "NONE")

        quality_processed = cls.analyze_quality(working)
        status = "DEGRADED" if warnings else "COMPLETED"
        meta: Dict[str, Any] = {
            "status": status,
            "perspective_correction_applied": perspective_applied,
            "perspective_correction_status": perspective_status,
            "deskew_applied": deskew_applied,
            "deskew_angle_deg": deskew_angle,
            "deskew_method": deskew_method,
            "coarse_orientation_note": (
                "Geometric deskew corrects residual tilt within +/-35 deg; "
                "180-degree inversion is not inferred without OCR orientation analysis."
            ),
            "boundary": boundary,
            "boundary_confidence": boundary.get("confidence", 0.0),
            "boundary_confidence_type": "GEOMETRIC_HEURISTIC_UNCALIBRATED",
            "original_resolution": orig_res,
            "processed_resolution": quality_processed["resolution"],
            "quality_original": quality_original,
            "quality_processed": quality_processed,
            "warnings": warnings,
            "error": None,
            "original_bytes_modified": False,
        }
        return working, meta


preprocessor = DocumentPreprocessor()

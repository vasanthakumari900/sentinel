import io
import logging
import os
from typing import Any, Dict, Optional, Tuple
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
    def analyze_quality(image: np.ndarray) -> Dict[str, Any]:
        """Performs OpenCV-based blur, contrast, brightness, and noise quality assessment."""
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if len(image.shape) == 3 else image
        h, w = gray.shape[:2]

        laplacian_var = float(cv2.Laplacian(gray, cv2.CV_64F).var())
        is_blurry = laplacian_var < 100.0

        brightness = float(np.mean(gray))
        contrast = float(np.std(gray))
        overexposed_ratio = float(np.mean(gray >= 245))
        underexposed_ratio = float(np.mean(gray <= 15))
        low_resolution = min(w, h) < 400
        has_glare_risk = overexposed_ratio > 0.15
        is_underexposed = brightness < 45.0 or underexposed_ratio > 0.35

        blurred = cv2.GaussianBlur(gray, (5, 5), 0)
        noise_diff = cv2.absdiff(gray, blurred)
        noise_variance = float(np.var(noise_diff))

        if laplacian_var < 50.0:
            quality_status = "POOR_BLURRY"
        elif contrast < 20.0:
            quality_status = "LOW_CONTRAST"
        elif low_resolution:
            quality_status = "LOW_RESOLUTION"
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
            "quality_status": quality_status,
        }

    @staticmethod
    def detect_document_boundary(image: np.ndarray) -> Optional[Dict[str, Any]]:
        """Attempts to detect rectangular document boundary via Canny edges & contours."""
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if len(image.shape) == 3 else image
        blurred = cv2.GaussianBlur(gray, (5, 5), 0)
        edges = cv2.Canny(blurred, 50, 150)

        contours, _ = cv2.findContours(edges, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
        if not contours:
            return None

        sorted_contours = sorted(contours, key=cv2.contourArea, reverse=True)[:5]
        h, w = image.shape[:2]
        image_area = h * w

        for c in sorted_contours:
            area = cv2.contourArea(c)
            if area < image_area * 0.2:
                continue
            peri = cv2.arcLength(c, True)
            approx = cv2.approxPolyDP(c, 0.02 * peri, True)
            if len(approx) == 4:
                pts = approx.reshape(4, 2).tolist()
                return {
                    "boundary_detected": True,
                    "polygon_points": pts,
                    "bounding_box_area_ratio": round(area / image_area, 3),
                }

        return {"boundary_detected": False, "notes": "No clear quadrilateral document boundary found"}


preprocessor = DocumentPreprocessor()

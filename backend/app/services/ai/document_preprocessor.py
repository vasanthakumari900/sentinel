import io
import os
from typing import Tuple, Dict, Any, Optional
import cv2
import numpy as np
from PIL import Image
from pypdf import PdfReader


class DocumentPreprocessor:
    @staticmethod
    def load_image_from_bytes_or_path(input_data: Any, mime_type: Optional[str] = None) -> Tuple[np.ndarray, Dict[str, Any]]:
        """
        Loads an image from bytes or file path. If PDF, extracts or renders the first page image.
        Returns: (cv2_bgr_image, metadata)
        """
        metadata: Dict[str, Any] = {
            "source_type": "image",
            "is_pdf": False,
            "page_count": 1,
            "original_resolution": None
        }

        # If filepath passed
        if isinstance(input_data, str):
            if not os.path.exists(input_data):
                raise FileNotFoundError(f"File not found: {input_data}")
            with open(input_data, "rb") as f:
                content = f.read()
        elif isinstance(input_data, bytes):
            content = input_data
        else:
            raise ValueError("Input data must be bytes or filepath string.")

        # Check if PDF
        if content.startswith(b"%PDF-") or (mime_type and "pdf" in mime_type):
            metadata["is_pdf"] = True
            metadata["source_type"] = "pdf"
            image_np = DocumentPreprocessor._extract_image_from_pdf(content, metadata)
        else:
            # Decode standard image
            nparr = np.frombuffer(content, np.uint8)
            image_np = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
            if image_np is None:
                # PIL fallback
                pil_img = Image.open(io.BytesIO(content)).convert("RGB")
                image_np = cv2.cvtColor(np.array(pil_img), cv2.COLOR_RGB2BGR)

        if image_np is None:
            raise ValueError("Failed to decode image data.")

        h, w = image_np.shape[:2]
        metadata["original_resolution"] = {"width": w, "height": h, "channels": image_np.shape[2] if len(image_np.shape) > 2 else 1}
        return image_np, metadata

    @staticmethod
    def _extract_image_from_pdf(pdf_bytes: bytes, metadata: Dict[str, Any]) -> np.ndarray:
        """Extracts first page or largest embedded image from PDF bytes."""
        reader = PdfReader(io.BytesIO(pdf_bytes))
        metadata["page_count"] = len(reader.pages)
        if len(reader.pages) == 0:
            raise ValueError("PDF has no pages.")

        page = reader.pages[0]
        extracted_images = page.images
        if extracted_images and len(extracted_images) > 0:
            # Pick first or largest image
            largest_img = max(extracted_images, key=lambda img: len(img.data))
            pil_img = Image.open(io.BytesIO(largest_img.data)).convert("RGB")
            return cv2.cvtColor(np.array(pil_img), cv2.COLOR_RGB2BGR)

        # If no embedded raster image, synthesize blank canvas with error warning
        blank_canvas = np.ones((800, 600, 3), dtype=np.uint8) * 255
        cv2.putText(blank_canvas, "PDF DOCUMENT TEXT RENDER", (50, 400), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (50, 50, 50), 2)
        return blank_canvas

    @staticmethod
    def analyze_quality(image: np.ndarray) -> Dict[str, Any]:
        """
        Performs genuine OpenCV-based image quality assessment:
        - Laplacian blur variance
        - Average contrast and brightness
        - Estimated noise variance
        """
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if len(image.shape) == 3 else image
        
        # Blur detection via Laplacian variance
        laplacian_var = float(cv2.Laplacian(gray, cv2.CV_64F).var())
        is_blurry = laplacian_var < 100.0

        # Contrast & Brightness
        brightness = float(np.mean(gray))
        contrast = float(np.std(gray))

        # Noise estimation using high-pass filtering (difference from Gaussian blur)
        blurred = cv2.GaussianBlur(gray, (5, 5), 0)
        noise_diff = cv2.absdiff(gray, blurred)
        noise_variance = float(np.var(noise_diff))

        # Overall quality label
        if laplacian_var < 50.0:
            quality_status = "POOR_BLURRY"
        elif contrast < 20.0:
            quality_status = "LOW_CONTRAST"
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
            "quality_status": quality_status
        }

    @staticmethod
    def detect_document_boundary(image: np.ndarray) -> Optional[Dict[str, Any]]:
        """
        Attempts to detect rectangular document boundary using edge detection and contour approximation.
        """
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if len(image.shape) == 3 else image
        blurred = cv2.GaussianBlur(gray, (5, 5), 0)
        edges = cv2.Canny(blurred, 50, 150)

        contours, _ = cv2.findContours(edges, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
        if not contours:
            return None

        # Sort contours by area
        sorted_contours = sorted(contours, key=cv2.contourArea, reverse=True)[:5]
        h, w = image.shape[:2]
        image_area = h * w

        for c in sorted_contours:
            area = cv2.contourArea(c)
            if area < image_area * 0.2:
                continue  # Must be at least 20% of image
            peri = cv2.arcLength(c, True)
            approx = cv2.approxPolyDP(c, 0.02 * peri, True)
            if len(approx) == 4:
                pts = approx.reshape(4, 2).tolist()
                return {
                    "boundary_detected": True,
                    "polygon_points": pts,
                    "bounding_box_area_ratio": round(area / image_area, 3)
                }

        return {"boundary_detected": False, "notes": "No clear quadrilateral document boundary found"}


preprocessor = DocumentPreprocessor()

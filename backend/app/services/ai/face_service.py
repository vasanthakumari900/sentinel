import os
from typing import Any, Dict, List, Optional
import cv2
import numpy as np
from app.core.config import settings


class FaceService:
    def __init__(self):
        self.cascades: List[cv2.CascadeClassifier] = []
        for fname in ("haarcascade_frontalface_default.xml", "haarcascade_frontalface_alt2.xml"):
            path = os.path.join(cv2.data.haarcascades, fname)
            if os.path.exists(path):
                clf = cv2.CascadeClassifier(path)
                if not clf.empty():
                    self.cascades.append(clf)

    def detect_faces(self, image_bgr: np.ndarray) -> List[Dict[str, int]]:
        """Detects faces using OpenCV Haar Cascades with histogram normalization."""
        if not self.cascades:
            return []

        gray = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY) if len(image_bgr.shape) == 3 else image_bgr
        gray_eq = cv2.equalizeHist(gray)

        for cascade in self.cascades:
            faces = cascade.detectMultiScale(
                gray_eq,
                scaleFactor=1.1,
                minNeighbors=5,
                minSize=(40, 40),
            )
            if len(faces) > 0:
                boxes = [{"x": int(x), "y": int(y), "w": int(w), "h": int(h)} for (x, y, w, h) in faces]
                # Largest detected face first
                boxes.sort(key=lambda b: b["w"] * b["h"], reverse=True)
                return boxes
        return []

    def extract_face_embedding(self, face_crop_bgr: np.ndarray) -> np.ndarray:
        """Generates L2-normalized structural HOG + intensity face vector."""
        resized = cv2.resize(face_crop_bgr, (64, 64))
        gray = cv2.cvtColor(resized, cv2.COLOR_BGR2GRAY)
        gray = cv2.equalizeHist(gray)

        gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=1)
        gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=1)
        mag, angle = cv2.cartToPolar(gx, gy, angleInDegrees=True)

        cell_size = 16
        hist_bins = 8
        features = []
        for y in range(0, 64, cell_size):
            for x in range(0, 64, cell_size):
                cell_mag = mag[y:y + cell_size, x:x + cell_size]
                cell_ang = angle[y:y + cell_size, x:x + cell_size]
                hist, _ = np.histogram(cell_ang, bins=hist_bins, range=(0, 360), weights=cell_mag)
                features.extend(hist)

        flat_pixels = (gray.flatten().astype(np.float32) - 128.0) / 128.0
        combined = np.concatenate([np.array(features, dtype=np.float32), flat_pixels[:128]])

        norm = np.linalg.norm(combined)
        if norm > 0:
            combined = combined / norm
        return combined

    def compare_faces(
        self,
        doc_image_bgr: np.ndarray,
        secondary_image_bgr: Optional[np.ndarray] = None,
        similarity_threshold: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Detects faces and computes cosine similarity between document photo and live selfie."""
        threshold = similarity_threshold if similarity_threshold is not None else settings.FACE_SIMILARITY_THRESHOLD
        doc_faces = self.detect_faces(doc_image_bgr)

        result: Dict[str, Any] = {
            "face_detected_document": len(doc_faces) > 0,
            "document_face_count": len(doc_faces),
            "document_face_boxes": doc_faces,
            "face_detected_secondary": False,
            "similarity_score": None,
            "match_status": "INCONCLUSIVE",
            "confidence": 0.0,
            "details": "",
        }

        if len(doc_faces) == 0:
            result["match_status"] = "FACE_NOT_DETECTED"
            result["details"] = "No human face was detected within the document image."
            return result

        if secondary_image_bgr is None:
            result["match_status"] = "SINGLE_FACE_ISOLATED"
            result["confidence"] = 85.0
            result["details"] = "Document photo detected. Provide a secondary photo or live capture for 1:1 biometric comparison."
            return result

        secondary_faces = self.detect_faces(secondary_image_bgr)
        result["face_detected_secondary"] = len(secondary_faces) > 0

        if len(secondary_faces) == 0:
            result["match_status"] = "FACE_NOT_DETECTED_IN_SECONDARY"
            result["details"] = "Face detected in document, but no face was found in the comparison selfie/secondary image."
            return result

        df = doc_faces[0]
        sf = secondary_faces[0]
        doc_crop = doc_image_bgr[df["y"]:df["y"] + df["h"], df["x"]:df["x"] + df["w"]]
        sec_crop = secondary_image_bgr[sf["y"]:sf["y"] + sf["h"], sf["x"]:sf["x"] + sf["w"]]

        if doc_crop.size == 0 or sec_crop.size == 0:
            result["match_status"] = "INCONCLUSIVE"
            result["details"] = "Invalid crop dimensions."
            return result

        emb1 = self.extract_face_embedding(doc_crop)
        emb2 = self.extract_face_embedding(sec_crop)

        cosine_sim = float(np.dot(emb1, emb2) / (np.linalg.norm(emb1) * np.linalg.norm(emb2) + 1e-7))
        normalized_sim = max(0.0, min(1.0, (cosine_sim + 1.0) / 2.0))
        result["similarity_score"] = round(normalized_sim * 100.0, 1)

        strong_cutoff = max(0.65, threshold + 0.08)
        possible_cutoff = max(0.45, threshold - 0.08)

        if normalized_sim >= strong_cutoff:
            result["match_status"] = "MATCH"
            result["confidence"] = round(normalized_sim * 100.0, 1)
            result["details"] = f"Strong biometric facial consistency verified ({result['similarity_score']}% similarity)."
        elif normalized_sim >= possible_cutoff:
            result["match_status"] = "POSSIBLE_MATCH"
            result["confidence"] = round(normalized_sim * 100.0, 1)
            result["details"] = f"Moderate facial consistency ({result['similarity_score']}% similarity). Human review recommended."
        else:
            result["match_status"] = "NO_MATCH"
            result["confidence"] = round((1.0 - normalized_sim) * 100.0, 1)
            result["details"] = f"Facial discrepancy detected ({result['similarity_score']}% similarity). Potential identity mismatch."

        return result


face_service = FaceService()

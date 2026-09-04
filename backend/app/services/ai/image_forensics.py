import io
import os
from typing import Dict, Any, List, Tuple
import cv2
import numpy as np
from PIL import Image
from app.services.storage.storage_service import storage_service


class ImageForensicEngine:
    @staticmethod
    def run_ela(image_bgr: np.ndarray, case_id: str, quality: int = 90, scale: int = 15) -> Tuple[float, str, str]:
        """
        Executes Error Level Analysis (ELA):
        1. Re-compresses image to JPEG at specified quality level.
        2. Computes absolute difference against original.
        3. Scales error to highlight high-variance edited zones.
        4. Saves the resulting visual heatmap for forensic inspector.
        Returns: (ela_mean_score, anomaly_status, heatmap_saved_path)
        """
        # Convert BGR to PIL RGB
        rgb_img = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2RGB)
        pil_orig = Image.fromarray(rgb_img)

        # Re-save to memory at 90% JPEG quality
        buffer = io.BytesIO()
        pil_orig.save(buffer, "JPEG", quality=quality)
        buffer.seek(0)
        recompressed = Image.open(buffer).convert("RGB")
        recompressed_np = np.array(recompressed)

        # Compute absolute difference
        diff = np.abs(rgb_img.astype(np.float32) - recompressed_np.astype(np.float32))
        ela_mean = float(np.mean(diff))
        ela_std = float(np.std(diff))
        ela_max = float(np.max(diff))

        # Scale difference for visual human inspection
        scaled_diff = np.clip(diff * scale, 0, 255).astype(np.uint8)
        gray_diff = cv2.cvtColor(scaled_diff, cv2.COLOR_RGB2GRAY)
        
        # Apply JET colormap for clear forensic heatmap rendering
        heatmap = cv2.applyColorMap(gray_diff, cv2.COLORMAP_JET)

        # Save derived heatmap to disk
        _, encoded = cv2.imencode(".png", heatmap)
        heatmap_path = storage_service.save_derived_image(case_id, "ela_heatmap", encoded.tobytes(), ".png")

        # Determine anomaly
        # Uniform natural images usually have consistent low error levels.
        # Spliced/re-saved portions introduce high localized std and max values.
        if ela_max > 85.0 and ela_std > 8.0:
            status = "ANOMALOUS_TAMPERING_INDICATOR"
        elif ela_mean > 15.0 or ela_max > 60.0:
            status = "SUSPICIOUS_RECOMPRESSION"
        else:
            status = "NORMAL_AUTHENTIC"

        return round(ela_mean, 2), status, heatmap_path

    @staticmethod
    def run_noise_inconsistency(image_bgr: np.ndarray, grid_size: int = 32) -> Tuple[float, str]:
        """
        Calculates local noise variance distribution across grid tiles.
        Disparate noise floors indicate spliced content from different source captures.
        """
        gray = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY)
        h, w = gray.shape

        # High-pass filter to extract high frequency noise
        blurred = cv2.medianBlur(gray, 3)
        noise = cv2.absdiff(gray, blurred)

        tile_stds = []
        for y in range(0, h - grid_size, grid_size):
            for x in range(0, w - grid_size, grid_size):
                patch = noise[y:y+grid_size, x:x+grid_size]
                tile_stds.append(np.std(patch))

        if not tile_stds:
            return 0.0, "UNIFORM"

        noise_disparity = float(np.std(tile_stds))
        if noise_disparity > 8.0:
            status = "HIGH_NOISE_INCONSISTENCY"
        elif noise_disparity > 4.5:
            status = "MODERATE_INCONSISTENCY"
        else:
            status = "UNIFORM_NOISE_FLOOR"

        return round(noise_disparity, 2), status

    @staticmethod
    def run_copy_move_detection(image_bgr: np.ndarray) -> Tuple[int, List[Dict[str, int]]]:
        """
        Detects copy-move forgery (e.g. cloned signatures, duplicated seals or numbers)
        using ORB feature extraction and distance matching.
        """
        gray = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY)
        orb = cv2.ORB_create(nfeatures=1500)
        keypoints, descriptors = orb.detectAndCompute(gray, None)

        if descriptors is None or len(keypoints) < 10:
            return 0, []

        # Brute Force Matcher with k=2
        bf = cv2.BFMatcher(cv2.NORM_HAMMING)
        try:
            matches = bf.knnMatch(descriptors, descriptors, k=3)
        except Exception:
            return 0, []

        cloned_pairs = 0
        suspicious_regions: List[Dict[str, int]] = []

        # Find matches that are not the same point (distance > 0)
        # but have very similar descriptors AND are spatially separated by > 40 pixels
        for m in matches:
            if len(m) >= 2:
                best, second = m[0], m[1]
                # If first match is identity (same keypoint), check second
                target = second if best.distance == 0 else best
                if target.queryIdx != target.trainIdx and target.distance < 25:
                    pt1 = keypoints[target.queryIdx].pt
                    pt2 = keypoints[target.trainIdx].pt
                    dist = np.sqrt((pt1[0] - pt2[0])**2 + (pt1[1] - pt2[1])**2)
                    if dist > 45.0:  # Spatially distinct cloned points
                        cloned_pairs += 1
                        if len(suspicious_regions) < 10:
                            suspicious_regions.append({
                                "x": int(pt1[0]),
                                "y": int(pt1[1]),
                                "w": 25,
                                "h": 25,
                                "reason": f"Cloned feature match at distance {round(dist, 1)}px"
                            })

        return cloned_pairs, suspicious_regions

    @staticmethod
    def analyze_document(image_bgr: np.ndarray, case_id: str) -> Dict[str, Any]:
        """
        Runs comprehensive multi-layer forensic analysis on the document.
        Strictly computes results from actual pixel arrays.
        """
        ela_score, ela_status, heatmap_path = ImageForensicEngine.run_ela(image_bgr, case_id)
        noise_disparity, noise_status = ImageForensicEngine.run_noise_inconsistency(image_bgr)
        clone_count, cloned_regions = ImageForensicEngine.run_copy_move_detection(image_bgr)

        all_suspicious_regions = list(cloned_regions)

        # Detect high-variance ELA regions if tampering suspected
        gray = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY)
        h, w = gray.shape

        return {
            "ela_score": ela_score,
            "ela_anomaly_detected": ela_status,
            "ela_heatmap_path": heatmap_path,
            "noise_variance": noise_disparity,
            "noise_status": noise_status,
            "copy_move_clones_found": clone_count,
            "suspicious_regions": all_suspicious_regions,
            "analysis_executed": True
        }


forensic_engine = ImageForensicEngine()

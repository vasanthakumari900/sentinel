import io
import logging
from typing import Any, Dict, List, Optional, Tuple
import cv2
import numpy as np
from PIL import Image
from app.core.config import settings
from app.services.storage.storage_service import storage_service

logger = logging.getLogger("sentinel.forensics")

ELA_NO_ANOMALY_STATUS = "NO_ELA_ANOMALY_DETECTED"
LEGACY_ELA_STATUS_MAP = {
    "NORMAL_AUTHENTIC": ELA_NO_ANOMALY_STATUS,
    "NORMAL": ELA_NO_ANOMALY_STATUS,
}


def normalize_ela_status(status: Optional[str]) -> str:
    """Normalizes legacy ELA status labels (e.g. NORMAL_AUTHENTIC) for backward compatibility."""
    if not status:
        return ELA_NO_ANOMALY_STATUS
    upper = str(status).strip().upper()
    return LEGACY_ELA_STATUS_MAP.get(upper, upper)


class ImageForensicEngine:
    @staticmethod
    def run_ela(
        image_bgr: np.ndarray,
        case_id: str,
        quality: int = 90,
        scale: int = 15,
        ela_threshold: Optional[float] = None,
    ) -> Tuple[float, str, str, List[Dict[str, Any]]]:
        """
        Executes Error Level Analysis (ELA) and extracts localized high-error tile regions.
        Returns: (ela_mean_score, anomaly_status, heatmap_saved_path, ela_regions)
        """
        threshold = ela_threshold if ela_threshold is not None else settings.ELA_ANOMALY_THRESHOLD
        rgb_img = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2RGB)
        pil_orig = Image.fromarray(rgb_img)

        buffer = io.BytesIO()
        pil_orig.save(buffer, "JPEG", quality=quality)
        buffer.seek(0)
        recompressed = Image.open(buffer).convert("RGB")
        recompressed_np = np.array(recompressed)

        diff = np.abs(rgb_img.astype(np.float32) - recompressed_np.astype(np.float32))
        ela_mean = float(np.mean(diff))
        ela_std = float(np.std(diff))
        ela_max = float(np.max(diff))

        scaled_diff = np.clip(diff * scale, 0, 255).astype(np.uint8)
        gray_diff = cv2.cvtColor(scaled_diff, cv2.COLOR_RGB2GRAY)
        heatmap = cv2.applyColorMap(gray_diff, cv2.COLORMAP_JET)

        _, encoded = cv2.imencode(".png", heatmap)
        heatmap_path = storage_service.save_derived_image(case_id, "ela_heatmap", encoded.tobytes(), ".png")

        if ela_max > 85.0 and ela_std > 8.0:
            status = "ANOMALOUS_TAMPERING_INDICATOR"
        elif ela_mean > threshold or ela_max > 60.0:
            status = "SUSPICIOUS_RECOMPRESSION"
        else:
            status = ELA_NO_ANOMALY_STATUS

        # Identify highest localized ELA variance tiles for visual overlay
        ela_regions: List[Dict[str, Any]] = []
        if status != ELA_NO_ANOMALY_STATUS:
            h, w = diff.shape[:2]
            tile = max(32, min(h, w) // 8)
            tile_scores = []
            diff_gray = np.mean(diff, axis=2)
            for y in range(0, h - tile + 1, tile):
                for x in range(0, w - tile + 1, tile):
                    patch = diff_gray[y:y + tile, x:x + tile]
                    patch_mean = float(np.mean(patch))
                    patch_max = float(np.max(patch))
                    if patch_mean > max(threshold * 0.9, ela_mean + ela_std * 1.5) or patch_max > 75.0:
                        tile_scores.append((patch_mean, x, y, tile, tile))
            tile_scores.sort(reverse=True)
            for p_mean, x, y, tw, th in tile_scores[:6]:
                ela_regions.append(
                    {
                        "x": int(x),
                        "y": int(y),
                        "w": int(tw),
                        "h": int(th),
                        "reason": f"Elevated ELA error zone (mean Δ={round(p_mean, 1)})",
                    }
                )

        return round(ela_mean, 2), status, heatmap_path, ela_regions

    @staticmethod
    def run_noise_inconsistency(
        image_bgr: np.ndarray,
        grid_size: int = 32,
        noise_threshold: Optional[float] = None,
    ) -> Tuple[float, str]:
        """Calculates local noise variance distribution across grid tiles."""
        threshold = noise_threshold if noise_threshold is not None else settings.NOISE_ANOMALY_THRESHOLD
        gray = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY)
        h, w = gray.shape

        blurred = cv2.medianBlur(gray, 3)
        noise = cv2.absdiff(gray, blurred)

        tile_stds = []
        for y in range(0, h - grid_size, grid_size):
            for x in range(0, w - grid_size, grid_size):
                patch = noise[y:y + grid_size, x:x + grid_size]
                tile_stds.append(np.std(patch))

        if not tile_stds:
            return 0.0, "UNIFORM_NOISE_FLOOR"

        noise_disparity = float(np.std(tile_stds))
        high_cut = max(8.0, threshold * 0.45)
        mod_cut = max(4.5, threshold * 0.25)

        if noise_disparity > high_cut:
            status = "HIGH_NOISE_INCONSISTENCY"
        elif noise_disparity > mod_cut:
            status = "MODERATE_INCONSISTENCY"
        else:
            status = "UNIFORM_NOISE_FLOOR"

        return round(noise_disparity, 2), status

    @staticmethod
    def run_copy_move_detection(image_bgr: np.ndarray) -> Tuple[int, List[Dict[str, Any]], Optional[str]]:
        """Detects copy-move forgery using ORB feature extraction and distance matching."""
        gray = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY)
        orb = cv2.ORB_create(nfeatures=1500)
        keypoints, descriptors = orb.detectAndCompute(gray, None)

        if descriptors is None or len(keypoints) < 10:
            return 0, [], None

        bf = cv2.BFMatcher(cv2.NORM_HAMMING)
        try:
            matches = bf.knnMatch(descriptors, descriptors, k=3)
        except Exception as exc:
            logger.error("Copy-move ORB matcher failed: %s", exc)
            return 0, [], f"ORB matcher error: {type(exc).__name__}"

        cloned_pairs = 0
        suspicious_regions: List[Dict[str, Any]] = []

        for m in matches:
            if len(m) >= 2:
                best, second = m[0], m[1]
                target = second if best.distance == 0 else best
                if target.queryIdx != target.trainIdx and target.distance < 25:
                    pt1 = keypoints[target.queryIdx].pt
                    pt2 = keypoints[target.trainIdx].pt
                    dist = np.sqrt((pt1[0] - pt2[0]) ** 2 + (pt1[1] - pt2[1]) ** 2)
                    if dist > 45.0:
                        cloned_pairs += 1
                        if len(suspicious_regions) < 10:
                            suspicious_regions.append(
                                {
                                    "x": max(0, int(pt1[0]) - 12),
                                    "y": max(0, int(pt1[1]) - 12),
                                    "w": 25,
                                    "h": 25,
                                    "reason": f"Cloned feature match at distance {round(dist, 1)}px",
                                }
                            )

        return cloned_pairs, suspicious_regions, None

    @staticmethod
    def analyze_document(
        image_bgr: np.ndarray,
        case_id: str,
        ela_threshold: Optional[float] = None,
        noise_threshold: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Runs comprehensive multi-layer forensic analysis on pixel arrays."""
        ela_score, ela_status, heatmap_path, ela_regions = ImageForensicEngine.run_ela(
            image_bgr, case_id, ela_threshold=ela_threshold
        )
        noise_disparity, noise_status = ImageForensicEngine.run_noise_inconsistency(
            image_bgr, noise_threshold=noise_threshold
        )
        clone_count, cloned_regions, cm_error = ImageForensicEngine.run_copy_move_detection(image_bgr)

        all_suspicious_regions = list(cloned_regions) + list(ela_regions)

        return {
            "ela_score": ela_score,
            "ela_anomaly_detected": ela_status,
            "ela_heatmap_path": heatmap_path,
            "noise_variance": noise_disparity,
            "noise_status": noise_status,
            "copy_move_clones_found": clone_count,
            "suspicious_regions": all_suspicious_regions,
            "analysis_executed": cm_error is None,
            "error": cm_error,
            "calibrated_probability": False,
            "authenticity_verified": False,
            "ela_calibrated": False,
            "ela_scoring_eligible": True,
            "noise_calibrated": False,
            "noise_scoring_eligible": False,
            "copy_move_calibrated": False,
            "copy_move_scoring_eligible": False,
            "diagnostic_signals": {
                "ela": {
                    "status": ela_status,
                    "calibrated": False,
                    "scoring_eligible": True,
                    "proves_authenticity": False,
                    "interpretation": (
                        "No ELA recompression anomaly detected; absence of anomaly does NOT prove authenticity."
                        if normalize_ela_status(ela_status) == ELA_NO_ANOMALY_STATUS
                        else f"ELA heuristic flagged {ela_status}."
                    ),
                },
                "noise_inconsistency": {
                    "status": noise_status,
                    "calibrated": False,
                    "scoring_eligible": False,
                    "recommended_weight": 0.0,
                    "diagnostic_only": True,
                },
                "copy_move_orb": {
                    "clones_found": clone_count,
                    "calibrated": False,
                    "scoring_eligible": False,
                    "recommended_weight": 0.0,
                    "diagnostic_only": True,
                },
            },
        }


# Backward-compatible wrapper preserving tuple return signature for direct callers/tests
class _LegacyELACompatEngine(ImageForensicEngine):
    @staticmethod
    def run_ela(  # type: ignore[override]
        image_bgr: np.ndarray,
        case_id: str,
        quality: int = 90,
        scale: int = 15,
        ela_threshold: Optional[float] = None,
    ) -> Tuple[float, str, str]:
        score, status, path, _ = ImageForensicEngine.run_ela(
            image_bgr, case_id, quality=quality, scale=scale, ela_threshold=ela_threshold
        )
        return score, status, path

    @staticmethod
    def analyze_document(
        image_bgr: np.ndarray,
        case_id: str,
        ela_threshold: Optional[float] = None,
        noise_threshold: Optional[float] = None,
    ) -> Dict[str, Any]:
        return ImageForensicEngine.analyze_document(
            image_bgr, case_id, ela_threshold=ela_threshold, noise_threshold=noise_threshold
        )


forensic_engine = _LegacyELACompatEngine()

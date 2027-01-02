import hashlib
import io
import logging
from typing import Any, Dict, List, Optional, Tuple
import cv2
import numpy as np
from PIL import ExifTags, Image
from app.core.config import settings
from app.services.storage.storage_service import storage_service

logger = logging.getLogger("sentinel.forensics")

FORENSICS_ALGORITHM_VERSION = "2.2.0-heuristic-diagnostic"
_EDITING_SOFTWARE_MARKERS = (
    "photoshop",
    "gimp",
    "canva",
    "snapseed",
    "lightroom",
    "affinity",
    "pixelmator",
    "paint.net",
    "picsart",
    "corel",
)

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
    def _run_ela_with_hash(
        image_bgr: np.ndarray,
        case_id: str,
        quality: int = 90,
        scale: int = 15,
        ela_threshold: Optional[float] = None,
    ) -> Tuple[float, str, str, List[Dict[str, Any]], str]:
        """Executes ELA and returns (mean_score, status, heatmap_path, ela_regions, heatmap_sha256)."""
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
        heatmap_bytes = encoded.tobytes()
        heatmap_path = storage_service.save_derived_image(case_id, "ela_heatmap", heatmap_bytes, ".png")
        heatmap_sha256 = hashlib.sha256(heatmap_bytes).hexdigest()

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

        return round(ela_mean, 2), status, heatmap_path, ela_regions, heatmap_sha256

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
        score, status, path, regions, _ = ImageForensicEngine._run_ela_with_hash(
            image_bgr, case_id, quality=quality, scale=scale, ela_threshold=ela_threshold
        )
        return score, status, path, regions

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
    def analyze_metadata(source_bytes: Optional[bytes]) -> Dict[str, Any]:
        """Inspects EXIF/container metadata conservatively.

        Missing metadata alone is informational and is NEVER treated as fraud.
        """
        if not source_bytes:
            return {
                "analysis_executed": False,
                "status": "NOT_AVAILABLE",
                "classification": "INCONCLUSIVE",
                "has_exif": False,
                "editing_software_detected": False,
                "software_tag": None,
                "timestamp_mismatch": False,
                "timestamps": {},
                "explanation": "Source bytes not provided for metadata inspection.",
            }
        if source_bytes.startswith(b"%PDF-"):
            return {
                "analysis_executed": True,
                "status": "PDF_CONTAINER_METADATA_LIMITED",
                "classification": "INFORMATIONAL",
                "has_exif": False,
                "editing_software_detected": False,
                "software_tag": None,
                "timestamp_mismatch": False,
                "timestamps": {},
                "explanation": "PDF container uploaded; raster EXIF inspection is not applicable.",
            }
        try:
            with Image.open(io.BytesIO(source_bytes)) as img:
                raw_exif = img.getexif()
                info_software = img.info.get("Software") or img.info.get("software")
        except Exception as exc:
            return {
                "analysis_executed": False,
                "status": "METADATA_PARSE_ERROR",
                "classification": "INCONCLUSIVE",
                "has_exif": False,
                "editing_software_detected": False,
                "software_tag": None,
                "timestamp_mismatch": False,
                "timestamps": {},
                "explanation": f"Unable to parse image metadata ({type(exc).__name__}).",
            }

        tag_map = {ExifTags.TAGS.get(k, str(k)): v for k, v in (raw_exif or {}).items()}
        if raw_exif:
            try:
                sub_ifd = raw_exif.get_ifd(0x8769)
                if isinstance(sub_ifd, dict):
                    for k, v in sub_ifd.items():
                        tag_name = ExifTags.TAGS.get(k, str(k))
                        tag_map.setdefault(tag_name, v)
            except Exception:
                pass
        has_exif = bool(tag_map)
        software_val = str(tag_map.get("Software") or info_software or "").strip() or None
        editing_software = bool(
            software_val and any(marker in software_val.lower() for marker in _EDITING_SOFTWARE_MARKERS)
        )
        timestamps = {
            k: str(tag_map[k]).strip()
            for k in ("DateTime", "DateTimeOriginal", "DateTimeDigitized")
            if tag_map.get(k)
        }
        unique_ts = set(timestamps.values())
        timestamp_mismatch = len(unique_ts) > 1

        if not has_exif and not software_val:
            status = "METADATA_ABSENT_NOT_FRAUD"
            classification = "INFORMATIONAL"
            explanation = (
                "No EXIF metadata present (common for messaging apps, scanners, and screenshots). "
                "Absence of metadata alone does NOT indicate tampering."
            )
        elif editing_software and timestamp_mismatch:
            status = "EDITING_SOFTWARE_AND_TIMESTAMP_MISMATCH"
            classification = "SUSPICIOUS"
            explanation = (
                f"Metadata references image-editing software ('{software_val}') and inconsistent timestamps; "
                "manual review recommended."
            )
        elif editing_software:
            status = "EDITING_SOFTWARE_TAG_PRESENT"
            classification = "SUSPICIOUS"
            explanation = (
                f"Metadata references image-editing software ('{software_val}'). "
                "Editing software may reflect harmless cropping/resizing; manual review recommended."
            )
        elif timestamp_mismatch:
            status = "TIMESTAMP_MISMATCH_OBSERVED"
            classification = "INCONCLUSIVE"
            explanation = "Creation and modification timestamps differ; may reflect re-saving or export."
        else:
            status = "METADATA_PRESENT_CONSISTENT"
            classification = "INFORMATIONAL"
            explanation = "EXIF metadata present without editing-software tags or timestamp conflicts."

        return {
            "analysis_executed": True,
            "status": status,
            "classification": classification,
            "has_exif": has_exif,
            "editing_software_detected": editing_software,
            "software_tag": software_val[:120] if software_val else None,
            "timestamp_mismatch": timestamp_mismatch,
            "timestamps": timestamps,
            "explanation": explanation,
            "proves_authenticity": False,
            "absence_is_fraud": False,
        }

    @staticmethod
    def analyze_copy_move_geometric(
        image_bgr: np.ndarray,
        *,
        bin_size_px: int = 16,
        min_cluster_size: int = 4,
    ) -> Dict[str, Any]:
        """Clusters ORB match displacement vectors to separate coherent cloned regions from repetitive text."""
        gray = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY)
        orb = cv2.ORB_create(nfeatures=1500)
        keypoints, descriptors = orb.detectAndCompute(gray, None)

        if descriptors is None or len(keypoints) < 10:
            return {
                "raw_cloned_pairs": 0,
                "consistent_clusters": 0,
                "max_cluster_size": 0,
                "clustered_pair_count": 0,
                "false_positive_reduction_pct": 0.0,
                "geometric_consistency_status": "NO_CLONE_CLUSTER_DETECTED",
                "suspicious_regions": [],
                "error": None,
            }

        bf = cv2.BFMatcher(cv2.NORM_HAMMING)
        try:
            matches = bf.knnMatch(descriptors, descriptors, k=3)
        except Exception as exc:
            logger.error("Copy-move ORB matcher failed: %s", exc)
            return {
                "raw_cloned_pairs": 0,
                "consistent_clusters": 0,
                "max_cluster_size": 0,
                "clustered_pair_count": 0,
                "false_positive_reduction_pct": 0.0,
                "geometric_consistency_status": "ERROR",
                "suspicious_regions": [],
                "error": f"ORB matcher error: {type(exc).__name__}",
            }

        raw_pairs = 0
        buckets: Dict[Tuple[int, int], List[Tuple[Tuple[float, float], float]]] = {}
        for m in matches:
            if len(m) >= 2:
                best, second = m[0], m[1]
                target = second if best.distance == 0 else best
                if target.queryIdx != target.trainIdx and target.distance < 25:
                    pt1 = keypoints[target.queryIdx].pt
                    pt2 = keypoints[target.trainIdx].pt
                    dx = pt2[0] - pt1[0]
                    dy = pt2[1] - pt1[1]
                    dist = float(np.sqrt(dx * dx + dy * dy))
                    if dist > 45.0:
                        raw_pairs += 1
                        key = (int(round(dx / bin_size_px)), int(round(dy / bin_size_px)))
                        buckets.setdefault(key, []).append(((float(pt1[0]), float(pt1[1])), dist))

        consistent_buckets = [items for items in buckets.values() if len(items) >= min_cluster_size]
        consistent_buckets.sort(key=len, reverse=True)
        clustered_pair_count = sum(len(items) for items in consistent_buckets)
        max_cluster = len(consistent_buckets[0]) if consistent_buckets else 0
        reduction_pct = (
            round(((raw_pairs - clustered_pair_count) / raw_pairs) * 100.0, 2)
            if raw_pairs > 0
            else 0.0
        )

        suspicious_regions: List[Dict[str, Any]] = []
        for items in consistent_buckets[:3]:
            for pt1, dist in items[:3]:
                if len(suspicious_regions) < 10:
                    suspicious_regions.append(
                        {
                            "x": max(0, int(pt1[0]) - 12),
                            "y": max(0, int(pt1[1]) - 12),
                            "w": 25,
                            "h": 25,
                            "reason": (
                                f"Geometrically clustered match (cluster={len(items)}, dist={round(dist, 1)}px)"
                            ),
                        }
                    )

        if max_cluster >= 8:
            geo_status = "COHERENT_COPY_MOVE_CLUSTER_DETECTED"
        elif consistent_buckets:
            geo_status = "WEAK_CLUSTER_INCONCLUSIVE"
        else:
            geo_status = "NO_CLONE_CLUSTER_DETECTED"

        return {
            "raw_cloned_pairs": raw_pairs,
            "consistent_clusters": len(consistent_buckets),
            "max_cluster_size": max_cluster,
            "clustered_pair_count": clustered_pair_count,
            "false_positive_reduction_pct": reduction_pct,
            "geometric_consistency_status": geo_status,
            "suspicious_regions": suspicious_regions,
            "error": None,
        }

    @staticmethod
    def analyze_resampling_indicators(image_bgr: np.ndarray) -> Dict[str, Any]:
        """Estimates uncalibrated periodic resampling cues via high-pass 2D FFT spectrum.

        Strictly diagnostic (weight 0.0). Periodicity can arise legitimately from scanners,
        halftones, PDF rasterization, or camera sensors and is NEVER proof of manipulation.
        """
        if image_bgr is None or not isinstance(image_bgr, np.ndarray) or image_bgr.size == 0:
            return {
                "analysis_executed": False,
                "status": "NOT_AVAILABLE",
                "peak_to_median_ratio": None,
                "calibrated": False,
                "scoring_eligible": False,
                "recommended_weight": 0.0,
                "diagnostic_only": True,
                "explanation": "Empty or invalid image buffer; resampling analysis skipped.",
            }
        gray = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY) if image_bgr.ndim == 3 else image_bgr
        h, w = gray.shape[:2]
        if min(h, w) < 64:
            return {
                "analysis_executed": False,
                "status": "RESOLUTION_TOO_LOW",
                "peak_to_median_ratio": None,
                "calibrated": False,
                "scoring_eligible": False,
                "recommended_weight": 0.0,
                "diagnostic_only": True,
                "explanation": "Image smaller than 64x64; spectral resampling cue unavailable.",
            }
        # Bound FFT size for predictable CPU and memory cost.
        max_edge = max(h, w)
        if max_edge > 512:
            scale = 512.0 / float(max_edge)
            work = cv2.resize(
                gray,
                (max(64, int(round(w * scale))), max(64, int(round(h * scale)))),
                interpolation=cv2.INTER_AREA,
            )
        else:
            work = gray

        work_f = work.astype(np.float32)
        high_pass = work_f - cv2.GaussianBlur(work_f, (5, 5), 1.0)
        window = np.outer(np.hanning(high_pass.shape[0]), np.hanning(high_pass.shape[1])).astype(np.float32)
        spectrum = np.abs(np.fft.fftshift(np.fft.fft2(high_pass * window)))

        # Exclude central DC neighborhood from peak statistics.
        cy, cx = spectrum.shape[0] // 2, spectrum.shape[1] // 2
        ry = max(4, spectrum.shape[0] // 16)
        rx = max(4, spectrum.shape[1] // 16)
        mask = np.ones_like(spectrum, dtype=bool)
        mask[cy - ry:cy + ry, cx - rx:cx + rx] = False
        outer = spectrum[mask]
        median_val = float(np.median(outer))
        peak_val = float(np.max(outer))
        if median_val <= 1e-6:
            return {
                "analysis_executed": True,
                "status": "UNIFORM_NO_RESAMPLING_CUE",
                "peak_to_median_ratio": 0.0,
                "calibrated": False,
                "scoring_eligible": False,
                "recommended_weight": 0.0,
                "diagnostic_only": True,
                "explanation": "Uniform high-pass spectrum; no periodic resampling cue observed.",
            }
        ratio = round(peak_val / median_val, 2)
        if ratio >= 25.0:
            status = "PERIODIC_RESAMPLING_CUE_OBSERVED"
            explanation = (
                f"High-frequency spectral peak ratio ({ratio}x) observed; may reflect resizing, "
                "halftone printing, or PDF rasterization (diagnostic only, NOT proof of tampering)."
            )
        else:
            status = "NO_STRONG_RESAMPLING_CUE"
            explanation = (
                f"No strong periodic resampling spike detected (peak/median={ratio}x; "
                "absence does NOT prove authenticity)."
            )
        return {
            "analysis_executed": True,
            "status": status,
            "peak_to_median_ratio": ratio,
            "calibrated": False,
            "scoring_eligible": False,
            "recommended_weight": 0.0,
            "diagnostic_only": True,
            "explanation": explanation,
        }

    @staticmethod
    def correlate_evidence(
        *,
        ela_status: str,
        noise_status: str,
        copy_move_geometry: Dict[str, Any],
        metadata_analysis: Dict[str, Any],
        resampling_analysis: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Produces conservative, explainable forensic indicator correlation.

        Groups correlated pixel-statistics signals (ELA, noise, resampling) under a shared
        `independent_signal_group` so overlapping anomalies are never double-counted.
        """
        norm_ela = normalize_ela_status(ela_status)
        indicators: List[Dict[str, str]] = []
        suspicious_groups: set[str] = set()

        if norm_ela == "ANOMALOUS_TAMPERING_INDICATOR":
            suspicious_groups.add("pixel_recompression_statistics")
            indicators.append(
                {
                    "signal": "ELA",
                    "independent_signal_group": "pixel_recompression_statistics",
                    "level": "SUSPICIOUS",
                    "explanation": "Elevated localized ELA recompression variance detected; requires manual review (not standalone proof).",
                }
            )
        elif norm_ela == "SUSPICIOUS_RECOMPRESSION":
            indicators.append(
                {
                    "signal": "ELA",
                    "independent_signal_group": "pixel_recompression_statistics",
                    "level": "INCONCLUSIVE",
                    "explanation": "Moderate ELA variance may reflect JPEG re-saving or compression history.",
                }
            )
        else:
            indicators.append(
                {
                    "signal": "ELA",
                    "independent_signal_group": "pixel_recompression_statistics",
                    "level": "INFORMATIONAL",
                    "explanation": "No ELA anomaly detected; absence of anomaly does NOT prove authenticity.",
                }
            )

        geo_status = str(copy_move_geometry.get("geometric_consistency_status") or "UNKNOWN")
        if geo_status == "COHERENT_COPY_MOVE_CLUSTER_DETECTED":
            suspicious_groups.add("spatial_keypoint_duplication")
            indicators.append(
                {
                    "signal": "COPY_MOVE_GEOMETRY",
                    "independent_signal_group": "spatial_keypoint_duplication",
                    "level": "SUSPICIOUS",
                    "explanation": (
                        f"Coherent displacement cluster (max={copy_move_geometry.get('max_cluster_size', 0)}) observed; "
                        "diagnostic only pending calibration."
                    ),
                }
            )
        else:
            indicators.append(
                {
                    "signal": "COPY_MOVE_GEOMETRY",
                    "independent_signal_group": "spatial_keypoint_duplication",
                    "level": "INFORMATIONAL",
                    "explanation": f"Copy-move geometric check status: {geo_status} (weight 0.0 diagnostic only).",
                }
            )

        indicators.append(
            {
                "signal": "NOISE_FLOOR",
                "independent_signal_group": "pixel_recompression_statistics",
                "level": "INCONCLUSIVE" if noise_status != "UNIFORM_NOISE_FLOOR" else "INFORMATIONAL",
                "explanation": f"Noise distribution status: {noise_status} (uncalibrated diagnostic only).",
            }
        )

        if resampling_analysis is not None:
            r_status = str(resampling_analysis.get("status") or "NOT_AVAILABLE")
            indicators.append(
                {
                    "signal": "RESAMPLING_FFT",
                    "independent_signal_group": "pixel_recompression_statistics",
                    "level": "INCONCLUSIVE" if r_status == "PERIODIC_RESAMPLING_CUE_OBSERVED" else "INFORMATIONAL",
                    "explanation": str(resampling_analysis.get("explanation") or "Resampling status unavailable."),
                }
            )

        meta_cls = str(metadata_analysis.get("classification") or "INCONCLUSIVE")
        if meta_cls == "SUSPICIOUS":
            suspicious_groups.add("container_metadata")
        indicators.append(
            {
                "signal": "METADATA",
                "independent_signal_group": "container_metadata",
                "level": meta_cls,
                "explanation": str(metadata_analysis.get("explanation") or "Metadata status unavailable."),
            }
        )

        suspicious_count = len(suspicious_groups)
        overall = "REQUIRES_MANUAL_REVIEW" if suspicious_count >= 1 else "INFORMATIONAL"
        return {
            "overall_forensic_level": overall,
            "suspicious_signal_count": suspicious_count,
            "suspicious_independent_groups": sorted(suspicious_groups),
            "double_counting_prevented": True,
            "indicators": indicators,
            "proves_authenticity": False,
            "proves_forgery": False,
        }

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
        source_bytes: Optional[bytes] = None,
    ) -> Dict[str, Any]:
        """Runs comprehensive multi-layer forensic analysis on pixel arrays and optional source bytes."""
        ela_score, ela_status, heatmap_path, ela_regions, heatmap_sha256 = (
            ImageForensicEngine._run_ela_with_hash(image_bgr, case_id, ela_threshold=ela_threshold)
        )
        noise_disparity, noise_status = ImageForensicEngine.run_noise_inconsistency(
            image_bgr, noise_threshold=noise_threshold
        )
        geo_cm = ImageForensicEngine.analyze_copy_move_geometric(image_bgr)
        clone_count = int(geo_cm["raw_cloned_pairs"])
        cloned_regions = list(geo_cm["suspicious_regions"])
        cm_error = geo_cm["error"]
        metadata_analysis = ImageForensicEngine.analyze_metadata(source_bytes)
        resampling_analysis = ImageForensicEngine.analyze_resampling_indicators(image_bgr)
        evidence_correlation = ImageForensicEngine.correlate_evidence(
            ela_status=ela_status,
            noise_status=noise_status,
            copy_move_geometry=geo_cm,
            metadata_analysis=metadata_analysis,
            resampling_analysis=resampling_analysis,
        )

        all_suspicious_regions = list(cloned_regions) + list(ela_regions)

        return {
            "algorithm_version": FORENSICS_ALGORITHM_VERSION,
            "ela_score": ela_score,
            "ela_anomaly_detected": ela_status,
            "ela_heatmap_path": heatmap_path,
            "derived_heatmap_sha256": heatmap_sha256,
            "source_sha256": hashlib.sha256(source_bytes).hexdigest() if source_bytes else None,
            "noise_variance": noise_disparity,
            "noise_status": noise_status,
            "copy_move_clones_found": clone_count,
            "copy_move_geometry": {
                k: v for k, v in geo_cm.items() if k != "suspicious_regions"
            },
            "metadata_analysis": metadata_analysis,
            "resampling_analysis": resampling_analysis,
            "evidence_correlation": evidence_correlation,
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
                    "consistent_clusters": geo_cm["consistent_clusters"],
                    "max_cluster_size": geo_cm["max_cluster_size"],
                    "geometric_consistency_status": geo_cm["geometric_consistency_status"],
                    "false_positive_reduction_pct": geo_cm["false_positive_reduction_pct"],
                    "calibrated": False,
                    "scoring_eligible": False,
                    "recommended_weight": 0.0,
                    "diagnostic_only": True,
                },
                "metadata": {
                    "status": metadata_analysis["status"],
                    "classification": metadata_analysis["classification"],
                    "calibrated": False,
                    "scoring_eligible": False,
                    "recommended_weight": 0.0,
                    "diagnostic_only": True,
                },
                "resampling_fft": resampling_analysis,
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
        source_bytes: Optional[bytes] = None,
    ) -> Dict[str, Any]:
        return ImageForensicEngine.analyze_document(
            image_bgr,
            case_id,
            ela_threshold=ela_threshold,
            noise_threshold=noise_threshold,
            source_bytes=source_bytes,
        )


forensic_engine = _LegacyELACompatEngine()

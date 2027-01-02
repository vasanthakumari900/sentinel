import asyncio
from datetime import datetime, timezone
import hashlib
import logging
import os
from typing import Any, Dict, List, Optional, Set, Tuple
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from app.api.deps import get_client_ip, get_current_user, require_role, verify_case_access
from app.core.config import settings
from app.core.crypto import crypto_service
from app.core.logging_utils import PIIRedactionFilter
from app.database.session import get_db
from app.models.analysis import CaseAnalysis, DocumentForensic, OCRResult
from app.models.analysis_run import CaseAnalysisRun
from app.models.blockchain import BlockchainRecord
from app.models.case import ScreeningCase
from app.models.consent import BiometricConsentStatus
from app.models.document import Document
from app.models.system_setting import SystemSetting
from app.models.user import User, UserRole
from app.schemas.case import CaseResponse
from app.services.ai.cross_document_service import cross_doc_service
from app.services.ai.document_classifier import document_classifier
from app.services.ai.document_preprocessor import preprocessor
from app.services.ai.face_service import face_service
from app.services.ai.image_forensics import forensic_engine
from app.services.ai.mrz_service import mrz_service
from app.services.ai.ocr_service import ocr_service
from app.services.ai.qr_service import qr_service
from app.services.ai.risk_engine import risk_engine
from app.services.ai.synthetic_media_service import synthetic_service
from app.services.blockchain.ledger_service import ledger_service
from app.services.security.analysis_history_service import (
    apply_effective_risk,
    build_evidence_fingerprint,
    case_has_prior_assessment,
    evaluate_downgrade_block,
    is_face_bearing_document_type,
    latest_approved_manual_override,
    latest_run,
    strongest_assessment,
    strongest_prior_assessment,
)
from app.services.security.audit_service import audit_service
from app.services.security.consent_service import (
    _collect_protected_persisted_paths,
    consent_service,
    resolve_session_dialect_name,
)
from app.services.security.decision_service import decision_service
from app.services.security.icao_passive_auth import verify_document_passive_auth
from app.services.security.icao_trust_loader import (
    STATUS_CSCA_NOT_CONFIGURED,
    load_configured_icao_verifier,
)
from app.services.security.trust_assessment_service import trust_assessment_service
from app.services.storage.storage_service import storage_service

logger = logging.getLogger("sentinel.screening")
if not any(isinstance(f, PIIRedactionFilter) for f in logger.filters):
    logger.addFilter(PIIRedactionFilter())
router = APIRouter(prefix="/screening", tags=["Screening & AI Pipeline"])

_QR_STATUS_PRIORITY = {
    "INCONSISTENT": 5,
    "CODE_UNREADABLE": 4,
    "INCONCLUSIVE": 3,
    "INCONCLUSIVE_FORMAT": 3,
    "CONSISTENT": 2,
    "NOT_PRESENT": 1,
}


def _select_worst_case_qr(per_doc_qr: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Selects deterministic summary QR status without letting later docs mask unreadable/inconsistent QRs."""
    if not per_doc_qr:
        return {"detected": False, "consistency_status": "NOT_PRESENT"}
    return max(
        per_doc_qr,
        key=lambda q: (
            _QR_STATUS_PRIORITY.get(str(q.get("consistency_status") or "NOT_PRESENT").upper(), 3),
            1 if q.get("applicable_for_doc_type") else 0,
            1 if q.get("detected") else 0,
        ),
    )


def _select_worst_case_mrz(per_doc_mrz: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Selects deterministic summary MRZ status with severity precedence regardless of document upload order."""
    if not per_doc_mrz:
        return {
            "mrz_detected": False,
            "checksum_valid": None,
            "ocr_consistency_status": "NOT_PRESENT",
            "document_authenticity_verified": False,
        }

    def _mrz_rank(m: Dict[str, Any]) -> tuple:
        detected = bool(m.get("mrz_detected"))
        chk = m.get("checksum_valid")
        struct_ok = bool(m.get("structure_valid", False))
        ocr_st = str(m.get("ocr_consistency_status") or "NOT_PRESENT").upper()
        if detected and (chk is False or not struct_ok):
            tier = 5
        elif detected and (ocr_st == "MISMATCH" or bool(m.get("discrepancies_with_ocr"))):
            tier = 4
        elif detected and (ocr_st == "INCONCLUSIVE" or chk is None):
            tier = 3
        elif detected and chk is True and ocr_st == "CONSISTENT":
            tier = 2
        else:
            tier = 1
        return (tier, 1 if m.get("applicable_for_doc_type") else 0, 1 if detected else 0)

    return max(per_doc_mrz, key=_mrz_rank)


def _build_consent_blocked_face_result(
    *,
    require_selfie: bool,
    has_docs: bool,
    has_selfie_doc: bool,
) -> Dict[str, Any]:
    """Builds non-fabricated unavailable face telemetry when biometric consent is absent/denied."""
    screening_mode = (
        "CONSENT_REQUIRED"
        if has_selfie_doc
        else ("SELFIE_REQUIRED_MISSING" if require_selfie else "DOCUMENT_ONLY")
    )
    if not has_docs:
        return {
            "face_detected_document": False,
            "document_face_count": 0,
            "document_face_boxes": [],
            "face_detected_secondary": False,
            "similarity_score": None,
            "match_status": "INCONCLUSIVE",
            "analysis_state": "NOT_APPLICABLE",
            "confidence": None,
            "calibrated": False,
            "calibrated_probability": False,
            "biometric_identity_verified": False,
            "biometric_consent_granted": False,
            "biometric_processing_blocked": True,
            "method": "BLOCKED_NO_BIOMETRIC_CONSENT",
            "verification_scope": "BIOMETRIC_PROCESSING_SKIPPED_NO_CONSENT",
            "selfie_uploaded": False,
            "selfie_required": bool(require_selfie),
            "screening_mode": screening_mode,
            "details": "Primary image missing or invalid for facial comparison (NOT_APPLICABLE).",
        }

    return {
        "face_detected_document": False,
        "document_face_count": 0,
        "document_face_boxes": [],
        "face_detected_secondary": False,
        "similarity_score": None,
        "match_status": "CONSENT_REQUIRED",
        "analysis_state": "CONSENT_REQUIRED",
        "confidence": None,
        "calibrated": False,
        "calibrated_probability": False,
        "biometric_identity_verified": False,
        "biometric_consent_granted": False,
        "biometric_processing_blocked": True,
        "method": "BLOCKED_NO_BIOMETRIC_CONSENT",
        "verification_scope": "BIOMETRIC_PROCESSING_SKIPPED_NO_CONSENT",
        "selfie_uploaded": False,
        "selfie_required": bool(require_selfie),
        "screening_mode": screening_mode,
        "details": "Biometric facial comparison blocked: explicit case biometric consent has not been granted.",
    }


def _run_document_pipeline(
    doc_payloads: List[Dict[str, Any]],
    case_id: str,
    face_threshold: float,
    ela_threshold: float,
    noise_threshold: float,
    preferred_ocr: str,
    require_selfie: bool = False,
    biometric_consent_granted: bool = False,
) -> Dict[str, Any]:
    """Executes CPU-bound CV/OCR/Forensics pipeline in a worker thread."""
    consent_granted = bool(biometric_consent_granted)
    per_doc_results: List[Dict[str, Any]] = []
    non_selfie_docs: List[Dict[str, Any]] = []
    processed_doc_forensics: List[Dict[str, Any]] = []
    processed_doc_ocrs: List[Dict[str, Any]] = []
    id_doc_images = []
    selfie_images = []
    ef_sod_items: List[Dict[str, Any]] = []
    has_selfie_doc = False
    biometric_document_ids: Set[str] = set()

    for item in doc_payloads:
        file_bytes = item["file_bytes"]
        is_pdf = item["mime_type"] == "application/pdf"
        raw_doc_type = str(item.get("doc_type") or "").strip().upper()
        is_selfie = raw_doc_type == "LIVE_SELFIE"
        is_ef_sod = raw_doc_type == "ICAO_EF_SOD"

        if is_ef_sod:
            ef_sod_items.append(item)
            per_doc_results.append(
                {
                    "document_id": item["document_id"],
                    "doc_type": "ICAO_EF_SOD",
                    "ocr_out": {
                        "available": False,
                        "engine_used": "SKIPPED_EF_SOD",
                        "analysis_state": "NOT_APPLICABLE",
                        "extracted_text": "",
                        "ocr_confidence": None,
                        "extraction_confidence": None,
                        "confidence_type": "NONE",
                        "calibrated_probability": False,
                        "authenticity_verified": False,
                        "pdf_stream_extracted": False,
                        "extraction_scope": "BINARY_CHIP_OBJECT_NOT_OCR",
                        "structured_fields": {},
                        "character_count": 0,
                        "bounding_boxes": [],
                        "errors": [],
                        "status_note": "Binary ICAO EF.SOD chip object routed to Passive Authentication verifier (not OCR).",
                    },
                    "forensic_out": {
                        "ela_score": None,
                        "ela_anomaly_detected": "NOT_APPLICABLE",
                        "ela_heatmap_path": None,
                        "noise_variance": None,
                        "noise_status": "NOT_APPLICABLE",
                        "copy_move_clones_found": None,
                        "suspicious_regions": [],
                        "analysis_executed": False,
                        "error": None,
                        "calibrated_probability": False,
                        "authenticity_verified": False,
                        "ela_calibrated": False,
                        "ela_scoring_eligible": False,
                        "noise_calibrated": False,
                        "noise_scoring_eligible": False,
                        "copy_move_calibrated": False,
                        "copy_move_scoring_eligible": False,
                        "diagnostic_signals": {},
                    },
                    "quality_meta": {"laplacian_blur_score": None, "quality_status": "NOT_APPLICABLE"},
                }
            )
            continue

        if is_selfie:
            has_selfie_doc = True
            classified_type = "LIVE_SELFIE"
            ocr_out = {
                "available": False,
                "engine_used": "SKIPPED_SELFIE",
                "analysis_state": "NOT_APPLICABLE",
                "extracted_text": "",
                "ocr_confidence": None,
                "extraction_confidence": None,
                "confidence_type": "NONE",
                "calibrated_probability": False,
                "authenticity_verified": False,
                "pdf_stream_extracted": False,
                "extraction_scope": "NOT_APPLICABLE_SELFIE_CAPTURE",
                "structured_fields": {},
                "character_count": 0,
                "bounding_boxes": [],
                "errors": [],
                "status_note": (
                    "OCR and biometric extraction skipped: explicit case biometric consent is not granted."
                    if not consent_granted
                    else "OCR skipped: live selfie portrait capture does not undergo identity document text extraction."
                ),
            }
            if consent_granted:
                img_bgr, _ = preprocessor.load_image_from_bytes_or_path(file_bytes, item["mime_type"])
                quality_meta = preprocessor.analyze_quality(img_bgr)
                forensic_out = forensic_engine.analyze_document(
                    img_bgr,
                    case_id,
                    ela_threshold=ela_threshold,
                    noise_threshold=noise_threshold,
                    source_bytes=file_bytes,
                )
                selfie_images.append(img_bgr)
                processed_doc_forensics.append(
                    {
                        **forensic_out,
                        "document_id": item["document_id"],
                        "doc_type": classified_type,
                        "quality_meta": quality_meta,
                    }
                )
            else:
                # Fail closed: do not decode or analyze selfie portrait when consent is absent/withdrawn
                quality_meta = {
                    "laplacian_blur_score": None,
                    "quality_status": "NOT_APPLICABLE",
                }
                forensic_out = {
                    "ela_score": None,
                    "ela_anomaly_detected": "CONSENT_REQUIRED",
                    "ela_heatmap_path": None,
                    "noise_variance": None,
                    "noise_status": "NOT_APPLICABLE",
                    "copy_move_clones_found": None,
                    "suspicious_regions": [],
                    "analysis_executed": False,
                    "error": "Biometric selfie analysis blocked without explicit biometric consent.",
                    "calibrated_probability": False,
                    "authenticity_verified": False,
                    "ela_calibrated": False,
                    "ela_scoring_eligible": False,
                    "noise_calibrated": False,
                    "noise_scoring_eligible": False,
                    "copy_move_calibrated": False,
                    "copy_move_scoring_eligible": False,
                    "diagnostic_signals": {},
                }
        else:
            extra_pdf_pages: List[Dict[str, Any]] = []
            pdf_bundle: Optional[Dict[str, Any]] = None
            if is_pdf:
                pdf_bundle = preprocessor.inspect_and_load_pdf_pages(file_bytes)
                loaded_pages = pdf_bundle.get("pages") or []
                first_img = next((p.get("image_bgr") for p in loaded_pages if p.get("image_bgr") is not None), None)
                if first_img is not None:
                    img_bgr = first_img
                else:
                    img_bgr, _ = preprocessor.load_image_from_bytes_or_path(file_bytes, item["mime_type"])
                extra_pdf_pages = [p for p in loaded_pages[1:] if p.get("image_bgr") is not None]
            else:
                img_bgr, _ = preprocessor.load_image_from_bytes_or_path(file_bytes, item["mime_type"])
            processed_bgr, preproc_meta = preprocessor.preprocess_document(
                img_bgr,
                allow_transform=True,
            )
            quality_meta = dict(preproc_meta.get("quality_original") or preprocessor.analyze_quality(img_bgr))
            # Save encrypted processed preview separately; never mutate original uploaded bytes.
            import cv2 as _cv2
            ok_pre, enc_pre = _cv2.imencode(".png", processed_bgr)
            if not ok_pre:
                raise RuntimeError("Failed to encode preprocessed document preview PNG.")
            preproc_path = storage_service.save_derived_image(case_id, "preproc", enc_pre.tobytes(), ".png")
            preproc_meta["preprocessed_image_path"] = preproc_path
            preproc_meta["preprocessed_preview_available"] = True

            # Run ELA / noise / ORB forensics on the unwarped raw image to preserve native JPEG DCT grids
            # and keep anomaly bounding boxes pixel-aligned with the original preview.
            forensic_out = forensic_engine.analyze_document(
                img_bgr,
                case_id,
                ela_threshold=ela_threshold,
                noise_threshold=noise_threshold,
                source_bytes=file_bytes,
            )
            id_doc_images.append((img_bgr, item))
            did_geom_transform = bool(
                preproc_meta.get("perspective_correction_applied") or preproc_meta.get("deskew_applied")
            )
            if is_pdf and pdf_bundle is not None:
                ocr_out = ocr_service.extract_pdf_multipage(
                    pdf_bundle["pages"],
                    total_pages=pdf_bundle["total_pages"],
                    truncated=pdf_bundle["truncated"],
                    truncation_warning=pdf_bundle["truncation_warning"],
                    preferred_engine=preferred_ocr,
                )
                preproc_meta["pdf_pages_meta"] = ocr_out.get("pdf_pages_meta")
                preproc_meta["ocr_source_image"] = "MULTIPAGE_PDF"
            else:
                # Run OCR on aligned/deskewed image; if geometric transform yielded no text, fall back to raw image.
                ocr_out = ocr_service.extract_text(
                    processed_bgr,
                    file_bytes=file_bytes,
                    is_pdf=False,
                    preferred_engine=preferred_ocr,
                )
                if did_geom_transform and not str(ocr_out.get("extracted_text") or "").strip():
                    raw_ocr_out = ocr_service.extract_text(
                        img_bgr,
                        file_bytes=file_bytes,
                        is_pdf=False,
                        preferred_engine=preferred_ocr,
                    )
                    if str(raw_ocr_out.get("extracted_text") or "").strip():
                        ocr_out = raw_ocr_out
                        preproc_meta["ocr_source_image"] = "ORIGINAL_FALLBACK"
                    else:
                        preproc_meta["ocr_source_image"] = "PREPROCESSED"
                else:
                    preproc_meta["ocr_source_image"] = "PREPROCESSED" if did_geom_transform else "ORIGINAL_EQUIVALENT"

            classification = document_classifier.classify(
                ocr_out["extracted_text"],
                ocr_out["structured_fields"],
                aspect_ratio=float((preproc_meta.get("boundary") or {}).get("aspect_ratio") or 1.0),
            )
            classified_type = classification["document_type"]
            ocr_out = {
                **ocr_out,
                "document_id": item["document_id"],
                "doc_type": classified_type,
                "classification_state": classification.get("classification_state", "UNKNOWN"),
                "classification": classification,
                "quality_meta": quality_meta,
                "preprocessing_meta": preproc_meta,
            }
            processed_doc_ocrs.append(ocr_out)
            doc_forensic_meta = {
                **forensic_out,
                "document_id": item["document_id"],
                "doc_type": classified_type,
                "quality_meta": quality_meta,
                "preprocessing_meta": preproc_meta,
                "classification": classification,
            }
            non_selfie_docs.append(
                {
                    "document_id": item["document_id"],
                    "doc_type": classified_type,
                    "img_bgr": img_bgr,
                    "processed_bgr": processed_bgr,
                    "extra_pdf_pages": extra_pdf_pages,
                    "did_geom_transform": did_geom_transform,
                    "ocr_out": ocr_out,
                }
            )
            processed_doc_forensics.append(doc_forensic_meta)

        per_doc_results.append(
            {
                "document_id": item["document_id"],
                "doc_type": classified_type,
                "ocr_out": ocr_out,
                "forensic_out": forensic_out,
                "quality_meta": quality_meta,
            }
        )

    selfie_uploaded = consent_granted and len(selfie_images) > 0

    if not consent_granted:
        face_out = _build_consent_blocked_face_result(
            require_selfie=require_selfie,
            has_docs=len(doc_payloads) > 0,
            has_selfie_doc=has_selfie_doc,
        )
    else:
        primary_id_entry = id_doc_images[0] if id_doc_images else None
        secondary_id_entry = (
            id_doc_images[1] if not selfie_images and len(id_doc_images) > 1 else None
        )
        primary_id_img = primary_id_entry[0] if primary_id_entry else (selfie_images[0] if selfie_images else None)
        secondary_face_img = selfie_images[0] if selfie_images else (
            secondary_id_entry[0] if secondary_id_entry else None
        )

        if primary_id_img is not None:
            face_out = face_service.compare_faces(
                primary_id_img, secondary_face_img, similarity_threshold=face_threshold
            )
        else:
            face_out = face_service.compare_faces(
                None, secondary_face_img, similarity_threshold=face_threshold
            )

        for face_entry in (primary_id_entry, secondary_id_entry):
            if face_entry is not None:
                biometric_document_ids.add(str(face_entry[1]["document_id"]))

        face_out["biometric_consent_granted"] = True
        face_out["biometric_processing_blocked"] = False
        face_out["selfie_uploaded"] = selfie_uploaded
        face_out["selfie_required"] = bool(require_selfie)
        if selfie_uploaded:
            face_out["screening_mode"] = "SELFIE_VERIFICATION"
        elif require_selfie:
            face_out["screening_mode"] = "SELFIE_REQUIRED_MISSING"
            if face_out.get("match_status") in ("SINGLE_FACE_ISOLATED", None):
                face_out["details"] = "Live selfie is required by screening workflow but was not uploaded."
        else:
            face_out["screening_mode"] = "DOCUMENT_ONLY"

    if consent_granted and selfie_uploaded:
        synthetic_out = synthetic_service.analyze_synthetic_artifacts(selfie_images[0])
        synthetic_out["applicable"] = True
        synthetic_out["selfie_uploaded"] = True
        synthetic_out["selfie_required"] = bool(require_selfie)
        synthetic_out["biometric_consent_granted"] = True
        synthetic_out["biometric_processing_blocked"] = False
    elif not consent_granted and has_selfie_doc:
        synthetic_out = synthetic_service.build_status_result(
            analysis_state="CONSENT_REQUIRED",
            reason="Synthetic portrait analysis blocked: explicit case biometric consent has not been granted.",
        )
        synthetic_out.update(
            {
                "analysis_state": "CONSENT_REQUIRED",
                "status": "CONSENT_REQUIRED",
                "applicable": False,
                "selfie_uploaded": False,
                "selfie_required": bool(require_selfie),
                "biometric_consent_granted": False,
                "biometric_processing_blocked": True,
                "confidence": None,
                "azimuthal_variance": None,
                "high_freq_ratio": None,
                "status_text": "Spectral Analysis CONSENT_REQUIRED (Biometric Consent Not Granted)",
                "model_info": "Portrait spectral check skipped (biometric consent not granted)",
            }
        )
    else:
        synth_reason = (
            "Synthetic portrait analysis skipped: live selfie required by workflow but not provided."
            if require_selfie
            else "Synthetic portrait analysis skipped: document-only screening without live selfie."
        )
        synthetic_out = synthetic_service.build_status_result(
            analysis_state="NOT_APPLICABLE",
            reason=synth_reason,
        )
        synthetic_out.update(
            {
                "analysis_state": "NOT_PRESENT" if require_selfie else "NOT_APPLICABLE",
                "status": "MISSING_REQUIRED_SELFIE" if require_selfie else "NOT_APPLICABLE_NO_SELFIE",
                "applicable": False,
                "selfie_uploaded": False,
                "selfie_required": bool(require_selfie),
                "biometric_consent_granted": consent_granted,
                "biometric_processing_blocked": not consent_granted,
                "confidence": None,
                "azimuthal_variance": None,
                "high_freq_ratio": None,
                "status_text": (
                    "Spectral Analysis NOT_PRESENT (Required Selfie Missing)"
                    if require_selfie
                    else "Spectral Analysis NOT_APPLICABLE"
                ),
                "model_info": "Portrait spectral check skipped (no LIVE_SELFIE uploaded)",
            }
        )

    # Document-specific QR and MRZ verification preserving every uploaded document's individual outcome
    per_document_qr: List[Dict[str, Any]] = []
    per_document_mrz: List[Dict[str, Any]] = []
    for doc_idx, doc_entry in enumerate(non_selfie_docs):
        doc_id = doc_entry["document_id"]
        doc_type = doc_entry["doc_type"]
        doc_img = doc_entry["img_bgr"]
        doc_text = doc_entry["ocr_out"].get("extracted_text", "") or ""
        doc_ocr_fields = dict(doc_entry["ocr_out"].get("structured_fields") or {})
        if not doc_ocr_fields.get("document_type_hint") and doc_type in (
            "NATIONAL_ID_AADHAAR",
            "TAX_IDENTITY_PAN",
            "PASSPORT",
        ):
            doc_ocr_fields["document_type_hint"] = doc_type

        qr_required = False
        if doc_type == "PASSPORT":
            qr_res: Dict[str, Any] = {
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
                "verification_details": {"uid_status": "NOT_APPLICABLE", "decode_stage": "skipped_for_doc_type"},
                "notes": "QR validation is not required for PASSPORT document type.",
                "disclaimer": "Local consistency validation only. Parsing XML or barcode payloads does not establish cryptographic authenticity.",
            }
            qr_applicable = False
        else:
            qr_res = qr_service.decode_and_validate(doc_entry.get("processed_bgr", doc_img), doc_ocr_fields)
            if (
                doc_entry.get("did_geom_transform")
                and not qr_res.get("payload_decoded")
                and not qr_res.get("detected")
            ):
                qr_raw = qr_service.decode_and_validate(doc_img, doc_ocr_fields)
                if qr_raw.get("payload_decoded") or qr_raw.get("detected"):
                    qr_res = qr_raw
            if not qr_res.get("payload_decoded") and doc_entry.get("extra_pdf_pages"):
                for extra_p in doc_entry["extra_pdf_pages"]:
                    extra_img = extra_p.get("image_bgr")
                    if extra_img is None:
                        continue
                    qr_extra = qr_service.decode_and_validate(extra_img, doc_ocr_fields)
                    if qr_extra.get("payload_decoded") or qr_extra.get("detected"):
                        qr_res = {**qr_extra, "source_page_number": extra_p.get("page_number")}
                        break
            if doc_type == "TAX_IDENTITY_PAN" and not qr_res.get("payload_decoded"):
                # Optional PAN QR: do not penalize non-QR PAN cards for spurious finder geometry
                qr_res = {
                    **qr_res,
                    "detected": False,
                    "code_type": "NONE",
                    "payload_format": "NONE",
                    "consistency_status": "NOT_PRESENT",
                    "notes": "No readable QR code present; QR validation is conditional for PAN documents.",
                }
            # QR applicability is conditional on presence/detection rather than mandatory for all Aadhaar crops
            qr_applicable = bool(qr_res.get("detected")) or bool(qr_res.get("payload_decoded"))

        per_document_qr.append(
            {
                **qr_res,
                "document_id": doc_id,
                "doc_index": doc_idx,
                "doc_type": doc_type,
                "qr_required": qr_required,
                "applicable_for_doc_type": qr_applicable,
                "qr_applicability_policy": "CONDITIONAL_ON_PRESENCE" if doc_type != "PASSPORT" else "NOT_REQUIRED",
            }
        )

        mrz_required = doc_type == "PASSPORT"
        has_mrz_candidate = any(
            "<" in ln and len(ln.strip().replace(" ", "")) >= 28 for ln in doc_text.split("\n")
        )
        if doc_type in ("PASSPORT", "UNKNOWN / REQUIRES REVIEW", "DRIVING_LICENCE") or has_mrz_candidate:
            mrz_res = mrz_service.find_and_parse_mrz(doc_text, doc_ocr_fields)
            mrz_applicable = mrz_required or bool(mrz_res.get("mrz_detected"))
        else:
            mrz_res = {
                "mrz_detected": False,
                "mrz_format": None,
                "structure_valid": False,
                "mrz_raw_lines": [],
                "checksum_valid": None,
                "ocr_consistency_status": "NOT_PRESENT",
                "document_authenticity_verified": False,
                "verification_scope": "NOT_APPLICABLE_FOR_DOCUMENT_TYPE",
                "field_comparisons": {},
                "parsed_fields": {},
                "discrepancies_with_ocr": [],
                "notes": f"Passport MRZ validation is not required for {doc_type} document type.",
            }
            mrz_applicable = False

        per_document_mrz.append(
            {
                **mrz_res,
                "document_id": doc_id,
                "doc_index": doc_idx,
                "doc_type": doc_type,
                "mrz_required": mrz_required,
                "applicable_for_doc_type": mrz_applicable,
            }
        )

    qr_out = dict(_select_worst_case_qr(per_document_qr))
    mrz_out = dict(_select_worst_case_mrz(per_document_mrz))
    qr_mrz_combined = {
        "qr_analysis": qr_out,
        "mrz_analysis": mrz_out,
        "per_document_qr": per_document_qr,
        "per_document_mrz": per_document_mrz,
    }

    # Phase D.4: Fail-closed optional ICAO Doc 9303 Passive Authentication via existing verifier.
    passive_auth_results: List[Dict[str, Any]] = []
    icao_verifier, csca_load_status, csca_load_note = load_configured_icao_verifier()
    primary_sod_item = ef_sod_items[0] if ef_sod_items else None
    primary_sod_bytes = primary_sod_item["file_bytes"] if primary_sod_item is not None else None
    for doc_entry in non_selfie_docs:
        d_type = str(doc_entry.get("doc_type") or "")
        d_id = str(doc_entry.get("document_id") or "")
        is_passport_like = "PASSPORT" in d_type.upper()
        if not is_passport_like and primary_sod_bytes is None:
            continue
        pa_res = verify_document_passive_auth(
            "PASSPORT" if is_passport_like else d_type,
            sod_bytes=primary_sod_bytes,
            data_groups=None,
            verifier=icao_verifier,
        )
        # Preserve explicit CSCA_NOT_CONFIGURED status honestly when trust store is unconfigured.
        if primary_sod_bytes is not None and icao_verifier is None:
            pa_res = {
                **pa_res,
                "status": csca_load_status or STATUS_CSCA_NOT_CONFIGURED,
                "verified": False,
                "document_authenticity_verified": False,
                "trust_chain_established": False,
                "reason": csca_load_note,
            }
        passive_auth_results.append(
            {
                **pa_res,
                "document_id": d_id,
                "sod_document_id": primary_sod_item["document_id"] if primary_sod_item else None,
                "trust_chain_established": bool(pa_res.get("trust_chain_established", False)),
            }
        )

    cross_out = cross_doc_service.reconcile_documents(processed_doc_ocrs)
    risk_out = risk_engine.calculate_trust_score(
        forensics_results=processed_doc_forensics,
        ocr_results=processed_doc_ocrs,
        face_analysis=face_out,
        qr_mrz_analysis=qr_mrz_combined,
        cross_doc_analysis=cross_out,
        synthetic_analysis=synthetic_out,
    )

    return {
        "per_doc_results": per_doc_results,
        "face_out": face_out,
        "synthetic_out": synthetic_out,
        "qr_mrz_combined": qr_mrz_combined,
        "cross_out": cross_out,
        "risk_out": risk_out,
        "passive_auth_results": passive_auth_results,
        "biometric_document_ids": sorted(biometric_document_ids),
    }


def _cleanup_aborted_derived_files(
    per_doc_results: List[Dict[str, Any]],
    protected_paths: Set[str],
) -> Tuple[int, int, List[str]]:
    """
    Verify-delete newly generated biometric derived files (and any unpersisted temp
    heatmaps from an aborted run), while strictly preserving held/persisted paths.
    """
    bio_deleted = 0
    bio_failed = 0
    failures: List[str] = []
    seen: Set[str] = set()
    for item in per_doc_results:
        f_out = item.get("forensic_out") or {}
        p_meta = (item.get("ocr_out") or {}).get("preprocessing_meta") or {}
        for candidate in (f_out.get("ela_heatmap_path"), p_meta.get("preprocessed_image_path")):
            if not candidate or not str(candidate).strip():
                continue
            cand_str = str(candidate)
            cand_abs = os.path.abspath(cand_str)
            if cand_abs in seen or cand_str in protected_paths or cand_abs in protected_paths:
                continue
            seen.add(cand_abs)
            is_bio = str(item.get("doc_type") or "").strip().upper() == "LIVE_SELFIE"
            del_res = storage_service.verify_and_secure_delete(cand_str)
            if is_bio:
                if del_res.get("verified_absent"):
                    bio_deleted += 1
                else:
                    bio_failed += 1
                    failures.append(f"{item.get('document_id')}: {del_res.get('error') or 'verification failed'}")
    return bio_deleted, bio_failed, failures


async def _reject_stale_screening_result(
    db: AsyncSession,
    *,
    case_id: str,
    expected_run_count: int,
    previous_case_status: str,
    actor_id: str,
    actor_name: str,
    actor_role: str,
    client_ip: Optional[str],
    pipeline_results: Dict[str, Any],
    protected_paths: Set[str],
    reason: str,
) -> None:
    """Discard stale pipeline artifacts and commit only a retryable conflict record."""
    bio_deleted, bio_failed, _cleanup_errors = _cleanup_aborted_derived_files(
        pipeline_results["per_doc_results"],
        protected_paths,
    )
    await db.rollback()
    await db.execute(
        update(ScreeningCase)
        .where(
            ScreeningCase.case_id == case_id,
            ScreeningCase.analysis_run_count == expected_run_count,
            ScreeningCase.status == "PROCESSING",
        )
        .values(status=previous_case_status, updated_at=datetime.now(timezone.utc))
    )
    await audit_service.log_event(
        db,
        action="SCREENING_STALE_RESULT_REJECTED",
        user_id=actor_id,
        user_name=actor_name,
        user_role=actor_role,
        resource=case_id,
        status="CONFLICT",
        ip_address=client_ip,
        details=(
            f"Rejected stale screening result for case {case_id}: {reason}; "
            f"biometric_derived_deleted={bio_deleted}, biometric_derived_failed={bio_failed}"
        ),
        commit=False,
    )
    await db.commit()


@router.get("/status/{case_id}")
async def get_screening_status(
    case_id: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Lightweight authenticated stage-polling endpoint (exposes zero extracted PII or scores)."""
    case = (await db.execute(select(ScreeningCase).where(ScreeningCase.case_id == case_id))).scalars().first()
    if not case:
        raise HTTPException(status_code=404, detail="Screening case not found.")
    await verify_case_access(case, current_user, db, request=request, require_write=False)
    return {
        "case_id": case.case_id,
        "status": case.status,
        "screening_stage": case.screening_stage,
        "screening_stage_detail": case.screening_stage_detail,
        "screening_stage_updated_at": case.screening_stage_updated_at,
        "updated_at": case.updated_at,
    }


@router.post("/process/{case_id}", response_model=CaseResponse)
async def process_screening_case(
    case_id: str,
    request: Request,
    require_selfie: bool = False,
    current_user: User = Depends(
        require_role([UserRole.ADMINISTRATOR.value, UserRole.INVESTIGATOR.value, UserRole.CUSTOMER.value])
    ),
    db: AsyncSession = Depends(get_db),
):
    stmt = (
        select(ScreeningCase)
        .options(
            selectinload(ScreeningCase.documents).selectinload(Document.ocr_result),
            selectinload(ScreeningCase.documents).selectinload(Document.forensic_result),
            selectinload(ScreeningCase.analysis),
        )
        .where(ScreeningCase.case_id == case_id)
    )
    result = await db.execute(stmt)
    case = result.scalars().first()
    if not case:
        raise HTTPException(status_code=404, detail="Screening case not found.")

    await verify_case_access(case, current_user, db, request=request, require_write=True)
    if case.status == "CLOSED":
        raise HTTPException(
            status_code=409,
            detail="Cannot reprocess a closed case. An administrator must reopen the case first.",
        )
    case_status_before_processing = case.status
    expected_analysis_run_count = int(case.analysis_run_count or 0)

    if not case.documents:
        raise HTTPException(status_code=400, detail="Cannot process case with zero uploaded documents.")

    active_docs = [d for d in case.documents if not d.is_deleted]
    if not active_docs:
        raise HTTPException(status_code=410, detail="All case evidence documents have expired and been securely deleted.")

    # Stage 2C: Capture immutable biometric consent status & version snapshot before pipeline work.
    consent_snapshot = consent_service.capture_consent_snapshot(case)
    consent_granted = consent_snapshot.biometric_processing_allowed
    consent_withdrawn_status = consent_snapshot.raw_consent_status == BiometricConsentStatus.WITHDRAWN.value
    has_selfie_docs = any(str(d.doc_type or "").strip().upper() == "LIVE_SELFIE" for d in active_docs)
    has_non_selfie_docs = any(str(d.doc_type or "").strip().upper() != "LIVE_SELFIE" for d in active_docs)

    actor_id = str(current_user.id)
    actor_name = str(current_user.name or "")
    actor_role = str(current_user.role)
    client_ip = get_client_ip(request)
    case_legal_hold = bool(case.legal_hold)
    withdrawn_at_iso = case.biometric_consent_withdrawn_at.isoformat() if case.biometric_consent_withdrawn_at else None
    doc_snapshots = [
        {
            "document_id": d.document_id,
            "doc_type": d.doc_type,
            "mime_type": d.mime_type,
            "storage_path": d.storage_path,
            "legal_hold": bool(d.legal_hold),
            "sha256_hash": str(d.sha256_hash or "").strip().lower(),
        }
        for d in active_docs
    ]
    processed_evidence_snapshot = {
        (str(item["document_id"]), item["sha256_hash"])
        for item in doc_snapshots
    }

    if has_selfie_docs and not consent_granted and not has_non_selfie_docs:
        await audit_service.log_event(
            db,
            action="BIOMETRIC_PROCESSING_DENIED",
            user_id=actor_id,
            user_name=actor_name,
            user_role=actor_role,
            resource=case_id,
            status="DENIED",
            ip_address=client_ip,
            details=f"Denied biometric screening for selfie-only case {case_id}: biometric consent not granted.",
            commit=True,
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Biometric consent has not been granted for this screening case. Biometric selfie processing is denied.",
        )

    await db.execute(
        update(ScreeningCase)
        .where(ScreeningCase.case_id == case_id)
        .values(
            status="PROCESSING",
            screening_stage="OCR_EXTRACTION",
            screening_stage_detail="Running preprocessing, classification, OCR, QR/MRZ, forensics, and optional ICAO checks.",
            screening_stage_updated_at=datetime.now(timezone.utc),
            updated_at=datetime.now(timezone.utc),
        )
    )
    await db.commit()

    # Load dynamic settings if stored in DB
    setting_res = await db.execute(select(SystemSetting).where(SystemSetting.key == "default"))
    sys_cfg = setting_res.scalars().first()
    face_thresh = sys_cfg.face_similarity_threshold if sys_cfg else settings.FACE_SIMILARITY_THRESHOLD
    ela_thresh = sys_cfg.ela_anomaly_threshold if sys_cfg else settings.ELA_ANOMALY_THRESHOLD
    noise_thresh = sys_cfg.noise_anomaly_threshold if sys_cfg else settings.NOISE_ANOMALY_THRESHOLD
    preferred_ocr = sys_cfg.preferred_ocr_engine if sys_cfg else "AUTO_SELECT"

    pipeline_out: Optional[Dict[str, Any]] = None
    consent_conflict_committed = False

    try:
        # Re-read persisted consent before decrypting LIVE_SELFIE pixels or spawning worker thread.
        fresh_case = (
            await db.execute(
                select(ScreeningCase)
                .where(ScreeningCase.case_id == case_id)
                .execution_options(populate_existing=True)
            )
        ).scalars().first()
        pre_valid, pre_reason = consent_service.validate_snapshot_against_case(consent_snapshot, fresh_case)
        if not pre_valid:
            curr_st = (
                str(getattr(fresh_case.biometric_consent_status, "value", fresh_case.biometric_consent_status) or "")
                if fresh_case
                else "MISSING"
            )
            curr_ver = getattr(fresh_case, "biometric_consent_version", None) if fresh_case else None
            await db.rollback()
            await db.execute(
                update(ScreeningCase)
                .where(ScreeningCase.case_id == case_id)
                .values(status="FAILED", updated_at=datetime.now(timezone.utc))
            )
            await audit_service.log_event(
                db,
                action="BIOMETRIC_SCREENING_ABORTED_CONSENT_CHANGED",
                user_id=actor_id,
                user_name=actor_name,
                user_role=actor_role,
                resource=case_id,
                status="FAILURE",
                ip_address=client_ip,
                details=(
                    f"Aborted screening prior to worker start for case {case_id}: {pre_reason} "
                    f"(snapshot={consent_snapshot.biometric_consent_status} v{consent_snapshot.biometric_consent_version}, "
                    f"current={curr_st} v{curr_ver}). Zero biometric results persisted."
                ),
                commit=False,
            )
            await db.commit()
            consent_conflict_committed = True
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Biometric consent was withdrawn or modified before screening execution. No biometric results were processed or persisted.",
            )

        doc_payloads: List[Dict[str, Any]] = []
        preserved_held_selfies: Set[str] = set()
        for doc_meta in doc_snapshots:
            is_selfie_doc = str(doc_meta["doc_type"] or "").strip().upper() == "LIVE_SELFIE"
            is_held_doc = bool(case_legal_hold or doc_meta["legal_hold"])
            if not doc_meta["storage_path"] or not os.path.exists(doc_meta["storage_path"]):
                raise FileNotFoundError(f"Evidence file missing on disk for document {doc_meta['document_id']}")
            if is_selfie_doc and not consent_granted:
                # Fail closed: never decrypt LIVE_SELFIE bytes when consent is not GRANTED; track held selfies.
                if is_held_doc:
                    preserved_held_selfies.add(doc_meta["document_id"])
                file_bytes = b""
            else:
                file_bytes = storage_service.read_decrypted_bytes(doc_meta["storage_path"])
            doc_payloads.append(
                {
                    "document_id": doc_meta["document_id"],
                    "doc_type": doc_meta["doc_type"],
                    "mime_type": doc_meta["mime_type"],
                    "file_bytes": file_bytes,
                }
            )

        if not consent_granted and has_selfie_docs:
            await audit_service.log_event(
                db,
                action="BIOMETRIC_PROCESSING_BLOCKED",
                user_id=actor_id,
                user_name=actor_name,
                user_role=actor_role,
                resource=case_id,
                status="DENIED",
                ip_address=client_ip,
                details=f"Blocked selfie biometric and synthetic analysis for case {case_id}: biometric consent not granted.",
                commit=True,
            )

        # Ensure zero open DB read locks/snapshots while CPU pipeline executes in worker thread.
        await db.rollback()

        pipeline_out = await asyncio.to_thread(
            _run_document_pipeline,
            doc_payloads,
            case_id,
            face_thresh,
            ela_thresh,
            noise_thresh,
            preferred_ocr,
            require_selfie,
            consent_granted,
        )

        # Serialize SQLite finalization before any case/run writes. PostgreSQL takes
        # the case/document locks first, then the audit-head lock in a consistent order.
        dialect_name = resolve_session_dialect_name(db)
        if dialect_name == "sqlite":
            await db.rollback()
            await audit_service.reserve_chain_head(db, retry_busy=True)
            post_check = await consent_service.lock_and_validate_screening_consent(
                db,
                case_id=case_id,
                snapshot=consent_snapshot,
                expected_analysis_run_count=expected_analysis_run_count,
                rollback_before_lock=False,
                sqlite_writer_lock_acquired=True,
            )
        else:
            post_check = await consent_service.lock_and_validate_screening_consent(
                db,
                case_id=case_id,
                snapshot=consent_snapshot,
                expected_analysis_run_count=expected_analysis_run_count,
            )
            if post_check.valid:
                await audit_service.reserve_chain_head(db)

        if not post_check.valid or post_check.locked_case is None:
            if post_check.reason_code == "SCREENING_STALE":
                await _reject_stale_screening_result(
                    db,
                    case_id=case_id,
                    expected_run_count=expected_analysis_run_count,
                    previous_case_status=case_status_before_processing,
                    actor_id=actor_id,
                    actor_name=actor_name,
                    actor_role=actor_role,
                    client_ip=client_ip,
                    pipeline_results=pipeline_out,
                    protected_paths=post_check.protected_persisted_paths,
                    reason="case analysis run count changed while screening was in progress",
                )
                consent_conflict_committed = True
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Screening output became stale while processing. Retry screening against current case state.",
                )
            bio_deleted, bio_failed, cleanup_errors = _cleanup_aborted_derived_files(
                pipeline_out["per_doc_results"],
                post_check.protected_persisted_paths,
            )
            await db.execute(
                update(ScreeningCase)
                .where(ScreeningCase.case_id == case_id)
                .values(status="FAILED", updated_at=datetime.now(timezone.utc))
            )
            await audit_service.log_event(
                db,
                action="BIOMETRIC_SCREENING_ABORTED_CONSENT_CHANGED",
                user_id=actor_id,
                user_name=actor_name,
                user_role=actor_role,
                resource=case_id,
                status="FAILURE",
                ip_address=client_ip,
                details=(
                    f"Discarded stale screening outputs for case {case_id}: {post_check.reason_code} "
                    f"(snapshot={consent_snapshot.biometric_consent_status} v{consent_snapshot.biometric_consent_version}, "
                    f"current={post_check.current_status} v{post_check.current_version}); "
                    f"bio_derived_deleted={bio_deleted}, bio_derived_failed={bio_failed}"
                    + (f", errors={'; '.join(cleanup_errors)}" if cleanup_errors else "")
                ),
                commit=False,
            )
            await db.commit()
            consent_conflict_committed = True
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    "Biometric screening could not complete because biometric consent was withdrawn or modified "
                    "while processing was in progress. Stale biometric outputs and newly generated biometric derived artifacts were discarded."
                ),
            )

        locked_case = post_check.locked_case
        locked_docs = post_check.locked_docs
        locked_analysis = post_check.locked_analysis
        final_active_evidence_snapshot = {
            (str(doc.document_id), str(doc.sha256_hash or "").strip().lower())
            for doc in locked_docs
            if not doc.is_deleted
        }
        if final_active_evidence_snapshot != processed_evidence_snapshot:
            await _reject_stale_screening_result(
                db,
                case_id=case_id,
                expected_run_count=expected_analysis_run_count,
                previous_case_status=case_status_before_processing,
                actor_id=actor_id,
                actor_name=actor_name,
                actor_role=actor_role,
                client_ip=client_ip,
                pipeline_results=pipeline_out,
                protected_paths=post_check.protected_persisted_paths,
                reason="active evidence identity changed while screening was in progress",
            )
            consent_conflict_committed = True
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Evidence changed while screening was in progress. Retry screening against current evidence.",
            )

        # Idempotent replacement of prior per-document & case analysis records while holding lock.
        doc_map = {d.document_id: d for d in locked_docs if not d.is_deleted}
        for res_item in pipeline_out["per_doc_results"]:
            doc = doc_map.get(res_item["document_id"])
            if doc is None:
                # Document was concurrently removed during processing; clean any unreferenced temp heatmap.
                temp_path = (res_item.get("forensic_out") or {}).get("ela_heatmap_path")
                if temp_path and str(temp_path) not in post_check.protected_persisted_paths:
                    storage_service.verify_and_secure_delete(str(temp_path))
                continue

            if doc.document_id in preserved_held_selfies or (
                str(doc.doc_type or "").strip().upper() == "LIVE_SELFIE"
                and not consent_granted
                and bool(locked_case.legal_hold or doc.legal_hold)
            ):
                # Strictly preserve held LIVE_SELFIE paths, files, OCRResult, and DocumentForensic telemetry.
                existing_ledger = await db.execute(
                    select(BlockchainRecord).where(
                        BlockchainRecord.document_id == doc.document_id,
                        BlockchainRecord.document_hash == doc.sha256_hash,
                    )
                )
                if not existing_ledger.scalars().first():
                    await ledger_service.record_document_hash(
                        db=db,
                        document_id=doc.document_id,
                        document_hash=doc.sha256_hash,
                        case_reference=locked_case.case_id,
                        commit=False,
                    )
                continue

            ocr_out = res_item["ocr_out"]
            forensic_out = res_item["forensic_out"]
            quality_meta = res_item["quality_meta"]

            # Clean up old derived heatmap & preprocessed preview if re-running
            if doc.derived_path and doc.derived_path != forensic_out["ela_heatmap_path"]:
                storage_service.delete_managed_file(doc.derived_path)
            preproc_meta = dict(ocr_out.get("preprocessing_meta") or {})
            classification_meta = dict(ocr_out.get("classification") or {})
            old_preproc_path = None
            if doc.forensic_result and isinstance(doc.forensic_result.compression_artifacts, dict):
                old_preproc = doc.forensic_result.compression_artifacts.get("preprocessing")
                if isinstance(old_preproc, dict):
                    old_preproc_path = old_preproc.get("preprocessed_image_path")
            new_preproc_path = preproc_meta.get("preprocessed_image_path")
            if old_preproc_path and old_preproc_path != new_preproc_path:
                storage_service.delete_managed_file(str(old_preproc_path))

            doc.doc_type = res_item["doc_type"]
            doc.derived_path = forensic_out["ela_heatmap_path"]
            doc.encryption_key_id = crypto_service.active_key_id()
            doc.processing_status = "PROCESSED"

            if doc.ocr_result:
                await db.delete(doc.ocr_result)
            if doc.forensic_result:
                await db.delete(doc.forensic_result)
            await db.flush()

            extracted_text_val = ocr_out.get("extracted_text", "")
            inferred_state = (
                "EXECUTED"
                if extracted_text_val
                else ("NOT_CONFIGURED" if not ocr_out.get("available", True) else "EXECUTED_NO_TEXT")
            )
            ocr_state = str(ocr_out.get("analysis_state") or inferred_state)
            unexecuted_ocr = (
                ocr_out.get("engine_used") == "SKIPPED_SELFIE"
                or ocr_state in ("NOT_APPLICABLE", "NOT_CONFIGURED", "EXECUTION_ERROR", "NOT_PRESENT")
            )
            ocr_raw_conf = None if unexecuted_ocr else ocr_out.get("ocr_confidence")
            ocr_extract_conf = None if unexecuted_ocr else ocr_out.get("extraction_confidence", ocr_raw_conf)

            db.add(
                OCRResult(
                    document_id=doc.document_id,
                    extracted_text=extracted_text_val,
                    structured_fields=ocr_out.get("structured_fields", {}),
                    ocr_confidence=ocr_raw_conf,
                    processing_metadata={
                        "engine": ocr_out.get("engine_used"),
                        "boxes": ocr_out.get("bounding_boxes", []),
                        "errors": ocr_out.get("errors", []),
                        "confidence_type": ocr_out.get("confidence_type", "NONE"),
                        "extraction_scope": ocr_out.get(
                            "extraction_scope",
                            "NOT_APPLICABLE_SELFIE_CAPTURE"
                            if doc.doc_type == "LIVE_SELFIE"
                            else "TEXT_EXTRACTION_ONLY_NOT_AUTHENTICITY_PROOF",
                        ),
                        "calibrated_probability": bool(ocr_out.get("calibrated_probability", False)),
                        "analysis_state": ocr_state,
                        "pdf_stream_extracted": bool(ocr_out.get("pdf_stream_extracted", False)),
                        "status_note": ocr_out.get("status_note"),
                        "extraction_confidence": ocr_extract_conf,
                        "classification_state": ocr_out.get("classification_state"),
                        "preprocessing_status": preproc_meta.get("status"),
                        "pdf_pages_meta": ocr_out.get("pdf_pages_meta"),
                    },
                )
            )
            db.add(
                DocumentForensic(
                    document_id=doc.document_id,
                    ela_score=forensic_out["ela_score"],
                    ela_anomaly_detected=forensic_out["ela_anomaly_detected"],
                    ela_heatmap_path=forensic_out["ela_heatmap_path"],
                    noise_variance=forensic_out["noise_variance"],
                    noise_status=forensic_out["noise_status"],
                    copy_move_clones_found=forensic_out["copy_move_clones_found"],
                    compression_artifacts={
                        "analysis_executed": forensic_out.get("analysis_executed", True),
                        "error": forensic_out.get("error"),
                        "calibrated_probability": bool(forensic_out.get("calibrated_probability", False)),
                        "authenticity_verified": bool(forensic_out.get("authenticity_verified", False)),
                        "ela_calibrated": bool(forensic_out.get("ela_calibrated", False)),
                        "ela_scoring_eligible": bool(forensic_out.get("ela_scoring_eligible", True)),
                        "noise_calibrated": bool(forensic_out.get("noise_calibrated", False)),
                        "noise_scoring_eligible": bool(forensic_out.get("noise_scoring_eligible", False)),
                        "copy_move_calibrated": bool(forensic_out.get("copy_move_calibrated", False)),
                        "copy_move_scoring_eligible": bool(forensic_out.get("copy_move_scoring_eligible", False)),
                        "diagnostic_signals": forensic_out.get("diagnostic_signals", {}),
                        "preprocessing": preproc_meta if preproc_meta else None,
                        "classification": classification_meta if classification_meta else None,
                    },
                    suspicious_regions=forensic_out["suspicious_regions"],
                    blur_score=quality_meta["laplacian_blur_score"],
                    image_quality=quality_meta["quality_status"],
                )
            )

            existing_ledger = await db.execute(
                select(BlockchainRecord).where(
                    BlockchainRecord.document_id == doc.document_id,
                    BlockchainRecord.document_hash == doc.sha256_hash,
                )
            )
            if not existing_ledger.scalars().first():
                await ledger_service.record_document_hash(
                    db=db,
                    document_id=doc.document_id,
                    document_hash=doc.sha256_hash,
                    case_reference=locked_case.case_id,
                    commit=False,
                )

        face_out = pipeline_out["face_out"]
        synthetic_out = pipeline_out["synthetic_out"]
        risk_out = pipeline_out["risk_out"]
        if consent_withdrawn_status:
            w_iso = (
                locked_case.biometric_consent_withdrawn_at.isoformat()
                if locked_case.biometric_consent_withdrawn_at
                else withdrawn_at_iso
            )
            face_out = {
                "face_detected_document": False,
                "document_face_count": 0,
                "document_face_boxes": [],
                "face_detected_secondary": False,
                "similarity_score": None,
                "match_status": "CONSENT_WITHDRAWN",
                "analysis_state": "CONSENT_WITHDRAWN",
                "confidence": None,
                "calibrated": False,
                "calibrated_probability": False,
                "biometric_identity_verified": False,
                "biometric_consent_granted": False,
                "biometric_processing_blocked": True,
                "biometric_data_erased": len(preserved_held_selfies) == 0 and not bool(locked_case.legal_hold),
                "method": "CONSENT_WITHDRAWN_SCRUBBED",
                "verification_scope": "BIOMETRIC_DATA_WITHDRAWN_AND_SCRUBBED",
                "selfie_uploaded": False,
                "selfie_required": bool(require_selfie),
                "screening_mode": "CONSENT_WITHDRAWN",
                "withdrawn_at": w_iso,
                "details": "Biometric consent withdrawn; facial telemetry excluded from screening.",
            }
            synthetic_out = {
                "synthetic_risk": "UNCONFIGURED",
                "analysis_state": "CONSENT_WITHDRAWN",
                "status": "CONSENT_WITHDRAWN",
                "applicable": False,
                "selfie_uploaded": False,
                "selfie_required": bool(require_selfie),
                "biometric_consent_granted": False,
                "biometric_processing_blocked": True,
                "confidence": None,
                "calibrated": False,
                "calibrated_probability": False,
                "method": "NONE",
                "onnx_inference_executed": False,
                "onnx_model_status": "NOT_EXECUTED_CONSENT_WITHDRAWN",
                "high_freq_ratio": None,
                "azimuthal_variance": None,
                "withdrawn_at": w_iso,
                "explanation": "Biometric consent withdrawn; synthetic portrait telemetry excluded.",
                "status_text": "Spectral Analysis CONSENT_WITHDRAWN",
                "model_info": "Portrait synthetic telemetry excluded due to biometric consent withdrawal.",
            }
            non_selfie_forensics = [
                {
                    **item["forensic_out"],
                    "document_id": item["document_id"],
                    "doc_type": item["doc_type"],
                    "quality_meta": item["quality_meta"],
                }
                for item in pipeline_out["per_doc_results"]
                if item["document_id"] not in preserved_held_selfies
                and str(item["doc_type"] or "").upper() not in ("LIVE_SELFIE", "ICAO_EF_SOD")
            ]
            non_selfie_ocrs = [
                item["ocr_out"]
                for item in pipeline_out["per_doc_results"]
                if item["document_id"] not in preserved_held_selfies
                and str(item["doc_type"] or "").upper() not in ("LIVE_SELFIE", "ICAO_EF_SOD")
            ]
            risk_out = risk_engine.calculate_trust_score(
                forensics_results=non_selfie_forensics,
                ocr_results=non_selfie_ocrs,
                face_analysis=face_out,
                qr_mrz_analysis=pipeline_out["qr_mrz_combined"],
                cross_doc_analysis=pipeline_out["cross_out"],
                synthetic_analysis=synthetic_out,
                workflow_config={"require_selfie": require_selfie},
            )

        # D2: append-only analysis history. The previous run and previous case risk are
        # read before the current projection is replaced, so the guard can compare them.
        previous_run = await latest_run(db, locked_case.case_id)
        original_doc_types = {item["document_id"]: item["doc_type"] for item in doc_snapshots}
        manifest_docs = [
            {
                "document_id": doc.document_id,
                "sha256_hash": doc.sha256_hash,
                "doc_type": original_doc_types.get(doc.document_id, doc.doc_type),
                "is_deleted": doc.is_deleted,
            }
            for doc in locked_docs
        ]
        classified_types = {str(doc.document_id): doc.doc_type for doc in locked_docs}
        biometric_document_ids = set(pipeline_out.get("biometric_document_ids", []))
        biometric_document_ids.update(
            str(doc.get("document_id"))
            for doc in manifest_docs
            if is_face_bearing_document_type(doc.get("doc_type"))
            or (
                str(classified_types.get(str(doc.get("document_id"))) or "").strip().upper()
                not in {"OTHER", "UNKNOWN", "UNKNOWN / REQUIRES REVIEW"}
                and is_face_bearing_document_type(
                    classified_types.get(str(doc.get("document_id")))
                )
            )
        )
        evidence_fingerprint, evidence_manifest, run_doc_ids, run_evidence_count = build_evidence_fingerprint(
            manifest_docs,
            biometric_document_ids=biometric_document_ids,
        )
        approved_override = await latest_approved_manual_override(db, locked_case.case_id)
        previous_risk_level, previous_score = await strongest_prior_assessment(
            db,
            locked_case.case_id,
            after=approved_override.decided_at if approved_override else None,
        )
        has_prior_assessment = case_has_prior_assessment(
            risk_level=locked_case.final_risk_level,
            trust_score=locked_case.trust_score,
            case_status=case_status_before_processing,
            has_analysis_history=previous_run is not None,
        )
        if has_prior_assessment:
            previous_risk_level, previous_score = strongest_assessment(
                [
                    (previous_risk_level, previous_score),
                    (locked_case.final_risk_level, locked_case.trust_score),
                ]
            )
        downgrade_blocked, blocked_reason, _evidence_change = evaluate_downgrade_block(
            previous_risk_level=previous_risk_level,
            previous_evidence_manifest=previous_run.evidence_manifest_json if previous_run else None,
            new_risk_level=risk_out["risk_level"],
            new_evidence_manifest=evidence_manifest,
        )
        effective_risk_level = previous_risk_level if downgrade_blocked else risk_out["risk_level"]
        effective_trust_score = previous_score if downgrade_blocked else risk_out["final_trust_score"]
        run_number = (previous_run.run_number if previous_run else 0) + 1
        effective_risk_breakdown = apply_effective_risk(
            risk_out,
            candidate_risk_level=risk_out["risk_level"],
            candidate_trust_score=risk_out["final_trust_score"],
            effective_risk_level=effective_risk_level,
            effective_trust_score=effective_trust_score,
        )

        if locked_analysis:
            await db.delete(locked_analysis)
            await db.flush()

        db.add(
            CaseAnalysis(
                case_id=locked_case.case_id,
                face_analysis=face_out,
                qr_mrz_analysis=pipeline_out["qr_mrz_combined"],
                cross_document_analysis=pipeline_out["cross_out"],
                synthetic_media_analysis=synthetic_out,
                risk_breakdown=effective_risk_breakdown,
                trust_score=effective_trust_score,
                final_risk_level=effective_risk_level,
            )
        )

        analysis_run_row = CaseAnalysisRun(
            case_id=locked_case.case_id,
            run_number=run_number,
            trigger="REPROCESS" if has_prior_assessment else "INITIAL",
            created_by=actor_id,
            evidence_fingerprint=evidence_fingerprint,
            evidence_fingerprint_version=1,
            evidence_manifest_json=evidence_manifest,
            biometric_manifest_minimized=True,
            evidence_count=run_evidence_count,
            document_ids_json=run_doc_ids,
            consent_version=int(locked_case.biometric_consent_version or 0),
            risk_level=risk_out["risk_level"],
            trust_score=risk_out["final_trust_score"],
            effective_risk_level=effective_risk_level,
            effective_trust_score=effective_trust_score,
            assurance_level=risk_out.get("authenticity_assurance_level"),
            sufficiency_state=risk_out.get("evidence_sufficiency_state"),
            summary=str(risk_out.get("summary") or "")[:500] or None,
            supersedes_run_id=previous_run.id if previous_run else None,
            downgrade_blocked=downgrade_blocked,
            blocked_reason=blocked_reason,
            contains_biometric_reference=bool(
                consent_granted and (has_selfie_docs or pipeline_out.get("biometric_document_ids"))
            ),
        )
        db.add(analysis_run_row)
        await db.flush()

        # Phase B: Deterministic, explainable PASS / REVIEW / FAIL decision (separate from V9 trust score).
        payload_hash_by_doc = {
            str(p["document_id"]): hashlib.sha256(p["file_bytes"]).hexdigest()
            for p in doc_payloads
            if str(p.get("doc_type") or "").strip().upper() != "LIVE_SELFIE" and p.get("file_bytes")
        }
        non_selfie_integrity_ok = True
        tampered_doc_id = None
        for doc in locked_docs:
            if doc.is_deleted or str(doc.doc_type or "").strip().upper() == "LIVE_SELFIE":
                continue
            computed_sha = payload_hash_by_doc.get(str(doc.document_id))
            recorded_sha = str(doc.sha256_hash or "").strip().lower()
            if not computed_sha or not recorded_sha or computed_sha.lower() != recorded_sha:
                non_selfie_integrity_ok = False
                tampered_doc_id = str(doc.document_id)
                break
        if not payload_hash_by_doc:
            integrity_payload: Dict[str, Any] = {"original_integrity_verified": None}
        else:
            integrity_payload = {
                "original_integrity_verified": non_selfie_integrity_ok,
                "confirmed_tampering": not non_selfie_integrity_ok,
                "document_id": tampered_doc_id,
                "details": (
                    "Original uploaded evidence SHA-256 mismatch detected during screening."
                    if not non_selfie_integrity_ok
                    else "Original uploaded evidence bytes matched recorded SHA-256 hashes."
                ),
            }

        res_by_doc = {str(r["document_id"]): r for r in pipeline_out["per_doc_results"]}
        decision_docs = [
            {
                "document_id": str(doc.document_id),
                "doc_type": doc.doc_type,
                "classification": (
                    (res_by_doc.get(str(doc.document_id), {}).get("ocr_out") or {}).get("classification")
                    or {}
                ),
                "ocr_out": res_by_doc.get(str(doc.document_id), {}).get("ocr_out") or {},
            }
            for doc in locked_docs
            if not doc.is_deleted and str(doc.doc_type or "").strip().upper() != "ICAO_EF_SOD"
        ]
        decision_ocrs = [
            item["ocr_out"]
            for item in pipeline_out["per_doc_results"]
            if item["document_id"] not in preserved_held_selfies
            and str(item["doc_type"] or "").strip().upper() not in ("LIVE_SELFIE", "ICAO_EF_SOD")
        ]
        decision_forensics = [
            {
                **item["forensic_out"],
                "document_id": item["document_id"],
                "doc_type": item["doc_type"],
                "quality_meta": item["quality_meta"],
                "preprocessing_meta": (item.get("ocr_out") or {}).get("preprocessing_meta") or {},
            }
            for item in pipeline_out["per_doc_results"]
            if item["document_id"] not in preserved_held_selfies
            and str(item["doc_type"] or "").strip().upper() not in ("LIVE_SELFIE", "ICAO_EF_SOD")
        ]
        locked_consent_status = str(
            locked_case.biometric_consent_status.value
            if hasattr(locked_case.biometric_consent_status, "value")
            else (locked_case.biometric_consent_status or "NOT_REQUESTED")
        )
        pa_results_out = list(pipeline_out.get("passive_auth_results") or [])
        decision_row = await decision_service.record_automated_decision(
            db,
            case=locked_case,
            decision_inputs={
                "documents": decision_docs,
                "ocr_results": decision_ocrs,
                "forensics_results": decision_forensics,
                "qr_mrz_analysis": pipeline_out["qr_mrz_combined"],
                "cross_doc_analysis": pipeline_out["cross_out"],
                "face_analysis": face_out,
                "synthetic_analysis": synthetic_out,
                "passive_auth_results": pa_results_out,
                "integrity_checks": integrity_payload,
                "risk_output": risk_out,
                "consent_status": locked_consent_status,
                "require_selfie": require_selfie,
            },
            analysis_run_id=analysis_run_row.id,
            trust_score_snapshot=effective_trust_score,
            risk_level_snapshot=effective_risk_level,
            actor_id=actor_id,
            actor_name=actor_name,
            actor_role=actor_role,
            client_ip=client_ip,
        )

        # Phase C: Evidence-Based Trust Assessment (separate from V9 score and Phase B decision authority).
        trust_assessment_row = await trust_assessment_service.record_trust_assessment(
            db,
            case=locked_case,
            assessment_inputs={
                "documents": decision_docs,
                "ocr_results": decision_ocrs,
                "forensics_results": decision_forensics,
                "qr_mrz_analysis": pipeline_out["qr_mrz_combined"],
                "cross_doc_analysis": pipeline_out["cross_out"],
                "face_analysis": face_out,
                "synthetic_analysis": synthetic_out,
                "passive_auth_results": pa_results_out,
                "integrity_checks": integrity_payload,
                "external_verification_results": [],
                "consent_status": locked_consent_status,
                "require_selfie": require_selfie,
            },
            document_id=(
                non_selfie_trust_docs[0]["document_id"]
                if len(
                    (non_selfie_trust_docs := [
                        d for d in decision_docs
                        if str(d.get("doc_type") or "").upper() != "LIVE_SELFIE"
                    ])
                ) == 1
                else None
            ),
            source_screening_run_id=analysis_run_row.id,
            source_decision_id=decision_row.id,
            actor_id=actor_id,
            actor_name=actor_name,
            actor_role=actor_role,
            client_ip=client_ip,
        )

        # Keep existing CaseAnalysis risk_breakdown fields untouched; add compact read-only summaries.
        effective_risk_breakdown["decision_summary"] = {
            "decision_id": decision_row.id,
            "decision": decision_row.decision,
            "decision_code": decision_row.decision_code,
            "policy_version": decision_row.policy_version,
            "confidence_level": decision_row.confidence_level,
            "version_number": decision_row.version_number,
        }
        effective_risk_breakdown["trust_assessment_summary"] = {
            "assessment_id": trust_assessment_row.id,
            "trust_score": trust_assessment_row.trust_score,
            "score_interpretation": trust_assessment_row.score_interpretation,
            "evidence_completeness": trust_assessment_row.evidence_completeness,
            "verification_coverage": trust_assessment_row.verification_coverage,
            "confidence_indicator": trust_assessment_row.confidence_indicator,
            "authenticity_verified": trust_assessment_row.authenticity_verified,
            "policy_version": trust_assessment_row.policy_version,
            "engine_version": trust_assessment_row.engine_version,
            "version_number": trust_assessment_row.version_number,
        }
        analysis_res = await db.execute(select(CaseAnalysis).where(CaseAnalysis.case_id == locked_case.case_id))
        analysis_obj = analysis_res.scalars().first()
        if analysis_obj is not None:
            analysis_obj.risk_breakdown = dict(effective_risk_breakdown)

        locked_case.status = "COMPLETED"
        locked_case.screening_stage = "COMPLETED"
        locked_case.screening_stage_detail = "Screening, Phase B decision, and Phase C trust assessment persisted."
        locked_case.screening_stage_updated_at = datetime.now(timezone.utc)
        locked_case.trust_score = effective_trust_score
        locked_case.final_risk_level = effective_risk_level
        locked_case.analysis_run_count = run_number
        locked_case.risk_downgrade_blocked = downgrade_blocked
        await db.flush()

        if downgrade_blocked:
            await audit_service.log_event(
                db,
                action="RISK_DOWNGRADE_BLOCKED",
                user_id=actor_id,
                user_name=actor_name,
                user_role=actor_role,
                resource=locked_case.case_id,
                status="BLOCKED",
                ip_address=client_ip,
                details=(
                    f"Run {run_number} did not lower case risk. {blocked_reason} "
                    f"Retained level: {effective_risk_level}, retained score: {effective_trust_score}."
                ),
                commit=False,
            )

        await audit_service.log_event(
            db,
            action="RUN_ANALYSIS",
            user_id=actor_id,
            user_name=actor_name,
            user_role=actor_role,
            resource=locked_case.case_id,
            status="SUCCESS",
            ip_address=client_ip,
            details=f"Completed screening pipeline run {run_number} for case {case_id}: Score {locked_case.trust_score}/100, Level: {locked_case.final_risk_level}",
            commit=False,
        )
        await db.commit()

    except HTTPException:
        if not consent_conflict_committed:
            await db.rollback()
            if pipeline_out is not None:
                docs_now = list(
                    (
                        await db.execute(
                            select(Document)
                            .options(selectinload(Document.forensic_result))
                            .where(Document.case_id == case_id)
                        )
                    )
                    .scalars()
                    .all()
                )
                _cleanup_aborted_derived_files(pipeline_out["per_doc_results"], _collect_protected_persisted_paths(docs_now))
            await db.execute(
                update(ScreeningCase)
                .where(ScreeningCase.case_id == case_id)
                .values(status="FAILED", updated_at=datetime.now(timezone.utc))
            )
            await db.commit()
        raise
    except Exception as exc:
        logger.exception("Screening pipeline failed for case %s", case_id)
        await db.rollback()
        if pipeline_out is not None:
            docs_now = list(
                (
                    await db.execute(
                        select(Document)
                        .options(selectinload(Document.forensic_result))
                        .where(Document.case_id == case_id)
                    )
                )
                .scalars()
                .all()
            )
            _cleanup_aborted_derived_files(pipeline_out["per_doc_results"], _collect_protected_persisted_paths(docs_now))
            await db.rollback()
        await db.execute(
            update(ScreeningCase)
            .where(ScreeningCase.case_id == case_id)
            .values(status="FAILED", updated_at=datetime.now(timezone.utc))
        )
        await audit_service.log_event(
            db,
            action="RUN_ANALYSIS",
            user_id=actor_id,
            user_name=actor_name,
            user_role=actor_role,
            resource=case_id,
            status="FAILURE",
            ip_address=client_ip,
            details=f"Pipeline failed ({type(exc).__name__})",
            commit=False,
        )
        await db.commit()
        raise HTTPException(
            status_code=422,
            detail="Document screening failed during forensic processing. Verify uploaded document formats.",
        )

    refresh_res = await db.execute(stmt.execution_options(populate_existing=True))
    return refresh_res.scalars().first()

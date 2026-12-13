import asyncio
from datetime import datetime, timezone
import logging
import os
from typing import Any, Dict, List, Optional, Set, Tuple
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from app.api.deps import get_client_ip, require_role, verify_case_access
from app.core.config import settings
from app.core.crypto import crypto_service
from app.core.logging_utils import PIIRedactionFilter
from app.database.session import get_db
from app.models.analysis import CaseAnalysis, DocumentForensic, OCRResult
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
from app.services.security.audit_service import audit_service
from app.services.security.consent_service import _collect_protected_persisted_paths, consent_service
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
    has_selfie_doc = False

    for item in doc_payloads:
        file_bytes = item["file_bytes"]
        is_pdf = item["mime_type"] == "application/pdf"
        is_selfie = str(item.get("doc_type") or "").strip().upper() == "LIVE_SELFIE"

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
            img_bgr, _ = preprocessor.load_image_from_bytes_or_path(file_bytes, item["mime_type"])
            quality_meta = preprocessor.analyze_quality(img_bgr)
            forensic_out = forensic_engine.analyze_document(
                img_bgr,
                case_id,
                ela_threshold=ela_threshold,
                noise_threshold=noise_threshold,
            )
            id_doc_images.append((img_bgr, item))
            ocr_out = ocr_service.extract_text(
                img_bgr,
                file_bytes=file_bytes,
                is_pdf=is_pdf,
                preferred_engine=preferred_ocr,
            )
            classification = document_classifier.classify(
                ocr_out["extracted_text"], ocr_out["structured_fields"]
            )
            classified_type = classification["document_type"]
            ocr_out = {
                **ocr_out,
                "document_id": item["document_id"],
                "doc_type": classified_type,
                "quality_meta": quality_meta,
            }
            processed_doc_ocrs.append(ocr_out)
            doc_forensic_meta = {
                **forensic_out,
                "document_id": item["document_id"],
                "doc_type": classified_type,
                "quality_meta": quality_meta,
            }
            non_selfie_docs.append(
                {
                    "document_id": item["document_id"],
                    "doc_type": classified_type,
                    "img_bgr": img_bgr,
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
        primary_id_img = id_doc_images[0][0] if id_doc_images else (selfie_images[0] if selfie_images else None)
        secondary_face_img = selfie_images[0] if selfie_images else (id_doc_images[1][0] if len(id_doc_images) > 1 else None)

        if primary_id_img is not None:
            face_out = face_service.compare_faces(
                primary_id_img, secondary_face_img, similarity_threshold=face_threshold
            )
        else:
            face_out = face_service.compare_faces(
                None, secondary_face_img, similarity_threshold=face_threshold
            )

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
            qr_res = qr_service.decode_and_validate(doc_img, doc_ocr_fields)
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
        candidate = f_out.get("ela_heatmap_path")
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


@router.post("/process/{case_id}", response_model=CaseResponse)
async def process_screening_case(
    case_id: str,
    request: Request,
    require_selfie: bool = False,
    current_user: User = Depends(require_role([UserRole.ADMINISTRATOR.value, UserRole.INVESTIGATOR.value])),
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
        }
        for d in active_docs
    ]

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
        .values(status="PROCESSING", updated_at=datetime.now(timezone.utc))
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

        # Stage 2C: Post-pipeline locked / atomic validation against the immutable snapshot.
        post_check = await consent_service.lock_and_validate_screening_consent(
            db,
            case_id=case_id,
            snapshot=consent_snapshot,
        )
        if not post_check.valid or post_check.locked_case is None:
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

            # Clean up old derived heatmap if re-running
            if doc.derived_path and doc.derived_path != forensic_out["ela_heatmap_path"]:
                storage_service.delete_managed_file(doc.derived_path)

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

        if locked_analysis:
            await db.delete(locked_analysis)
            await db.flush()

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
                if item["document_id"] not in preserved_held_selfies and str(item["doc_type"] or "").upper() != "LIVE_SELFIE"
            ]
            non_selfie_ocrs = [
                item["ocr_out"]
                for item in pipeline_out["per_doc_results"]
                if item["document_id"] not in preserved_held_selfies and str(item["doc_type"] or "").upper() != "LIVE_SELFIE"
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

        db.add(
            CaseAnalysis(
                case_id=locked_case.case_id,
                face_analysis=face_out,
                qr_mrz_analysis=pipeline_out["qr_mrz_combined"],
                cross_document_analysis=pipeline_out["cross_out"],
                synthetic_media_analysis=synthetic_out,
                risk_breakdown=risk_out,
                trust_score=risk_out["final_trust_score"],
                final_risk_level=risk_out["risk_level"],
            )
        )

        locked_case.status = "COMPLETED"
        locked_case.trust_score = risk_out["final_trust_score"]
        locked_case.final_risk_level = risk_out["risk_level"]
        await db.commit()

        await audit_service.log_event(
            db,
            action="RUN_ANALYSIS",
            user_id=actor_id,
            user_name=actor_name,
            user_role=actor_role,
            resource=locked_case.case_id,
            status="SUCCESS",
            ip_address=client_ip,
            details=f"Completed screening pipeline for case {case_id}: Score {locked_case.trust_score}/100, Level: {locked_case.final_risk_level}",
            commit=True,
        )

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

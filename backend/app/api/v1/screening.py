import asyncio
import logging
import os
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from app.api.deps import get_client_ip, require_role, verify_case_access
from app.core.config import settings
from app.core.crypto import crypto_service
from app.database.session import get_db
from app.models.analysis import CaseAnalysis, DocumentForensic, OCRResult
from app.models.blockchain import BlockchainRecord
from app.models.case import ScreeningCase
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
from app.services.storage.storage_service import storage_service

logger = logging.getLogger("sentinel.screening")
router = APIRouter(prefix="/screening", tags=["Screening & AI Pipeline"])


def _run_document_pipeline(
    doc_payloads: List[Dict[str, Any]],
    case_id: str,
    face_threshold: float,
    ela_threshold: float,
    noise_threshold: float,
    preferred_ocr: str,
) -> Dict[str, Any]:
    """Executes CPU-bound CV/OCR/Forensics pipeline in a worker thread."""
    per_doc_results: List[Dict[str, Any]] = []
    processed_doc_forensics: List[Dict[str, Any]] = []
    processed_doc_ocrs: List[Dict[str, Any]] = []
    id_doc_images = []
    selfie_images = []

    for item in doc_payloads:
        file_bytes = item["file_bytes"]
        is_pdf = item["mime_type"] == "application/pdf"
        is_selfie = item["doc_type"] == "LIVE_SELFIE"

        img_bgr, _ = preprocessor.load_image_from_bytes_or_path(file_bytes, item["mime_type"])
        quality_meta = preprocessor.analyze_quality(img_bgr)
        forensic_out = forensic_engine.analyze_document(
            img_bgr,
            case_id,
            ela_threshold=ela_threshold,
            noise_threshold=noise_threshold,
        )
        processed_doc_forensics.append(forensic_out)

        if is_selfie:
            selfie_images.append(img_bgr)
            ocr_out = {
                "available": True,
                "engine_used": "SKIPPED_SELFIE",
                "extracted_text": "",
                "ocr_confidence": 100.0,
                "structured_fields": {},
                "bounding_boxes": [],
            }
            classified_type = "LIVE_SELFIE"
        else:
            id_doc_images.append((img_bgr, item))
            ocr_out = ocr_service.extract_text(
                img_bgr,
                file_bytes=file_bytes,
                is_pdf=is_pdf,
                preferred_engine=preferred_ocr,
            )
            processed_doc_ocrs.append(ocr_out)
            classification = document_classifier.classify(
                ocr_out["extracted_text"], ocr_out["structured_fields"]
            )
            classified_type = classification["document_type"]

        per_doc_results.append(
            {
                "document_id": item["document_id"],
                "doc_type": classified_type,
                "ocr_out": ocr_out,
                "forensic_out": forensic_out,
                "quality_meta": quality_meta,
            }
        )

    primary_id_img = id_doc_images[0][0] if id_doc_images else (selfie_images[0] if selfie_images else None)
    secondary_face_img = selfie_images[0] if selfie_images else (id_doc_images[1][0] if len(id_doc_images) > 1 else None)

    if primary_id_img is not None:
        face_out = face_service.compare_faces(
            primary_id_img, secondary_face_img, similarity_threshold=face_threshold
        )
    else:
        face_out = {"match_status": "INCONCLUSIVE", "confidence": 0.0}

    synth_target = selfie_images[0] if selfie_images else primary_id_img
    if synth_target is not None:
        synthetic_out = synthetic_service.analyze_synthetic_artifacts(synth_target)
    else:
        synthetic_out = {"synthetic_risk": "UNCONFIGURED", "confidence": 0.0}

    # Check QR across all identity documents, prioritizing any inconsistent or detected result
    qr_out: Dict[str, Any] = {"detected": False, "consistency_status": "NOT_PRESENT"}
    for idx, (doc_img, _) in enumerate(id_doc_images):
        ocr_fields = processed_doc_ocrs[idx].get("structured_fields", {}) if idx < len(processed_doc_ocrs) else {}
        candidate_qr = qr_service.decode_and_validate(doc_img, ocr_fields)
        if candidate_qr.get("detected"):
            qr_out = candidate_qr
            if candidate_qr.get("consistency_status") == "INCONSISTENT":
                break

    full_text = "\n".join(o.get("extracted_text", "") for o in processed_doc_ocrs)
    first_ocr_fields = processed_doc_ocrs[0].get("structured_fields", {}) if processed_doc_ocrs else {}
    mrz_out = mrz_service.find_and_parse_mrz(full_text, first_ocr_fields)
    qr_mrz_combined = {"qr_analysis": qr_out, "mrz_analysis": mrz_out}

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


@router.post("/process/{case_id}", response_model=CaseResponse)
async def process_screening_case(
    case_id: str,
    request: Request,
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

    case.status = "PROCESSING"
    await db.commit()

    # Load dynamic settings if stored in DB
    setting_res = await db.execute(select(SystemSetting).where(SystemSetting.key == "default"))
    sys_cfg = setting_res.scalars().first()
    face_thresh = sys_cfg.face_similarity_threshold if sys_cfg else settings.FACE_SIMILARITY_THRESHOLD
    ela_thresh = sys_cfg.ela_anomaly_threshold if sys_cfg else settings.ELA_ANOMALY_THRESHOLD
    noise_thresh = sys_cfg.noise_anomaly_threshold if sys_cfg else settings.NOISE_ANOMALY_THRESHOLD
    preferred_ocr = sys_cfg.preferred_ocr_engine if sys_cfg else "AUTO_SELECT"

    try:
        doc_payloads: List[Dict[str, Any]] = []
        for doc in active_docs:
            if not doc.storage_path or not os.path.exists(doc.storage_path):
                raise FileNotFoundError(f"Evidence file missing on disk for document {doc.document_id}")
            file_bytes = storage_service.read_decrypted_bytes(doc.storage_path)
            doc_payloads.append(
                {
                    "document_id": doc.document_id,
                    "doc_type": doc.doc_type,
                    "mime_type": doc.mime_type,
                    "file_bytes": file_bytes,
                }
            )

        pipeline_out = await asyncio.to_thread(
            _run_document_pipeline,
            doc_payloads,
            case_id,
            face_thresh,
            ela_thresh,
            noise_thresh,
            preferred_ocr,
        )

        # Idempotent replacement of prior per-document & case analysis records
        doc_map = {d.document_id: d for d in active_docs}
        for res_item in pipeline_out["per_doc_results"]:
            doc = doc_map[res_item["document_id"]]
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

            db.add(
                OCRResult(
                    document_id=doc.document_id,
                    extracted_text=ocr_out.get("extracted_text", ""),
                    structured_fields=ocr_out.get("structured_fields", {}),
                    ocr_confidence=ocr_out.get("ocr_confidence", 0.0),
                    processing_metadata={
                        "engine": ocr_out.get("engine_used"),
                        "boxes": ocr_out.get("bounding_boxes", []),
                        "errors": ocr_out.get("errors", []),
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
                    case_reference=case.case_id,
                    commit=False,
                )

        if case.analysis:
            await db.delete(case.analysis)
            await db.flush()

        risk_out = pipeline_out["risk_out"]
        db.add(
            CaseAnalysis(
                case_id=case.case_id,
                face_analysis=pipeline_out["face_out"],
                qr_mrz_analysis=pipeline_out["qr_mrz_combined"],
                cross_document_analysis=pipeline_out["cross_out"],
                synthetic_media_analysis=pipeline_out["synthetic_out"],
                risk_breakdown=risk_out,
                trust_score=risk_out["final_trust_score"],
                final_risk_level=risk_out["risk_level"],
            )
        )

        case.status = "COMPLETED"
        case.trust_score = risk_out["final_trust_score"]
        case.final_risk_level = risk_out["risk_level"]
        await db.commit()

        await audit_service.log_event(
            db,
            action="RUN_ANALYSIS",
            user_id=current_user.id,
            user_name=current_user.name,
            user_role=current_user.role,
            resource=case.case_id,
            status="SUCCESS",
            ip_address=get_client_ip(request),
            details=f"Completed screening pipeline for case {case_id}: Score {case.trust_score}/100, Level: {case.final_risk_level}",
            commit=True,
        )

    except HTTPException:
        case.status = "FAILED"
        await db.commit()
        raise
    except Exception as exc:
        logger.exception("Screening pipeline failed for case %s", case_id)
        await db.rollback()
        failed_res = await db.execute(select(ScreeningCase).where(ScreeningCase.case_id == case_id))
        failed_case = failed_res.scalars().first()
        if failed_case:
            failed_case.status = "FAILED"
            await db.commit()
        await audit_service.log_event(
            db,
            action="RUN_ANALYSIS",
            user_id=current_user.id,
            user_name=current_user.name,
            user_role=current_user.role,
            resource=case_id,
            status="FAILURE",
            ip_address=get_client_ip(request),
            details=f"Pipeline failed ({type(exc).__name__})",
            commit=True,
        )
        raise HTTPException(
            status_code=422,
            detail="Document screening failed during forensic processing. Verify uploaded document formats.",
        )

    refresh_res = await db.execute(stmt.execution_options(populate_existing=True))
    return refresh_res.scalars().first()

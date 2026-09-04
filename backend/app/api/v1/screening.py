from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from sqlalchemy.orm import selectinload
from app.database.session import get_db
from app.models.user import User
from app.models.case import ScreeningCase
from app.models.document import Document
from app.models.analysis import OCRResult, DocumentForensic, CaseAnalysis
from app.schemas.case import CaseResponse
from app.api.deps import get_current_user
from app.services.ai.document_preprocessor import preprocessor
from app.services.ai.ocr_service import ocr_service
from app.services.ai.document_classifier import document_classifier
from app.services.ai.image_forensics import forensic_engine
from app.services.ai.face_service import face_service
from app.services.ai.synthetic_media_service import synthetic_service
from app.services.ai.qr_service import qr_service
from app.services.ai.mrz_service import mrz_service
from app.services.ai.cross_document_service import cross_doc_service
from app.services.ai.risk_engine import risk_engine
from app.services.blockchain.ledger_service import ledger_service
from app.services.security.audit_service import audit_service

router = APIRouter(prefix="/screening", tags=["Screening & AI Pipeline"])


@router.post("/process/{case_id}", response_model=CaseResponse)
async def process_screening_case(
    case_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    stmt = select(ScreeningCase).where(ScreeningCase.case_id == case_id)
    result = await db.execute(stmt)
    case = result.scalars().first()
    if not case:
        raise HTTPException(status_code=404, detail="Screening case not found.")

    if not case.documents:
        raise HTTPException(status_code=400, detail="Cannot process case with zero uploaded documents.")

    case.status = "PROCESSING"
    await db.commit()

    processed_doc_forensics = []
    processed_doc_ocrs = []
    doc_images = []

    # 1. Process each uploaded document
    for doc in case.documents:
        # Load image via preprocessor
        with open(doc.storage_path, "rb") as f:
            file_bytes = f.read()

        is_pdf = doc.mime_type == "application/pdf"
        try:
            img_bgr, meta = preprocessor.load_image_from_bytes_or_path(file_bytes, doc.mime_type)
        except Exception as e:
            img_bgr = None

        if img_bgr is None:
            continue

        doc_images.append(img_bgr)

        # Image quality check
        quality_meta = preprocessor.analyze_quality(img_bgr)

        # OCR extraction
        ocr_out = ocr_service.extract_text(img_bgr, file_bytes=file_bytes, is_pdf=is_pdf)
        processed_doc_ocrs.append(ocr_out)

        # Document classification
        classification = document_classifier.classify(ocr_out["extracted_text"], ocr_out["structured_fields"])
        doc.doc_type = classification["document_type"]

        # Forensics (ELA, noise, copy-move)
        forensic_out = forensic_engine.analyze_document(img_bgr, case_id)
        processed_doc_forensics.append(forensic_out)

        doc.derived_path = forensic_out["ela_heatmap_path"]
        doc.processing_status = "PROCESSED"

        # Persist OCRResult
        ocr_record = OCRResult(
            document_id=doc.document_id,
            extracted_text=ocr_out["extracted_text"],
            structured_fields=ocr_out["structured_fields"],
            ocr_confidence=ocr_out["ocr_confidence"],
            processing_metadata={"engine": ocr_out["engine_used"], "boxes": ocr_out["bounding_boxes"]}
        )
        db.add(ocr_record)

        # Persist DocumentForensic
        forensic_record = DocumentForensic(
            document_id=doc.document_id,
            ela_score=forensic_out["ela_score"],
            ela_anomaly_detected=forensic_out["ela_anomaly_detected"],
            ela_heatmap_path=forensic_out["ela_heatmap_path"],
            noise_variance=forensic_out["noise_variance"],
            noise_status=forensic_out["noise_status"],
            copy_move_clones_found=forensic_out["copy_move_clones_found"],
            suspicious_regions=forensic_out["suspicious_regions"],
            blur_score=quality_meta["laplacian_blur_score"],
            image_quality=quality_meta["quality_status"]
        )
        db.add(forensic_record)

        # Record hash on Blockchain Integrity Ledger
        await ledger_service.record_document_hash(
            db=db,
            document_id=doc.document_id,
            document_hash=doc.sha256_hash,
            case_reference=case.case_id
        )

    # 2. Face Analysis
    primary_img = doc_images[0] if len(doc_images) > 0 else None
    secondary_img = doc_images[1] if len(doc_images) > 1 else None

    if primary_img is not None:
        face_out = face_service.compare_faces(primary_img, secondary_img)
    else:
        face_out = {"match_status": "INCONCLUSIVE", "confidence": 0.0}

    # 3. Synthetic Media / FFT Spectrum Analysis
    if primary_img is not None:
        synthetic_out = synthetic_service.analyze_synthetic_artifacts(primary_img)
    else:
        synthetic_out = {"synthetic_risk": "UNCONFIGURED", "confidence": 0.0}

    # 4. QR Code & Barcode Analysis
    first_ocr = processed_doc_ocrs[0] if processed_doc_ocrs else {}
    if primary_img is not None:
        qr_out = qr_service.decode_and_validate(primary_img, first_ocr.get("structured_fields", {}))
    else:
        qr_out = {"detected": False, "consistency_status": "NOT_PRESENT"}

    # 5. MRZ Validation
    full_text = "\n".join([o.get("extracted_text", "") for o in processed_doc_ocrs])
    mrz_out = mrz_service.find_and_parse_mrz(full_text, first_ocr.get("structured_fields", {}))

    qr_mrz_combined = {
        "qr_analysis": qr_out,
        "mrz_analysis": mrz_out
    }

    # 6. Cross-Document Reconciliation
    cross_out = cross_doc_service.reconcile_documents(processed_doc_ocrs)

    # 7. Aggregate Multi-Layer Risk Engine (0 to 100)
    risk_out = risk_engine.calculate_trust_score(
        forensics_results=processed_doc_forensics,
        ocr_results=processed_doc_ocrs,
        face_analysis=face_out,
        qr_mrz_analysis=qr_mrz_combined,
        cross_doc_analysis=cross_out,
        synthetic_analysis=synthetic_out
    )

    # 8. Save CaseAnalysis
    case_analysis = CaseAnalysis(
        case_id=case.case_id,
        face_analysis=face_out,
        qr_mrz_analysis=qr_mrz_combined,
        cross_document_analysis=cross_out,
        synthetic_media_analysis=synthetic_out,
        risk_breakdown=risk_out,
        trust_score=risk_out["final_trust_score"],
        final_risk_level=risk_out["risk_level"]
    )
    db.add(case_analysis)

    case.status = "COMPLETED"
    case.trust_score = risk_out["final_trust_score"]
    case.final_risk_level = risk_out["risk_level"]
    await db.commit()

    await audit_service.log_event(
        db, action="RUN_ANALYSIS", user_id=current_user.id,
        user_name=current_user.name, user_role=current_user.role,
        resource=case.case_id, status="SUCCESS",
        details=f"Completed screening pipeline for case {case_id}: Score {case.trust_score}/100, Level: {case.final_risk_level}"
    )

    # Re-fetch with eager loaded relationships to avoid greenlet/lazy loading errors
    stmt = (
        select(ScreeningCase)
        .options(
            selectinload(ScreeningCase.documents).selectinload(Document.ocr_result),
            selectinload(ScreeningCase.documents).selectinload(Document.forensic_result),
            selectinload(ScreeningCase.analysis)
        )
        .where(ScreeningCase.case_id == case_id)
    )
    res = await db.execute(stmt)
    return res.scalars().first()

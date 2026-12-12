import asyncio
import hashlib
import os
import uuid
from typing import Any, Dict, List
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.api.deps import get_client_ip, get_current_user, verify_case_access
from app.core.crypto import crypto_service
from app.database.session import get_db
from app.models.blockchain import BlockchainRecord
from app.models.case import ScreeningCase
from app.models.report import ReportArtifact
from app.models.user import User
from app.services.reports.pdf_generator import pdf_generator
from app.services.security.audit_service import audit_service
from app.services.security.retention_service import retention_service
from app.services.storage.storage_service import storage_service

router = APIRouter(prefix="/reports", tags=["Report Generation"])


@router.get("/{case_id}/download")
async def download_case_report(
    case_id: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(ScreeningCase).where(ScreeningCase.case_id == case_id))
    case = result.scalars().first()
    if not case:
        raise HTTPException(status_code=404, detail="Screening case not found.")

    await verify_case_access(case, current_user, db, request=request, require_write=False)

    if not case.analysis:
        raise HTTPException(status_code=400, detail="Cannot generate report for an unprocessed case.")

    active_docs = [d for d in case.documents if not d.is_deleted]
    if case.documents and not active_docs:
        await audit_service.log_event(
            db,
            action="ACCESS_DELETED_EVIDENCE_BLOCKED",
            user_id=current_user.id,
            user_name=current_user.name,
            user_role=current_user.role,
            resource=case.case_id,
            status="DENIED",
            ip_address=get_client_ip(request),
            details=f"Blocked report generation for case {case.case_id} whose evidence has expired.",
            commit=True,
        )
        raise HTTPException(status_code=410, detail="Case evidence has expired and been permanently deleted.")

    b_res = await db.execute(select(BlockchainRecord).where(BlockchainRecord.case_reference == case_id))
    blockchain_records = [
        {
            "tx_hash": r.tx_hash,
            "block_number": r.block_number,
            "network": r.network,
            "document_hash": r.document_hash,
        }
        for r in b_res.scalars().all()
    ]

    docs_data = [
        {
            "original_filename": d.original_filename,
            "doc_type": d.doc_type,
            "file_size": d.file_size,
            "sha256_hash": d.sha256_hash,
        }
        for d in active_docs
    ]

    analysis_dict = {
        "trust_score": case.trust_score,
        "final_risk_level": case.final_risk_level,
        "face_analysis": case.analysis.face_analysis or {},
        "qr_mrz_analysis": case.analysis.qr_mrz_analysis or {},
        "cross_document_analysis": case.analysis.cross_document_analysis or {},
        "synthetic_media_analysis": case.analysis.synthetic_media_analysis or {},
        "risk_breakdown": case.analysis.risk_breakdown or {},
    }

    report_id = str(uuid.uuid4())
    artifact_filename = f"SENTINEL_DOSSIER_{case.case_id}_{report_id[:8]}.pdf"
    pdf_path = await asyncio.to_thread(
        pdf_generator.generate_screening_report,
        case.case_id,
        {"status": case.status, "title": case.title},
        docs_data,
        analysis_dict,
        blockchain_records,
        artifact_filename,
    )
    pdf_bytes = storage_service.read_decrypted_bytes(pdf_path)

    expires_at = await retention_service.compute_report_expiry(db)
    artifact = ReportArtifact(
        id=report_id,
        case_id=case.case_id,
        filename=artifact_filename,
        file_path=pdf_path,
        sha256_hash=hashlib.sha256(pdf_bytes).hexdigest(),
        file_size=len(pdf_bytes),
        encryption_key_id=crypto_service.active_key_id(),
        created_by=current_user.id,
        expires_at=expires_at,
    )
    db.add(artifact)
    await db.commit()

    await audit_service.log_event(
        db,
        action="EXPORT_REPORT",
        user_id=current_user.id,
        user_name=current_user.name,
        user_role=current_user.role,
        resource=case.case_id,
        status="SUCCESS",
        ip_address=get_client_ip(request),
        details=f"Generated and downloaded encrypted PDF forensic dossier {report_id} for case {case.case_id}",
        commit=True,
    )

    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="SENTINEL_DOSSIER_{case.case_id}.pdf"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
            "X-Report-Artifact-Id": report_id,
        },
    )


@router.get("/{case_id}/artifacts")
async def list_case_report_artifacts(
    case_id: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> List[Dict[str, Any]]:
    case = (await db.execute(select(ScreeningCase).where(ScreeningCase.case_id == case_id))).scalars().first()
    if not case:
        raise HTTPException(status_code=404, detail="Screening case not found.")
    await verify_case_access(case, current_user, db, request=request, require_write=False)

    rows = (
        await db.execute(
            select(ReportArtifact)
            .where(ReportArtifact.case_id == case_id)
            .order_by(desc(ReportArtifact.created_at))
        )
    ).scalars().all()
    return [
        {
            "id": r.id,
            "case_id": r.case_id,
            "filename": r.filename,
            "file_size": r.file_size,
            "sha256_hash": r.sha256_hash,
            "encryption_key_id": r.encryption_key_id,
            "created_at": r.created_at,
            "expires_at": r.expires_at,
            "is_deleted": r.is_deleted,
            "deleted_at": r.deleted_at,
        }
        for r in rows
    ]


@router.get("/artifacts/{report_id}/download")
async def download_report_artifact(
    report_id: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    artifact = (await db.execute(select(ReportArtifact).where(ReportArtifact.id == report_id))).scalars().first()
    if not artifact:
        raise HTTPException(status_code=404, detail="Report artifact not found.")

    case = (await db.execute(select(ScreeningCase).where(ScreeningCase.case_id == artifact.case_id))).scalars().first()
    if not case:
        raise HTTPException(status_code=404, detail="Parent case not found.")

    await verify_case_access(case, current_user, db, request=request, require_write=False)

    if artifact.is_deleted:
        await audit_service.log_event(
            db,
            action="ACCESS_DELETED_REPORT_BLOCKED",
            user_id=current_user.id,
            user_name=current_user.name,
            user_role=current_user.role,
            resource=artifact.id,
            status="DENIED",
            ip_address=get_client_ip(request),
            details=f"Blocked download attempt on securely deleted report artifact {artifact.id}",
            commit=True,
        )
        raise HTTPException(status_code=410, detail="Report artifact has expired and been permanently deleted.")

    if not artifact.file_path or not os.path.exists(artifact.file_path):
        raise HTTPException(status_code=404, detail="Report file not found on disk.")

    pdf_bytes = storage_service.read_decrypted_bytes(artifact.file_path)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="SENTINEL_DOSSIER_{artifact.case_id}.pdf"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        },
    )

import os
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.database.session import get_db
from app.models.user import User
from app.models.case import ScreeningCase
from app.models.blockchain import BlockchainRecord
from app.api.deps import get_current_user
from app.services.reports.pdf_generator import pdf_generator
from app.services.security.audit_service import audit_service

router = APIRouter(prefix="/reports", tags=["Report Generation"])


@router.get("/{case_id}/download")
async def download_case_report(
    case_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    stmt = select(ScreeningCase).where(ScreeningCase.case_id == case_id)
    result = await db.execute(stmt)
    case = result.scalars().first()
    if not case:
        raise HTTPException(status_code=404, detail="Screening case not found.")

    if not case.analysis:
        raise HTTPException(status_code=400, detail="Cannot generate report for an unprocessed case.")

    # Fetch blockchain records for this case
    b_stmt = select(BlockchainRecord).where(BlockchainRecord.case_reference == case_id)
    b_res = await db.execute(b_stmt)
    blockchain_records = [
        {
            "tx_hash": r.tx_hash,
            "block_number": r.block_number,
            "network": r.network,
            "document_hash": r.document_hash
        }
        for r in b_res.scalars().all()
    ]

    docs_data = [
        {
            "original_filename": d.original_filename,
            "doc_type": d.doc_type,
            "file_size": d.file_size,
            "sha256_hash": d.sha256_hash
        }
        for d in case.documents
    ]

    analysis_dict = {
        "trust_score": case.trust_score,
        "final_risk_level": case.final_risk_level,
        "risk_breakdown": case.analysis.risk_breakdown or {}
    }

    pdf_path = pdf_generator.generate_screening_report(
        case_id=case.case_id,
        case_data={"status": case.status, "title": case.title},
        documents=docs_data,
        analysis_data=analysis_dict,
        blockchain_records=blockchain_records
    )

    await audit_service.log_event(
        db, action="EXPORT_REPORT", user_id=current_user.id,
        user_name=current_user.name, user_role=current_user.role,
        resource=case.case_id, status="SUCCESS",
        details=f"Generated and downloaded PDF forensic dossier for case {case.case_id}"
    )

    return FileResponse(
        pdf_path,
        media_type="application/pdf",
        filename=f"SENTINEL_DOSSIER_{case.case_id}.pdf"
    )

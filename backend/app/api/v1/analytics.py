from typing import Dict, Any
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from app.database.session import get_db
from app.models.user import User
from app.models.case import ScreeningCase
from app.models.document import Document
from app.models.blockchain import BlockchainRecord
from app.api.deps import get_current_user

router = APIRouter(prefix="/analytics", tags=["Analytics & System Intelligence"])


@router.get("/summary")
async def get_analytics_summary(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
) -> Dict[str, Any]:
    """
    Computes real system-wide metrics exclusively from live database records.
    No simulated or mock numbers.
    """
    # Total cases count
    total_cases_res = await db.execute(select(func.count(ScreeningCase.case_id)))
    total_cases = total_cases_res.scalar() or 0

    # Processed cases
    processed_res = await db.execute(select(func.count(ScreeningCase.case_id)).where(ScreeningCase.status == "COMPLETED"))
    processed_cases = processed_res.scalar() or 0

    # Pending cases
    pending_res = await db.execute(select(func.count(ScreeningCase.case_id)).where(ScreeningCase.status.in_(["PENDING", "PROCESSING"])))
    pending_cases = pending_res.scalar() or 0

    # High risk cases
    high_risk_res = await db.execute(select(func.count(ScreeningCase.case_id)).where(ScreeningCase.final_risk_level == "HIGH_FRAUD_RISK"))
    high_risk_cases = high_risk_res.scalar() or 0

    # Suspicious cases
    suspicious_res = await db.execute(select(func.count(ScreeningCase.case_id)).where(ScreeningCase.final_risk_level == "SUSPICIOUS"))
    suspicious_cases = suspicious_res.scalar() or 0

    # Low risk cases
    low_risk_res = await db.execute(select(func.count(ScreeningCase.case_id)).where(ScreeningCase.final_risk_level == "LOW_RISK"))
    low_risk_cases = low_risk_res.scalar() or 0

    # Requires review
    review_res = await db.execute(select(func.count(ScreeningCase.case_id)).where(ScreeningCase.final_risk_level == "REQUIRES_REVIEW"))
    review_cases = review_res.scalar() or 0

    # Total documents uploaded
    doc_count_res = await db.execute(select(func.count(Document.document_id)))
    total_documents = doc_count_res.scalar() or 0

    # Total blockchain ledger entries
    ledger_count_res = await db.execute(select(func.count(BlockchainRecord.id)))
    total_ledger_records = ledger_count_res.scalar() or 0

    # Average Trust Score across completed cases
    avg_score_res = await db.execute(select(func.avg(ScreeningCase.trust_score)).where(ScreeningCase.trust_score.isnot(None)))
    avg_trust_score = round(float(avg_score_res.scalar() or 0.0), 1)

    # Risk level distribution breakdown
    risk_distribution = {
        "LOW_RISK": low_risk_cases,
        "REQUIRES_REVIEW": review_cases,
        "SUSPICIOUS": suspicious_cases,
        "HIGH_FRAUD_RISK": high_risk_cases
    }

    # Document type distribution
    doc_types_stmt = select(Document.doc_type, func.count(Document.document_id)).group_by(Document.doc_type)
    doc_types_res = await db.execute(doc_types_stmt)
    doc_types = {row[0]: row[1] for row in doc_types_res.all()}

    return {
        "total_cases": total_cases,
        "processed_cases": processed_cases,
        "pending_cases": pending_cases,
        "high_risk_cases": high_risk_cases,
        "total_documents": total_documents,
        "total_ledger_records": total_ledger_records,
        "average_trust_score": avg_trust_score,
        "risk_distribution": risk_distribution,
        "document_type_distribution": doc_types,
        "has_data": total_cases > 0
    }

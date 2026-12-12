from typing import Any, Dict
from fastapi import APIRouter, Depends
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.api.deps import get_current_user
from app.database.session import get_db
from app.models.blockchain import BlockchainRecord
from app.models.case import ScreeningCase
from app.models.document import Document
from app.models.user import User, UserRole

router = APIRouter(prefix="/analytics", tags=["Analytics & System Intelligence"])


@router.get("/summary")
async def get_analytics_summary(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    """Computes real system metrics strictly from database records scoped to operator permissions."""
    is_admin = current_user.role == UserRole.ADMINISTRATOR.value
    case_scope = (
        True
        if is_admin
        else or_(
            ScreeningCase.created_by == current_user.id,
            ScreeningCase.assigned_to == current_user.id,
        )
    )

    total_cases = (await db.execute(select(func.count(ScreeningCase.case_id)).where(case_scope))).scalar() or 0
    processed_cases = (
        await db.execute(
            select(func.count(ScreeningCase.case_id)).where(case_scope, ScreeningCase.status == "COMPLETED")
        )
    ).scalar() or 0
    pending_cases = (
        await db.execute(
            select(func.count(ScreeningCase.case_id)).where(
                case_scope, ScreeningCase.status.in_(["PENDING", "PROCESSING"])
            )
        )
    ).scalar() or 0
    high_risk_cases = (
        await db.execute(
            select(func.count(ScreeningCase.case_id)).where(
                case_scope, ScreeningCase.final_risk_level == "HIGH_FRAUD_RISK"
            )
        )
    ).scalar() or 0
    suspicious_cases = (
        await db.execute(
            select(func.count(ScreeningCase.case_id)).where(
                case_scope, ScreeningCase.final_risk_level == "SUSPICIOUS"
            )
        )
    ).scalar() or 0
    low_risk_cases = (
        await db.execute(
            select(func.count(ScreeningCase.case_id)).where(
                case_scope, ScreeningCase.final_risk_level == "LOW_RISK"
            )
        )
    ).scalar() or 0
    review_cases = (
        await db.execute(
            select(func.count(ScreeningCase.case_id)).where(
                case_scope, ScreeningCase.final_risk_level == "REQUIRES_REVIEW"
            )
        )
    ).scalar() or 0
    inconclusive_cases = (
        await db.execute(
            select(func.count(ScreeningCase.case_id)).where(
                case_scope,
                ScreeningCase.status == "COMPLETED",
                ScreeningCase.final_risk_level == "INCONCLUSIVE",
            )
        )
    ).scalar() or 0

    allowed_case_ids = select(ScreeningCase.case_id).where(case_scope)
    total_documents = (
        await db.execute(
            select(func.count(Document.document_id)).where(
                Document.is_deleted.is_(False),
                True if is_admin else Document.case_id.in_(allowed_case_ids),
            )
        )
    ).scalar() or 0
    total_ledger_records = (
        await db.execute(
            select(func.count(BlockchainRecord.id)).where(
                True if is_admin else BlockchainRecord.case_reference.in_(allowed_case_ids)
            )
        )
    ).scalar() or 0

    avg_score_res = await db.execute(
        select(func.avg(ScreeningCase.trust_score)).where(case_scope, ScreeningCase.trust_score.isnot(None))
    )
    avg_trust_score = round(float(avg_score_res.scalar() or 0.0), 1)

    doc_types_stmt = (
        select(Document.doc_type, func.count(Document.document_id))
        .where(
            Document.is_deleted.is_(False),
            True if is_admin else Document.case_id.in_(allowed_case_ids),
        )
        .group_by(Document.doc_type)
    )
    doc_types_res = await db.execute(doc_types_stmt)
    doc_types = {row[0]: row[1] for row in doc_types_res.all()}

    return {
        "total_cases": total_cases,
        "processed_cases": processed_cases,
        "pending_cases": pending_cases,
        "inconclusive_cases": inconclusive_cases,
        "high_risk_cases": high_risk_cases,
        "total_documents": total_documents,
        "total_ledger_records": total_ledger_records,
        "average_trust_score": avg_trust_score,
        "risk_distribution": {
            "LOW_RISK": low_risk_cases,
            "REQUIRES_REVIEW": review_cases,
            "SUSPICIOUS": suspicious_cases,
            "HIGH_FRAUD_RISK": high_risk_cases,
            "INCONCLUSIVE": inconclusive_cases,
            "PENDING": pending_cases,
        },
        "document_type_distribution": doc_types,
        "has_data": total_cases > 0,
    }

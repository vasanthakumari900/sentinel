from typing import Any, Dict, Optional
from fastapi import APIRouter, Depends
from sqlalchemy import and_, func, or_, select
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
    case_scope = and_(
        ScreeningCase.is_deleted.is_(False),
        True
        if is_admin
        else or_(
            ScreeningCase.created_by == current_user.id,
            ScreeningCase.assigned_to == current_user.id,
        ),
    )

    # Single grouped lifecycle status query ensures exact reconciliation with total_cases
    status_res = await db.execute(
        select(ScreeningCase.status, func.count(ScreeningCase.case_id))
        .where(case_scope)
        .group_by(ScreeningCase.status)
    )
    status_counts: Dict[str, int] = {}
    for raw_status, count_val in status_res.all():
        status_key = str(raw_status or "").strip().upper() or "UNKNOWN"
        status_counts[status_key] = status_counts.get(status_key, 0) + int(count_val or 0)

    total_cases = sum(status_counts.values())
    processed_cases = status_counts.get("COMPLETED", 0)
    queued_pending_cases = status_counts.get("PENDING", 0)
    processing_cases = status_counts.get("PROCESSING", 0)
    pending_cases = queued_pending_cases + processing_cases
    failed_cases = status_counts.get("FAILED", 0)
    closed_cases = status_counts.get("CLOSED", 0)
    other_status_cases = sum(
        cnt
        for st, cnt in status_counts.items()
        if st not in ("COMPLETED", "PENDING", "PROCESSING", "FAILED", "CLOSED")
    )

    status_distribution: Dict[str, int] = {
        "COMPLETED": processed_cases,
        "PENDING": queued_pending_cases,
        "PROCESSING": processing_cases,
        "FAILED": failed_cases,
    }
    if closed_cases > 0:
        status_distribution["CLOSED"] = closed_cases
    if other_status_cases > 0:
        status_distribution["OTHER"] = other_status_cases

    # Risk outcomes strictly require status == "COMPLETED" so failed re-runs retaining
    # prior final_risk_level values or unprocessed queue entries never enter completed buckets.
    completed_risk_res = await db.execute(
        select(ScreeningCase.final_risk_level, func.count(ScreeningCase.case_id))
        .where(case_scope, ScreeningCase.status == "COMPLETED")
        .group_by(ScreeningCase.final_risk_level)
    )
    completed_risk_counts: Dict[str, int] = {}
    for raw_risk, count_val in completed_risk_res.all():
        risk_key = str(raw_risk or "").strip().upper() or "UNCLASSIFIED"
        completed_risk_counts[risk_key] = completed_risk_counts.get(risk_key, 0) + int(count_val or 0)

    low_risk_cases = completed_risk_counts.get("LOW_RISK", 0)
    review_cases = completed_risk_counts.get("REQUIRES_REVIEW", 0)
    suspicious_cases = completed_risk_counts.get("SUSPICIOUS", 0)
    high_risk_cases = completed_risk_counts.get("HIGH_FRAUD_RISK", 0)
    inconclusive_cases = completed_risk_counts.get("INCONCLUSIVE", 0)
    other_completed_risk_cases = sum(
        cnt
        for lvl, cnt in completed_risk_counts.items()
        if lvl not in ("LOW_RISK", "REQUIRES_REVIEW", "SUSPICIOUS", "HIGH_FRAUD_RISK", "INCONCLUSIVE")
    )

    risk_distribution: Dict[str, int] = {
        "LOW_RISK": low_risk_cases,
        "REQUIRES_REVIEW": review_cases,
        "SUSPICIOUS": suspicious_cases,
        "HIGH_FRAUD_RISK": high_risk_cases,
        "INCONCLUSIVE": inconclusive_cases,
        "PENDING": pending_cases,
    }
    if other_completed_risk_cases > 0:
        risk_distribution["OTHER"] = other_completed_risk_cases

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

    # Aggregate trust scores strictly over COMPLETED cases with non-null scores;
    # preserve genuine 0.0 averages while returning None when no valid scores exist.
    avg_score_res = await db.execute(
        select(
            func.avg(ScreeningCase.trust_score),
            func.count(ScreeningCase.case_id),
        ).where(
            case_scope,
            ScreeningCase.status == "COMPLETED",
            ScreeningCase.trust_score.isnot(None),
        )
    )
    avg_row = avg_score_res.first()
    raw_avg_score = avg_row[0] if avg_row else None
    scored_cases = int(avg_row[1] or 0) if avg_row else 0
    if raw_avg_score is not None and scored_cases > 0:
        rounded_avg = round(float(raw_avg_score), 1)
        avg_trust_score: Optional[float] = 0.0 if rounded_avg == 0 else rounded_avg
    else:
        avg_trust_score = None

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
        "queued_pending_cases": queued_pending_cases,
        "processing_cases": processing_cases,
        "failed_cases": failed_cases,
        "closed_cases": closed_cases,
        "inconclusive_cases": inconclusive_cases,
        "high_risk_cases": high_risk_cases,
        "scored_cases": scored_cases,
        "total_documents": total_documents,
        "total_ledger_records": total_ledger_records,
        "average_trust_score": avg_trust_score,
        "status_distribution": status_distribution,
        "risk_distribution": risk_distribution,
        "document_type_distribution": doc_types,
        "has_data": total_cases > 0,
    }

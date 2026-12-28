from typing import Any, Dict, Optional
from fastapi import APIRouter, Depends
from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.api.deps import get_current_user
from app.database.session import get_db
from app.models.blockchain import BlockchainRecord
from app.models.case import ScreeningCase
from app.models.decision import CaseDecision
from app.models.document import Document
from app.models.trust_assessment import TrustAssessment
from app.models.user import User, UserRole
from app.services.ai.evidence_trust_engine import ALL_CATEGORIES

router = APIRouter(prefix="/analytics", tags=["Analytics & System Intelligence"])


@router.get("/summary")
async def get_analytics_summary(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    """Computes real system metrics strictly from database records scoped to operator permissions."""
    is_admin = current_user.role == UserRole.ADMINISTRATOR.value
    is_customer = current_user.role == UserRole.CUSTOMER.value
    case_scope = and_(
        ScreeningCase.is_deleted.is_(False),
        True
        if is_admin
        else (
            ScreeningCase.created_by == current_user.id
            if is_customer
            else or_(
                ScreeningCase.created_by == current_user.id,
                ScreeningCase.assigned_to == current_user.id,
            )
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

    # Phase B & C operational analytics (strictly scoped by case_scope, zero PII).
    dec_sub = (
        select(
            CaseDecision.case_id,
            func.max(CaseDecision.version_number).label("max_ver"),
        )
        .where(
            CaseDecision.case_id.in_(allowed_case_ids),
            CaseDecision.approval_status.notin_(("PENDING_SECOND_REVIEW", "REJECTED")),
        )
        .group_by(CaseDecision.case_id)
        .subquery()
    )
    latest_decisions = (
        await db.execute(
            select(CaseDecision.case_id, CaseDecision.decision).join(
                dec_sub,
                (CaseDecision.case_id == dec_sub.c.case_id)
                & (CaseDecision.version_number == dec_sub.c.max_ver),
            )
        )
    ).all()
    decision_distribution: Dict[str, int] = {"PASS": 0, "REVIEW": 0, "FAIL": 0, "LEGACY": 0}
    decided_case_ids = set()
    for cid, d_val in latest_decisions:
        decided_case_ids.add(cid)
        dk = str(d_val or "").upper()
        if dk in decision_distribution:
            decision_distribution[dk] += 1

    # Count unresolved PENDING_SECOND_REVIEW proposals (matches DecisionService semantics).
    all_adj_rows = (
        await db.execute(
            select(
                CaseDecision.id,
                CaseDecision.case_id,
                CaseDecision.decision_type,
                CaseDecision.approval_status,
                CaseDecision.supersedes_decision_id,
            ).where(
                CaseDecision.case_id.in_(allowed_case_ids),
                CaseDecision.approval_status.in_(("PENDING_SECOND_REVIEW", "APPROVED", "REJECTED")),
            )
        )
    ).all()
    resolved_proposal_ids = {
        r.supersedes_decision_id
        for r in all_adj_rows
        if r.decision_type == "HUMAN_ADJUDICATION"
        and r.approval_status in ("APPROVED", "REJECTED")
        and r.supersedes_decision_id
    }
    pending_adjudications = sum(
        1
        for r in all_adj_rows
        if r.approval_status == "PENDING_SECOND_REVIEW" and r.id not in resolved_proposal_ids
    )

    ta_sub = (
        select(
            TrustAssessment.case_id,
            func.max(TrustAssessment.version_number).label("max_ver"),
        )
        .where(TrustAssessment.case_id.in_(allowed_case_ids))
        .group_by(TrustAssessment.case_id)
        .subquery()
    )
    latest_tas = (
        await db.execute(
            select(
                TrustAssessment.case_id,
                TrustAssessment.trust_score,
                TrustAssessment.verification_coverage,
                TrustAssessment.evidence_completeness,
                TrustAssessment.category_scores,
            ).join(
                ta_sub,
                (TrustAssessment.case_id == ta_sub.c.case_id)
                & (TrustAssessment.version_number == ta_sub.c.max_ver),
            )
        )
    ).all()
    trust_score_distribution: Dict[str, int] = {
        "0-14": 0,
        "15-44": 0,
        "45-74": 0,
        "75-100": 0,
        "UNAVAILABLE": 0,
    }
    evidence_coverage_distribution: Dict[str, int] = {"0%": 0, "1-49%": 0, "50-74%": 0, "75-100%": 0}
    evidence_completeness_distribution: Dict[str, int] = {"0%": 0, "1-49%": 0, "50-74%": 0, "75-100%": 0}
    category_availability: Dict[str, Dict[str, int]] = {
        cat: {"VERIFIED": 0, "FAILED": 0, "INCONCLUSIVE": 0, "NOT_AVAILABLE": 0, "NOT_APPLICABLE": 0}
        for cat in ALL_CATEGORIES
    }
    assessed_case_ids = set()
    for cid, score_val, cov_val, comp_val, cat_scores_json in latest_tas:
        assessed_case_ids.add(cid)
        if score_val is None:
            trust_score_distribution["UNAVAILABLE"] += 1
        elif score_val >= 75:
            trust_score_distribution["75-100"] += 1
        elif score_val >= 45:
            trust_score_distribution["45-74"] += 1
        elif score_val >= 15:
            trust_score_distribution["15-44"] += 1
        else:
            trust_score_distribution["0-14"] += 1

        for val, bucket in (
            (cov_val or 0.0, evidence_coverage_distribution),
            (comp_val or 0.0, evidence_completeness_distribution),
        ):
            if val <= 0:
                bucket["0%"] += 1
            elif val < 50:
                bucket["1-49%"] += 1
            elif val < 75:
                bucket["50-74%"] += 1
            else:
                bucket["75-100%"] += 1

        if isinstance(cat_scores_json, dict):
            for cat in ALL_CATEGORIES:
                c_obj = cat_scores_json.get(cat)
                if isinstance(c_obj, dict):
                    st = str(c_obj.get("status") or "").upper()
                    if st in category_availability[cat]:
                        category_availability[cat][st] += 1

    # Completed cases lacking Phase B / Phase C assessments are counted as legacy honestly.
    completed_ids = {
        r[0]
        for r in (
            await db.execute(
                select(ScreeningCase.case_id).where(case_scope, ScreeningCase.status == "COMPLETED")
            )
        ).all()
    }
    legacy_without_decision = len(completed_ids - decided_case_ids)
    legacy_without_trust = len(completed_ids - assessed_case_ids)
    decision_distribution["LEGACY"] = legacy_without_decision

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
        "decision_distribution": decision_distribution,
        "pending_adjudications": pending_adjudications,
        "phase_c_assessed_cases": len(assessed_case_ids),
        "legacy_cases_without_decision": legacy_without_decision,
        "legacy_cases_without_trust_assessment": legacy_without_trust,
        "trust_score_distribution": trust_score_distribution,
        "evidence_coverage_distribution": evidence_coverage_distribution,
        "evidence_completeness_distribution": evidence_completeness_distribution,
        "category_availability": category_availability,
        "has_data": total_cases > 0,
    }

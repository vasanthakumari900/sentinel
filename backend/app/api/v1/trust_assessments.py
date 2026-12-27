"""API endpoints for Phase C Evidence-Based Trust Assessments."""
from typing import List

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_client_ip, get_current_user, verify_case_access
from app.database.session import get_db
from app.models.case import ScreeningCase
from app.models.user import User
from app.schemas.trust_assessment import (
    TrustAssessmentEvidenceResponse,
    TrustAssessmentResponse,
)
from app.services.ai.evidence_trust_engine import evidence_trust_engine
from app.services.security.audit_service import audit_service
from app.services.security.consent_service import resolve_session_dialect_name
from app.services.security.trust_assessment_service import (
    serialize_trust_assessment,
    trust_assessment_service,
)

router = APIRouter(tags=["Trust Assessments"])


def _consent_status_str(case: ScreeningCase) -> str:
    raw = case.biometric_consent_status
    return str(raw.value if hasattr(raw, "value") else (raw or "NOT_REQUESTED"))


async def _load_authorized_case(
    db: AsyncSession,
    case_id: str,
    current_user: User,
    request: Request,
) -> ScreeningCase:
    case = (
        await db.execute(select(ScreeningCase).where(ScreeningCase.case_id == case_id))
    ).scalars().first()
    if case is None:
        raise HTTPException(status_code=404, detail="Screening case not found.")
    await verify_case_access(case, current_user, db, request=request, require_write=False)
    return case


@router.get("/trust-assessment/policy")
async def get_trust_assessment_policy(
    current_user: User = Depends(get_current_user),
):
    """Returns read-only policy weights, thresholds, and capability disclosures."""
    return evidence_trust_engine.get_policy_metadata()


@router.get("/cases/{case_id}/trust-assessment", response_model=TrustAssessmentResponse)
async def get_case_trust_assessment(
    case_id: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    case = await _load_authorized_case(db, case_id, current_user, request)
    row = await trust_assessment_service.get_latest_assessment(db, case.case_id)
    if row is None:
        raise HTTPException(
            status_code=404,
            detail="No evidence-based trust assessment has been recorded for this case yet.",
        )

    consent_st = _consent_status_str(case)
    serialized = serialize_trust_assessment(row, consent_status=consent_st)

    if resolve_session_dialect_name(db) == "sqlite":
        await audit_service.reserve_chain_head(db, retry_busy=True)
    await audit_service.log_event(
        db,
        action="TRUST_ASSESSMENT_ACCESSED",
        user_id=current_user.id,
        user_name=current_user.name,
        user_role=current_user.role,
        resource=case.case_id,
        status="SUCCESS",
        ip_address=get_client_ip(request),
        details=(
            f"Accessed trust assessment v{serialized['version_number']} "
            f"policy={serialized['policy_version']} score={serialized['trust_score']}"
        ),
        commit=True,
    )
    return serialized


@router.get("/cases/{case_id}/trust-assessment/history", response_model=List[TrustAssessmentResponse])
async def get_case_trust_assessment_history(
    case_id: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    case = await _load_authorized_case(db, case_id, current_user, request)
    rows = await trust_assessment_service.get_assessment_history(db, case.case_id)
    consent_st = _consent_status_str(case)
    return [serialize_trust_assessment(row, consent_status=consent_st) for row in rows]


@router.get("/cases/{case_id}/trust-assessment/evidence", response_model=TrustAssessmentEvidenceResponse)
async def get_case_trust_assessment_evidence(
    case_id: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    case = await _load_authorized_case(db, case_id, current_user, request)
    row = await trust_assessment_service.get_latest_assessment(db, case.case_id)
    if row is None:
        raise HTTPException(
            status_code=404,
            detail="No evidence-based trust assessment has been recorded for this case yet.",
        )
    data = serialize_trust_assessment(row, consent_status=_consent_status_str(case))
    return {
        "case_id": case.case_id,
        "assessment_id": data["id"],
        "policy_version": data["policy_version"],
        "engine_version": data["engine_version"],
        "coverage_summary": data["coverage_summary"],
        "evidence_items": data["evidence_items"],
    }

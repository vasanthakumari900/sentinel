"""API endpoints for explainable PASS / REVIEW / FAIL screening decisions (Phase B + B.1)."""
from typing import List

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_client_ip, get_current_user, require_role, verify_case_access
from app.database.session import get_db
from app.models.case import ScreeningCase
from app.models.user import User, UserRole
from app.schemas.decision import (
    AdjudicationConfirmRequest,
    CaseDecisionEvidenceResponse,
    CaseDecisionResponse,
    CaseDecisionRulesResponse,
    DecisionOverrideRequest,
    HumanAdjudicationRequest,
    HumanReviewRequest,
)
from app.services.ai.decision_engine import decision_engine
from app.services.security.audit_service import audit_service
from app.services.security.consent_service import resolve_session_dialect_name
from app.services.security.decision_service import decision_service, serialize_decision

router = APIRouter(tags=["Screening Decisions"])


def _consent_status_str(case: ScreeningCase) -> str:
    raw = case.biometric_consent_status
    return str(raw.value if hasattr(raw, "value") else (raw or "NOT_REQUESTED"))


async def _load_authorized_case(
    db: AsyncSession,
    case_id: str,
    current_user: User,
    request: Request,
    *,
    require_write: bool = False,
    for_update: bool = False,
) -> ScreeningCase:
    stmt = select(ScreeningCase).where(ScreeningCase.case_id == case_id)
    if for_update:
        stmt = stmt.with_for_update()
    case = (await db.execute(stmt)).scalars().first()
    if case is None:
        raise HTTPException(status_code=404, detail="Screening case not found.")
    await verify_case_access(case, current_user, db, request=request, require_write=require_write)
    return case


@router.get("/decision-policy")
async def get_decision_policy(
    current_user: User = Depends(get_current_user),
):
    """Returns read-only metadata describing the active decision policy version and rules."""
    return decision_engine.get_policy_metadata()


@router.get("/cases/{case_id}/decision", response_model=CaseDecisionResponse)
async def get_case_decision(
    case_id: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    case = await _load_authorized_case(db, case_id, current_user, request, require_write=False)
    row = await decision_service.get_latest_decision(db, case.case_id)
    if row is None:
        raise HTTPException(status_code=404, detail="No screening decision has been recorded for this case yet.")
    consent_st = _consent_status_str(case)
    pending = await decision_service.get_pending_adjudication(db, case.case_id)
    pending_payload = serialize_decision(pending, consent_status=consent_st) if pending is not None else None
    return serialize_decision(row, consent_status=consent_st, pending_adjudication=pending_payload)


@router.get("/cases/{case_id}/decision/evidence", response_model=CaseDecisionEvidenceResponse)
async def get_case_decision_evidence(
    case_id: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    case = await _load_authorized_case(db, case_id, current_user, request, require_write=False)
    row = await decision_service.get_latest_decision(db, case.case_id)
    if row is None:
        raise HTTPException(status_code=404, detail="No screening decision has been recorded for this case yet.")
    data = serialize_decision(row, consent_status=_consent_status_str(case))
    return {
        "case_id": case.case_id,
        "decision_id": data["id"],
        "decision": data["decision"],
        "policy_version": data["policy_version"],
        "evidence_summary": data["evidence_summary"],
        "positive_evidence": data["positive_evidence"],
        "negative_evidence": data["negative_evidence"],
        "missing_evidence": data["missing_evidence"],
        "conflicting_evidence": data["conflicting_evidence"],
        "evidence_items": data["evidence_items"],
    }


@router.get("/cases/{case_id}/decision/rules", response_model=CaseDecisionRulesResponse)
async def get_case_decision_rules(
    case_id: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    case = await _load_authorized_case(db, case_id, current_user, request, require_write=False)
    row = await decision_service.get_latest_decision(db, case.case_id)
    if row is None:
        raise HTTPException(status_code=404, detail="No screening decision has been recorded for this case yet.")
    data = serialize_decision(row, consent_status=_consent_status_str(case))
    return {
        "case_id": case.case_id,
        "decision_id": data["id"],
        "decision": data["decision"],
        "policy_version": data["policy_version"],
        "mandatory_review_reasons": data["mandatory_review_reasons"],
        "rule_results": data["rule_results"],
    }


@router.get("/cases/{case_id}/decision/history", response_model=List[CaseDecisionResponse])
async def get_case_decision_history(
    case_id: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    case = await _load_authorized_case(db, case_id, current_user, request, require_write=False)
    rows = await decision_service.get_decision_history(db, case.case_id)
    consent_st = _consent_status_str(case)
    return [serialize_decision(row, consent_status=consent_st) for row in rows]


@router.post("/cases/{case_id}/decision/review", response_model=CaseDecisionResponse, status_code=201)
async def submit_human_review(
    case_id: str,
    payload: HumanReviewRequest,
    request: Request,
    current_user: User = Depends(require_role([UserRole.ADMINISTRATOR.value, UserRole.INVESTIGATOR.value])),
    db: AsyncSession = Depends(get_db),
):
    if resolve_session_dialect_name(db) == "sqlite":
        await audit_service.reserve_chain_head(db, retry_busy=True)
    case = await _load_authorized_case(db, case_id, current_user, request, require_write=True, for_update=True)
    if case.is_deleted:
        raise HTTPException(status_code=410, detail="Deleted cases cannot receive decision reviews.")
    if (
        current_user.role == UserRole.INVESTIGATOR.value
        and case.assigned_to != current_user.id
        and case.created_by != current_user.id
    ):
        raise HTTPException(status_code=403, detail="Only assigned investigators or administrators may review this decision.")

    try:
        row = await decision_service.record_human_review(
            db,
            case=case,
            actor=current_user,
            comment=payload.comment,
            client_ip=get_client_ip(request),
        )
        await db.commit()
    except ValueError as exc:
        await db.rollback()
        code = str(exc)
        if code == "NO_DECISION_EXISTS":
            raise HTTPException(status_code=404, detail="No screening decision exists to review yet.")
        raise HTTPException(status_code=422, detail="Review comment is not meaningful after privacy redaction.")
    return serialize_decision(row, consent_status=_consent_status_str(case))


@router.post("/cases/{case_id}/decision/adjudicate", response_model=CaseDecisionResponse, status_code=201)
async def submit_human_adjudication(
    case_id: str,
    payload: HumanAdjudicationRequest,
    request: Request,
    current_user: User = Depends(require_role([UserRole.ADMINISTRATOR.value, UserRole.INVESTIGATOR.value])),
    db: AsyncSession = Depends(get_db),
):
    """Formal human adjudication separate from automated outcomes and admin overrides.

    Proposing FAIL requires supporting evidence references and awaits confirmation
    by a SECOND distinct ADMINISTRATOR before becoming effective.
    """
    if resolve_session_dialect_name(db) == "sqlite":
        await audit_service.reserve_chain_head(db, retry_busy=True)
    case = await _load_authorized_case(db, case_id, current_user, request, require_write=True, for_update=True)
    if case.is_deleted:
        raise HTTPException(status_code=410, detail="Deleted cases cannot receive human adjudication.")
    if (
        current_user.role == UserRole.INVESTIGATOR.value
        and case.assigned_to != current_user.id
        and case.created_by != current_user.id
    ):
        raise HTTPException(status_code=403, detail="Only assigned investigators or administrators may adjudicate this decision.")

    try:
        row = await decision_service.record_human_adjudication(
            db,
            case=case,
            actor=current_user,
            target_decision=payload.decision,
            reason=payload.reason,
            evidence_refs=payload.evidence_refs,
            comment=payload.comment,
            client_ip=get_client_ip(request),
        )
        await db.commit()
    except ValueError as exc:
        await db.rollback()
        code = str(exc)
        if code == "NO_DECISION_EXISTS":
            raise HTTPException(status_code=404, detail="No screening decision exists to adjudicate yet.")
        if code == "PENDING_ADJUDICATION_EXISTS":
            raise HTTPException(status_code=409, detail="A FAIL adjudication is already pending second-reviewer confirmation.")
        if code == "MISSING_EVIDENCE_REFS":
            raise HTTPException(status_code=422, detail="Human FAIL adjudication requires at least one supporting evidence reference.")
        if code == "INVALID_EVIDENCE_REF":
            raise HTTPException(status_code=422, detail="Evidence references must match an existing evidence/rule ID or use 'EXT:<reference>'.")
        raise HTTPException(status_code=422, detail="Adjudication explanation is not meaningful after privacy redaction.")
    return serialize_decision(row, consent_status=_consent_status_str(case))


@router.post("/cases/{case_id}/decision/adjudicate/{decision_id}/confirm", response_model=CaseDecisionResponse, status_code=201)
async def confirm_human_adjudication(
    case_id: str,
    decision_id: str,
    payload: AdjudicationConfirmRequest,
    request: Request,
    current_user: User = Depends(require_role([UserRole.ADMINISTRATOR.value])),
    db: AsyncSession = Depends(get_db),
):
    """Second distinct ADMINISTRATOR confirms or rejects a pending FAIL adjudication."""
    if resolve_session_dialect_name(db) == "sqlite":
        await audit_service.reserve_chain_head(db, retry_busy=True)
    case = await _load_authorized_case(db, case_id, current_user, request, require_write=True, for_update=True)
    if case.is_deleted:
        raise HTTPException(status_code=410, detail="Deleted cases cannot receive adjudication confirmations.")

    try:
        row = await decision_service.confirm_pending_adjudication(
            db,
            case=case,
            proposal_id=decision_id,
            second_reviewer=current_user,
            approved=payload.approved,
            comment=payload.comment,
            client_ip=get_client_ip(request),
        )
        await db.commit()
    except ValueError as exc:
        await db.rollback()
        code = str(exc)
        if code == "PROPOSAL_NOT_FOUND":
            raise HTTPException(status_code=404, detail="Pending adjudication proposal not found.")
        if code in ("PROPOSAL_NOT_PENDING", "PROPOSAL_ALREADY_RESOLVED"):
            raise HTTPException(status_code=409, detail="This adjudication proposal is no longer pending confirmation.")
        if code == "SELF_APPROVAL_FORBIDDEN":
            raise HTTPException(status_code=403, detail="A second distinct administrator must confirm a FAIL adjudication.")
        raise HTTPException(status_code=422, detail="Confirmation comment is not meaningful after privacy redaction.")
    return serialize_decision(row, consent_status=_consent_status_str(case))


@router.post("/cases/{case_id}/decision/override", response_model=CaseDecisionResponse, status_code=201)
async def override_case_decision(
    case_id: str,
    payload: DecisionOverrideRequest,
    request: Request,
    current_user: User = Depends(require_role([UserRole.ADMINISTRATOR.value])),
    db: AsyncSession = Depends(get_db),
):
    """Only ADMINISTRATOR may override the active decision; FAIL requires evidence refs."""
    if resolve_session_dialect_name(db) == "sqlite":
        await audit_service.reserve_chain_head(db, retry_busy=True)
    case = await _load_authorized_case(db, case_id, current_user, request, require_write=True, for_update=True)
    if case.is_deleted:
        await audit_service.log_event(
            db,
            action="DECISION_OVERRIDE_BLOCKED",
            user_id=current_user.id,
            user_name=current_user.name,
            user_role=current_user.role,
            resource=case_id,
            status="DENIED",
            ip_address=get_client_ip(request),
            details="Blocked decision override on deleted case.",
            commit=True,
        )
        raise HTTPException(status_code=410, detail="Deleted cases cannot receive decision overrides.")

    try:
        row = await decision_service.record_human_override(
            db,
            case=case,
            actor=current_user,
            new_decision=payload.new_decision,
            reason=payload.reason,
            evidence_refs=payload.evidence_refs,
            comment=payload.comment,
            client_ip=get_client_ip(request),
        )
        await db.commit()
    except ValueError as exc:
        await db.rollback()
        code = str(exc)
        if code == "NO_DECISION_EXISTS":
            raise HTTPException(status_code=404, detail="No screening decision exists to override yet.")
        if code == "MISSING_EVIDENCE_REFS":
            raise HTTPException(
                status_code=422,
                detail="Overriding to FAIL requires at least one supporting evidence reference.",
            )
        if code == "INVALID_EVIDENCE_REF":
            raise HTTPException(
                status_code=422,
                detail="Evidence references must match an existing evidence/rule ID or use 'EXT:<reference>'.",
            )
        raise HTTPException(
            status_code=422,
            detail="Override reason must remain meaningful (at least 10 alphanumeric characters) after privacy redaction.",
        )
    return serialize_decision(row, consent_status=_consent_status_str(case))

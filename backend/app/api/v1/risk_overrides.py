from datetime import datetime, timezone
from typing import List, NamedTuple, Optional, Union
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from app.api.deps import get_client_ip, get_current_user, require_role, verify_case_access
from app.database.session import get_db
from app.models.case import ScreeningCase
from app.models.manual_risk_override import ManualRiskOverride
from app.models.user import User, UserRole
from app.schemas.risk_override import RiskOverrideDecision, RiskOverrideRequest, RiskOverrideResponse
from app.services.security.audit_service import audit_service
from app.services.security.pii_redactor import sanitize_audit_text
from app.services.security.risk_override_service import case_override_block

router = APIRouter(prefix="/cases", tags=["Manual Risk Overrides"])


class _AuditActor(NamedTuple):
    id: str
    name: str
    role: str


_Actor = Union[User, _AuditActor]


def _snapshot_actor(actor: User) -> _AuditActor:
    return _AuditActor(id=actor.id, name=actor.name, role=actor.role)


async def _log_blocked_attempt(
    db: AsyncSession,
    request: Request,
    actor: _Actor,
    *,
    action: str,
    resource: str,
    details: str,
) -> None:
    await audit_service.log_event(
        db,
        action=action,
        user_id=actor.id,
        user_name=actor.name,
        user_role=actor.role,
        resource=resource,
        status="DENIED",
        ip_address=get_client_ip(request),
        details=details,
        commit=True,
    )


def _safe_decision_reason(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    sanitized = sanitize_audit_text(value, max_len=1000)
    return sanitized or None


async def _commit_with_audit(
    db: AsyncSession,
    request: Request,
    actor: _Actor,
    *,
    action: str,
    resource: str,
    status: str,
    details: str,
) -> None:
    try:
        await audit_service.log_event(
            db,
            action=action,
            user_id=actor.id,
            user_name=actor.name,
            user_role=actor.role,
            resource=resource,
            status=status,
            ip_address=get_client_ip(request),
            details=details,
            commit=False,
        )
        await db.commit()
    except Exception:
        await db.rollback()
        raise


async def _claim_pending_decision(
    db: AsyncSession,
    override_id: str,
    *,
    actor_id: str,
    decision_status: str,
    decided_at: datetime,
    decision_reason: Optional[str],
) -> tuple[bool, Optional[ManualRiskOverride]]:
    predicates = [
        ManualRiskOverride.id == override_id,
        ManualRiskOverride.status == "PENDING",
    ]
    values = {
        "status": decision_status,
        "decided_at": decided_at,
        "decision_reason": decision_reason,
        "approved_by": actor_id if decision_status == "APPROVED" else None,
        "rejected_by": actor_id if decision_status == "REJECTED" else None,
    }
    if decision_status == "APPROVED":
        predicates.append(ManualRiskOverride.requested_by != actor_id)

    result = await db.execute(
        update(ManualRiskOverride)
        .where(*predicates)
        .values(**values)
        .execution_options(synchronize_session=False)
    )
    if int(result.rowcount or 0) != 1:
        await db.rollback()
        return False, await _get_override(db, override_id)
    return True, await _get_override(db, override_id)


async def _get_override(
    db: AsyncSession,
    override_id: str,
) -> Optional[ManualRiskOverride]:
    return (
        await db.execute(
            select(ManualRiskOverride)
            .where(ManualRiskOverride.id == override_id)
        )
    ).scalars().first()


@router.post("/{case_id}/risk-overrides", response_model=RiskOverrideResponse, status_code=201)
async def request_risk_override(
    case_id: str,
    payload: RiskOverrideRequest,
    request: Request,
    current_user: User = Depends(
        require_role([UserRole.ADMINISTRATOR.value, UserRole.INVESTIGATOR.value])
    ),
    db: AsyncSession = Depends(get_db),
):
    case = (
        await db.execute(
            select(ScreeningCase)
            .where(ScreeningCase.case_id == case_id)
            .with_for_update()
        )
    ).scalars().first()
    if case is None:
        raise HTTPException(status_code=404, detail="Screening case not found.")
    if case.is_deleted:
        await _log_blocked_attempt(
            db,
            request,
            current_user,
            action="MANUAL_RISK_OVERRIDE_REQUEST_BLOCKED",
            resource=case_id,
            details="Blocked manual risk override request for a deleted case.",
        )
        raise HTTPException(status_code=410, detail="Deleted cases cannot receive manual risk overrides.")

    if (
        current_user.role == UserRole.INVESTIGATOR.value
        and case.assigned_to != current_user.id
    ):
        await _log_blocked_attempt(
            db,
            request,
            current_user,
            action="ACCESS_DENIED",
            resource=case_id,
            details="Investigator requested a manual risk override for a case not assigned to them.",
        )
        raise HTTPException(status_code=403, detail="Investigators may request overrides only for assigned cases.")

    block = await case_override_block(db, case)
    if block is not None:
        status_code, detail = block
        await _log_blocked_attempt(
            db,
            request,
            current_user,
            action="MANUAL_RISK_OVERRIDE_REQUEST_BLOCKED",
            resource=case_id,
            details=detail,
        )
        raise HTTPException(status_code=status_code, detail=detail)

    if str(case.final_risk_level or "").upper() == payload.requested_risk_level:
        detail = "Requested risk level already matches the current case risk."
        await _log_blocked_attempt(
            db,
            request,
            current_user,
            action="MANUAL_RISK_OVERRIDE_REQUEST_BLOCKED",
            resource=case_id,
            details=detail,
        )
        raise HTTPException(status_code=409, detail=detail)

    pending = (
        await db.execute(
            select(ManualRiskOverride.id).where(
                ManualRiskOverride.case_id == case_id,
                ManualRiskOverride.status == "PENDING",
            )
        )
    ).scalar_one_or_none()
    if pending is not None:
        detail = "A manual risk override request is already pending for this case."
        await _log_blocked_attempt(
            db,
            request,
            current_user,
            action="MANUAL_RISK_OVERRIDE_REQUEST_BLOCKED",
            resource=case_id,
            details=detail,
        )
        raise HTTPException(status_code=409, detail=detail)

    cleaned_reason = sanitize_audit_text(payload.reason, max_len=1000)
    if not cleaned_reason or sum(character.isalnum() for character in cleaned_reason) < 10:
        raise HTTPException(status_code=422, detail="Override reason is not meaningful after privacy redaction.")

    override = ManualRiskOverride(
        case_id=case_id,
        original_risk_level=case.final_risk_level,
        requested_risk_level=payload.requested_risk_level,
        reason=cleaned_reason,
        requested_by=current_user.id,
        requested_at=datetime.now(timezone.utc),
        status="PENDING",
    )
    db.add(override)
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        detail = "A manual risk override request is already pending for this case."
        await _log_blocked_attempt(
            db,
            request,
            current_user,
            action="MANUAL_RISK_OVERRIDE_REQUEST_BLOCKED",
            resource=case_id,
            details=detail,
        )
        raise HTTPException(status_code=409, detail=detail)

    await _commit_with_audit(
        db,
        request,
        current_user,
        action="MANUAL_RISK_OVERRIDE_REQUESTED",
        resource=case_id,
        status="PENDING",
        details=(
            f"Manual risk override {override.id} requested: original={override.original_risk_level}, "
            f"requested={override.requested_risk_level}, requester={current_user.id}, "
            f"reason={override.reason}"
        ),
    )
    return override


@router.get("/{case_id}/risk-overrides", response_model=List[RiskOverrideResponse])
async def list_case_risk_overrides(
    case_id: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """List manual risk override requests for a specific case using case-read RBAC."""
    case = (
        await db.execute(
            select(ScreeningCase).where(ScreeningCase.case_id == case_id)
        )
    ).scalars().first()
    if case is None:
        raise HTTPException(status_code=404, detail="Screening case not found.")

    await verify_case_access(case, current_user, db, request=request, require_write=False)

    return (
        await db.execute(
            select(ManualRiskOverride)
            .where(ManualRiskOverride.case_id == case_id)
            .order_by(ManualRiskOverride.requested_at.desc())
        )
    ).scalars().all()


@router.get("/risk-overrides/pending", response_model=List[RiskOverrideResponse])
async def list_pending_risk_overrides(
    current_user: User = Depends(require_role([UserRole.ADMINISTRATOR.value])),
    db: AsyncSession = Depends(get_db),
):
    return (
        await db.execute(
            select(ManualRiskOverride)
            .where(ManualRiskOverride.status == "PENDING")
            .order_by(ManualRiskOverride.requested_at.asc())
        )
    ).scalars().all()


@router.get("/risk-overrides/{override_id}", response_model=RiskOverrideResponse)
async def get_risk_override(
    override_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    override = (
        await db.execute(
            select(ManualRiskOverride).where(ManualRiskOverride.id == override_id)
        )
    ).scalars().first()
    if override is None:
        raise HTTPException(status_code=404, detail="Manual risk override request not found.")
    if (
        current_user.role != UserRole.ADMINISTRATOR.value
        and override.requested_by != current_user.id
    ):
        raise HTTPException(status_code=403, detail="Access denied to this manual risk override request.")
    return override


@router.post("/risk-overrides/{override_id}/approve", response_model=RiskOverrideResponse)
async def approve_risk_override(
    override_id: str,
    payload: RiskOverrideDecision,
    request: Request,
    current_user: User = Depends(require_role([UserRole.ADMINISTRATOR.value])),
    db: AsyncSession = Depends(get_db),
):
    actor = _snapshot_actor(current_user)
    await db.rollback()
    now = datetime.now(timezone.utc)
    decision_reason = _safe_decision_reason(payload.decision_reason)
    claimed, override = await _claim_pending_decision(
        db,
        override_id,
        actor_id=actor.id,
        decision_status="APPROVED",
        decided_at=now,
        decision_reason=decision_reason,
    )
    if override is None:
        raise HTTPException(status_code=404, detail="Manual risk override request not found.")
    if not claimed and override.requested_by == actor.id:
        await _log_blocked_attempt(
            db,
            request,
            actor,
            action="MANUAL_RISK_OVERRIDE_SELF_APPROVAL_REJECTED",
            resource=override.case_id,
            details=f"Administrator {actor.id} attempted to approve their own override request {override.id}.",
        )
        raise HTTPException(status_code=403, detail="A different administrator must approve this request.")
    if not claimed:
        detail = f"Cannot approve a request with status {override.status}."
        await _log_blocked_attempt(
            db,
            request,
            actor,
            action="MANUAL_RISK_OVERRIDE_APPROVAL_BLOCKED",
            resource=override.case_id,
            details=detail,
        )
        raise HTTPException(status_code=409, detail=detail)

    case_id = override.case_id
    case = (
        await db.execute(
            select(ScreeningCase)
            .options(selectinload(ScreeningCase.analysis))
            .where(ScreeningCase.case_id == case_id)
            .with_for_update()
        )
    ).scalars().first()
    if case is None:
        await db.rollback()
        raise HTTPException(status_code=404, detail="Screening case not found.")

    block = await case_override_block(db, case)
    if block is not None:
        status_code, detail = block
        await db.rollback()
        await _log_blocked_attempt(
            db,
            request,
            actor,
            action="MANUAL_RISK_OVERRIDE_APPROVAL_BLOCKED",
            resource=case_id,
            details=detail,
        )
        raise HTTPException(status_code=status_code, detail=detail)
    if case.final_risk_level != override.original_risk_level:
        detail = "Case risk changed after this request; submit a new override request."
        await db.rollback()
        await _log_blocked_attempt(
            db,
            request,
            actor,
            action="MANUAL_RISK_OVERRIDE_APPROVAL_BLOCKED",
            resource=case_id,
            details=detail,
        )
        raise HTTPException(status_code=409, detail=detail)

    case.final_risk_level = override.requested_risk_level
    case.risk_downgrade_blocked = False
    if case.analysis is not None:
        breakdown = dict(case.analysis.risk_breakdown or {})
        breakdown.setdefault(
            "candidate_assessment",
            {
                "risk_level": case.analysis.final_risk_level,
                "trust_score": case.analysis.trust_score,
            },
        )
        breakdown["risk_level"] = override.requested_risk_level
        breakdown["manual_override"] = {
            "override_id": override.id,
            "original_risk_level": override.original_risk_level,
            "requested_risk_level": override.requested_risk_level,
            "approved_at": now.isoformat(),
        }
        case.analysis.risk_breakdown = breakdown
        case.analysis.final_risk_level = override.requested_risk_level

    await _commit_with_audit(
        db,
        request,
        actor,
        action="MANUAL_RISK_OVERRIDE_APPROVED",
        resource=override.case_id,
        status="APPROVED",
        details=(
            f"Manual risk override {override.id} approved: original={override.original_risk_level}, "
            f"requested={override.requested_risk_level}, requester={override.requested_by}, "
            f"approver={actor.id}, reason={override.reason}, "
            f"decision_reason={decision_reason or 'unspecified'}"
        ),
    )
    return override


@router.post("/risk-overrides/{override_id}/reject", response_model=RiskOverrideResponse)
async def reject_risk_override(
    override_id: str,
    payload: RiskOverrideDecision,
    request: Request,
    current_user: User = Depends(require_role([UserRole.ADMINISTRATOR.value])),
    db: AsyncSession = Depends(get_db),
):
    actor = _snapshot_actor(current_user)
    await db.rollback()
    decision_reason = _safe_decision_reason(payload.decision_reason)
    claimed, override = await _claim_pending_decision(
        db,
        override_id,
        actor_id=actor.id,
        decision_status="REJECTED",
        decided_at=datetime.now(timezone.utc),
        decision_reason=decision_reason,
    )
    if override is None:
        raise HTTPException(status_code=404, detail="Manual risk override request not found.")
    if not claimed:
        detail = f"Cannot reject a request with status {override.status}."
        await _log_blocked_attempt(
            db,
            request,
            actor,
            action="MANUAL_RISK_OVERRIDE_REJECTION_BLOCKED",
            resource=override.case_id,
            details=detail,
        )
        raise HTTPException(status_code=409, detail=detail)

    await _commit_with_audit(
        db,
        request,
        actor,
        action="MANUAL_RISK_OVERRIDE_REJECTED",
        resource=override.case_id,
        status="REJECTED",
        details=(
            f"Manual risk override {override.id} rejected: original={override.original_risk_level}, "
            f"requested={override.requested_risk_level}, requester={override.requested_by}, "
            f"reviewer={actor.id}, decision_reason={decision_reason or 'unspecified'}"
        ),
    )
    return override

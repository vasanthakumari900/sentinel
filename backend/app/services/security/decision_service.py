"""Persistence, RBAC-safe serialization, dual-control adjudication, and audit integration."""
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.case import ScreeningCase
from app.models.decision import CaseDecision
from app.models.user import User
from app.services.ai.decision_engine import decision_engine
from app.services.security.audit_service import audit_service
from app.services.security.pii_redactor import sanitize_audit_text


def _as_utc(value: Optional[datetime]) -> datetime:
    if value is None:
        return datetime.now(timezone.utc)
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _redact_biometric_if_withdrawn(payload: Dict[str, Any], consent_status: Optional[str]) -> Dict[str, Any]:
    """Ensure withdrawn biometric details never leak through decision read responses."""
    if str(consent_status or "").strip().upper() != "WITHDRAWN":
        return payload

    def _scrub_items(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        out = []
        for item in items or []:
            if isinstance(item, dict) and item.get("category") in (
                "BIOMETRIC_VERIFICATION",
                "SYNTHETIC_MEDIA_HEURISTIC",
            ):
                copy_item = dict(item)
                copy_item["verification_details"] = (
                    "Biometric consent withdrawn; biometric telemetry excluded from decision."
                )
                copy_item["metadata"] = {"consent_withdrawn": True}
                out.append(copy_item)
            else:
                out.append(item)
        return out

    sanitized = dict(payload)
    for key in ("evidence_items", "positive_evidence", "negative_evidence", "missing_evidence", "conflicting_evidence"):
        sanitized[key] = _scrub_items(sanitized.get(key) or [])
    return sanitized


def _validate_evidence_refs(
    raw_refs: List[str],
    base_decision: CaseDecision,
    *,
    required: bool,
) -> List[str]:
    """Validate and sanitize supporting evidence references against the active decision."""
    valid_ids = {
        str(e.get("evidence_id"))
        for e in (base_decision.evidence_items or [])
        if isinstance(e, dict) and e.get("evidence_id")
    } | {
        str(r.get("rule_id"))
        for r in (base_decision.rule_results or [])
        if isinstance(r, dict) and r.get("rule_id")
    }
    cleaned: List[str] = []
    for ref in raw_refs or []:
        text = sanitize_audit_text(str(ref or "").strip(), max_len=120) or ""
        if not text:
            continue
        if text in valid_ids:
            cleaned.append(text)
        elif text.upper().startswith("EXT:") and len(text) >= 6:
            cleaned.append(text)
        else:
            raise ValueError("INVALID_EVIDENCE_REF")
    deduped = list(dict.fromkeys(cleaned))
    if required and not deduped:
        raise ValueError("MISSING_EVIDENCE_REFS")
    return deduped


def serialize_decision(
    row: CaseDecision,
    *,
    consent_status: Optional[str] = None,
    pending_adjudication: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    data: Dict[str, Any] = {
        "id": row.id,
        "case_id": row.case_id,
        "version_number": row.version_number,
        "decision_type": row.decision_type,
        "decision": row.decision,
        "previous_decision": row.previous_decision,
        "decision_code": row.decision_code,
        "decision_reason": row.decision_reason,
        "confidence_level": row.confidence_level,
        "policy_version": row.policy_version,
        "evidence_summary": dict(row.evidence_summary or {}),
        "positive_evidence": list(row.positive_evidence or []),
        "negative_evidence": list(row.negative_evidence or []),
        "missing_evidence": list(row.missing_evidence or []),
        "conflicting_evidence": list(row.conflicting_evidence or []),
        "mandatory_review_reasons": list(row.mandatory_review_reasons or []),
        "rule_results": list(row.rule_results or []),
        "evidence_items": list(row.evidence_items or []),
        "evidence_refs": list(row.evidence_refs or []),
        "analysis_run_id": row.analysis_run_id,
        "trust_score_snapshot": row.trust_score_snapshot,
        "risk_level_snapshot": row.risk_level_snapshot,
        "human_generated": bool(row.human_generated),
        "is_cryptographic_verification": False if row.human_generated else bool(row.is_cryptographic_verification),
        "requires_second_review": bool(row.requires_second_review),
        "approval_status": row.approval_status or "NOT_REQUIRED",
        "decided_by": row.decided_by,
        "decided_by_name": row.decided_by_name,
        "decided_by_role": row.decided_by_role,
        "second_reviewer_id": row.second_reviewer_id,
        "second_reviewer_name": row.second_reviewer_name,
        "second_reviewer_role": row.second_reviewer_role,
        "review_comment": row.review_comment,
        "override_reason": row.override_reason,
        "supersedes_decision_id": row.supersedes_decision_id,
        "pending_adjudication": pending_adjudication,
        "decision_timestamp": _as_utc(row.created_at),
    }
    return _redact_biometric_if_withdrawn(data, consent_status)


class DecisionService:
    async def get_latest_decision(self, db: AsyncSession, case_id: str) -> Optional[CaseDecision]:
        """Returns the latest *effective* decision (excludes unconfirmed/rejected proposals)."""
        res = await db.execute(
            select(CaseDecision)
            .where(
                CaseDecision.case_id == case_id,
                CaseDecision.approval_status.notin_(("PENDING_SECOND_REVIEW", "REJECTED")),
            )
            .order_by(desc(CaseDecision.version_number))
            .limit(1)
        )
        return res.scalars().first()

    async def get_pending_adjudication(self, db: AsyncSession, case_id: str) -> Optional[CaseDecision]:
        """Returns the open PENDING_SECOND_REVIEW FAIL adjudication if not yet resolved."""
        rows = list(
            (
                await db.execute(
                    select(CaseDecision)
                    .where(CaseDecision.case_id == case_id)
                    .order_by(desc(CaseDecision.version_number))
                )
            )
            .scalars()
            .all()
        )
        resolved_ids = {
            r.supersedes_decision_id
            for r in rows
            if r.decision_type == "HUMAN_ADJUDICATION"
            and r.approval_status in ("APPROVED", "REJECTED")
            and r.supersedes_decision_id
        }
        for row in rows:
            if row.approval_status == "PENDING_SECOND_REVIEW" and row.id not in resolved_ids:
                return row
        return None

    async def get_decision_history(self, db: AsyncSession, case_id: str) -> List[CaseDecision]:
        res = await db.execute(
            select(CaseDecision)
            .where(CaseDecision.case_id == case_id)
            .order_by(desc(CaseDecision.version_number))
        )
        return list(res.scalars().all())

    async def _next_version_number(self, db: AsyncSession, case_id: str) -> int:
        max_ver = (
            await db.execute(
                select(func.coalesce(func.max(CaseDecision.version_number), 0)).where(
                    CaseDecision.case_id == case_id
                )
            )
        ).scalar_one()
        return int(max_ver or 0) + 1

    async def record_automated_decision(
        self,
        db: AsyncSession,
        *,
        case: ScreeningCase,
        decision_inputs: Dict[str, Any],
        analysis_run_id: Optional[str],
        trust_score_snapshot: Optional[float],
        risk_level_snapshot: Optional[str],
        actor_id: Optional[str],
        actor_name: Optional[str],
        actor_role: Optional[str],
        client_ip: Optional[str],
    ) -> CaseDecision:
        """Evaluates and appends an immutable AUTOMATED CaseDecision inside caller's transaction."""
        now_dt = datetime.now(timezone.utc)
        result = decision_engine.evaluate_case_decision_safe(
            decision_timestamp=now_dt.isoformat(),
            **decision_inputs,
        )
        prev = await self.get_latest_decision(db, case.case_id)
        version_num = await self._next_version_number(db, case.case_id)
        row = CaseDecision(
            case_id=case.case_id,
            version_number=version_num,
            decision_type="AUTOMATED",
            decision=result["decision"],
            previous_decision=prev.decision if prev else None,
            decision_code=result["decision_code"],
            decision_reason=sanitize_audit_text(result["decision_reason"], max_len=1000) or result["decision_code"],
            confidence_level=result["confidence_level"],
            policy_version=result["policy_version"],
            evidence_summary=result["evidence_summary"],
            positive_evidence=result["positive_evidence"],
            negative_evidence=result["negative_evidence"],
            missing_evidence=result["missing_evidence"],
            conflicting_evidence=result["conflicting_evidence"],
            mandatory_review_reasons=result["mandatory_review_reasons"],
            rule_results=result["rule_results"],
            evidence_items=result["evidence_items"],
            evidence_refs=[e["evidence_id"] for e in result["evidence_items"][:25]],
            analysis_run_id=analysis_run_id,
            trust_score_snapshot=trust_score_snapshot,
            risk_level_snapshot=risk_level_snapshot,
            human_generated=False,
            is_cryptographic_verification=False,
            requires_second_review=False,
            approval_status="NOT_REQUIRED",
            decided_by=actor_id,
            decided_by_name=sanitize_audit_text(actor_name or "AUTOMATED_ENGINE", max_len=120),
            decided_by_role=actor_role or "SYSTEM",
            supersedes_decision_id=prev.id if prev else None,
            created_at=now_dt,
        )
        db.add(row)
        await db.flush()

        triggered_ids = [
            r["rule_id"] for r in result["rule_results"] if r.get("outcome") in ("TRIGGERED", "SATISFIED")
        ]
        ev_refs = [e["evidence_id"] for e in result["evidence_items"][:20]]
        await audit_service.log_event(
            db,
            action="DECISION_RECORDED",
            user_id=actor_id,
            user_name=actor_name,
            user_role=actor_role,
            resource=case.case_id,
            status="SUCCESS",
            ip_address=client_ip,
            details=(
                f"Decision v{version_num} AUTOMATED ({row.decision}) code={row.decision_code} "
                f"prev={row.previous_decision or 'NONE'} policy={row.policy_version} "
                f"rules={','.join(triggered_ids[:12]) or 'NONE'} evidence={','.join(ev_refs[:12]) or 'NONE'}"
            ),
            commit=False,
        )
        return row

    async def record_human_review(
        self,
        db: AsyncSession,
        *,
        case: ScreeningCase,
        actor: User,
        comment: str,
        client_ip: Optional[str],
    ) -> CaseDecision:
        """Appends a HUMAN_REVIEW record preserving the active decision and all prior rows."""
        prev = await self.get_latest_decision(db, case.case_id)
        if prev is None:
            raise ValueError("NO_DECISION_EXISTS")

        cleaned_comment = sanitize_audit_text(comment, max_len=1000)
        if not cleaned_comment or sum(ch.isalnum() for ch in cleaned_comment) < 5:
            raise ValueError("INVALID_COMMENT")

        now_dt = datetime.now(timezone.utc)
        version_num = await self._next_version_number(db, case.case_id)
        row = CaseDecision(
            case_id=case.case_id,
            version_number=version_num,
            decision_type="HUMAN_REVIEW",
            decision=prev.decision,
            previous_decision=prev.decision,
            decision_code=f"DEC_HUMAN_REVIEW_{prev.decision}",
            decision_reason=(
                f"Human review recorded by {actor.role} without changing active decision ({prev.decision}). "
                "Human review is not cryptographic document verification."
            ),
            confidence_level=prev.confidence_level,
            policy_version=prev.policy_version,
            evidence_summary={
                **dict(prev.evidence_summary or {}),
                "human_generated": True,
                "is_cryptographic_verification": False,
                "pass_guarantees_authenticity": False,
            },
            positive_evidence=list(prev.positive_evidence or []),
            negative_evidence=list(prev.negative_evidence or []),
            missing_evidence=list(prev.missing_evidence or []),
            conflicting_evidence=list(prev.conflicting_evidence or []),
            mandatory_review_reasons=list(prev.mandatory_review_reasons or []),
            rule_results=list(prev.rule_results or []),
            evidence_items=list(prev.evidence_items or []),
            evidence_refs=[],
            analysis_run_id=prev.analysis_run_id,
            trust_score_snapshot=prev.trust_score_snapshot,
            risk_level_snapshot=prev.risk_level_snapshot,
            human_generated=True,
            is_cryptographic_verification=False,
            requires_second_review=False,
            approval_status="NOT_REQUIRED",
            decided_by=actor.id,
            decided_by_name=sanitize_audit_text(actor.name, max_len=120),
            decided_by_role=actor.role,
            review_comment=cleaned_comment,
            supersedes_decision_id=prev.id,
            created_at=now_dt,
        )
        db.add(row)
        await db.flush()

        await audit_service.log_event(
            db,
            action="DECISION_HUMAN_REVIEWED",
            user_id=actor.id,
            user_name=actor.name,
            user_role=actor.role,
            resource=case.case_id,
            status="SUCCESS",
            ip_address=client_ip,
            details=(
                f"Decision v{version_num} HUMAN_REVIEW decision={row.decision} "
                f"supersedes={prev.id} reviewer={actor.id} comment={cleaned_comment}"
            ),
            commit=False,
        )
        return row

    async def record_human_adjudication(
        self,
        db: AsyncSession,
        *,
        case: ScreeningCase,
        actor: User,
        target_decision: str,
        reason: str,
        evidence_refs: List[str],
        comment: Optional[str],
        client_ip: Optional[str],
    ) -> CaseDecision:
        """Records a formal HUMAN_ADJUDICATION separate from automated results and overrides.

        FAIL adjudications require supporting evidence references and remain
        PENDING_SECOND_REVIEW until confirmed by a second distinct ADMINISTRATOR.
        """
        prev = await self.get_latest_decision(db, case.case_id)
        if prev is None:
            raise ValueError("NO_DECISION_EXISTS")

        cleaned_reason = sanitize_audit_text(reason, max_len=1000)
        if not cleaned_reason or sum(ch.isalnum() for ch in cleaned_reason) < 10:
            raise ValueError("INVALID_REASON")
        cleaned_comment = sanitize_audit_text(comment, max_len=1000) if comment else None

        is_fail = target_decision == "FAIL"
        validated_refs = _validate_evidence_refs(evidence_refs, prev, required=is_fail)

        if is_fail and (await self.get_pending_adjudication(db, case.case_id)) is not None:
            raise ValueError("PENDING_ADJUDICATION_EXISTS")

        now_dt = datetime.now(timezone.utc)
        version_num = await self._next_version_number(db, case.case_id)
        approval_st = "PENDING_SECOND_REVIEW" if is_fail else "NOT_REQUIRED"

        row = CaseDecision(
            case_id=case.case_id,
            version_number=version_num,
            decision_type="HUMAN_ADJUDICATION",
            decision=target_decision,
            previous_decision=prev.decision,
            decision_code=(
                f"DEC_HUMAN_ADJUDICATION_{target_decision}_PENDING"
                if is_fail
                else f"DEC_HUMAN_ADJUDICATION_{target_decision}"
            ),
            decision_reason=(
                (
                    f"Human FAIL adjudication proposed by {actor.role} ({prev.decision} -> FAIL); "
                    "awaiting second distinct ADMINISTRATOR confirmation before taking effect. "
                    "Human adjudication is NOT cryptographic document verification."
                )
                if is_fail
                else (
                    f"Human adjudication recorded by {actor.role} ({prev.decision} -> {target_decision}). "
                    "Human adjudication is NOT cryptographic document verification."
                )
            ),
            confidence_level="HUMAN_ADJUDICATION",
            policy_version=prev.policy_version,
            evidence_summary={
                **dict(prev.evidence_summary or {}),
                "human_generated": True,
                "is_cryptographic_verification": False,
                "requires_second_review": is_fail,
                "approval_status": approval_st,
                "previous_decision": prev.decision,
                "pass_guarantees_authenticity": False,
            },
            positive_evidence=list(prev.positive_evidence or []),
            negative_evidence=list(prev.negative_evidence or []),
            missing_evidence=list(prev.missing_evidence or []),
            conflicting_evidence=list(prev.conflicting_evidence or []),
            mandatory_review_reasons=list(prev.mandatory_review_reasons or []),
            rule_results=list(prev.rule_results or []),
            evidence_items=list(prev.evidence_items or []),
            evidence_refs=validated_refs,
            analysis_run_id=prev.analysis_run_id,
            trust_score_snapshot=prev.trust_score_snapshot,
            risk_level_snapshot=prev.risk_level_snapshot,
            human_generated=True,
            is_cryptographic_verification=False,
            requires_second_review=is_fail,
            approval_status=approval_st,
            decided_by=actor.id,
            decided_by_name=sanitize_audit_text(actor.name, max_len=120),
            decided_by_role=actor.role,
            review_comment=cleaned_comment,
            override_reason=cleaned_reason,
            supersedes_decision_id=prev.id,
            created_at=now_dt,
        )
        db.add(row)
        await db.flush()

        await audit_service.log_event(
            db,
            action="DECISION_ADJUDICATION_PENDING_SECOND_REVIEW" if is_fail else "DECISION_ADJUDICATION_RECORDED",
            user_id=actor.id,
            user_name=actor.name,
            user_role=actor.role,
            resource=case.case_id,
            status="PENDING" if is_fail else "SUCCESS",
            ip_address=client_ip,
            details=(
                f"Decision v{version_num} HUMAN_ADJUDICATION status={approval_st} "
                f"prev={prev.decision} -> target={target_decision} supersedes={prev.id} "
                f"refs={','.join(validated_refs) or 'NONE'} reviewer={actor.id} reason={cleaned_reason}"
            ),
            commit=False,
        )
        return row

    async def confirm_pending_adjudication(
        self,
        db: AsyncSession,
        *,
        case: ScreeningCase,
        proposal_id: str,
        second_reviewer: User,
        approved: bool,
        comment: str,
        client_ip: Optional[str],
    ) -> CaseDecision:
        """Confirms or rejects a pending FAIL adjudication by a SECOND distinct ADMINISTRATOR."""
        proposal = (
            await db.execute(
                select(CaseDecision).where(
                    CaseDecision.id == proposal_id,
                    CaseDecision.case_id == case.case_id,
                )
            )
        ).scalars().first()
        if proposal is None:
            raise ValueError("PROPOSAL_NOT_FOUND")
        if proposal.approval_status != "PENDING_SECOND_REVIEW":
            raise ValueError("PROPOSAL_NOT_PENDING")
        open_pending = await self.get_pending_adjudication(db, case.case_id)
        if open_pending is None or open_pending.id != proposal.id:
            raise ValueError("PROPOSAL_ALREADY_RESOLVED")
        if proposal.decided_by == second_reviewer.id:
            await audit_service.log_event(
                db,
                action="DECISION_ADJUDICATION_SELF_APPROVAL_REJECTED",
                user_id=second_reviewer.id,
                user_name=second_reviewer.name,
                user_role=second_reviewer.role,
                resource=case.case_id,
                status="DENIED",
                ip_address=client_ip,
                details=f"Reviewer {second_reviewer.id} attempted to self-confirm adjudication {proposal.id}.",
                commit=True,
            )
            raise ValueError("SELF_APPROVAL_FORBIDDEN")

        cleaned_comment = sanitize_audit_text(comment, max_len=1000)
        if not cleaned_comment or sum(ch.isalnum() for ch in cleaned_comment) < 5:
            raise ValueError("INVALID_COMMENT")

        now_dt = datetime.now(timezone.utc)
        version_num = await self._next_version_number(db, case.case_id)
        active_prev = await self.get_latest_decision(db, case.case_id)
        final_decision = proposal.decision if approved else (active_prev.decision if active_prev else "REVIEW")
        approval_st = "APPROVED" if approved else "REJECTED"

        row = CaseDecision(
            case_id=case.case_id,
            version_number=version_num,
            decision_type="HUMAN_ADJUDICATION",
            decision=final_decision,
            previous_decision=active_prev.decision if active_prev else proposal.previous_decision,
            decision_code=f"DEC_HUMAN_ADJUDICATION_{proposal.decision}_{approval_st}",
            decision_reason=(
                (
                    f"Second reviewer ({second_reviewer.role}) confirmed human FAIL adjudication "
                    f"({proposal.previous_decision} -> {final_decision}). NOT cryptographic document verification."
                )
                if approved
                else (
                    f"Second reviewer ({second_reviewer.role}) rejected proposed human FAIL adjudication; "
                    f"active decision remains {final_decision}."
                )
            ),
            confidence_level="HUMAN_ADJUDICATION",
            policy_version=proposal.policy_version,
            evidence_summary={
                **dict(proposal.evidence_summary or {}),
                "human_generated": True,
                "is_cryptographic_verification": False,
                "requires_second_review": True,
                "approval_status": approval_st,
                "pass_guarantees_authenticity": False,
            },
            positive_evidence=list(proposal.positive_evidence or []),
            negative_evidence=list(proposal.negative_evidence or []),
            missing_evidence=list(proposal.missing_evidence or []),
            conflicting_evidence=list(proposal.conflicting_evidence or []),
            mandatory_review_reasons=list(proposal.mandatory_review_reasons or []),
            rule_results=list(proposal.rule_results or []),
            evidence_items=list(proposal.evidence_items or []),
            evidence_refs=list(proposal.evidence_refs or []),
            analysis_run_id=proposal.analysis_run_id,
            trust_score_snapshot=proposal.trust_score_snapshot,
            risk_level_snapshot=proposal.risk_level_snapshot,
            human_generated=True,
            is_cryptographic_verification=False,
            requires_second_review=True,
            approval_status=approval_st,
            decided_by=proposal.decided_by,
            decided_by_name=proposal.decided_by_name,
            decided_by_role=proposal.decided_by_role,
            second_reviewer_id=second_reviewer.id,
            second_reviewer_name=sanitize_audit_text(second_reviewer.name, max_len=120),
            second_reviewer_role=second_reviewer.role,
            review_comment=cleaned_comment,
            override_reason=proposal.override_reason,
            supersedes_decision_id=proposal.id,
            created_at=now_dt,
        )
        db.add(row)
        await db.flush()

        await audit_service.log_event(
            db,
            action="DECISION_ADJUDICATION_CONFIRMED" if approved else "DECISION_ADJUDICATION_REJECTED",
            user_id=second_reviewer.id,
            user_name=second_reviewer.name,
            user_role=second_reviewer.role,
            resource=case.case_id,
            status=approval_st,
            ip_address=client_ip,
            details=(
                f"Decision v{version_num} HUMAN_ADJUDICATION {approval_st} proposal={proposal.id} "
                f"prev={row.previous_decision} -> active={row.decision} "
                f"proposer={proposal.decided_by} second_reviewer={second_reviewer.id} "
                f"refs={','.join(row.evidence_refs or []) or 'NONE'} comment={cleaned_comment}"
            ),
            commit=False,
        )
        return row

    async def record_human_override(
        self,
        db: AsyncSession,
        *,
        case: ScreeningCase,
        actor: User,
        new_decision: str,
        reason: str,
        evidence_refs: List[str],
        comment: Optional[str],
        client_ip: Optional[str],
    ) -> CaseDecision:
        """Appends an ADMINISTRATOR HUMAN_OVERRIDE record preserving all prior decisions verbatim.

        Overriding to FAIL requires non-empty validated supporting evidence references.
        """
        prev = await self.get_latest_decision(db, case.case_id)
        if prev is None:
            raise ValueError("NO_DECISION_EXISTS")

        cleaned_reason = sanitize_audit_text(reason, max_len=1000)
        if not cleaned_reason or sum(ch.isalnum() for ch in cleaned_reason) < 10:
            raise ValueError("INVALID_OVERRIDE_REASON")
        cleaned_comment = sanitize_audit_text(comment, max_len=1000) if comment else None
        validated_refs = _validate_evidence_refs(
            evidence_refs,
            prev,
            required=(new_decision == "FAIL"),
        )

        now_dt = datetime.now(timezone.utc)
        version_num = await self._next_version_number(db, case.case_id)
        row = CaseDecision(
            case_id=case.case_id,
            version_number=version_num,
            decision_type="HUMAN_OVERRIDE",
            decision=new_decision,
            previous_decision=prev.decision,
            decision_code=f"DEC_HUMAN_OVERRIDE_{new_decision}",
            decision_reason=(
                f"Administrative override by {actor.role} from {prev.decision} to {new_decision}. "
                f"Human override is NOT cryptographic document verification. Reason: {cleaned_reason}"
            ),
            confidence_level="HUMAN_OVERRIDE",
            policy_version=prev.policy_version,
            evidence_summary={
                **dict(prev.evidence_summary or {}),
                "human_override_applied": True,
                "human_generated": True,
                "is_cryptographic_verification": False,
                "previous_decision": prev.decision,
                "pass_guarantees_authenticity": False,
            },
            positive_evidence=list(prev.positive_evidence or []),
            negative_evidence=list(prev.negative_evidence or []),
            missing_evidence=list(prev.missing_evidence or []),
            conflicting_evidence=list(prev.conflicting_evidence or []),
            mandatory_review_reasons=list(prev.mandatory_review_reasons or []),
            rule_results=list(prev.rule_results or []),
            evidence_items=list(prev.evidence_items or []),
            evidence_refs=validated_refs,
            analysis_run_id=prev.analysis_run_id,
            trust_score_snapshot=prev.trust_score_snapshot,
            risk_level_snapshot=prev.risk_level_snapshot,
            human_generated=True,
            is_cryptographic_verification=False,
            requires_second_review=False,
            approval_status="NOT_REQUIRED",
            decided_by=actor.id,
            decided_by_name=sanitize_audit_text(actor.name, max_len=120),
            decided_by_role=actor.role,
            review_comment=cleaned_comment,
            override_reason=cleaned_reason,
            supersedes_decision_id=prev.id,
            created_at=now_dt,
        )
        db.add(row)
        await db.flush()

        await audit_service.log_event(
            db,
            action="DECISION_HUMAN_OVERRIDDEN",
            user_id=actor.id,
            user_name=actor.name,
            user_role=actor.role,
            resource=case.case_id,
            status="SUCCESS",
            ip_address=client_ip,
            details=(
                f"Decision v{version_num} HUMAN_OVERRIDE prev={prev.decision} -> new={new_decision} "
                f"supersedes={prev.id} policy={prev.policy_version} refs={','.join(validated_refs) or 'NONE'} "
                f"reviewer={actor.id} reason={cleaned_reason}"
            ),
            commit=False,
        )
        return row


decision_service = DecisionService()

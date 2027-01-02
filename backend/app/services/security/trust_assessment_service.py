"""Persistence, RBAC-safe serialization, and audit integration for Phase C trust assessments."""
from datetime import datetime, timezone
import logging
from typing import Any, Dict, List, Optional

from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.case import ScreeningCase
from app.models.trust_assessment import TrustAssessment
from app.services.ai.evidence_trust_engine import (
    ALL_CATEGORIES,
    CAT_BIOMETRICS,
    TRUST_ENGINE_VERSION,
    TRUST_POLICY_VERSION,
    evidence_trust_engine,
)
from app.services.security.audit_service import audit_service
from app.services.security.pii_redactor import sanitize_audit_text

logger = logging.getLogger("sentinel.trust_assessment")


def _as_utc(value: Optional[datetime]) -> datetime:
    if value is None:
        return datetime.now(timezone.utc)
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _scrub_biometric_if_withdrawn(payload: Dict[str, Any], consent_status: Optional[str]) -> Dict[str, Any]:
    """Ensure withdrawn biometric details never leak through trust-assessment API responses."""
    if str(consent_status or "").strip().upper() != "WITHDRAWN":
        return payload

    sanitized = dict(payload)
    scrubbed_items: List[Dict[str, Any]] = []
    for item in payload.get("evidence_items") or []:
        is_bio_item = isinstance(item, dict) and (
            item.get("category") == CAT_BIOMETRICS
            or str(item.get("applicable_document_type") or "").upper() == "LIVE_SELFIE"
            or str(item.get("evidence_reference") or "").upper() == "LIVE_SELFIE"
            or str(item.get("verification_method") or "").upper() == "FFT_SPECTRAL_ANALYSIS"
        )
        if is_bio_item:
            copy_item = dict(item)
            copy_item["reason"] = "Biometric consent withdrawn; biometric telemetry excluded from assessment."
            copy_item["evidence_reference"] = None
            copy_item["limitations"] = ["Biometric consent has been withdrawn for this case."]
            scrubbed_items.append(copy_item)
        else:
            scrubbed_items.append(item)
    sanitized["evidence_items"] = scrubbed_items

    cat_scores = dict(payload.get("category_scores") or {})
    if CAT_BIOMETRICS in cat_scores and isinstance(cat_scores[CAT_BIOMETRICS], dict):
        bio_cat = dict(cat_scores[CAT_BIOMETRICS])
        bio_cat["explanation"] = "Biometric consent withdrawn; biometric evidence excluded (0.0 points earned)."
        bio_cat["what_remains_unverified"] = "Consent withdrawn — biometric processing is disabled."
        cat_scores[CAT_BIOMETRICS] = bio_cat
    sanitized["category_scores"] = cat_scores
    return sanitized


def _sanitize_evidence_items(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Defensively strip any accidental secrets/paths/PII before persisting or returning."""
    safe_list: List[Dict[str, Any]] = []
    for item in items or []:
        if not isinstance(item, dict):
            continue
        clean = dict(item)
        if clean.get("reason") is not None:
            clean["reason"] = sanitize_audit_text(str(clean["reason"]), max_len=360) or ""
        if clean.get("evidence_reference") is not None:
            clean["evidence_reference"] = sanitize_audit_text(str(clean["evidence_reference"]), max_len=120)
        if isinstance(clean.get("limitations"), list):
            clean["limitations"] = [
                sanitize_audit_text(str(lim), max_len=240) or ""
                for lim in clean["limitations"]
                if lim
            ]
        safe_list.append(clean)
    return safe_list


def serialize_trust_assessment(
    row: TrustAssessment,
    *,
    consent_status: Optional[str] = None,
) -> Dict[str, Any]:
    data: Dict[str, Any] = {
        "id": row.id,
        "case_id": row.case_id,
        "document_id": row.document_id,
        "version_number": row.version_number,
        "trust_score": row.trust_score,
        "score_interpretation": row.score_interpretation,
        "evidence_completeness": float(row.evidence_completeness or 0.0),
        "verification_coverage": float(row.verification_coverage or 0.0),
        "confidence_indicator": row.confidence_indicator or "INSUFFICIENT",
        "authenticity_verified": bool(row.authenticity_verified),
        "category_scores": dict(row.category_scores or {}),
        "evidence_items": _sanitize_evidence_items(list(row.evidence_items or [])),
        "coverage_summary": dict(row.coverage_summary or {}),
        "limitations": [
            sanitize_audit_text(str(lim), max_len=300) or ""
            for lim in (row.limitations or [])
            if lim
        ],
        "policy_version": row.policy_version,
        "engine_version": row.engine_version,
        "source_screening_run_id": row.source_screening_run_id,
        "source_decision_id": row.source_decision_id,
        "previous_assessment_id": row.previous_assessment_id,
        "created_by": row.created_by,
        "assessment_timestamp": _as_utc(row.created_at),
    }
    return _scrub_biometric_if_withdrawn(data, consent_status)


def _fallback_failed_assessment(ts_iso: str, err_type: str) -> Dict[str, Any]:
    return {
        "trust_score": None,
        "score_interpretation": "INSUFFICIENT_EVIDENCE",
        "evidence_completeness": 0.0,
        "verification_coverage": 0.0,
        "confidence_indicator": "INSUFFICIENT",
        "authenticity_verified": False,
        "category_scores": {},
        "evidence_items": [],
        "coverage_summary": {
            "applicable_categories": [],
            "missing_categories": list(ALL_CATEGORIES),
            "total_evidence_items": 0,
            "applicable_count": 0,
            "verified_count": 0,
            "failed_count": 0,
            "inconclusive_count": 0,
            "not_available_count": 0,
            "not_applicable_count": 0,
            "verification_coverage": 0.0,
            "evidence_completeness": 0.0,
            "authoritative_failure_detected": False,
            "engine_error": err_type,
        },
        "limitations": [
            "Trust assessment engine encountered an unexpected error; score was withheld rather than fabricated.",
            "Phase B DecisionEngine remains authoritative for PASS / REVIEW / FAIL.",
        ],
        "policy_version": TRUST_POLICY_VERSION,
        "engine_version": TRUST_ENGINE_VERSION,
        "assessment_timestamp": ts_iso,
    }


class TrustAssessmentService:
    async def get_latest_assessment(self, db: AsyncSession, case_id: str) -> Optional[TrustAssessment]:
        res = await db.execute(
            select(TrustAssessment)
            .where(TrustAssessment.case_id == case_id)
            .order_by(desc(TrustAssessment.version_number))
            .limit(1)
        )
        return res.scalars().first()

    async def get_assessment_history(self, db: AsyncSession, case_id: str) -> List[TrustAssessment]:
        res = await db.execute(
            select(TrustAssessment)
            .where(TrustAssessment.case_id == case_id)
            .order_by(desc(TrustAssessment.version_number))
        )
        return list(res.scalars().all())

    async def _next_version_number(self, db: AsyncSession, case_id: str) -> int:
        max_ver = (
            await db.execute(
                select(func.coalesce(func.max(TrustAssessment.version_number), 0)).where(
                    TrustAssessment.case_id == case_id
                )
            )
        ).scalar_one()
        return int(max_ver or 0) + 1

    async def record_trust_assessment(
        self,
        db: AsyncSession,
        *,
        case: ScreeningCase,
        assessment_inputs: Dict[str, Any],
        document_id: Optional[str] = None,
        source_screening_run_id: Optional[str] = None,
        source_decision_id: Optional[str] = None,
        actor_id: Optional[str] = None,
        actor_name: Optional[str] = None,
        actor_role: Optional[str] = None,
        client_ip: Optional[str] = None,
    ) -> TrustAssessment:
        """Evaluates and appends an immutable TrustAssessment inside the caller's transaction."""
        now_dt = datetime.now(timezone.utc)
        engine_failed = False
        err_type = ""
        try:
            result = evidence_trust_engine.assess_case(
                assessment_timestamp=now_dt.isoformat(),
                **assessment_inputs,
            )
        except Exception as exc:
            engine_failed = True
            err_type = type(exc).__name__
            logger.exception("TrustAssessmentEngine failed for case %s (%s)", case.case_id, err_type)
            result = _fallback_failed_assessment(now_dt.isoformat(), err_type)

        prev = await self.get_latest_assessment(db, case.case_id)
        version_num = await self._next_version_number(db, case.case_id)

        safe_items = _sanitize_evidence_items(result.get("evidence_items") or [])
        safe_limitations = [
            sanitize_audit_text(str(lim), max_len=300) or ""
            for lim in (result.get("limitations") or [])
            if lim
        ]

        row = TrustAssessment(
            case_id=case.case_id,
            document_id=document_id,
            version_number=version_num,
            trust_score=result.get("trust_score"),
            score_interpretation=result.get("score_interpretation") or "INSUFFICIENT_EVIDENCE",
            evidence_completeness=float(result.get("evidence_completeness") or 0.0),
            verification_coverage=float(result.get("verification_coverage") or 0.0),
            confidence_indicator=result.get("confidence_indicator") or "INSUFFICIENT",
            authenticity_verified=bool(result.get("authenticity_verified", False)),
            category_scores=dict(result.get("category_scores") or {}),
            evidence_items=safe_items,
            coverage_summary=dict(result.get("coverage_summary") or {}),
            limitations=safe_limitations,
            policy_version=result.get("policy_version") or TRUST_POLICY_VERSION,
            engine_version=result.get("engine_version") or TRUST_ENGINE_VERSION,
            source_screening_run_id=source_screening_run_id,
            source_decision_id=source_decision_id,
            previous_assessment_id=prev.id if prev else None,
            created_by=actor_id,
            created_at=now_dt,
        )
        db.add(row)
        await db.flush()

        if engine_failed:
            action = "TRUST_ASSESSMENT_FAILED"
            status_str = "FAILURE"
            details = (
                f"Trust assessment v{version_num} failed safely ({err_type}) "
                f"policy={row.policy_version} score=WITHHELD"
            )
        else:
            action = "TRUST_ASSESSMENT_RECALCULATED" if prev is not None else "TRUST_ASSESSMENT_GENERATED"
            status_str = "SUCCESS"
            cov = row.coverage_summary or {}
            details = (
                f"Trust assessment v{version_num} score={row.trust_score} band={row.score_interpretation} "
                f"coverage={row.verification_coverage}% completeness={row.evidence_completeness}% "
                f"auth_verified={row.authenticity_verified} policy={row.policy_version} "
                f"engine={row.engine_version} verified={cov.get('verified_count', 0)} "
                f"failed={cov.get('failed_count', 0)} inconclusive={cov.get('inconclusive_count', 0)} "
                f"na={cov.get('not_available_count', 0)}"
            )

        await audit_service.log_event(
            db,
            action=action,
            user_id=actor_id,
            user_name=actor_name,
            user_role=actor_role,
            resource=case.case_id,
            status=status_str,
            ip_address=client_ip,
            details=details,
            commit=False,
        )
        return row


trust_assessment_service = TrustAssessmentService()

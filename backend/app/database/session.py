import json
import os
from datetime import datetime
from typing import Any, AsyncGenerator, Dict, List
from sqlalchemy import func, insert, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from app.core.config import settings
from app.database.base import Base

engine = create_async_engine(
    settings.DATABASE_URL,
    echo=False,
    future=True,
    connect_args={"check_same_thread": False, "timeout": 5.0}
    if "sqlite" in settings.DATABASE_URL
    else {},
)

AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autocommit=False,
    autoflush=False,
)

# Additive schema migrations for existing local SQLite or PostgreSQL databases
_COLUMN_MIGRATIONS = [
    ("users", "is_active", "BOOLEAN NOT NULL DEFAULT TRUE"),
    ("users", "token_version", "INTEGER NOT NULL DEFAULT 1"),
    ("users", "failed_login_attempts", "INTEGER NOT NULL DEFAULT 0"),
    ("users", "locked_until", "TIMESTAMP"),
    ("users", "must_change_password", "BOOLEAN NOT NULL DEFAULT FALSE"),
    ("users", "mfa_enabled", "BOOLEAN NOT NULL DEFAULT FALSE"),
    ("users", "totp_secret", "TEXT"),
    ("cases", "assigned_to", "VARCHAR(36)"),
    ("cases", "biometric_consent_granted", "BOOLEAN NOT NULL DEFAULT FALSE"),
    ("cases", "biometric_consent_at", "TIMESTAMP"),
    ("cases", "biometric_consent_status", "VARCHAR(30) NOT NULL DEFAULT 'NOT_REQUESTED'"),
    ("cases", "biometric_consent_version", "INTEGER NOT NULL DEFAULT 0"),
    ("cases", "biometric_consent_granted_by", "VARCHAR(36)"),
    ("cases", "biometric_consent_withdrawn_at", "TIMESTAMP"),
    ("cases", "biometric_consent_withdrawn_by", "VARCHAR(36)"),
    ("cases", "biometric_consent_withdrawal_reason", "VARCHAR(255)"),
    ("cases", "biometric_erasure_status", "VARCHAR(30) NOT NULL DEFAULT 'NONE'"),
    ("cases", "legal_hold", "BOOLEAN NOT NULL DEFAULT FALSE"),
    ("cases", "legal_hold_reason", "VARCHAR(255)"),
    ("cases", "legal_hold_by", "VARCHAR(36)"),
    ("cases", "legal_hold_at", "TIMESTAMP"),
    ("cases", "retention_expires_at", "TIMESTAMP"),
    ("cases", "is_deleted", "BOOLEAN NOT NULL DEFAULT FALSE"),
    ("cases", "deleted_at", "TIMESTAMP"),
    ("cases", "deleted_by", "VARCHAR(36)"),
    ("cases", "deletion_status", "VARCHAR(30)"),
    ("cases", "analysis_run_count", "INTEGER NOT NULL DEFAULT 0"),
    ("cases", "risk_downgrade_blocked", "BOOLEAN NOT NULL DEFAULT FALSE"),
    ("cases", "screening_stage", "VARCHAR(60)"),
    ("cases", "screening_stage_detail", "VARCHAR(255)"),
    ("cases", "screening_stage_updated_at", "TIMESTAMP"),
    ("case_analysis_runs", "evidence_fingerprint_version", "INTEGER NOT NULL DEFAULT 1"),
    ("case_analysis_runs", "evidence_manifest_json", "JSON"),
    ("case_analysis_runs", "biometric_manifest_minimized", "BOOLEAN NOT NULL DEFAULT FALSE"),
    ("case_analysis_runs", "effective_risk_level", "VARCHAR(40)"),
    ("case_analysis_runs", "effective_trust_score", "FLOAT"),
    ("documents", "encryption_key_id", "VARCHAR(32) DEFAULT 'k1'"),
    ("documents", "expires_at", "TIMESTAMP"),
    ("documents", "legal_hold", "BOOLEAN NOT NULL DEFAULT FALSE"),
    ("documents", "legal_hold_reason", "VARCHAR(255)"),
    ("documents", "legal_hold_by", "VARCHAR(36)"),
    ("documents", "legal_hold_at", "TIMESTAMP"),
    ("documents", "is_deleted", "BOOLEAN NOT NULL DEFAULT FALSE"),
    ("documents", "deleted_at", "TIMESTAMP"),
    ("documents", "deleted_by", "VARCHAR(36)"),
    ("documents", "deletion_reason", "VARCHAR(255)"),
    ("report_artifacts", "expires_at", "TIMESTAMP"),
    ("report_artifacts", "is_deleted", "BOOLEAN NOT NULL DEFAULT FALSE"),
    ("report_artifacts", "deleted_at", "TIMESTAMP"),
    ("report_artifacts", "deleted_by", "VARCHAR(36)"),
    ("report_artifacts", "deletion_reason", "VARCHAR(255)"),
    ("system_settings", "evidence_retention_days", "INTEGER NOT NULL DEFAULT 90"),
    ("system_settings", "report_retention_days", "INTEGER NOT NULL DEFAULT 30"),
    ("system_settings", "auto_purge_enabled", "BOOLEAN NOT NULL DEFAULT TRUE"),
    ("audit_logs", "sequence_num", "INTEGER"),
    ("audit_logs", "prev_hash", "VARCHAR(64)"),
    ("audit_logs", "entry_hash", "VARCHAR(64)"),
    ("audit_logs", "canonical_version", "INTEGER"),
    ("audit_legacy_anchors", "attribution_snapshot_fingerprint_sha256", "VARCHAR(64)"),
    ("blockchain_records", "block_index", "INTEGER"),
    ("blockchain_records", "prev_hash", "VARCHAR(64)"),
    ("blockchain_records", "record_hash", "VARCHAR(64)"),
    ("case_decisions", "evidence_refs", "JSON"),
    ("case_decisions", "human_generated", "BOOLEAN NOT NULL DEFAULT FALSE"),
    ("case_decisions", "is_cryptographic_verification", "BOOLEAN NOT NULL DEFAULT FALSE"),
    ("case_decisions", "requires_second_review", "BOOLEAN NOT NULL DEFAULT FALSE"),
    ("case_decisions", "approval_status", "VARCHAR(30) NOT NULL DEFAULT 'NOT_REQUIRED'"),
    ("case_decisions", "second_reviewer_id", "VARCHAR(36)"),
    ("case_decisions", "second_reviewer_name", "VARCHAR(120)"),
    ("case_decisions", "second_reviewer_role", "VARCHAR(40)"),
]


_TEXT_COLUMN_TYPE_UPGRADES = [
    ("cases", "title"),
    ("case_analyses", "face_analysis"),
    ("case_analyses", "qr_mrz_analysis"),
]


def _erasure_state_after(erasure_before: str, is_legal_hold: bool) -> str:
    """Return the truthful erasure state to store after a fail-closed consent repair.

    A legal hold wins. A verified ERASED result is never downgraded. A PARTIAL_FAILURE
    retry marker is kept. Everything else is queued as PENDING, never ERASED.
    """
    from app.models.consent import BiometricErasureStatus

    if is_legal_hold:
        return BiometricErasureStatus.SUSPENDED_LEGAL_HOLD.value
    if erasure_before == BiometricErasureStatus.ERASED.value:
        return BiometricErasureStatus.ERASED.value
    if erasure_before == BiometricErasureStatus.PARTIAL_FAILURE.value:
        return BiometricErasureStatus.PARTIAL_FAILURE.value
    return BiometricErasureStatus.PENDING.value


async def _audit_consent_state_repairs(conn, repairs: List[Dict[str, Any]]) -> None:
    """Write system audit entries for startup consent repairs inside the caller's transaction.

    Covers both fail-closed startup repairs: WITHDRAWN rows with a stale granted flag
    and GRANTED rows with a false granted flag. The actor is the system, not a human.
    No withdrawal reason and no consent event are invented, because this is a data
    repair and not a user withdrawal action.
    """
    if not repairs:
        return

    from sqlalchemy.ext.asyncio import AsyncSession

    from app.services.security.audit_service import audit_service

    # "rollback_only": the session must not commit or roll back the caller's transaction.
    async with AsyncSession(bind=conn, join_transaction_mode="rollback_only") as audit_db:
        for rep in repairs:
            await audit_service.log_event(
                audit_db,
                action="BIOMETRIC_CONSENT_STATE_REPAIRED",
                user_id=None,
                user_name="SYSTEM",
                user_role="SYSTEM",
                resource=rep["case_id"],
                status="SUCCESS",
                details=(
                    "System startup repair of inconsistent biometric consent data: "
                    f"trigger={rep['trigger']}, "
                    f"status_before={rep['status_before']}, granted_before={rep['granted_before']}, "
                    f"version_before={rep['version_before']}, erasure_before={rep['erasure_before']}, "
                    f"legal_hold={rep['legal_hold']}; "
                    f"repaired_to={rep['status_after']}, granted_after=false, "
                    f"version_after={rep['version_after']}, erasure_after={rep['erasure_after']}. "
                    "No human actor, withdrawal reason, or consent withdrawal event was recorded."
                ),
                commit=False,
            )


async def _ensure_audit_chain_head(conn) -> None:
    """Seed or verify the audit-chain head without rewriting existing audit rows."""
    from sqlalchemy.ext.asyncio import AsyncSession

    from app.services.security.audit_service import audit_service

    async with AsyncSession(bind=conn, join_transaction_mode="rollback_only") as audit_db:
        await audit_service.ensure_chain_head(audit_db)


async def _migrate_legacy_audit_history(target_engine=None) -> None:
    """Anchor the approved legacy snapshot under a database-level migration lock."""
    from sqlalchemy.ext.asyncio import AsyncSession

    from app.services.security.audit_service import audit_service

    target_engine = target_engine or engine
    dialect_name = target_engine.dialect.name

    async def migrate(conn) -> None:
        async with AsyncSession(
            bind=conn,
            join_transaction_mode="rollback_only",
        ) as migration_db:
            await audit_service.anchor_legacy_history(migration_db)

    if dialect_name == "sqlite":
        async with target_engine.connect() as conn:
            await conn.exec_driver_sql("BEGIN IMMEDIATE")
            try:
                await migrate(conn)
                await conn.commit()
            except BaseException:
                await conn.rollback()
                raise
        return

    if dialect_name == "postgresql":
        async with target_engine.begin() as conn:
            await conn.execute(
                text("SELECT pg_advisory_xact_lock(:namespace, :migration_key)"),
                {"namespace": 1397040724, "migration_key": 1096041801},
            )
            await migrate(conn)
        return

    raise RuntimeError(
        f"Legacy audit migration is unsupported for database dialect {dialect_name!r}."
    )


async def _backfill_analysis_runs(conn) -> int:
    """Create one LEGACY run per existing case analysis without recomputing scores.

    Additive and idempotent: a case that already has any analysis run is skipped.
    The evidence snapshot uses only active non-biometric documents. Historical
    scores are copied exactly as stored and are never recomputed.
    """
    from app.models.analysis import CaseAnalysis
    from app.models.analysis_run import CaseAnalysisRun
    from app.models.case import ScreeningCase
    from app.models.document import Document
    from app.services.security.analysis_history_service import (
        apply_effective_risk,
        build_evidence_fingerprint,
        strongest_assessment,
    )

    existing_case_ids = {
        str(row[0])
        for row in (await conn.execute(text("SELECT DISTINCT case_id FROM case_analysis_runs"))).fetchall()
    }
    rows = (
        await conn.execute(
            text(
                "SELECT ca.case_id, ca.trust_score, ca.final_risk_level, ca.risk_breakdown, ca.created_at, "
                "c.trust_score, c.final_risk_level, c.biometric_consent_status, "
                "c.biometric_consent_granted, c.biometric_consent_version "
                "FROM case_analyses ca JOIN cases c ON c.case_id = ca.case_id"
            )
        )
    ).fetchall()

    inserted = 0
    for row in rows:
        case_id = str(row[0])
        if case_id in existing_case_ids:
            continue

        doc_rows = (
            await conn.execute(
                select(Document.document_id, Document.sha256_hash, Document.doc_type)
                .where(
                    Document.case_id == case_id,
                    Document.is_deleted.is_(False),
                    func.upper(func.trim(Document.doc_type)) != "LIVE_SELFIE",
                )
                .order_by(Document.document_id)
            )
        ).fetchall()
        biometric_history = (
            bool(row[8])
            or int(row[9] or 0) > 0
            or str(row[7] or "").upper() in ("GRANTED", "WITHDRAWN")
        )
        fingerprint, manifest, doc_ids, evidence_count = build_evidence_fingerprint(
            [
                {
                    "document_id": d[0],
                    "sha256_hash": d[1],
                    "doc_type": d[2],
                    "is_deleted": False,
                }
                for d in doc_rows
            ],
            biometric_document_ids=[d[0] for d in doc_rows] if biometric_history else (),
        )

        raw_breakdown = row[3]
        if isinstance(raw_breakdown, str):
            try:
                breakdown = json.loads(raw_breakdown) if raw_breakdown else {}
            except (TypeError, ValueError):
                breakdown = {}
        elif isinstance(raw_breakdown, dict):
            breakdown = raw_breakdown
        else:
            breakdown = {}
        if not isinstance(breakdown, dict):
            breakdown = {}

        stored_risk = str(row[2] or "INCONCLUSIVE")
        effective_risk, effective_score = strongest_assessment(
            [
                (stored_risk, row[1]),
                (row[6] or "INCONCLUSIVE", row[5]),
            ]
        )
        effective_breakdown = apply_effective_risk(
            breakdown,
            candidate_risk_level=stored_risk,
            candidate_trust_score=row[1],
            effective_risk_level=effective_risk or "INCONCLUSIVE",
            effective_trust_score=effective_score,
        )
        created_at = row[4]
        if isinstance(created_at, str):
            created_at = datetime.fromisoformat(created_at.replace("Z", "+00:00"))
        await conn.execute(
            insert(CaseAnalysisRun).values(
                case_id=case_id,
                run_number=1,
                trigger="LEGACY",
                created_at=created_at,
                created_by=None,
                evidence_fingerprint=fingerprint,
                evidence_fingerprint_version=1,
                evidence_manifest_json=manifest,
                biometric_manifest_minimized=True,
                evidence_count=evidence_count,
                document_ids_json=doc_ids,
                consent_version=0,
                risk_level=stored_risk,
                trust_score=row[1],
                effective_risk_level=effective_risk or "INCONCLUSIVE",
                effective_trust_score=effective_score,
                assurance_level=breakdown.get("authenticity_assurance_level"),
                sufficiency_state=breakdown.get("evidence_sufficiency_state"),
                summary=None,
                supersedes_run_id=None,
                downgrade_blocked=False,
                blocked_reason=None,
                contains_biometric_reference=False,
                biometric_scrub_state="NONE",
            )
        )
        await conn.execute(
            text(
                "UPDATE cases SET final_risk_level = :risk_level, trust_score = :trust_score, "
                "analysis_run_count = 1, risk_downgrade_blocked = FALSE WHERE case_id = :case_id"
            ),
            {"case_id": case_id, "risk_level": effective_risk, "trust_score": effective_score},
        )
        await conn.execute(
            update(CaseAnalysis)
            .where(CaseAnalysis.case_id == case_id)
            .values(
                risk_breakdown=effective_breakdown,
                final_risk_level=effective_risk,
                trust_score=effective_score,
            )
        )
        existing_case_ids.add(case_id)
        inserted += 1

    return inserted


def _decode_json_list(value: Any) -> List[Any]:
    if isinstance(value, list):
        return value
    if isinstance(value, str):
        try:
            decoded = json.loads(value)
        except (TypeError, ValueError):
            return []
        return decoded if isinstance(decoded, list) else []
    return []


async def _sanitize_existing_analysis_runs(conn) -> None:
    """Remove biometric identities from legacy manifests and backfill effective fields."""
    from app.models.analysis_run import CaseAnalysisRun
    from app.models.analysis import CaseAnalysis
    from app.models.case import ScreeningCase
    from app.models.document import Document
    from app.services.security.analysis_history_service import (
        apply_effective_risk,
        build_evidence_fingerprint,
        strongest_assessment,
    )

    runs = (
        await conn.execute(
            select(
                CaseAnalysisRun.id,
                CaseAnalysisRun.case_id,
                CaseAnalysisRun.run_number,
                CaseAnalysisRun.document_ids_json,
                CaseAnalysisRun.evidence_manifest_json,
                CaseAnalysisRun.risk_level,
                CaseAnalysisRun.trust_score,
                CaseAnalysisRun.effective_risk_level,
                CaseAnalysisRun.effective_trust_score,
                CaseAnalysisRun.biometric_manifest_minimized,
                CaseAnalysisRun.consent_version,
                CaseAnalysisRun.contains_biometric_reference,
            )
        )
    ).all()
    grouped: Dict[str, List[Any]] = {}
    for run in runs:
        grouped.setdefault(str(run.case_id), []).append(run)

    for case_id, case_runs in grouped.items():
        case_values = (
            await conn.execute(
                select(
                    ScreeningCase.final_risk_level,
                    ScreeningCase.trust_score,
                    ScreeningCase.biometric_consent_status,
                    ScreeningCase.biometric_consent_granted,
                    ScreeningCase.biometric_consent_version,
                ).where(ScreeningCase.case_id == case_id)
            )
        ).first()
        case_has_biometric_history = bool(
            case_values
            and (
                bool(case_values[3])
                or int(case_values[4] or 0) > 0
                or str(case_values[2] or "").upper() in ("GRANTED", "WITHDRAWN")
            )
        )
        case_assessments = []
        for run in case_runs:
            if bool(run.biometric_manifest_minimized):
                evidence_docs = [
                    {
                        "document_id": item.get("document_id"),
                        "sha256_hash": item.get("sha256_hash"),
                        "doc_type": "SUPPORTING_DOCUMENT",
                        "is_deleted": False,
                    }
                    for item in _decode_json_list(run.evidence_manifest_json)
                    if isinstance(item, dict)
                ]
                biometric_ids = ()
            else:
                legacy_ids = [str(item) for item in _decode_json_list(run.document_ids_json) if item]
                doc_rows = []
                if legacy_ids:
                    doc_rows = (
                        await conn.execute(
                            select(Document.document_id, Document.sha256_hash, Document.doc_type)
                            .where(
                                Document.case_id == case_id,
                                Document.document_id.in_(legacy_ids),
                                func.upper(func.trim(Document.doc_type)) != "LIVE_SELFIE",
                            )
                        )
                    ).all()
                evidence_docs = [
                    {
                        "document_id": doc.document_id,
                        "sha256_hash": doc.sha256_hash,
                        "doc_type": doc.doc_type,
                        "is_deleted": False,
                    }
                    for doc in doc_rows
                ]
                biometric_ids = (
                    legacy_ids
                    if case_has_biometric_history
                    or int(run.consent_version or 0) > 0
                    or bool(run.contains_biometric_reference)
                    else ()
                )

            fingerprint, manifest, doc_ids, evidence_count = build_evidence_fingerprint(
                evidence_docs,
                biometric_document_ids=biometric_ids,
            )
            effective_risk, effective_score = strongest_assessment(
                [
                    (
                        run.effective_risk_level or run.risk_level or "INCONCLUSIVE",
                        run.effective_trust_score
                        if run.effective_trust_score is not None
                        else run.trust_score,
                    ),
                    (run.risk_level, run.trust_score),
                ]
            )
            await conn.execute(
                update(CaseAnalysisRun)
                .where(CaseAnalysisRun.id == run.id)
                .values(
                    evidence_fingerprint=fingerprint,
                    evidence_fingerprint_version=1,
                    evidence_manifest_json=manifest,
                    biometric_manifest_minimized=True,
                    evidence_count=evidence_count,
                    document_ids_json=doc_ids,
                    effective_risk_level=effective_risk,
                    effective_trust_score=effective_score,
                )
            )
            case_assessments.extend(
                (
                    (run.risk_level, run.trust_score),
                    (effective_risk, effective_score),
                )
            )

        latest = max(case_runs, key=lambda item: int(item.run_number))
        if case_values:
            case_assessments.append((case_values[0], case_values[1]))
        effective_risk, effective_score = strongest_assessment(case_assessments)
        if effective_risk is not None:
            await conn.execute(
                update(CaseAnalysisRun)
                .where(CaseAnalysisRun.id == latest.id)
                .values(
                    effective_risk_level=effective_risk,
                    effective_trust_score=effective_score,
                )
            )
            await conn.execute(
                update(ScreeningCase)
                .where(ScreeningCase.case_id == case_id)
                .values(
                    final_risk_level=effective_risk,
                    trust_score=effective_score,
                    analysis_run_count=len(case_runs),
                )
            )

            analysis_values = (
                await conn.execute(
                    select(
                        CaseAnalysis.risk_breakdown,
                        CaseAnalysis.final_risk_level,
                        CaseAnalysis.trust_score,
                    ).where(CaseAnalysis.case_id == case_id)
                )
            ).first()
            if analysis_values:
                raw_breakdown = analysis_values[0]
                if isinstance(raw_breakdown, str):
                    try:
                        breakdown = json.loads(raw_breakdown) if raw_breakdown else {}
                    except (TypeError, ValueError):
                        breakdown = {}
                elif isinstance(raw_breakdown, dict):
                    breakdown = raw_breakdown
                else:
                    breakdown = {}
                candidate = breakdown.get("candidate_assessment")
                if isinstance(candidate, dict):
                    candidate_risk = candidate.get("risk_level") or analysis_values[1] or effective_risk
                    candidate_score = candidate.get("trust_score")
                else:
                    candidate_risk = analysis_values[1] or effective_risk
                    candidate_score = analysis_values[2]
                candidate_risk, candidate_score = strongest_assessment(
                    [(candidate_risk, candidate_score)]
                )
                effective_breakdown = apply_effective_risk(
                    breakdown,
                    candidate_risk_level=candidate_risk,
                    candidate_trust_score=candidate_score,
                    effective_risk_level=effective_risk,
                    effective_trust_score=effective_score,
                )
                await conn.execute(
                    update(CaseAnalysis)
                    .where(CaseAnalysis.case_id == case_id)
                    .values(
                        risk_breakdown=effective_breakdown,
                        final_risk_level=effective_risk,
                        trust_score=effective_score,
                    )
                )


async def _ensure_schema_columns(
    conn,
    *,
    schema_only: bool = False,
    apply_schema: bool = True,
) -> List[Dict[str, Any]]:
    is_sqlite = conn.dialect.name == "sqlite"
    if apply_schema:
        for table_name, col_name, col_type in _COLUMN_MIGRATIONS:
            if is_sqlite:
                res = await conn.execute(text(f"PRAGMA table_info({table_name})"))
                existing = {row[1] for row in res.fetchall()}
                if col_name not in existing:
                    await conn.execute(
                        text(f"ALTER TABLE {table_name} ADD COLUMN {col_name} {col_type}")
                    )
            else:
                pg_type = col_type.replace("TIMESTAMP", "TIMESTAMPTZ")
                await conn.execute(
                    text(
                        f"ALTER TABLE {table_name} ADD COLUMN IF NOT EXISTS "
                        f"{col_name} {pg_type}"
                    )
                )

        await conn.execute(
            text(
                "CREATE INDEX IF NOT EXISTS ix_cases_biometric_consent_status "
                "ON cases (biometric_consent_status)"
            )
        )
    if schema_only:
        return []

    from app.models.consent import BiometricErasureStatus

    await _ensure_audit_chain_head(conn)

    # STATEMENT ORDER IS A SECURITY CONTROL. Keep this order:
    #   1. repair contradictory WITHDRAWN rows (clear a stale granted=TRUE flag),
    #   2. repair GRANTED rows whose flag is FALSE (fail closed to WITHDRAWN),
    #   3. normalise legacy rows with granted=TRUE to GRANTED.
    # Statement 3 must NEVER run before statement 1. A WITHDRAWN row with a stale
    # granted=TRUE flag and version 0 would otherwise be re-granted, which would
    # restore biometric consent that the user already removed.

    # 1. Fail-closed guard first: a WITHDRAWN status must never retain biometric_consent_granted=TRUE.
    #    Read the original values first so the repair can be audited, and store a truthful
    #    erasure lifecycle state so the retention sweep can process the case.
    withdrawn_rows = (
        await conn.execute(
            text(
                "SELECT case_id, biometric_consent_status, biometric_consent_granted, "
                "biometric_consent_version, biometric_erasure_status, legal_hold "
                "FROM cases "
                "WHERE biometric_consent_status = 'WITHDRAWN' "
                "AND (biometric_consent_granted IS TRUE OR biometric_consent_version < 1)"
            )
        )
    ).mappings().all()

    repaired_withdrawn_drifts: List[Dict[str, Any]] = []
    for row in withdrawn_rows:
        erasure_before = str(row["biometric_erasure_status"] or BiometricErasureStatus.NONE.value)
        is_legal_hold = bool(row["legal_hold"])
        erasure_after = _erasure_state_after(erasure_before, is_legal_hold)

        version_before = int(row["biometric_consent_version"] or 0)
        version_after = max(1, version_before)
        upd = await conn.execute(
            text(
                "UPDATE cases "
                "SET biometric_consent_granted = FALSE, "
                "biometric_consent_version = :version_after, "
                "biometric_erasure_status = :erasure_after "
                "WHERE case_id = :case_id "
                "AND biometric_consent_status = 'WITHDRAWN' "
                "AND (biometric_consent_granted IS TRUE OR biometric_consent_version < 1)"
            ),
            {
                "version_after": version_after,
                "erasure_after": erasure_after,
                "case_id": row["case_id"],
            },
        )
        if (upd.rowcount or 0) == 1:
            # Only the granted flag, version and erasure state are repaired. Withdrawal
            # timestamps, actor and reason stay untouched because this was not a user action.
            repaired_withdrawn_drifts.append(
                {
                    "case_id": str(row["case_id"]),
                    "trigger": "WITHDRAWN_STALE_GRANT_OR_VERSION"
                    if bool(row["biometric_consent_granted"])
                    else "WITHDRAWN_VERSION_NORMALISED",
                    "status_before": str(row["biometric_consent_status"]),
                    "granted_before": bool(row["biometric_consent_granted"]),
                    "version_before": version_before,
                    "erasure_before": erasure_before,
                    "status_after": "WITHDRAWN",
                    "version_after": version_after,
                    "erasure_after": erasure_after,
                    "legal_hold": is_legal_hold,
                }
            )

    # 2. Fail-closed guard for direct SQL revocations that flipped biometric_consent_granted=FALSE
    #    on GRANTED rows. Read the original values first so the repair can be audited.
    drift_rows = (
        await conn.execute(
            text(
                "SELECT case_id, biometric_consent_status, biometric_consent_granted, "
                "biometric_consent_version, biometric_erasure_status, legal_hold "
                "FROM cases "
                "WHERE biometric_consent_granted IS FALSE AND biometric_consent_status = 'GRANTED'"
            )
        )
    ).mappings().all()

    repaired_consent_drifts: List[Dict[str, Any]] = []
    for row in drift_rows:
        erasure_before = str(row["biometric_erasure_status"] or BiometricErasureStatus.NONE.value)
        is_legal_hold = bool(row["legal_hold"])
        erasure_after = _erasure_state_after(erasure_before, is_legal_hold)

        version_before = int(row["biometric_consent_version"] or 0)
        version_after = max(1, version_before)
        upd = await conn.execute(
            text(
                "UPDATE cases "
                "SET biometric_consent_status = 'WITHDRAWN', "
                "biometric_consent_version = :version_after, "
                "biometric_erasure_status = :erasure_after "
                "WHERE case_id = :case_id "
                "AND biometric_consent_granted IS FALSE "
                "AND biometric_consent_status = 'GRANTED'"
            ),
            {
                "version_after": version_after,
                "erasure_after": erasure_after,
                "case_id": row["case_id"],
            },
        )
        if (upd.rowcount or 0) == 1:
            # Only the consent status, version and erasure state are repaired. Withdrawal
            # timestamps, actor and reason stay untouched because this was not a user action.
            repaired_consent_drifts.append(
                {
                    "case_id": str(row["case_id"]),
                    "trigger": "GRANTED_FALSE_FLAG",
                    "status_before": str(row["biometric_consent_status"]),
                    "granted_before": bool(row["biometric_consent_granted"]),
                    "version_before": version_before,
                    "erasure_before": erasure_before,
                    "status_after": "WITHDRAWN",
                    "version_after": version_after,
                    "erasure_after": erasure_after,
                    "legal_hold": is_legal_hold,
                }
            )

    # 3. Preserve existing granted consent records cleanly without overwriting timestamps or creating fake events.
    #    Runs AFTER statement 1 so a stale granted=TRUE flag on a WITHDRAWN row cannot re-grant consent.
    await conn.execute(
        text(
            "UPDATE cases "
            "SET biometric_consent_status = 'GRANTED', "
            "biometric_consent_version = CASE WHEN biometric_consent_version < 1 THEN 1 ELSE biometric_consent_version END "
            "WHERE biometric_consent_granted IS TRUE "
            "AND (biometric_consent_status = 'NOT_REQUESTED' OR biometric_consent_version < 1)"
        )
    )

    # Audit both repairs in the same transaction, so each repair and its audit entry commit together.
    await _audit_consent_state_repairs(conn, repaired_withdrawn_drifts + repaired_consent_drifts)

    # Remove legacy selfie identities before startup backfills or new runs use manifests.
    await _sanitize_existing_analysis_runs(conn)

    # D2 additive backfill: one LEGACY run per pre-existing analysis. Scores are copied, never recomputed.
    await _backfill_analysis_runs(conn)

    # Phase B.1 upgrade: ensure existing case_decisions CHECK constraint permits HUMAN_ADJUDICATION.
    if is_sqlite:
        tbl_sql = (
            await conn.execute(
                text("SELECT sql FROM sqlite_master WHERE type='table' AND name='case_decisions'")
            )
        ).scalar()
        if tbl_sql and "HUMAN_ADJUDICATION" not in str(tbl_sql):
            existing_cols = [
                r[1] for r in (await conn.execute(text("PRAGMA table_info(case_decisions)"))).all()
            ]
            new_table = Base.metadata.tables["case_decisions"]
            target_cols = [c.name for c in new_table.columns if c.name in existing_cols]
            cols_csv = ", ".join(target_cols)
            await conn.execute(text("DROP TABLE IF EXISTS case_decisions_b1_new"))
            await conn.execute(
                text(
                    "CREATE TABLE case_decisions_b1_new ("
                    "id VARCHAR(36) NOT NULL, "
                    "case_id VARCHAR(50) NOT NULL, "
                    "version_number INTEGER NOT NULL, "
                    "decision_type VARCHAR(30) NOT NULL, "
                    "decision VARCHAR(10) NOT NULL, "
                    "previous_decision VARCHAR(10), "
                    "decision_code VARCHAR(80) NOT NULL, "
                    "decision_reason TEXT NOT NULL, "
                    "confidence_level VARCHAR(30) NOT NULL, "
                    "policy_version VARCHAR(40) NOT NULL, "
                    "evidence_summary JSON, "
                    "positive_evidence JSON, "
                    "negative_evidence JSON, "
                    "missing_evidence JSON, "
                    "conflicting_evidence JSON, "
                    "mandatory_review_reasons JSON, "
                    "rule_results JSON, "
                    "evidence_items JSON, "
                    "evidence_refs JSON, "
                    "analysis_run_id VARCHAR(36), "
                    "trust_score_snapshot FLOAT, "
                    "risk_level_snapshot VARCHAR(40), "
                    "human_generated BOOLEAN DEFAULT 0 NOT NULL, "
                    "is_cryptographic_verification BOOLEAN DEFAULT 0 NOT NULL, "
                    "requires_second_review BOOLEAN DEFAULT 0 NOT NULL, "
                    "approval_status VARCHAR(30) DEFAULT 'NOT_REQUIRED' NOT NULL, "
                    "decided_by VARCHAR(36), "
                    "decided_by_name VARCHAR(120), "
                    "decided_by_role VARCHAR(40), "
                    "second_reviewer_id VARCHAR(36), "
                    "second_reviewer_name VARCHAR(120), "
                    "second_reviewer_role VARCHAR(40), "
                    "review_comment TEXT, "
                    "override_reason TEXT, "
                    "supersedes_decision_id VARCHAR(36), "
                    "created_at DATETIME NOT NULL, "
                    "PRIMARY KEY (id), "
                    "CONSTRAINT ck_case_decisions_outcome CHECK (decision IN ('PASS', 'REVIEW', 'FAIL')), "
                    "CONSTRAINT ck_case_decisions_type CHECK (decision_type IN ('AUTOMATED', 'HUMAN_REVIEW', 'HUMAN_ADJUDICATION', 'HUMAN_OVERRIDE')), "
                    "CONSTRAINT ck_case_decisions_version_pos CHECK (version_number >= 1), "
                    "CONSTRAINT uq_case_decisions_case_version UNIQUE (case_id, version_number), "
                    "FOREIGN KEY(case_id) REFERENCES cases (case_id) ON DELETE CASCADE, "
                    "FOREIGN KEY(decided_by) REFERENCES users (id) ON DELETE SET NULL, "
                    "FOREIGN KEY(second_reviewer_id) REFERENCES users (id) ON DELETE SET NULL"
                    ")"
                )
            )
            await conn.execute(
                text(
                    f"INSERT INTO case_decisions_b1_new ({cols_csv}) "
                    f"SELECT {cols_csv} FROM case_decisions"
                )
            )
            await conn.execute(text("DROP TABLE case_decisions"))
            await conn.execute(text("ALTER TABLE case_decisions_b1_new RENAME TO case_decisions"))
            await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_case_decisions_case_id ON case_decisions (case_id)"))
            await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_case_decisions_version_number ON case_decisions (version_number)"))
            await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_case_decisions_decision ON case_decisions (decision)"))
            await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_case_decisions_policy_version ON case_decisions (policy_version)"))
            await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_case_decisions_created_at ON case_decisions (created_at)"))
    else:
        await conn.execute(text("ALTER TABLE case_decisions DROP CONSTRAINT IF EXISTS ck_case_decisions_type"))
        await conn.execute(
            text(
                "ALTER TABLE case_decisions ADD CONSTRAINT ck_case_decisions_type "
                "CHECK (decision_type IN ('AUTOMATED', 'HUMAN_REVIEW', 'HUMAN_ADJUDICATION', 'HUMAN_OVERRIDE'))"
            )
        )

    if not is_sqlite:
        for table_name, col_name in _TEXT_COLUMN_TYPE_UPGRADES:
            type_res = await conn.execute(
                text(
                    "SELECT data_type FROM information_schema.columns "
                    "WHERE table_schema = current_schema() AND table_name = :t AND column_name = :c"
                ),
                {"t": table_name, "c": col_name},
            )
            dtype = (type_res.scalar() or "").lower()
            if dtype and dtype != "text":
                await conn.execute(
                    text(f"ALTER TABLE {table_name} ALTER COLUMN {col_name} TYPE TEXT USING {col_name}::text")
                )

    return repaired_withdrawn_drifts + repaired_consent_drifts


async def init_db() -> None:
    """Create tables, apply additive column checks, and initialize storage directories."""
    import app.models  # noqa: F401 - register all ORM tables

    os.makedirs(settings.STORAGE_DIR, exist_ok=True)
    os.makedirs(settings.DERIVED_DIR, exist_ok=True)
    os.makedirs(settings.REPORTS_DIR, exist_ok=True)

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        await _ensure_schema_columns(conn, schema_only=True)

    await _migrate_legacy_audit_history()

    async with engine.begin() as conn:
        await _ensure_schema_columns(conn, apply_schema=False)
        from app.database.immutability import install_append_only_triggers

        await install_append_only_triggers(conn)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()

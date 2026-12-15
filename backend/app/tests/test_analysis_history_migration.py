from datetime import datetime, timezone

import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401
from app.database.base import Base
from app.database.session import (
    _backfill_analysis_runs,
    _ensure_schema_columns,
    _sanitize_existing_analysis_runs,
)
from app.models.analysis import CaseAnalysis
from app.models.analysis_run import CaseAnalysisRun
from app.models.case import ScreeningCase
from app.models.document import Document
from app.models.user import User


async def _make_engine():
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        echo=False,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    return engine


async def _seed_case(session: AsyncSession, case_id: str, user_id: str, with_existing_run: bool):
    session.add(
        ScreeningCase(
            case_id=case_id,
            created_by=user_id,
            status="COMPLETED",
            final_risk_level="HIGH_FRAUD_RISK",
            trust_score=21.5,
        )
    )
    await session.flush()

    active_id = f"{case_id}-active"
    deleted_id = f"{case_id}-deleted"
    selfie_id = f"{case_id}-selfie"
    passport_id = f"{case_id}-passport"
    for document_id, doc_type, is_deleted, digest in (
        (active_id, "SUPPORTING_DOCUMENT", False, "a" * 64),
        (deleted_id, "SUPPORTING_DOCUMENT", True, "b" * 64),
        (selfie_id, "LIVE_SELFIE", False, "c" * 64),
        (passport_id, "PASSPORT", False, "d" * 64),
    ):
        session.add(
            Document(
                document_id=document_id,
                case_id=case_id,
                original_filename=f"{document_id}.png",
                storage_path="",
                mime_type="image/png",
                file_size=10,
                sha256_hash=digest,
                doc_type=doc_type,
                is_deleted=is_deleted,
            )
        )

    session.add(
        CaseAnalysis(
            case_id=case_id,
            risk_breakdown={
                "risk_level": "HIGH_FRAUD_RISK",
                "final_trust_score": 21.5,
                "authenticity_assurance_level": "UNVERIFIED_INSUFFICIENT",
                "evidence_sufficiency_state": "INSUFFICIENT_USABLE_EVIDENCE",
            },
            trust_score=21.5,
            final_risk_level="HIGH_FRAUD_RISK",
        )
    )
    if with_existing_run:
        session.add(
            CaseAnalysisRun(
                case_id=case_id,
                run_number=1,
                trigger="REPROCESS",
                risk_level="HIGH_FRAUD_RISK",
                trust_score=21.5,
                document_ids_json=[active_id, deleted_id, selfie_id, passport_id],
                evidence_fingerprint="legacy-fingerprint-including-selfie",
                contains_biometric_reference=False,
            )
        )
    await session.commit()


@pytest.mark.asyncio
async def test_backfill_is_active_non_biometric_only_and_idempotent():
    engine = await _make_engine()
    session_factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    user_id = "migration-test-user"
    try:
        async with session_factory() as session:
            session.add(
                User(
                    id=user_id,
                    name="Migration Test",
                    email="migration-test@example.com",
                    password_hash="test-hash",
                )
            )
            await session.commit()
            await _seed_case(session, "CAS-MIGRATION-LEGACY", user_id, with_existing_run=False)
            await _seed_case(session, "CAS-MIGRATION-EXISTING", user_id, with_existing_run=True)

        async with engine.begin() as conn:
            await _sanitize_existing_analysis_runs(conn)
            inserted_first = await _backfill_analysis_runs(conn)
        assert inserted_first == 1

        async with engine.begin() as conn:
            await _sanitize_existing_analysis_runs(conn)
            inserted_second = await _backfill_analysis_runs(conn)
        assert inserted_second == 0

        async with session_factory() as session:
            legacy = (
                await session.execute(
                    select(CaseAnalysisRun).where(CaseAnalysisRun.case_id == "CAS-MIGRATION-LEGACY")
                )
            ).scalars().one()
            existing = (
                await session.execute(
                    select(CaseAnalysisRun).where(CaseAnalysisRun.case_id == "CAS-MIGRATION-EXISTING")
                )
            ).scalars().one()

            assert legacy.trigger == "LEGACY"
            assert legacy.risk_level == "HIGH_FRAUD_RISK"
            assert legacy.trust_score == 21.5
            assert legacy.effective_risk_level == "HIGH_FRAUD_RISK"
            assert legacy.effective_trust_score == 21.5
            assert legacy.document_ids_json == ["CAS-MIGRATION-LEGACY-active"]
            assert legacy.evidence_count == 1
            assert legacy.evidence_manifest_json == [
                {
                    "document_id": "CAS-MIGRATION-LEGACY-active",
                    "sha256_hash": "a" * 64,
                }
            ]

            # Existing history is sanitized in place: the selfie is removed, while
            # a historically referenced soft-deleted non-biometric document remains.
            assert existing.document_ids_json == [
                "CAS-MIGRATION-EXISTING-active",
                "CAS-MIGRATION-EXISTING-deleted",
            ]
            assert "CAS-MIGRATION-EXISTING-selfie" not in str(existing.document_ids_json)
            assert "CAS-MIGRATION-EXISTING-passport" not in str(existing.document_ids_json)
            assert ("c" * 64) not in str(existing.evidence_manifest_json)
            assert ("d" * 64) not in str(existing.evidence_manifest_json)
            assert existing.evidence_count == 2
            assert existing.biometric_manifest_minimized is True
            assert existing.effective_risk_level == "HIGH_FRAUD_RISK"
            assert existing.effective_trust_score == 21.5
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_sanitization_preserves_stronger_history_and_repeats_identically():
    engine = await _make_engine()
    session_factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    user_id = "migration-mismatch-user"
    case_id = "CAS-MIGRATION-MISMATCH"
    try:
        async with session_factory() as session:
            session.add(
                User(
                    id=user_id,
                    name="Risk Mismatch",
                    email="risk-mismatch@example.com",
                    password_hash="test-hash",
                )
            )
            await session.commit()
            await _seed_case(session, case_id, user_id, with_existing_run=True)

            case = (
                await session.execute(select(ScreeningCase).where(ScreeningCase.case_id == case_id))
            ).scalars().one()
            analysis = (
                await session.execute(select(CaseAnalysis).where(CaseAnalysis.case_id == case_id))
            ).scalars().one()
            case.final_risk_level = "LOW_RISK"
            case.trust_score = 94.0
            analysis.final_risk_level = "LOW_RISK"
            analysis.trust_score = 94.0
            analysis.risk_breakdown = {
                "risk_level": "LOW_RISK",
                "final_trust_score": 94.0,
                "score_dimensions": {"identity_trust_score": 94.0},
            }
            await session.commit()

        async with engine.begin() as conn:
            await _sanitize_existing_analysis_runs(conn)

        async with session_factory() as session:
            run = (
                await session.execute(select(CaseAnalysisRun).where(CaseAnalysisRun.case_id == case_id))
            ).scalars().one()
            case = (
                await session.execute(select(ScreeningCase).where(ScreeningCase.case_id == case_id))
            ).scalars().one()
            analysis = (
                await session.execute(select(CaseAnalysis).where(CaseAnalysis.case_id == case_id))
            ).scalars().one()

            first_snapshot = (
                run.evidence_fingerprint,
                run.evidence_manifest_json,
                run.document_ids_json,
                run.effective_risk_level,
                run.effective_trust_score,
                case.final_risk_level,
                case.trust_score,
                analysis.risk_breakdown,
                analysis.final_risk_level,
                analysis.trust_score,
            )
            assert run.effective_risk_level == "HIGH_FRAUD_RISK"
            assert run.effective_trust_score == 21.5
            assert case.final_risk_level == "HIGH_FRAUD_RISK"
            assert case.trust_score == 21.5
            assert analysis.final_risk_level == "HIGH_FRAUD_RISK"
            assert analysis.trust_score == 21.5
            assert analysis.risk_breakdown["candidate_assessment"] == {
                "risk_level": "LOW_RISK",
                "trust_score": 94.0,
            }

        async with engine.begin() as conn:
            await _sanitize_existing_analysis_runs(conn)

        async with session_factory() as session:
            run = (
                await session.execute(select(CaseAnalysisRun).where(CaseAnalysisRun.case_id == case_id))
            ).scalars().one()
            case = (
                await session.execute(select(ScreeningCase).where(ScreeningCase.case_id == case_id))
            ).scalars().one()
            analysis = (
                await session.execute(select(CaseAnalysis).where(CaseAnalysis.case_id == case_id))
            ).scalars().one()
            second_snapshot = (
                run.evidence_fingerprint,
                run.evidence_manifest_json,
                run.document_ids_json,
                run.effective_risk_level,
                run.effective_trust_score,
                case.final_risk_level,
                case.trust_score,
                analysis.risk_breakdown,
                analysis.final_risk_level,
                analysis.trust_score,
            )
            assert second_snapshot == first_snapshot
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_startup_sanitization_rejects_unsupported_legacy_risk_deterministically():
    """Unsupported legacy risk aborts sanitization instead of entering effective history."""
    engine = await _make_engine()
    session_factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    user_id = "migration-invalid-risk-user"
    case_id = "CAS-MIGRATION-INVALID-RISK"
    unsupported_risk = "UNRECOGNIZED_LEGACY_RISK"
    try:
        async with session_factory() as session:
            session.add(
                User(
                    id=user_id,
                    name="Invalid Legacy Risk",
                    email="invalid-legacy-risk@example.com",
                    password_hash="test-hash",
                )
            )
            await session.commit()
            await _seed_case(session, case_id, user_id, with_existing_run=True)

            run = (
                await session.execute(
                    select(CaseAnalysisRun).where(CaseAnalysisRun.case_id == case_id)
                )
            ).scalars().one()
            run.risk_level = unsupported_risk
            run.effective_risk_level = None
            run.effective_trust_score = None
            await session.commit()

        errors = []
        for _ in range(2):
            with pytest.raises(ValueError, match="Unsupported risk level") as exc_info:
                async with engine.begin() as conn:
                    await _sanitize_existing_analysis_runs(conn)
            errors.append(str(exc_info.value))
        assert errors == [
            f"Unsupported risk level: {unsupported_risk!r}",
            f"Unsupported risk level: {unsupported_risk!r}",
        ]

        async with session_factory() as session:
            run = (
                await session.execute(
                    select(CaseAnalysisRun).where(CaseAnalysisRun.case_id == case_id)
                )
            ).scalars().one()
            case = (
                await session.execute(
                    select(ScreeningCase).where(ScreeningCase.case_id == case_id)
                )
            ).scalars().one()
            analysis = (
                await session.execute(
                    select(CaseAnalysis).where(CaseAnalysis.case_id == case_id)
                )
            ).scalars().one()

            assert run.risk_level == unsupported_risk
            assert run.effective_risk_level is None
            assert run.effective_risk_level != "LOW_RISK"
            assert case.final_risk_level == "HIGH_FRAUD_RISK"
            assert case.final_risk_level != "LOW_RISK"
            assert analysis.final_risk_level == "HIGH_FRAUD_RISK"
            assert analysis.final_risk_level != "LOW_RISK"
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_startup_adds_d2_columns_to_legacy_sqlite_table_idempotently():
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        echo=False,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    session_factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    legacy_run_ddl = """
        CREATE TABLE case_analysis_runs (
            id VARCHAR(36) PRIMARY KEY,
            case_id VARCHAR(50) NOT NULL,
            run_number INTEGER NOT NULL,
            trigger VARCHAR(40) NOT NULL,
            created_at DATETIME,
            created_by VARCHAR(36),
            evidence_fingerprint VARCHAR(64),
            evidence_count INTEGER NOT NULL DEFAULT 0,
            document_ids_json JSON,
            consent_version INTEGER NOT NULL DEFAULT 0,
            risk_level VARCHAR(40) NOT NULL,
            trust_score FLOAT,
            assurance_level VARCHAR(60),
            sufficiency_state VARCHAR(60),
            summary VARCHAR(500),
            supersedes_run_id VARCHAR(36),
            downgrade_blocked BOOLEAN NOT NULL DEFAULT 0,
            blocked_reason VARCHAR(500),
            contains_biometric_reference BOOLEAN NOT NULL DEFAULT 0,
            biometric_scrub_state VARCHAR(30) NOT NULL DEFAULT 'NONE',
            CONSTRAINT uq_case_analysis_runs_case_run UNIQUE (case_id, run_number)
        )
    """
    try:
        async with engine.begin() as conn:
            await conn.execute(text(legacy_run_ddl))
            await conn.run_sync(Base.metadata.create_all)

        user_id = "legacy-migration-user"
        async with session_factory() as session:
            session.add(
                User(
                    id=user_id,
                    name="Legacy Migration",
                    email="legacy-migration@example.com",
                    password_hash="test-hash",
                )
            )
            await session.commit()
            await _seed_case(session, "CAS-OLD-HISTORY", user_id, with_existing_run=False)
            await _seed_case(session, "CAS-OLD-BACKFILL", user_id, with_existing_run=False)

        async with engine.begin() as conn:
            await conn.execute(
                text(
                    "INSERT INTO case_analysis_runs "
                    "(id, case_id, run_number, trigger, created_at, evidence_fingerprint, "
                    "evidence_count, document_ids_json, consent_version, risk_level, trust_score, "
                    "contains_biometric_reference, biometric_scrub_state) "
                    "VALUES ('old-run-1', 'CAS-OLD-HISTORY', 1, 'REPROCESS', :created_at, "
                    "'legacy-fingerprint', 3, :document_ids, 0, 'HIGH_FRAUD_RISK', 21.5, 1, 'NONE')"
                ),
                {
                    "created_at": datetime.now(timezone.utc).isoformat(),
                    "document_ids": '["CAS-OLD-HISTORY-active","CAS-OLD-HISTORY-deleted","CAS-OLD-HISTORY-selfie","CAS-OLD-HISTORY-passport"]',
                },
            )

        async with engine.begin() as conn:
            await _ensure_schema_columns(conn)
        async with engine.begin() as conn:
            await _ensure_schema_columns(conn)

        async with session_factory() as session:
            old_run = (
                await session.execute(
                    select(CaseAnalysisRun).where(CaseAnalysisRun.case_id == "CAS-OLD-HISTORY")
                )
            ).scalars().one()
            backfilled = (
                await session.execute(
                    select(CaseAnalysisRun).where(CaseAnalysisRun.case_id == "CAS-OLD-BACKFILL")
                )
            ).scalars().one()

            assert old_run.evidence_fingerprint != "legacy-fingerprint"
            assert old_run.document_ids_json == []
            assert "CAS-OLD-HISTORY-selfie" not in str(old_run.evidence_manifest_json)
            assert "CAS-OLD-HISTORY-passport" not in str(old_run.document_ids_json)
            assert old_run.biometric_manifest_minimized is True
            assert old_run.evidence_count == 0
            assert old_run.effective_risk_level == "HIGH_FRAUD_RISK"
            assert old_run.effective_trust_score == 21.5
            assert backfilled.trigger == "LEGACY"
            assert backfilled.document_ids_json == ["CAS-OLD-BACKFILL-active"]
            assert backfilled.evidence_count == 1
            assert backfilled.effective_risk_level == "HIGH_FRAUD_RISK"
            assert backfilled.effective_trust_score == 21.5

            run_count = (
                await session.execute(
                    select(CaseAnalysisRun.id).where(CaseAnalysisRun.case_id == "CAS-OLD-BACKFILL")
                )
            ).all()
            assert len(run_count) == 1
    finally:
        await engine.dispose()

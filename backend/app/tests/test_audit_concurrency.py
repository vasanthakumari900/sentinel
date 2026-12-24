import asyncio
import os
import uuid

import pytest
from sqlalchemy import delete, select, text, update
from sqlalchemy.dialects import postgresql
from sqlalchemy.engine import make_url
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

import app.models  # noqa: F401
from app.database.base import Base
from app.models.analysis import CaseAnalysis
from app.models.analysis_run import CaseAnalysisRun
from app.models.audit import AuditLog
from app.models.audit_chain_head import AuditChainHead
from app.models.audit_legacy_anchor import AuditLegacyAnchor
from app.models.case import ScreeningCase
from app.models.user import User
from app.services.security.audit_service import audit_service


async def _make_file_database(tmp_path, *, timeout=5.0):
    database_file = tmp_path / "audit_concurrency.sqlite"
    engine = create_async_engine(
        f"sqlite+aiosqlite:///{database_file.as_posix()}",
        connect_args={"check_same_thread": False, "timeout": timeout},
    )
    session_factory = async_sessionmaker(
        bind=engine,
        class_=AsyncSession,
        expire_on_commit=False,
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with session_factory() as session:
        await audit_service.ensure_chain_head(session)
        await session.commit()
    return engine, session_factory


@pytest.mark.asyncio
async def test_concurrent_sqlite_audit_appends_keep_a_single_valid_chain(tmp_path):
    engine, session_factory = await _make_file_database(tmp_path)
    event_count = 24
    try:
        async def append_event(index):
            async with session_factory() as session:
                return await audit_service.log_event(
                    session,
                    action="CONCURRENT_TEST_APPEND",
                    resource=f"sqlite-concurrent-{index}",
                    details=f"append-{index}",
                    retry_busy=True,
                )

        appended = await asyncio.gather(
            *(append_event(index) for index in range(event_count))
        )
        sequences = sorted(entry.sequence_num for entry in appended)
        assert sequences == list(range(1, event_count + 1))

        async with session_factory() as session:
            rows = (
                await session.execute(
                    select(AuditLog).order_by(AuditLog.sequence_num.asc())
                )
            ).scalars().all()
            assert len(rows) == event_count
            assert [row.sequence_num for row in rows] == list(range(1, event_count + 1))
            assert rows[0].prev_hash == "0" * 64
            assert all(
                rows[index].prev_hash == rows[index - 1].entry_hash
                for index in range(1, len(rows))
            )
            head = (
                await session.execute(
                    select(AuditChainHead).where(AuditChainHead.chain_name == "audit")
                )
            ).scalars().one()
            assert head.last_sequence == event_count
            assert head.last_hash == rows[-1].entry_hash
            assert (await audit_service.verify_audit_chain(session))["valid"] is True
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_sqlite_busy_contention_retries_and_exhaustion_rolls_back(tmp_path):
    engine, session_factory = await _make_file_database(tmp_path, timeout=0.01)
    try:
        async with session_factory() as blocker:
            await blocker.execute(
                update(AuditChainHead)
                .where(AuditChainHead.chain_name == "audit")
                .values(last_sequence=AuditChainHead.last_sequence)
            )

            async def release_writer():
                await asyncio.sleep(0.06)
                await blocker.rollback()

            release_task = asyncio.create_task(release_writer())
            async with session_factory() as retrying:
                await audit_service.reserve_chain_head(retrying, retry_busy=True)
                await audit_service.log_event(
                    retrying,
                    action="SQLITE_RETRIED_APPEND",
                    resource="retry-success",
                    commit=False,
                )
                await retrying.commit()
            await release_task

        async with session_factory() as session:
            before_head = (
                await session.execute(
                    select(AuditChainHead).where(AuditChainHead.chain_name == "audit")
                )
            ).scalars().one()
            before_sequence = before_head.last_sequence
            before_hash = before_head.last_hash

        async with session_factory() as blocker:
            await blocker.execute(
                update(AuditChainHead)
                .where(AuditChainHead.chain_name == "audit")
                .values(last_sequence=AuditChainHead.last_sequence)
            )
            async with session_factory() as exhausted:
                with pytest.raises(OperationalError, match="locked|busy"):
                    await audit_service.reserve_chain_head(exhausted, retry_busy=True)
                await exhausted.rollback()
            await blocker.rollback()

        async with session_factory() as session:
            head = (
                await session.execute(
                    select(AuditChainHead).where(AuditChainHead.chain_name == "audit")
                )
            ).scalars().one()
            rows = (await session.execute(select(AuditLog))).scalars().all()
            assert head.last_sequence == before_sequence
            assert head.last_hash == before_hash
            assert len(rows) == 1
            assert (await audit_service.verify_audit_chain(session))["valid"] is True
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_sqlite_rollback_reverts_head_and_analysis_writes(tmp_path):
    engine, session_factory = await _make_file_database(tmp_path)
    user_id = str(uuid.uuid4())
    case_id = "CAS-AUDIT-ROLLBACK"
    try:
        async with session_factory() as session:
            session.add(
                User(
                    id=user_id,
                    name="Rollback Test",
                    email="rollback-test@example.com",
                    password_hash="test-hash",
                )
            )
            session.add(
                ScreeningCase(
                    case_id=case_id,
                    created_by=user_id,
                    status="COMPLETED",
                    final_risk_level="HIGH_FRAUD_RISK",
                    trust_score=18.0,
                )
            )
            session.add(
                CaseAnalysis(
                    case_id=case_id,
                    risk_breakdown={"risk_level": "HIGH_FRAUD_RISK"},
                    final_risk_level="HIGH_FRAUD_RISK",
                    trust_score=18.0,
                )
            )
            await session.commit()

        async with session_factory() as session:
            head = (
                await session.execute(
                    select(AuditChainHead).where(AuditChainHead.chain_name == "audit")
                )
            ).scalars().one()
            before_head = (head.last_sequence, head.last_hash)
            before_audit_count = (await session.execute(select(AuditLog))).scalars().all()
            assert before_audit_count == []

        async with session_factory() as session:
            await audit_service.reserve_chain_head(session)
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
            session.add(
                CaseAnalysisRun(
                    case_id=case_id,
                    run_number=1,
                    trigger="REPROCESS",
                    risk_level="LOW_RISK",
                    trust_score=94.0,
                    effective_risk_level="LOW_RISK",
                    effective_trust_score=94.0,
                )
            )
            await session.flush()
            await session.rollback()

        async with session_factory() as session:
            head = (
                await session.execute(
                    select(AuditChainHead).where(AuditChainHead.chain_name == "audit")
                )
            ).scalars().one()
            case = (
                await session.execute(select(ScreeningCase).where(ScreeningCase.case_id == case_id))
            ).scalars().one()
            analysis = (
                await session.execute(select(CaseAnalysis).where(CaseAnalysis.case_id == case_id))
            ).scalars().one()
            runs = (
                await session.execute(
                    select(CaseAnalysisRun).where(CaseAnalysisRun.case_id == case_id)
                )
            ).scalars().all()
            audit_rows = (await session.execute(select(AuditLog))).scalars().all()

            assert (head.last_sequence, head.last_hash) == before_head
            assert runs == []
            assert audit_rows == []
            assert case.final_risk_level == "HIGH_FRAUD_RISK"
            assert case.trust_score == 18.0
            assert analysis.final_risk_level == "HIGH_FRAUD_RISK"
            assert analysis.trust_score == 18.0
            assert (await audit_service.verify_audit_chain(session))["valid"] is True
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_chain_head_is_seeded_from_verified_legacy_tail_without_rewriting_rows(tmp_path):
    engine, session_factory = await _make_file_database(tmp_path)
    try:
        async with session_factory() as session:
            await audit_service.log_event(
                session,
                action="LEGACY_CHAIN_TAIL",
                resource="seed-tail",
            )
            tail = (
                await session.execute(
                    select(AuditLog.sequence_num, AuditLog.prev_hash, AuditLog.entry_hash)
                    .order_by(AuditLog.sequence_num.desc())
                )
            ).first()
            await session.execute(delete(AuditChainHead))
            await session.commit()

        async with session_factory() as session:
            await audit_service.ensure_chain_head(session)
            await session.commit()
            seeded_head = (
                await session.execute(
                    select(AuditChainHead).where(AuditChainHead.chain_name == "audit")
                )
            ).scalars().one()
            stored_tail = (
                await session.execute(
                    select(AuditLog.sequence_num, AuditLog.prev_hash, AuditLog.entry_hash)
                    .order_by(AuditLog.sequence_num.desc())
                )
            ).first()
            assert tuple(stored_tail) == tuple(tail)
            assert seeded_head.last_sequence == tail.sequence_num
            assert seeded_head.last_hash == tail.entry_hash
            assert (await audit_service.verify_audit_chain(session))["valid"] is True
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_invalid_legacy_audit_chain_fails_closed_without_seeding_head(tmp_path):
    engine, session_factory = await _make_file_database(tmp_path)
    try:
        async with session_factory() as session:
            await session.execute(delete(AuditChainHead))
            session.add(AuditLog(action="UNCHAINED_LEGACY_ENTRY", status="SUCCESS"))
            await session.commit()

        async with session_factory() as session:
            with pytest.raises(RuntimeError, match="Cannot initialize audit chain head"):
                await audit_service.ensure_chain_head(session)
            await session.rollback()

        async with session_factory() as session:
            head = (
                await session.execute(
                    select(AuditChainHead).where(AuditChainHead.chain_name == "audit")
                )
            ).scalars().first()
            assert head is None
    finally:
        await engine.dispose()


def test_postgresql_chain_head_query_compiles_with_row_lock():
    statement = (
        select(AuditChainHead)
        .where(AuditChainHead.chain_name == "audit")
        .with_for_update()
    )
    assert "FOR UPDATE" in str(statement.compile(dialect=postgresql.dialect())).upper()


@pytest.mark.asyncio
async def test_postgresql_concurrent_audit_appends_serialize_on_chain_head():
    raw_url = os.getenv("SENTINEL_TEST_POSTGRES_URL")
    if not raw_url:
        pytest.skip("SENTINEL_TEST_POSTGRES_URL is not configured.")

    schema_name = f"sentinel_d22_audit_{uuid.uuid4().hex}"
    url = make_url(raw_url)
    if url.drivername in {"postgres", "postgresql"}:
        url = url.set(drivername="postgresql+asyncpg")
    root_engine = create_async_engine(url)
    schema_created = False
    test_engine = None
    try:
        async with root_engine.begin() as conn:
            await conn.execute(text(f'CREATE SCHEMA "{schema_name}"'))
            schema_created = True
        test_engine = create_async_engine(
            url,
            connect_args={"server_settings": {"search_path": schema_name}},
        )
        async with test_engine.begin() as conn:
            await conn.run_sync(AuditLog.__table__.create)
            await conn.run_sync(AuditChainHead.__table__.create)
            await conn.run_sync(AuditLegacyAnchor.__table__.create)

        session_factory = async_sessionmaker(
            bind=test_engine,
            class_=AsyncSession,
            expire_on_commit=False,
        )
        async with session_factory() as session:
            await audit_service.ensure_chain_head(session)
            await session.commit()

        event_count = 16

        async def append_event(index):
            async with session_factory() as session:
                return await audit_service.log_event(
                    session,
                    action="POSTGRES_CONCURRENT_TEST_APPEND",
                    resource=f"postgres-concurrent-{index}",
                    details=f"append-{index}",
                )

        appended = await asyncio.gather(
            *(append_event(index) for index in range(event_count))
        )
        assert sorted(entry.sequence_num for entry in appended) == list(
            range(1, event_count + 1)
        )
        async with session_factory() as session:
            assert (await audit_service.verify_audit_chain(session))["valid"] is True
            head = (
                await session.execute(
                    select(AuditChainHead).where(AuditChainHead.chain_name == "audit")
                )
            ).scalars().one()
            assert head.last_sequence == event_count
    finally:
        if test_engine is not None:
            await test_engine.dispose()
        if schema_created:
            async with root_engine.begin() as conn:
                await conn.execute(text(f'DROP SCHEMA "{schema_name}" CASCADE'))
        await root_engine.dispose()

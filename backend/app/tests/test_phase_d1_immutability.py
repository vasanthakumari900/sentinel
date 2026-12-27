"""Phase D.1 tests: ORM/Core/SQL/DB-trigger immutability, cascade policy, isolation, and audit diagnostics."""
import importlib.util
import os
import sqlite3
import sys
import types
from datetime import datetime, timezone

import pytest
import sqlalchemy as sa
from sqlalchemy import delete, select, text, update
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from app.core.security import get_password_hash  # noqa: E402
from app.database.base import Base  # noqa: E402
from app.database.immutability import (  # noqa: E402
    APPEND_ONLY_TABLES,
    ImmutableAuditLogError,
    get_trigger_ddl_for_dialect,
    install_append_only_triggers,
)
from app.database.session import AsyncSessionLocal, get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.models.audit import AuditLog  # noqa: E402
from app.models.case import ScreeningCase  # noqa: E402
from app.models.consent import BiometricConsentEvent, ImmutableConsentEventError  # noqa: E402
from app.models.decision import CaseDecision, ImmutableDecisionError  # noqa: E402
from app.models.trust_assessment import ImmutableTrustAssessmentError, TrustAssessment  # noqa: E402
from app.models.user import User, UserRole  # noqa: E402
from app.services.security.audit_service import audit_service  # noqa: E402


@pytest.fixture
def d1_db_path(tmp_path):
    return tmp_path / "d1_triggers.sqlite"


async def _seed_protected_rows(sf):
    async with sf() as db:
        u = User(
            name="D1 User",
            email="d1-user@sentinel-demo.org",
            password_hash=get_password_hash("StrongPass#D1!2026"),
            role=UserRole.ADMINISTRATOR.value,
            is_active=True,
        )
        db.add(u)
        await db.flush()
        c = ScreeningCase(title="D1 Case", created_by=u.id, status="COMPLETED")
        db.add(c)
        await db.flush()
        d = CaseDecision(
            case_id=c.case_id,
            version_number=1,
            decision_type="AUTOMATED",
            decision="REVIEW",
            decision_code="DEC_REVIEW_TEST",
            decision_reason="Test review",
            policy_version="sentinel-decision-v1.0",
        )
        t = TrustAssessment(
            case_id=c.case_id,
            version_number=1,
            trust_score=20.0,
            score_interpretation="LIMITED_EVIDENCE_SUPPORT",
            evidence_completeness=25.0,
            verification_coverage=25.0,
            confidence_indicator="LOW",
            policy_version="sentinel-trust-v1.0",
            engine_version="evidence-trust-engine-1.0.0",
        )
        ev = BiometricConsentEvent(
            case_id=c.case_id,
            action="GRANTED",
            status_before="NOT_REQUESTED",
            status_after="GRANTED",
            consent_version=1,
            actor_user_id=u.id,
        )
        al = await audit_service.log_event(
            db,
            action="D1_SEED_AUDIT",
            user_id=u.id,
            user_name=u.name,
            user_role=u.role,
            resource=c.case_id,
            status="SUCCESS",
            details="Seeded row for immutability test",
            commit=False,
        )
        db.add_all([d, t, ev])
        await db.commit()
        return c.case_id, d.id, t.id, ev.id, al.id


@pytest.mark.asyncio
async def test_orm_bulk_core_and_raw_sql_blocked_on_all_four_tables(d1_db_path):
    eng = create_async_engine(f"sqlite+aiosqlite:///{d1_db_path.as_posix()}", future=True)
    sf = async_sessionmaker(eng, class_=AsyncSession, expire_on_commit=False)
    try:
        async with eng.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
            await install_append_only_triggers(conn)
            # Re-install must be idempotent
            await install_append_only_triggers(conn)

        case_id, d_id, t_id, ev_id, al_id = await _seed_protected_rows(sf)

        specs = (
            (TrustAssessment, "trust_assessments", t_id, {"trust_score": 99.0}, ImmutableTrustAssessmentError),
            (CaseDecision, "case_decisions", d_id, {"decision": "PASS"}, ImmutableDecisionError),
            (BiometricConsentEvent, "biometric_consent_events", ev_id, {"reason": "x"}, ImmutableConsentEventError),
            (AuditLog, "audit_logs", al_id, {"details": "tampered"}, ImmutableAuditLogError),
        )

        for model, tbl, row_id, patch_vals, exc_cls in specs:
            # 1. ORM instance update & delete
            async with sf() as db:
                obj = (await db.execute(select(model).where(model.id == row_id))).scalar_one()
                for k, v in patch_vals.items():
                    setattr(obj, k, v)
                with pytest.raises(exc_cls):
                    await db.flush()
                await db.rollback()
            async with sf() as db:
                obj = (await db.execute(select(model).where(model.id == row_id))).scalar_one()
                await db.delete(obj)
                with pytest.raises(exc_cls):
                    await db.flush()
                await db.rollback()
            # 2. Bulk SQLAlchemy update() & delete()
            async with sf() as db:
                with pytest.raises(exc_cls):
                    await db.execute(update(model).where(model.id == row_id).values(**patch_vals))
            async with sf() as db:
                with pytest.raises(exc_cls):
                    await db.execute(delete(model).where(model.id == row_id))
            # 3. Raw SQL via sa.text()
            col_k, col_v = next(iter(patch_vals.items()))
            async with sf() as db:
                with pytest.raises(exc_cls):
                    await db.execute(text(f"UPDATE {tbl} SET {col_k} = :v WHERE id = :id"), {"v": col_v, "id": row_id})
            async with sf() as db:
                with pytest.raises(exc_cls):
                    await db.execute(text(f"DELETE FROM {tbl} WHERE id = :id"), {"id": row_id})

        # 4. Out-of-band raw sqlite3 UPDATE/DELETE blocked by DB triggers!
        raw = sqlite3.connect(str(d1_db_path))
        try:
            for tbl, col_k, col_v, row_id in (
                ("trust_assessments", "trust_score", 99.0, t_id),
                ("case_decisions", "decision", "PASS", d_id),
                ("biometric_consent_events", "reason", "tampered", ev_id),
                ("audit_logs", "details", "tampered", al_id),
            ):
                with pytest.raises(sqlite3.IntegrityError, match="append-only"):
                    raw.execute(f"UPDATE {tbl} SET {col_k} = ? WHERE id = ?", (col_v, row_id))
                with pytest.raises(sqlite3.IntegrityError, match="append-only"):
                    raw.execute(f"DELETE FROM {tbl} WHERE id = ?", (row_id,))

            # 5. Hard DELETE of case carrying protected history blocked by trigger!
            with pytest.raises(sqlite3.IntegrityError, match="soft-delete"):
                raw.execute("DELETE FROM cases WHERE case_id = ?", (case_id,))
        finally:
            raw.close()

        # 6. Soft-delete (is_deleted=True) on case remains completely functional!
        async with sf() as db:
            case_obj = (await db.execute(select(ScreeningCase).where(ScreeningCase.case_id == case_id))).scalar_one()
            case_obj.is_deleted = True
            case_obj.deleted_at = datetime.now(timezone.utc)
            await db.commit()
    finally:
        await eng.dispose()


def test_migration_0005_sqlite_and_postgres_ddl_compile():
    pg_ddl = get_trigger_ddl_for_dialect("postgresql")
    assert any("sentinel_block_append_only_mutation" in s for s in pg_ddl["upgrade"])
    assert any("sentinel_block_case_hard_delete" in s for s in pg_ddl["upgrade"])
    for tbl in APPEND_ONLY_TABLES:
        assert any(f"trg_{tbl}_append_only" in s for s in pg_ddl["upgrade"])
    assert len(pg_ddl["downgrade"]) >= 6

    mig_path = os.path.join(BACKEND_DIR, "alembic", "versions", "0005_phase_d_immutability_and_pages.py")
    spec = importlib.util.spec_from_file_location("mig_0005_check", mig_path)
    mod = importlib.util.module_from_spec(spec)
    executed = []
    dropped_cols = []
    fake_alembic = types.ModuleType("alembic")

    class _Op:
        @staticmethod
        def get_bind():
            return types.SimpleNamespace(dialect=postgresql.dialect())

        @staticmethod
        def add_column(tbl, col):
            return None

        @staticmethod
        def drop_column(tbl, name):
            dropped_cols.append((tbl, name))

        @staticmethod
        def execute(stmt):
            executed.append(str(stmt))

    fake_alembic.op = _Op
    prev = sys.modules.get("alembic")
    sys.modules["alembic"] = fake_alembic
    try:
        spec.loader.exec_module(mod)
        mod.upgrade()
        assert len(executed) == len(pg_ddl["upgrade"])
        executed.clear()
        mod.downgrade()
        assert len(executed) == len(pg_ddl["downgrade"])
        assert {c[1] for c in dropped_cols} == {
            "screening_stage",
            "screening_stage_detail",
            "screening_stage_updated_at",
        }
    finally:
        if prev is not None:
            sys.modules["alembic"] = prev
        else:
            sys.modules.pop("alembic", None)

    sq_ddl = get_trigger_ddl_for_dialect("sqlite")
    assert len(sq_ddl["upgrade"]) == 9
    assert len(sq_ddl["downgrade"]) == 9


@pytest.mark.asyncio
async def test_test_database_isolation_survives_missing_override_restore():
    prev_override = app.dependency_overrides.get(get_db)
    try:
        # Simulate a buggy test that pops conftest's override without restoring it!
        app.dependency_overrides.pop(get_db, None)
        async with AsyncSessionLocal() as db:
            bind_url = str(db.bind.url)
            assert "sentinel.db" not in bind_url.replace("\\", "/").lower()
            assert "sentinel_pytest_" in bind_url
    finally:
        if prev_override is not None:
            app.dependency_overrides[get_db] = prev_override


@pytest.mark.asyncio
async def test_audit_diagnostic_distinguishes_key_mismatch_from_broken_prev_hash(tmp_path):
    db_file = tmp_path / "diag.sqlite"
    eng = create_async_engine(f"sqlite+aiosqlite:///{db_file.as_posix()}", future=True)
    sf = async_sessionmaker(eng, class_=AsyncSession, expire_on_commit=False)
    try:
        async with eng.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        async with sf() as db:
            r1 = await audit_service.log_event(db, action="DIAG_1", status="SUCCESS", commit=False)
            r2 = await audit_service.log_event(db, action="DIAG_2", status="SUCCESS", commit=False)
            r3 = await audit_service.log_event(db, action="DIAG_3", status="SUCCESS", commit=False)
            await db.commit()

        # Simulate rows 2 and 3 signed with a different/lost historical key while keeping prev_hash intact
        raw = sqlite3.connect(str(db_file))
        fake2 = "a" * 64
        fake3 = "b" * 64
        raw.execute("UPDATE audit_logs SET entry_hash = ? WHERE id = ?", (fake2, r2.id))
        raw.execute("UPDATE audit_logs SET prev_hash = ?, entry_hash = ? WHERE id = ?", (fake2, fake3, r3.id))
        raw.commit()
        raw.close()

        async with sf() as db:
            diag = await audit_service.verify_audit_chain(db)
            assert diag["valid"] is False
            assert diag["prev_hash_continuity"] == "INTACT"
            assert diag["hmac_verification"] == "KEY_MISMATCH_OR_MISSING_KEY"
            assert diag["missing_historical_key_possible"] is True
            assert diag["unverified_hmac_range"] == {"start_seq": 2, "end_seq": 3, "count": 2}
            assert "does not prove individual record tampering" in diag["message"]

        # Now break prev_hash linkage directly -> must classify as PREV_HASH_BROKEN
        raw = sqlite3.connect(str(db_file))
        raw.execute("UPDATE audit_logs SET prev_hash = ? WHERE id = ?", ("c" * 64, r2.id))
        raw.commit()
        raw.close()

        async with sf() as db:
            broken = await audit_service.verify_audit_chain(db)
            assert broken["valid"] is False
            assert broken["prev_hash_continuity"] == "BROKEN"
            assert broken["failure_classification"] == "PREV_HASH_BROKEN"
            assert broken["missing_historical_key_possible"] is False
    finally:
        await eng.dispose()

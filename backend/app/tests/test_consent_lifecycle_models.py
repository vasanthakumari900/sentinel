import secrets
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from httpx import ASGITransport, AsyncClient
from pydantic import ValidationError
from sqlalchemy import delete, event, select, text, update
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool
from sqlalchemy.schema import CreateTable

from app.core.security import get_password_hash
from app.database.base import Base
from app.database.session import _ensure_schema_columns, get_db
from app.main import app as fastapi_app
from app.models.audit import AuditLog
from app.models.blockchain import BlockchainRecord
from app.models.case import ScreeningCase
from app.models.consent import (
    BiometricConsentAction,
    BiometricConsentEvent,
    BiometricConsentRetentionAction,
    BiometricConsentStatus,
    BiometricErasureStatus,
    ImmutableConsentEventError,
)
from app.models.user import User, UserRole
from app.schemas.case import CaseCreate, CaseResponse, CaseUpdate
from app.schemas.consent import BiometricConsentEventCreate, BiometricConsentEventResponse, BiometricConsentLifecycleState
from app.services.security.audit_service import audit_service


from app.tests.auth_test_helpers import login_with_email_otp

@pytest.mark.asyncio
async def test_legacy_sqlite_migration_preserves_existing_consent_and_timestamps():
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        echo=False,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    try:
        # Build a pre-Stage-2A schema lacking new consent lifecycle columns and biometric_consent_events
        async with engine.begin() as conn:
            await conn.execute(
                text(
                    """
                    CREATE TABLE users (
                        id VARCHAR(36) PRIMARY KEY,
                        name VARCHAR(100) NOT NULL,
                        email VARCHAR(255) NOT NULL UNIQUE,
                        password_hash VARCHAR(255) NOT NULL,
                        role VARCHAR(30) NOT NULL,
                        is_active BOOLEAN NOT NULL DEFAULT TRUE,
                        token_version INTEGER NOT NULL DEFAULT 1,
                        failed_login_attempts INTEGER NOT NULL DEFAULT 0,
                        locked_until TIMESTAMP,
                        must_change_password BOOLEAN NOT NULL DEFAULT FALSE,
                        mfa_enabled BOOLEAN NOT NULL DEFAULT FALSE,
                        totp_secret TEXT,
                        created_at TIMESTAMP,
                        updated_at TIMESTAMP,
                        last_login TIMESTAMP
                    )
                    """
                )
            )
            await conn.execute(
                text(
                    """
                    CREATE TABLE cases (
                        case_id VARCHAR(50) PRIMARY KEY,
                        title TEXT,
                        created_by VARCHAR(36) NOT NULL,
                        assigned_to VARCHAR(36),
                        status VARCHAR(30),
                        final_risk_level VARCHAR(40),
                        trust_score FLOAT,
                        summary_notes TEXT,
                        biometric_consent_granted BOOLEAN NOT NULL DEFAULT FALSE,
                        biometric_consent_at TIMESTAMP,
                        legal_hold BOOLEAN NOT NULL DEFAULT FALSE,
                        legal_hold_reason VARCHAR(255),
                        legal_hold_by VARCHAR(36),
                        legal_hold_at TIMESTAMP,
                        retention_expires_at TIMESTAMP,
                        created_at TIMESTAMP,
                        updated_at TIMESTAMP
                    )
                    """
                )
            )
            await conn.execute(
                text(
                    """
                    CREATE TABLE audit_logs (
                        id VARCHAR(36) PRIMARY KEY,
                        sequence_num INTEGER,
                        user_id VARCHAR(36),
                        user_name VARCHAR(100),
                        user_role VARCHAR(50),
                        action VARCHAR(100) NOT NULL,
                        resource VARCHAR(100),
                        status VARCHAR(30),
                        ip_address VARCHAR(50),
                        details TEXT,
                        prev_hash VARCHAR(64),
                        entry_hash VARCHAR(64),
                        timestamp TIMESTAMP
                    )
                    """
                )
            )
            await conn.execute(
                text(
                    """
                    CREATE TABLE blockchain_records (
                        id VARCHAR(36) PRIMARY KEY,
                        block_index INTEGER,
                        document_id VARCHAR(36) NOT NULL,
                        document_hash VARCHAR(64) NOT NULL,
                        case_reference VARCHAR(50) NOT NULL,
                        prev_hash VARCHAR(64),
                        record_hash VARCHAR(64),
                        tx_hash VARCHAR(100),
                        block_number INTEGER,
                        network VARCHAR(50),
                        verification_result VARCHAR(50),
                        integrity_status VARCHAR(50),
                        timestamp TIMESTAMP
                    )
                    """
                )
            )
            # Pre-Stage-2A documents & system_settings tables matching prior production schema
            await conn.execute(
                text(
                    """
                    CREATE TABLE documents (
                        document_id VARCHAR(36) PRIMARY KEY,
                        case_id VARCHAR(50) NOT NULL,
                        original_filename VARCHAR(255) NOT NULL,
                        storage_path VARCHAR(500) NOT NULL,
                        derived_path VARCHAR(500),
                        mime_type VARCHAR(100) NOT NULL,
                        file_size INTEGER NOT NULL,
                        sha256_hash VARCHAR(64) NOT NULL,
                        doc_type VARCHAR(50),
                        processing_status VARCHAR(30),
                        upload_timestamp TIMESTAMP
                    )
                    """
                )
            )
            await conn.execute(text("CREATE TABLE system_settings (key VARCHAR(50) PRIMARY KEY)"))

            await conn.execute(
                text(
                    "INSERT INTO users (id, name, email, password_hash, role) "
                    "VALUES ('u-1', 'Legacy User', 'legacy@example.com', 'hash', 'INVESTIGATOR')"
                )
            )
            # Pre-existing inconsistent direct-SQL edge rows:
            # - granted=1 with version=0 -> version becomes 1
            # - status='WITHDRAWN' with granted=1 -> granted fails closed to 0
            await conn.execute(
                text(
                    "INSERT INTO cases (case_id, title, created_by, status, final_risk_level, "
                    "biometric_consent_granted, biometric_consent_at) VALUES "
                    "('CAS-LEG-FALSE', 'Legacy False', 'u-1', 'COMPLETED', 'REQUIRES_REVIEW', FALSE, NULL), "
                    "('CAS-LEG-TRUE', 'Legacy True', 'u-1', 'COMPLETED', 'REQUIRES_REVIEW', TRUE, '2025-11-15 09:30:00')"
                )
            )
            await conn.execute(
                text(
                    "INSERT INTO blockchain_records (id, block_index, document_id, document_hash, case_reference, record_hash) "
                    "VALUES ('blk-1', 1, 'doc-1', 'deadbeef', 'CAS-LEG-TRUE', 'rec123')"
                )
            )

        # Prepare additive columns before the current chain writer is used.
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
            await _ensure_schema_columns(conn, schema_only=True)

        async with AsyncSession(engine) as session:
            audit_entry = await audit_service.log_event(
                session,
                action="CREATE_CASE",
                details="Existing audit entry",
                commit=True,
            )
            audit_snapshot = {
                "id": audit_entry.id,
                "sequence_num": audit_entry.sequence_num,
                "prev_hash": audit_entry.prev_hash,
                "entry_hash": audit_entry.entry_hash,
                "details": audit_entry.details,
            }

        # Execute the additive column migration against the legacy schema.
        async with engine.begin() as conn:
            await _ensure_schema_columns(conn)

        # Simulate a direct SQL drift on an upgraded DB and re-run migration fail-closed guards
        async with engine.begin() as conn:
            await conn.execute(
                text(
                    "INSERT INTO cases (case_id, title, created_by, status, final_risk_level, "
                    "biometric_consent_granted, biometric_consent_at, biometric_consent_status, biometric_consent_version) "
                    "VALUES ('CAS-SQL-DRIFT', 'SQL Drift', 'u-1', 'COMPLETED', 'REQUIRES_REVIEW', "
                    "TRUE, '2025-12-01 00:00:00', 'WITHDRAWN', 0)"
                )
            )
            await _ensure_schema_columns(conn)

        async with AsyncSession(engine) as session:
            false_case = (
                await session.execute(select(ScreeningCase).where(ScreeningCase.case_id == "CAS-LEG-FALSE"))
            ).scalars().first()
            true_case = (
                await session.execute(select(ScreeningCase).where(ScreeningCase.case_id == "CAS-LEG-TRUE"))
            ).scalars().first()

            assert false_case is not None
            assert false_case.biometric_consent_granted is False
            assert false_case.biometric_consent_at is None
            assert false_case.biometric_consent_status == BiometricConsentStatus.NOT_REQUESTED.value
            assert false_case.biometric_consent_version == 0
            assert false_case.biometric_erasure_status == BiometricErasureStatus.NONE.value

            assert true_case is not None
            assert true_case.biometric_consent_granted is True
            assert true_case.biometric_consent_at is not None
            assert true_case.biometric_consent_at.strftime("%Y-%m-%d %H:%M:%S") == "2025-11-15 09:30:00"
            assert true_case.biometric_consent_status == BiometricConsentStatus.GRANTED.value
            assert true_case.biometric_consent_version == 1
            assert true_case.biometric_erasure_status == BiometricErasureStatus.NONE.value

            # Zero fake historical consent events invented; audit & blockchain rows preserved intact.
            events_count = (await session.execute(text("SELECT COUNT(*) FROM biometric_consent_events"))).scalar()
            assert events_count == 0
            aud = (
                await session.execute(select(AuditLog).where(AuditLog.id == audit_snapshot["id"]))
            ).scalars().first()
            blk = (await session.execute(select(BlockchainRecord).where(BlockchainRecord.id == "blk-1"))).scalars().first()
            assert aud is not None
            assert aud.sequence_num == audit_snapshot["sequence_num"]
            assert aud.prev_hash == audit_snapshot["prev_hash"]
            assert aud.entry_hash == audit_snapshot["entry_hash"]
            assert aud.details == audit_snapshot["details"]
            assert blk is not None and blk.record_hash == "rec123"

            drift_case = (
                await session.execute(select(ScreeningCase).where(ScreeningCase.case_id == "CAS-SQL-DRIFT"))
            ).scalars().first()
            assert drift_case is not None
            assert drift_case.biometric_consent_status == BiometricConsentStatus.WITHDRAWN.value
            assert drift_case.biometric_consent_granted is False
            assert drift_case.biometric_consent_version == 1
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_legacy_sqlite_migration_rejects_unchained_audit_without_rewriting_it():
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        echo=False,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
            await conn.execute(
                text(
                    "INSERT INTO audit_logs "
                    "(id, sequence_num, action, status, details, entry_hash) "
                    "VALUES ('aud-unchained', 1, 'LEGACY_EVENT', 'SUCCESS', "
                    "'Preserve this legacy row', 'abc123')"
                )
            )

        with pytest.raises(RuntimeError, match="Legacy unchained audit record detected"):
            async with engine.begin() as conn:
                await _ensure_schema_columns(conn)

        async with AsyncSession(engine) as session:
            row = (
                await session.execute(
                    text(
                        "SELECT sequence_num, action, status, details, prev_hash, entry_hash "
                        "FROM audit_logs WHERE id = 'aud-unchained'"
                    )
                )
            ).one()
            assert tuple(row) == (
                1,
                "LEGACY_EVENT",
                "SUCCESS",
                "Preserve this legacy row",
                None,
                "abc123",
            )
            chain_heads = (
                await session.execute(text("SELECT COUNT(*) FROM audit_chain_heads"))
            ).scalar_one()
            assert chain_heads == 0
    finally:
        await engine.dispose()


def test_new_case_defaults_valid_states_and_schema_validation():
    now = datetime.now(timezone.utc)
    default_case = ScreeningCase(case_id="CAS-NEW-01", created_by="u-1", created_at=now, updated_at=now)
    assert default_case.biometric_consent_granted is False
    assert default_case.biometric_consent_status == "NOT_REQUESTED"
    assert default_case.biometric_consent_version == 0
    assert default_case.biometric_consent_at is None
    assert default_case.biometric_consent_withdrawn_at is None
    assert default_case.biometric_erasure_status == "NONE"

    granted_case = ScreeningCase(
        case_id="CAS-NEW-02",
        created_by="u-1",
        biometric_consent_granted=True,
        biometric_consent_at=now,
        biometric_consent_granted_by="u-1",
        created_at=now,
        updated_at=now,
    )
    assert granted_case.biometric_consent_status == "GRANTED"
    assert granted_case.biometric_consent_version == 1
    assert granted_case.biometric_consent_at == now

    withdrawn_case = ScreeningCase(
        case_id="CAS-NEW-03",
        created_by="u-1",
        status="COMPLETED",
        final_risk_level="REQUIRES_REVIEW",
        legal_hold=False,
        biometric_consent_granted=False,
        biometric_consent_at=now,
        biometric_consent_status="WITHDRAWN",
        biometric_consent_version=2,
        biometric_consent_granted_by="u-1",
        biometric_consent_withdrawn_at=now,
        biometric_consent_withdrawn_by="u-1",
        biometric_consent_withdrawal_reason="Applicant requested erasure (Aadhaar: 2345 6789 0123)",
        biometric_erasure_status="ERASED",
        created_at=now,
        updated_at=now,
    )
    parsed_withdrawn = CaseResponse.model_validate(withdrawn_case)
    assert parsed_withdrawn.biometric_consent_status == BiometricConsentStatus.WITHDRAWN
    assert parsed_withdrawn.biometric_consent_version == 2
    assert parsed_withdrawn.biometric_consent_at == now
    assert parsed_withdrawn.biometric_erasure_status == BiometricErasureStatus.ERASED
    assert "[REDACTED_AADHAAR]" in (parsed_withdrawn.biometric_consent_withdrawal_reason or "")
    assert "2345 6789 0123" not in (parsed_withdrawn.biometric_consent_withdrawal_reason or "")

    # Backward compatibility: legacy dict omitting new lifecycle fields
    legacy_true_dict = {
        "case_id": "CAS-DICT-OLD",
        "created_by": "u-1",
        "status": "COMPLETED",
        "final_risk_level": "REQUIRES_REVIEW",
        "biometric_consent_granted": True,
        "biometric_consent_at": now,
        "created_at": now,
        "updated_at": now,
        "documents": [],
    }
    legacy_resp = CaseResponse.model_validate(legacy_true_dict)
    assert legacy_resp.biometric_consent_status == BiometricConsentStatus.GRANTED
    assert legacy_resp.biometric_consent_version == 1
    assert legacy_resp.biometric_erasure_status == BiometricErasureStatus.NONE

    legacy_orm_stub = SimpleNamespace(
        case_id="CAS-STUB",
        title="Stub",
        created_by="u-1",
        assigned_to=None,
        status="PENDING",
        final_risk_level="INCONCLUSIVE",
        trust_score=None,
        summary_notes=None,
        biometric_consent_granted=True,
        biometric_consent_at=now,
        legal_hold=False,
        legal_hold_reason=None,
        legal_hold_at=None,
        retention_expires_at=None,
        created_at=now,
        updated_at=now,
        documents=[],
        analysis=None,
    )
    stub_resp = CaseResponse.model_validate(legacy_orm_stub)
    assert stub_resp.biometric_consent_status == BiometricConsentStatus.GRANTED
    assert stub_resp.biometric_consent_version == 1

    # Invalid lifecycle statuses rejected
    for bad_status in ("REVOKED", "UNKNOWN", "", "pending"):
        with pytest.raises(ValidationError):
            CaseResponse.model_validate({**legacy_true_dict, "biometric_consent_status": bad_status})
        with pytest.raises(ValidationError):
            BiometricConsentLifecycleState.model_validate({"biometric_consent_status": bad_status})

    # Contradictory consent status / flag / version combinations rejected
    with pytest.raises(ValidationError):
        CaseResponse.model_validate({**legacy_true_dict, "biometric_consent_status": "WITHDRAWN"})
    with pytest.raises(ValidationError):
        CaseResponse.model_validate({**legacy_true_dict, "biometric_consent_status": "NOT_REQUESTED"})
    with pytest.raises(ValidationError):
        CaseResponse.model_validate(
            {**legacy_true_dict, "biometric_consent_granted": False, "biometric_consent_status": "GRANTED"}
        )
    with pytest.raises(ValidationError):
        CaseResponse.model_validate(
            {**legacy_true_dict, "biometric_consent_granted": True, "biometric_consent_status": "GRANTED", "biometric_consent_version": 0}
        )
    with pytest.raises(ValidationError):
        CaseResponse.model_validate(
            {**legacy_true_dict, "biometric_consent_granted": False, "biometric_consent_status": "WITHDRAWN", "biometric_consent_version": 0}
        )
    with pytest.raises(ValidationError):
        BiometricConsentLifecycleState.model_validate(
            {"biometric_consent_granted": False, "biometric_consent_status": "GRANTED", "biometric_consent_version": 1}
        )
    with pytest.raises(ValidationError):
        BiometricConsentLifecycleState.model_validate(
            {"biometric_consent_granted": True, "biometric_consent_status": "GRANTED", "biometric_consent_version": 0}
        )

    # Direct SQL update setting biometric_consent_granted=False on ORM row whose status is still GRANTED
    # must fail closed in CaseResponse (never emit GRANTED when granted=False)
    sql_revoked_orm = ScreeningCase(
        case_id="CAS-SQL-REV",
        created_by="u-1",
        status="COMPLETED",
        final_risk_level="REQUIRES_REVIEW",
        legal_hold=False,
        biometric_consent_granted=False,
        biometric_consent_status="GRANTED",
        biometric_consent_version=1,
        created_at=now,
        updated_at=now,
    )
    sql_revoked_resp = CaseResponse.model_validate(sql_revoked_orm)
    assert sql_revoked_resp.biometric_consent_granted is False
    assert sql_revoked_resp.biometric_consent_status == BiometricConsentStatus.WITHDRAWN
    assert sql_revoked_resp.biometric_consent_version == 1

    # Invalid erasure statuses rejected
    with pytest.raises(ValidationError):
        CaseResponse.model_validate({**legacy_true_dict, "biometric_erasure_status": "DELETED_FOREVER"})

    # Negative / bool / null / invalid versions rejected
    for bad_ver in (-1, -42, True, False, None, 1.5, "abc"):
        with pytest.raises(ValidationError):
            CaseResponse.model_validate({**legacy_true_dict, "biometric_consent_version": bad_ver})
        with pytest.raises(ValidationError):
            BiometricConsentEventCreate(
                case_id="CAS-NEW-01",
                action=BiometricConsentAction.GRANTED,
                status_before=BiometricConsentStatus.NOT_REQUESTED,
                status_after=BiometricConsentStatus.GRANTED,
                consent_version=bad_ver,
            )

    # Withdrawal reason > 255 characters rejected (never silently truncated past validation)
    with pytest.raises(ValidationError):
        CaseResponse.model_validate(
            {**legacy_true_dict, "biometric_consent_withdrawal_reason": "r" * 256}
        )
    with pytest.raises(ValidationError):
        BiometricConsentEventCreate(
            case_id="CAS-NEW-01",
            action=BiometricConsentAction.WITHDRAWN,
            status_before=BiometricConsentStatus.GRANTED,
            status_after=BiometricConsentStatus.WITHDRAWN,
            consent_version=2,
            reason="r" * 256,
        )

    # Valid BiometricConsentEventCreate schema rejects invalid action / inconsistent status_after
    with pytest.raises(ValidationError):
        BiometricConsentEventCreate(
            case_id="CAS-NEW-01",
            action="MODIFIED",
            status_before=BiometricConsentStatus.GRANTED,
            status_after=BiometricConsentStatus.WITHDRAWN,
            consent_version=2,
        )
    with pytest.raises(ValidationError):
        BiometricConsentEventCreate(
            case_id="CAS-NEW-01",
            action=BiometricConsentAction.WITHDRAWN,
            status_before=BiometricConsentStatus.GRANTED,
            status_after=BiometricConsentStatus.GRANTED,
            consent_version=2,
        )

    # Client input schemas forbid server-controlled consent lifecycle fields
    for forbidden_payload in (
        {"title": "Spoof", "biometric_consent_version": 99},
        {"title": "Spoof", "biometric_consent_status": "WITHDRAWN"},
        {"title": "Spoof", "biometric_consent_granted_by": "adm-1"},
        {"title": "Spoof", "biometric_consent_withdrawn_by": "adm-1"},
        {"title": "Spoof", "biometric_consent_withdrawn_at": now},
        {"title": "Spoof", "biometric_consent_withdrawal_reason": "Injected"},
        {"title": "Spoof", "biometric_erasure_status": "ERASED"},
        {"title": "Spoof", "biometric_consent_at": now},
    ):
        with pytest.raises(ValidationError):
            CaseCreate.model_validate(forbidden_payload)
        with pytest.raises(ValidationError):
            CaseUpdate.model_validate(forbidden_payload)


@pytest.mark.asyncio
async def test_biometric_consent_event_fk_integrity_immutability_and_pg_ddl():
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        echo=False,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine.sync_engine, "connect")
    def _enable_sqlite_fk(dbapi_conn, _record):
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

        async with AsyncSession(engine, expire_on_commit=False) as session:
            user = User(
                id="usr-cons-1",
                name="Consent Actor",
                email="actor@example.com",
                role=UserRole.INVESTIGATOR.value,
                password_hash=get_password_hash(f"Test!{secrets.token_hex(8)}9A"),
                is_active=True,
            )
            session.add(user)
            await session.commit()

            case = ScreeningCase(
                case_id="CAS-EVT-01",
                title="Event Integrity Case",
                created_by=user.id,
                biometric_consent_granted=True,
                biometric_consent_granted_by=user.id,
            )
            session.add(case)
            await session.commit()

            evt_grant = BiometricConsentEvent(
                case_id=case.case_id,
                action=BiometricConsentAction.GRANTED.value,
                status_before=BiometricConsentStatus.NOT_REQUESTED.value,
                status_after=BiometricConsentStatus.GRANTED.value,
                consent_version=1,
                actor_user_id=user.id,
                reason="Initial consent recorded via intake modal",
                retention_action=BiometricConsentRetentionAction.NONE.value,
                legal_hold_active=False,
            )
            evt_withdraw = BiometricConsentEvent(
                case_id=case.case_id,
                action=BiometricConsentAction.WITHDRAWN.value,
                status_before=BiometricConsentStatus.GRANTED.value,
                status_after=BiometricConsentStatus.WITHDRAWN.value,
                consent_version=2,
                actor_user_id=user.id,
                reason="Subject contacted user@example.com for biometric withdrawal",
                retention_action=BiometricConsentRetentionAction.IMMEDIATE_BIOMETRIC_PURGE.value,
                legal_hold_active=True,
            )
            session.add_all([evt_grant, evt_withdraw])
            await session.commit()
            grant_event_id = evt_grant.id

            evt_resp = BiometricConsentEventResponse.model_validate(evt_withdraw)
            assert evt_resp.action == BiometricConsentAction.WITHDRAWN
            assert evt_resp.consent_version == 2
            assert "[REDACTED_EMAIL]" in (evt_resp.reason or "")
            assert "user@example.com" not in (evt_resp.reason or "")
            assert evt_resp.legal_hold_active is True

            # FK integrity: non-existent case_id must fail cleanly
            bad_fk = BiometricConsentEvent(
                case_id="CAS-DOES-NOT-EXIST",
                action=BiometricConsentAction.GRANTED.value,
                status_before=BiometricConsentStatus.NOT_REQUESTED.value,
                status_after=BiometricConsentStatus.GRANTED.value,
                consent_version=1,
                actor_user_id=user.id,
            )
            session.add(bad_fk)
            with pytest.raises(IntegrityError):
                await session.commit()
            await session.rollback()

            # Append-only immutability: ORM instance mutation or deletion forbidden
            loaded = (
                await session.execute(select(BiometricConsentEvent).where(BiometricConsentEvent.id == grant_event_id))
            ).scalars().first()
            assert loaded is not None

            loaded.reason = "Tampered reason"
            with pytest.raises(ImmutableConsentEventError):
                await session.flush()
            await session.rollback()

            loaded_del = (
                await session.execute(select(BiometricConsentEvent).where(BiometricConsentEvent.id == grant_event_id))
            ).scalars().first()
            await session.delete(loaded_del)
            with pytest.raises(ImmutableConsentEventError):
                await session.flush()
            await session.rollback()

            # Append-only immutability: bulk ORM, Session.query, bulk_update_mappings, and Connection Table DML forbidden
            with pytest.raises(ImmutableConsentEventError):
                await session.execute(
                    update(BiometricConsentEvent)
                    .where(BiometricConsentEvent.id == grant_event_id)
                    .values(reason="Bulk tamper")
                )
            with pytest.raises(ImmutableConsentEventError):
                await session.execute(delete(BiometricConsentEvent).where(BiometricConsentEvent.id == grant_event_id))
            with pytest.raises(ImmutableConsentEventError):
                await session.run_sync(
                    lambda sync_s: sync_s.bulk_update_mappings(
                        BiometricConsentEvent, [{"id": grant_event_id, "reason": "Bulk mapping tamper"}]
                    )
                )
            with pytest.raises(ImmutableConsentEventError):
                await session.run_sync(
                    lambda sync_s: sync_s.query(BiometricConsentEvent)
                    .filter_by(id=grant_event_id)
                    .update({"reason": "Query tamper"})
                )
            with pytest.raises(ImmutableConsentEventError):
                await session.run_sync(
                    lambda sync_s: sync_s.query(BiometricConsentEvent).filter_by(id=grant_event_id).delete()
                )
            with pytest.raises(ImmutableConsentEventError):
                await session.execute(
                    BiometricConsentEvent.__table__.update()
                    .where(BiometricConsentEvent.__table__.c.id == grant_event_id)
                    .values(reason="Table update tamper")
                )
            with pytest.raises(ImmutableConsentEventError):
                await session.execute(
                    BiometricConsentEvent.__table__.delete().where(
                        BiometricConsentEvent.__table__.c.id == grant_event_id
                    )
                )

        async with engine.begin() as direct_conn:
            with pytest.raises(ImmutableConsentEventError):
                await direct_conn.execute(
                    BiometricConsentEvent.__table__.delete().where(
                        BiometricConsentEvent.__table__.c.id == grant_event_id
                    )
                )
            with pytest.raises(ImmutableConsentEventError):
                await direct_conn.execute(
                    BiometricConsentEvent.__table__.update()
                    .where(BiometricConsentEvent.__table__.c.id == grant_event_id)
                    .values(reason="Conn update tamper")
                )

        # PostgreSQL DDL compile compatibility check (compile check only, not live Postgres execution)
        pg_dialect = postgresql.dialect()
        cases_ddl = str(CreateTable(Base.metadata.tables["cases"]).compile(dialect=pg_dialect))
        events_ddl = str(CreateTable(Base.metadata.tables["biometric_consent_events"]).compile(dialect=pg_dialect))
        assert "DATETIME" not in cases_ddl.upper()
        assert "DATETIME" not in events_ddl.upper()
        assert "biometric_consent_status" in cases_ddl
        assert "biometric_consent_version" in cases_ddl
        assert "biometric_erasure_status" in cases_ddl
        assert "FOREIGN KEY(case_id) REFERENCES cases (case_id) ON DELETE CASCADE" in events_ddl
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_existing_case_api_schema_compatibility_and_spoof_rejection():
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        echo=False,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    session_local = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    admin_email = f"stage2a_adm_{secrets.token_hex(4)}@example.com"
    admin_pw = f"Adm2A!{secrets.token_hex(8)}9A"
    async with session_local() as seed:
        seed.add(
            User(
                name="Stage2A Admin",
                email=admin_email,
                role=UserRole.ADMINISTRATOR.value,
                password_hash=get_password_hash(admin_pw),
                is_active=True,
            )
        )
        await seed.commit()

    prev_override = fastapi_app.dependency_overrides.get(get_db)

    async def _override():
        async with session_local() as session:
            try:
                yield session
                await session.commit()
            except Exception:
                await session.rollback()
                raise

    fastapi_app.dependency_overrides[get_db] = _override
    try:
        async with AsyncClient(transport=ASGITransport(app=fastapi_app), base_url="http://testserver") as client:
            login = await login_with_email_otp(client, admin_email, admin_pw)
            assert login.status_code == 200
            hdr = {"Authorization": f"Bearer {login.json()['access_token']}"}

            # Case without consent -> NOT_REQUESTED, version 0, erasure NONE
            res_default = await client.post("/api/v1/cases", json={"title": "Default Consent"}, headers=hdr)
            assert res_default.status_code == 200
            body_default = res_default.json()
            assert body_default["biometric_consent_granted"] is False
            assert body_default["biometric_consent_status"] == "NOT_REQUESTED"
            assert body_default["biometric_consent_version"] == 0
            assert body_default["biometric_erasure_status"] == "NONE"

            # Case with consent=True -> GRANTED, version 1, timestamp set
            res_granted = await client.post(
                "/api/v1/cases",
                json={"title": "Granted Consent", "biometric_consent_granted": True},
                headers=hdr,
            )
            assert res_granted.status_code == 200
            body_granted = res_granted.json()
            assert body_granted["biometric_consent_granted"] is True
            assert body_granted["biometric_consent_status"] == "GRANTED"
            assert body_granted["biometric_consent_version"] == 1
            assert body_granted["biometric_consent_at"] is not None
            assert body_granted["biometric_erasure_status"] == "NONE"

            # Client attempting to forge server-controlled consent lifecycle fields is rejected (422)
            spoof_res = await client.post(
                "/api/v1/cases",
                json={
                    "title": "Spoof Attempt",
                    "biometric_consent_version": 9,
                    "biometric_erasure_status": "ERASED",
                },
                headers=hdr,
            )
            assert spoof_res.status_code == 422
    finally:
        if prev_override is not None:
            fastapi_app.dependency_overrides[get_db] = prev_override
        else:
            fastapi_app.dependency_overrides.pop(get_db, None)
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
        await engine.dispose()

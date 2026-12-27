import asyncio
import os
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import delete, select, text, update
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

import app.models  # noqa: F401
from app.core.crypto import crypto_service
from app.models.audit import AuditLog
from app.models.audit_chain_head import AuditChainHead
from app.models.audit_legacy_anchor import AuditLegacyAnchor
from app.services.security.audit_service import (
    AuditService,
    _canonical_audit_payload,
    _audit_snapshot_fingerprint,
    audit_service,
)


_AUDIT_FIELDS = (
    "id",
    "sequence_num",
    "user_id",
    "user_name",
    "user_role",
    "action",
    "resource",
    "status",
    "ip_address",
    "details",
    "prev_hash",
    "entry_hash",
    "timestamp",
)


def _record_values(row):
    return tuple(getattr(row, field) for field in _AUDIT_FIELDS)


async def _seed_migration_database(engine):
    session_factory = async_sessionmaker(
        bind=engine,
        class_=AsyncSession,
        expire_on_commit=False,
    )
    async with engine.begin() as conn:
        await conn.run_sync(
            lambda sync_conn: AuditLog.__table__.create(sync_conn, checkfirst=True)
        )
        await conn.run_sync(
            lambda sync_conn: AuditChainHead.__table__.create(sync_conn, checkfirst=True)
        )
        await conn.run_sync(
            lambda sync_conn: AuditLegacyAnchor.__table__.create(sync_conn, checkfirst=True)
        )

    async with session_factory() as session:
        head = AuditChainHead(
            chain_name="audit",
            last_sequence=0,
            last_hash="0" * 64,
        )
        session.add(head)
        await session.flush()
        previous_hash = "0" * 64
        chained_rows = []
        chain_time = datetime(2026, 8, 1, tzinfo=timezone.utc)
        for sequence in range(1, 95):
            timestamp = chain_time + timedelta(seconds=sequence)
            action = "PRE_MIGRATION_CHAIN_ENTRY"
            resource = f"chain-{sequence}"
            details = f"verified-existing-entry-{sequence}"
            timestamp_iso = timestamp.replace(microsecond=0).isoformat()
            payload = _canonical_audit_payload(
                sequence,
                previous_hash,
                timestamp_iso,
                action,
                None,
                resource,
                "SUCCESS",
                details,
                canonical_version=1,
            )
            entry_hash = crypto_service.compute_chain_hmac(payload)
            chained_rows.append(
                AuditLog(
                    id=f"chained-audit-{sequence:03d}",
                    sequence_num=sequence,
                    action=action,
                    resource=resource,
                    status="SUCCESS",
                    details=details,
                    prev_hash=previous_hash,
                    entry_hash=entry_hash,
                    timestamp=timestamp,
                    canonical_version=None,
                )
            )
            previous_hash = entry_hash
        session.add_all(chained_rows)
        head.last_sequence = 94
        head.last_hash = previous_hash
        legacy_time = datetime(2026, 9, 4, 12, 0, tzinfo=timezone.utc)
        legacy_rows = [
            AuditLog(
                id=f"legacy-audit-{index:02d}",
                user_id=f"synthetic-user-{index:02d}",
                user_name=f"Synthetic User {index:02d}",
                user_role="INVESTIGATOR",
                action="LEGACY_TEST_EVENT",
                resource=f"synthetic-resource-{index:02d}",
                status="SUCCESS",
                ip_address=f"192.0.2.{index + 1}",
                details=f"synthetic legacy event {index:02d}",
                timestamp=legacy_time + timedelta(minutes=index),
            )
            for index in range(12)
        ]
        session.add_all(legacy_rows)
        await session.commit()

    async with session_factory() as session:
        original_rows = (
            await session.execute(select(AuditLog).order_by(AuditLog.id.asc()))
        ).scalars().all()
        legacy_rows = [row for row in original_rows if row.sequence_num is None]
        chained_rows = [row for row in original_rows if row.sequence_num is not None]
        expected = {
            "legacy_count": len(legacy_rows),
            "legacy_fingerprint": _audit_snapshot_fingerprint(legacy_rows),
            "chained_count": len(chained_rows),
            "chained_fingerprint": _audit_snapshot_fingerprint(chained_rows),
        }
        snapshot = {
            "rows": {row.id: _record_values(row) for row in original_rows},
            "chained_hashes": [
                row.entry_hash
                for row in sorted(chained_rows, key=lambda item: item.sequence_num)
            ],
        }
    return session_factory, expected, snapshot


def _use_expected_snapshot(monkeypatch, expected):
    import app.services.security.audit_service as audit_module

    monkeypatch.setattr(
        audit_module, "_EXPECTED_LEGACY_AUDIT_RECORD_COUNT", expected["legacy_count"]
    )
    monkeypatch.setattr(
        audit_module,
        "_EXPECTED_LEGACY_AUDIT_FINGERPRINT_SHA256",
        expected["legacy_fingerprint"],
    )
    monkeypatch.setattr(
        audit_module, "_EXPECTED_AUDIT_CHAIN_PREFIX_COUNT", expected["chained_count"]
    )
    monkeypatch.setattr(
        audit_module,
        "_EXPECTED_AUDIT_CHAIN_PREFIX_FINGERPRINT_SHA256",
        expected["chained_fingerprint"],
    )


@pytest.fixture
def sqlite_engine(tmp_path):
    async def create():
        database_file = tmp_path / "legacy_audit.sqlite"
        return create_async_engine(
            f"sqlite+aiosqlite:///{database_file.as_posix()}",
            connect_args={"check_same_thread": False, "timeout": 5.0},
        )

    return create


@pytest.mark.asyncio
async def test_legacy_audit_anchor_preserves_rows_and_existing_chain(
    sqlite_engine, monkeypatch
):
    import app.database.session as database_session

    engine = await sqlite_engine()
    try:
        session_factory, expected, snapshot = await _seed_migration_database(engine)
        _use_expected_snapshot(monkeypatch, expected)

        await database_session._migrate_legacy_audit_history(engine)

        async with session_factory() as session:
            rows = (
                await session.execute(select(AuditLog).order_by(AuditLog.id.asc()))
            ).scalars().all()
            after = {row.id: _record_values(row) for row in rows}
            for row_id, values in snapshot["rows"].items():
                assert after[row_id] == values

            chained = sorted(
                (row for row in rows if row.sequence_num is not None),
                key=lambda row: row.sequence_num,
            )
            assert [row.sequence_num for row in chained[:94]] == list(range(1, 95))
            assert all(row.canonical_version is None for row in chained[:94])
            assert [row.entry_hash for row in chained[:94]] == snapshot["chained_hashes"]
            anchor_event = chained[94]
            assert anchor_event.sequence_num == 95
            assert anchor_event.canonical_version == 2
            assert anchor_event.action == "LEGACY_AUDIT_HISTORY_ANCHORED"
            assert anchor_event.prev_hash == chained[93].entry_hash
            assert anchor_event.entry_hash

            anchor = (
                await session.execute(
                    select(AuditLegacyAnchor).where(
                        AuditLegacyAnchor.anchor_key == "legacy-audit-v1"
                    )
                )
            ).scalars().one()
            assert anchor.record_count == 12
            assert anchor.status == "ANCHORED_UNVERIFIED"
            assert anchor.audit_event_id == anchor_event.id
            head = (
                await session.execute(
                    select(AuditChainHead).where(AuditChainHead.chain_name == "audit")
                )
            ).scalars().one()
            assert head.last_sequence == 95
            assert head.last_hash == anchor_event.entry_hash

            verification = await audit_service.verify_audit_chain(session)
            assert verification["valid"] is True
            assert verification["chain_status"] == "VERIFIED"
            assert verification["cryptographically_verified_entries"] == 95
            assert verification["legacy_history"] == {
                "status": "ANCHORED_UNVERIFIED",
                "record_count": 12,
                "cryptographically_verified": False,
            }
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_legacy_audit_anchor_is_idempotent_and_serialized_on_sqlite(
    sqlite_engine, monkeypatch
):
    import app.database.session as database_session

    engine = await sqlite_engine()
    try:
        session_factory, expected, _ = await _seed_migration_database(engine)
        _use_expected_snapshot(monkeypatch, expected)
        await asyncio.gather(
            database_session._migrate_legacy_audit_history(engine),
            database_session._migrate_legacy_audit_history(engine),
        )
        await database_session._migrate_legacy_audit_history(engine)

        async with session_factory() as session:
            anchors = (
                await session.execute(
                    select(AuditLegacyAnchor).where(
                        AuditLegacyAnchor.anchor_key == "legacy-audit-v1"
                    )
                )
            ).scalars().all()
            assert len(anchors) == 1
            anchor_events = (
                await session.execute(
                    select(AuditLog).where(
                        AuditLog.action == "LEGACY_AUDIT_HISTORY_ANCHORED"
                    )
                )
            ).scalars().all()
            assert len(anchor_events) == 1
            assert anchor_events[0].sequence_num == 95
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_legacy_audit_migration_rolls_back_anchor_head_and_event(
    sqlite_engine, monkeypatch
):
    import app.database.session as database_session

    engine = await sqlite_engine()
    try:
        session_factory, expected, snapshot = await _seed_migration_database(engine)
        _use_expected_snapshot(monkeypatch, expected)

        async def fail_final_verification(_db):
            return {"valid": False, "message": "injected verification failure"}

        with monkeypatch.context() as patch:
            patch.setattr(
                AuditService,
                "verify_audit_chain",
                staticmethod(fail_final_verification),
            )
            with pytest.raises(RuntimeError, match="failed verification"):
                await database_session._migrate_legacy_audit_history(engine)

        async with session_factory() as session:
            assert (
                await session.execute(select(AuditLegacyAnchor))
            ).scalars().all() == []
            assert (
                await session.execute(
                    select(AuditLog).where(
                        AuditLog.action == "LEGACY_AUDIT_HISTORY_ANCHORED"
                    )
                )
            ).scalars().all() == []
            head = (
                await session.execute(
                    select(AuditChainHead).where(AuditChainHead.chain_name == "audit")
                )
            ).scalars().one()
            assert head.last_sequence == 94
            assert head.last_hash == snapshot["chained_hashes"][-1]
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_legacy_audit_migration_rejects_changed_legacy_snapshot(
    sqlite_engine, monkeypatch
):
    import app.database.session as database_session

    engine = await sqlite_engine()
    try:
        session_factory, expected, _ = await _seed_migration_database(engine)
        _use_expected_snapshot(monkeypatch, expected)
        async with session_factory() as session:
            conn = await session.connection()
            await conn.exec_driver_sql(
                "UPDATE audit_logs SET details = 'changed after approved snapshot' WHERE id = 'legacy-audit-00'"
            )
            await session.commit()

        with pytest.raises(RuntimeError, match="differs from the approved migration snapshot"):
            await database_session._migrate_legacy_audit_history(engine)

        async with session_factory() as session:
            assert (
                await session.execute(select(AuditLegacyAnchor))
            ).scalars().all() == []
            assert (
                await session.execute(
                    select(AuditLog).where(
                        AuditLog.action == "LEGACY_AUDIT_HISTORY_ANCHORED"
                    )
                )
            ).scalars().all() == []
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_legacy_audit_migration_rejects_corrupted_chained_record(
    sqlite_engine, monkeypatch
):
    import app.database.session as database_session

    engine = await sqlite_engine()
    try:
        session_factory, expected, _ = await _seed_migration_database(engine)
        _use_expected_snapshot(monkeypatch, expected)
        async with session_factory() as session:
            conn = await session.connection()
            await conn.exec_driver_sql(
                "UPDATE audit_logs SET entry_hash = ? WHERE sequence_num = 94",
                ("f" * 64,),
            )
            await session.commit()

        with pytest.raises(RuntimeError, match="existing chain is invalid"):
            await database_session._migrate_legacy_audit_history(engine)

        async with session_factory() as session:
            assert (
                await session.execute(select(AuditLegacyAnchor))
            ).scalars().all() == []
            assert (
                await session.execute(
                    select(AuditLog).where(
                        AuditLog.action == "LEGACY_AUDIT_HISTORY_ANCHORED"
                    )
                )
            ).scalars().all() == []
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_migration_rejects_missing_legacy_snapshot_before_first_anchor(
    sqlite_engine, monkeypatch
):
    import app.database.session as database_session

    engine = await sqlite_engine()
    try:
        session_factory, expected, _ = await _seed_migration_database(engine)
        _use_expected_snapshot(monkeypatch, expected)
        async with session_factory() as session:
            conn = await session.connection()
            await conn.exec_driver_sql("DELETE FROM audit_logs WHERE sequence_num IS NULL")
            await session.commit()

        with pytest.raises(RuntimeError, match="Approved legacy audit records are missing"):
            await database_session._migrate_legacy_audit_history(engine)

        async with session_factory() as session:
            assert (
                await session.execute(select(AuditLegacyAnchor))
            ).scalars().all() == []
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_verification_rejects_missing_anchor_metadata_with_legacy_rows(
    sqlite_engine, monkeypatch
):
    import app.database.session as database_session

    engine = await sqlite_engine()
    try:
        session_factory, expected, _ = await _seed_migration_database(engine)
        _use_expected_snapshot(monkeypatch, expected)
        await database_session._migrate_legacy_audit_history(engine)
        async with session_factory() as session:
            await session.execute(delete(AuditLegacyAnchor))
            await session.commit()

        async with session_factory() as session:
            verification = await audit_service.verify_audit_chain(session)
            assert verification["valid"] is False
            assert verification["legacy_history"]["status"] == "UNANCHORED"
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_verification_rejects_all_legacy_rows_removed_after_anchoring(
    sqlite_engine, monkeypatch
):
    import app.database.session as database_session

    engine = await sqlite_engine()
    try:
        session_factory, expected, _ = await _seed_migration_database(engine)
        _use_expected_snapshot(monkeypatch, expected)
        await database_session._migrate_legacy_audit_history(engine)
        async with session_factory() as session:
            conn = await session.connection()
            await conn.exec_driver_sql("DELETE FROM audit_logs WHERE sequence_num IS NULL")
            await session.commit()

        async with session_factory() as session:
            verification = await audit_service.verify_audit_chain(session)
            assert verification["valid"] is False
            assert verification["legacy_history"]["status"] == "ANCHOR_SOURCE_MISSING"
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_verification_rejects_legacy_attribution_field_changes(
    sqlite_engine, monkeypatch
):
    import app.database.session as database_session

    engine = await sqlite_engine()
    try:
        session_factory, expected, _ = await _seed_migration_database(engine)
        _use_expected_snapshot(monkeypatch, expected)
        await database_session._migrate_legacy_audit_history(engine)
        async with session_factory() as session:
            conn = await session.connection()
            await conn.exec_driver_sql(
                "UPDATE audit_logs SET user_name = 'Altered Legacy Name' WHERE id = 'legacy-audit-00'"
            )
            await session.commit()

        async with session_factory() as session:
            verification = await audit_service.verify_audit_chain(session)
            assert verification["valid"] is False
            assert verification["legacy_history"]["status"] == "ANCHOR_MISMATCH"
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_verification_rejects_original_chained_attribution_field_changes(
    sqlite_engine, monkeypatch
):
    import app.database.session as database_session

    engine = await sqlite_engine()
    try:
        session_factory, expected, _ = await _seed_migration_database(engine)
        _use_expected_snapshot(monkeypatch, expected)
        await database_session._migrate_legacy_audit_history(engine)
        async with session_factory() as session:
            conn = await session.connection()
            await conn.exec_driver_sql(
                "UPDATE audit_logs SET user_role = 'ALTERED_ROLE' WHERE sequence_num = 1"
            )
            await session.commit()

        async with session_factory() as session:
            verification = await audit_service.verify_audit_chain(session)
            assert verification["valid"] is False
            assert verification["legacy_history"]["status"] == "ANCHOR_MISMATCH"
    finally:
        await engine.dispose()


@pytest.mark.parametrize("field", ["user_name", "user_role", "ip_address"])
@pytest.mark.asyncio
async def test_new_entry_hmac_covers_all_attribution_fields(
    field, sqlite_engine, monkeypatch
):
    import app.database.session as database_session

    engine = await sqlite_engine()
    try:
        session_factory, expected, _ = await _seed_migration_database(engine)
        _use_expected_snapshot(monkeypatch, expected)
        await database_session._migrate_legacy_audit_history(engine)
        async with session_factory() as session:
            conn = await session.connection()
            await conn.exec_driver_sql(
                f"UPDATE audit_logs SET {field} = 'Altered Anchor Attribution' WHERE sequence_num = 95"
            )
            await session.commit()

        async with session_factory() as session:
            verification = await audit_service.verify_audit_chain(session)
            assert verification["valid"] is False
            assert verification["chain_status"] == "FAILED"
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_verification_rejects_missing_legacy_rows_and_anchor_metadata(
    sqlite_engine, monkeypatch
):
    import app.database.session as database_session

    engine = await sqlite_engine()
    try:
        session_factory, expected, _ = await _seed_migration_database(engine)
        _use_expected_snapshot(monkeypatch, expected)
        await database_session._migrate_legacy_audit_history(engine)

        async with session_factory() as session:
            conn = await session.connection()
            await conn.exec_driver_sql("DELETE FROM audit_logs WHERE sequence_num IS NULL")
            await session.execute(delete(AuditLegacyAnchor))
            await session.commit()

        async with session_factory() as session:
            verification = await audit_service.verify_audit_chain(session)
            assert verification["valid"] is False
            assert verification["legacy_history"]["status"] == "ANCHOR_METADATA_MISSING"
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_verification_rejects_legacy_record_changed_after_anchoring(
    sqlite_engine, monkeypatch
):
    import app.database.session as database_session

    engine = await sqlite_engine()
    try:
        session_factory, expected, _ = await _seed_migration_database(engine)
        _use_expected_snapshot(monkeypatch, expected)
        await database_session._migrate_legacy_audit_history(engine)

        async with session_factory() as session:
            conn = await session.connection()
            await conn.exec_driver_sql(
                "UPDATE audit_logs SET details = 'tampered after anchoring' WHERE id = 'legacy-audit-00'"
            )
            await session.commit()

        async with session_factory() as session:
            verification = await audit_service.verify_audit_chain(session)
            assert verification["valid"] is False
            assert verification["legacy_history"]["status"] == "ANCHOR_MISMATCH"
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_audit_verification_api_separates_verified_chain_from_legacy(
    client, admin_headers, monkeypatch
):
    import app.api.v1.audit as audit_api

    async def verification_response(_db):
        return {
            "valid": True,
            "checked_entries": 95,
            "cryptographically_verified_entries": 95,
            "chain_status": "VERIFIED",
            "legacy_history": {
                "status": "ANCHORED_UNVERIFIED",
                "record_count": 12,
                "cryptographically_verified": False,
            },
            "message": "Chained records verified; legacy records remain unverified.",
        }

    monkeypatch.setattr(
        audit_api.audit_service, "verify_audit_chain", verification_response
    )
    response = await client.get(
        "/api/v1/audit/verify-chain",
        headers=admin_headers,
    )
    assert response.status_code == 200
    body = response.json()
    assert body["chain_status"] == "VERIFIED"
    assert body["cryptographically_verified_entries"] == 95
    assert body["legacy_history"]["status"] == "ANCHORED_UNVERIFIED"
    assert body["legacy_history"]["cryptographically_verified"] is False


@pytest.mark.asyncio
async def test_postgresql_legacy_audit_migration_is_concurrent_and_idempotent(
    monkeypatch,
):
    import app.database.session as database_session

    raw_url = os.getenv("SENTINEL_TEST_POSTGRES_URL")
    if not raw_url:
        pytest.skip("SENTINEL_TEST_POSTGRES_URL is not configured.")

    schema_name = f"sentinel_legacy_audit_{uuid.uuid4().hex}"
    url = make_url(raw_url)
    if url.drivername in {"postgres", "postgresql"}:
        url = url.set(drivername="postgresql+asyncpg")
    root_engine = create_async_engine(url)
    test_engine = None
    schema_created = False
    try:
        async with root_engine.begin() as conn:
            await conn.execute(text(f'CREATE SCHEMA "{schema_name}"'))
            schema_created = True
        test_engine = create_async_engine(
            url,
            connect_args={"server_settings": {"search_path": schema_name}},
        )
        session_factory, expected, _ = await _seed_migration_database(test_engine)
        _use_expected_snapshot(monkeypatch, expected)

        await asyncio.gather(
            database_session._migrate_legacy_audit_history(test_engine),
            database_session._migrate_legacy_audit_history(test_engine),
        )

        async with session_factory() as session:
            verification = await audit_service.verify_audit_chain(session)
            assert verification["valid"] is True
            assert verification["cryptographically_verified_entries"] == 95
            assert verification["legacy_history"]["status"] == "ANCHORED_UNVERIFIED"
    finally:
        if test_engine is not None:
            await test_engine.dispose()
        if schema_created:
            async with root_engine.begin() as conn:
                await conn.execute(text(f'DROP SCHEMA "{schema_name}" CASCADE'))
        await root_engine.dispose()

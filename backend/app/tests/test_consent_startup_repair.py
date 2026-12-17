"""Regression tests for startup consent repair, audit, erasure state and retention sweep."""

from datetime import datetime, timezone

import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401 - register all ORM tables on Base.metadata
from app.database.base import Base
from app.database.session import _ensure_schema_columns
from app.models.audit import AuditLog
from app.models.case import ScreeningCase
from app.models.consent import BiometricConsentEvent, BiometricErasureStatus
from app.models.document import Document
from app.services.security.retention_service import retention_service

REPAIR_ACTION = "BIOMETRIC_CONSENT_STATE_REPAIRED"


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


async def _insert_case(conn, case_id, *, granted, status, version, erasure="NONE", legal_hold=False, is_deleted=False):
    await conn.execute(
        text(
            "INSERT INTO cases (case_id, title, created_by, status, final_risk_level, "
            "biometric_consent_granted, biometric_consent_status, biometric_consent_version, "
            "biometric_erasure_status, legal_hold, is_deleted) "
            "VALUES (:case_id, NULL, 'u-system', 'COMPLETED', 'REQUIRES_REVIEW', "
            ":granted, :status, :version, :erasure, :legal_hold, :is_deleted)"
        ),
        {
            "case_id": case_id,
            "granted": granted,
            "status": status,
            "version": version,
            "erasure": erasure,
            "legal_hold": legal_hold,
            "is_deleted": is_deleted,
        },
    )


async def _insert_document(conn, document_id, case_id, doc_type, *, legal_hold=False, is_deleted=False):
    await conn.execute(
        text(
            "INSERT INTO documents (document_id, case_id, original_filename, storage_path, "
            "mime_type, file_size, sha256_hash, doc_type, processing_status, legal_hold, is_deleted) "
            "VALUES (:document_id, :case_id, :filename, '', 'image/png', 10, :sha, "
            ":doc_type, 'PROCESSED', :legal_hold, :is_deleted)"
        ),
        {
            "document_id": document_id,
            "case_id": case_id,
            "filename": f"{doc_type.lower()}.png",
            "sha": "a" * 64,
            "doc_type": doc_type,
            "legal_hold": legal_hold,
            "is_deleted": is_deleted,
        },
    )


@pytest.mark.asyncio
async def test_startup_repairs_granted_false_flag_with_system_audit_and_pending_erasure():
    engine = await _make_engine()
    try:
        async with engine.begin() as conn:
            await _insert_case(conn, "CAS-DRIFT-1", granted=False, status="GRANTED", version=0)
            await _insert_case(
                conn, "CAS-DRIFT-HOLD", granted=False, status="GRANTED", version=4, legal_hold=True
            )
            await _insert_case(conn, "CAS-DRIFT-ERASED", granted=False, status="GRANTED", version=2, erasure="ERASED")
            await _insert_case(conn, "CAS-LEGACY-TRUE", granted=True, status="NOT_REQUESTED", version=0)
            await _insert_case(conn, "CAS-LEGACY-FALSE", granted=False, status="NOT_REQUESTED", version=0)

        async with engine.begin() as conn:
            repairs = await _ensure_schema_columns(conn)

        assert {r["case_id"] for r in repairs} == {"CAS-DRIFT-1", "CAS-DRIFT-HOLD", "CAS-DRIFT-ERASED"}

        async with async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)() as session:
            d1 = (await session.execute(select(ScreeningCase).where(ScreeningCase.case_id == "CAS-DRIFT-1"))).scalars().first()
            hold = (
                await session.execute(select(ScreeningCase).where(ScreeningCase.case_id == "CAS-DRIFT-HOLD"))
            ).scalars().first()
            erased = (
                await session.execute(select(ScreeningCase).where(ScreeningCase.case_id == "CAS-DRIFT-ERASED"))
            ).scalars().first()
            legacy_true = (
                await session.execute(select(ScreeningCase).where(ScreeningCase.case_id == "CAS-LEGACY-TRUE"))
            ).scalars().first()
            legacy_false = (
                await session.execute(select(ScreeningCase).where(ScreeningCase.case_id == "CAS-LEGACY-FALSE"))
            ).scalars().first()

            # Repaired fail-closed, never GRANTED.
            for repaired in (d1, hold, erased):
                assert repaired.biometric_consent_status == "WITHDRAWN"
                assert repaired.biometric_consent_granted is False
                assert repaired.biometric_consent_version >= 1
                # No fabricated human withdrawal metadata or event.
                assert repaired.biometric_consent_withdrawn_at is None
                assert repaired.biometric_consent_withdrawn_by is None
                assert repaired.biometric_consent_withdrawal_reason is None

            # Pending erasure, legal hold preserved, verified ERASED not downgraded.
            assert d1.biometric_erasure_status == BiometricErasureStatus.PENDING.value
            assert hold.biometric_erasure_status == BiometricErasureStatus.SUSPENDED_LEGAL_HOLD.value
            assert erased.biometric_erasure_status == BiometricErasureStatus.ERASED.value

            # Unrelated legacy rows keep their expected values.
            assert legacy_true.biometric_consent_status == "GRANTED"
            assert legacy_true.biometric_consent_version == 1
            assert legacy_false.biometric_consent_status == "NOT_REQUESTED"
            assert legacy_false.biometric_consent_version == 0

            # No consent withdrawal event was invented.
            events = (await session.execute(select(BiometricConsentEvent))).scalars().all()
            assert events == []

            audit_rows = (
                await session.execute(select(AuditLog).where(AuditLog.action == REPAIR_ACTION))
            ).scalars().all()
            assert len(audit_rows) == 3
            by_resource = {row.resource: row for row in audit_rows}
            assert set(by_resource) == {"CAS-DRIFT-1", "CAS-DRIFT-HOLD", "CAS-DRIFT-ERASED"}
            for row in audit_rows:
                assert row.user_id is None
                assert row.user_name == "SYSTEM"
                assert row.user_role == "SYSTEM"
                assert row.status == "SUCCESS"
                assert "status_before=GRANTED" in row.details
                assert "granted_before=False" in row.details
                assert "repaired_to=WITHDRAWN" in row.details
                assert "No human actor, withdrawal reason, or consent withdrawal event was recorded." in row.details
            assert "version_before=0" in by_resource["CAS-DRIFT-1"].details
            assert "erasure_before=NONE" in by_resource["CAS-DRIFT-1"].details
            assert "erasure_after=PENDING" in by_resource["CAS-DRIFT-1"].details
            assert "erasure_after=SUSPENDED_LEGAL_HOLD" in by_resource["CAS-DRIFT-HOLD"].details

            # Repeated startup is idempotent and creates no duplicate audit rows.
            async with engine.begin() as conn:
                second_repairs = await _ensure_schema_columns(conn)
            assert second_repairs == []
            again = (
                await session.execute(select(AuditLog).where(AuditLog.action == REPAIR_ACTION))
            ).scalars().all()
            assert len(again) == 3
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_startup_repairs_withdrawn_stale_grant_with_system_audit_and_erasure_state():
    engine = await _make_engine()
    try:
        async with engine.begin() as conn:
            # Stale grant on a WITHDRAWN row: must stay WITHDRAWN (never re-granted).
            await _insert_case(conn, "CAS-WD-STALE", granted=True, status="WITHDRAWN", version=0)
            await _insert_case(
                conn, "CAS-WD-HOLD", granted=True, status="WITHDRAWN", version=3, legal_hold=True
            )
            await _insert_case(conn, "CAS-WD-ERASED", granted=True, status="WITHDRAWN", version=2, erasure="ERASED")
            await _insert_case(
                conn, "CAS-WD-PARTIAL", granted=True, status="WITHDRAWN", version=2, erasure="PARTIAL_FAILURE"
            )
            # WITHDRAWN with version 0 but no stale grant: version normalised and audited.
            await _insert_case(conn, "CAS-WD-VERSION", granted=False, status="WITHDRAWN", version=0)
            # Unrelated rows must not be touched.
            await _insert_case(conn, "CAS-WD-CLEAN", granted=False, status="WITHDRAWN", version=5, erasure="ERASED")
            await _insert_case(conn, "CAS-OTHER", granted=True, status="GRANTED", version=1)

        async with engine.begin() as conn:
            repairs = await _ensure_schema_columns(conn)

        repaired_ids = {r["case_id"] for r in repairs}
        assert repaired_ids == {
            "CAS-WD-STALE", "CAS-WD-HOLD", "CAS-WD-ERASED", "CAS-WD-PARTIAL", "CAS-WD-VERSION"
        }

        async with async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)() as session:
            cases = {
                c.case_id: c
                for c in (await session.execute(select(ScreeningCase))).scalars().all()
            }

            for case_id in ("CAS-WD-STALE", "CAS-WD-HOLD", "CAS-WD-ERASED", "CAS-WD-PARTIAL", "CAS-WD-VERSION"):
                repaired = cases[case_id]
                # Ordering preserved: a WITHDRAWN row is never re-granted by statement 3.
                assert repaired.biometric_consent_status == "WITHDRAWN"
                assert repaired.biometric_consent_granted is False
                assert repaired.biometric_consent_version >= 1
                # No fabricated human withdrawal metadata.
                assert repaired.biometric_consent_withdrawn_at is None
                assert repaired.biometric_consent_withdrawn_by is None
                assert repaired.biometric_consent_withdrawal_reason is None

            assert cases["CAS-WD-STALE"].biometric_erasure_status == BiometricErasureStatus.PENDING.value
            assert cases["CAS-WD-HOLD"].biometric_erasure_status == BiometricErasureStatus.SUSPENDED_LEGAL_HOLD.value
            assert cases["CAS-WD-ERASED"].biometric_erasure_status == BiometricErasureStatus.ERASED.value
            assert cases["CAS-WD-PARTIAL"].biometric_erasure_status == BiometricErasureStatus.PARTIAL_FAILURE.value
            assert cases["CAS-WD-VERSION"].biometric_erasure_status == BiometricErasureStatus.PENDING.value

            # Untouched rows keep their state.
            assert cases["CAS-WD-CLEAN"].biometric_erasure_status == BiometricErasureStatus.ERASED.value
            assert cases["CAS-OTHER"].biometric_consent_status == "GRANTED"
            assert cases["CAS-OTHER"].biometric_consent_granted is True

            # No consent event was invented.
            assert (await session.execute(select(BiometricConsentEvent))).scalars().all() == []

            audit_rows = (
                await session.execute(select(AuditLog).where(AuditLog.action == REPAIR_ACTION))
            ).scalars().all()
            by_resource = {row.resource: row for row in audit_rows}
            assert set(by_resource) == repaired_ids
            for row in audit_rows:
                assert row.user_id is None
                assert row.user_name == "SYSTEM"
                assert row.user_role == "SYSTEM"
                assert row.status == "SUCCESS"
                assert "status_before=WITHDRAWN" in row.details
                assert "repaired_to=WITHDRAWN" in row.details
                assert "granted_after=false" in row.details
                assert "No human actor, withdrawal reason, or consent withdrawal event was recorded." in row.details

            stale = by_resource["CAS-WD-STALE"].details
            assert "trigger=WITHDRAWN_STALE_GRANT_OR_VERSION" in stale
            assert "granted_before=True" in stale
            assert "version_before=0" in stale
            assert "erasure_before=NONE" in stale
            assert "erasure_after=PENDING" in stale
            assert "trigger=WITHDRAWN_VERSION_NORMALISED" in by_resource["CAS-WD-VERSION"].details
            assert "erasure_after=SUSPENDED_LEGAL_HOLD" in by_resource["CAS-WD-HOLD"].details
            assert "erasure_after=ERASED" in by_resource["CAS-WD-ERASED"].details
            assert "erasure_after=PARTIAL_FAILURE" in by_resource["CAS-WD-PARTIAL"].details

            # Repeated startup is idempotent and adds no duplicate audit rows.
            async with engine.begin() as conn:
                assert await _ensure_schema_columns(conn) == []
            assert (
                await session.execute(select(AuditLog).where(AuditLog.action == REPAIR_ACTION))
            ).scalars().all().__len__() == len(repaired_ids)
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_retention_sweep_processes_pending_erasure_preserves_holds_and_non_biometric_evidence():
    engine = await _make_engine()
    try:
        async with engine.begin() as conn:
            await _insert_case(conn, "CAS-PENDING", granted=False, status="WITHDRAWN", version=2, erasure="PENDING")
            await _insert_document(conn, "DOC-SELFIE-PENDING", "CAS-PENDING", "LIVE_SELFIE")
            await _insert_document(conn, "DOC-PASSPORT-PENDING", "CAS-PENDING", "PASSPORT")

            await _insert_case(
                conn, "CAS-HELD", granted=False, status="WITHDRAWN", version=2,
                erasure="SUSPENDED_LEGAL_HOLD", legal_hold=True,
            )
            await _insert_document(conn, "DOC-SELFIE-HELD", "CAS-HELD", "LIVE_SELFIE", legal_hold=True)

        async with async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)() as session:
            result = await retention_service.run_purge_cycle(
                session, force=True, now=datetime.now(timezone.utc)
            )

            pending_case = (
                await session.execute(select(ScreeningCase).where(ScreeningCase.case_id == "CAS-PENDING"))
            ).scalars().first()
            held_case = (
                await session.execute(select(ScreeningCase).where(ScreeningCase.case_id == "CAS-HELD"))
            ).scalars().first()
            docs = {
                d.document_id: d
                for d in (await session.execute(select(Document))).scalars().all()
            }

            # PENDING case is picked up and its unheld selfie is disposed with verified status.
            assert "CAS-PENDING" in {item["case_id"] for item in result["withdrawn_biometrics_disposed"]}
            assert docs["DOC-SELFIE-PENDING"].is_deleted is True
            assert docs["DOC-SELFIE-PENDING"].deletion_reason == "BIOMETRIC_CONSENT_WITHDRAWN"
            assert pending_case.biometric_erasure_status == BiometricErasureStatus.ERASED.value

            # Non-biometric evidence is preserved.
            assert docs["DOC-PASSPORT-PENDING"].is_deleted is False
            pending_summary = next(
                item["summary"] for item in result["withdrawn_biometrics_disposed"] if item["case_id"] == "CAS-PENDING"
            )
            assert pending_summary["non_biometric_documents_preserved"] == 1

            # Legal hold is preserved: no deletion, erasure stays suspended.
            assert docs["DOC-SELFIE-HELD"].is_deleted is False
            assert held_case.biometric_erasure_status == BiometricErasureStatus.SUSPENDED_LEGAL_HOLD.value
    finally:
        await engine.dispose()

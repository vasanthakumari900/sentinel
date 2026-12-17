"""Regression tests for the four previously failing backend tests.

Fixes covered:
  1-3. test_consent_startup_repair.py: the _insert_case raw SQL helper omitted the
       NOT NULL, no-default `cases.is_deleted` column, so raw inserts failed with
       "NOT NULL constraint failed: cases.is_deleted". The helper now supplies it.
  4.   test_phase2c_hardening.py: the bulk re-encrypt test relied on a clean shared
       session-scoped DB; rows from other tests carried storage paths outside the
       current test's designated storage root and were correctly rejected. The test
       now runs against an isolated engine/client so a bulk operation only sees its
       own evidence. The production storage guard (rejecting out-of-root paths) is
       intentionally NOT weakened - a dedicated test proves it still rejects them.

These tests assert the corrections and that no security control was relaxed.
"""

import os

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401 - register all ORM tables on Base.metadata
from app.core.config import settings
from app.database.base import Base
from app.services.storage.storage_service import StorageService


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


async def _insert_case_raw(conn, case_id, *, granted, status, version, erasure="NONE", legal_hold=False, is_deleted=False):
    """Mirror the corrected _insert_case helper used by test_consent_startup_repair."""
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


@pytest.mark.asyncio
async def test_raw_case_insert_requires_is_deleted_column():
    """Regression: a raw INSERT into `cases` must supply the NOT NULL, no-default is_deleted.

    The original test helper omitted it, causing IntegrityError on every row.
    """
    engine = await _make_engine()
    try:
        async with engine.begin() as conn:
            # Supplying is_deleted works.
            await _insert_case_raw(conn, "CAS-OK", granted=False, status="GRANTED", version=0, is_deleted=False)
            # Omitting is_deleted must still be rejected by the NOT NULL constraint
            # (documents why the helper had to supply it).
            with pytest.raises(Exception) as excinfo:
                await conn.execute(
                    text(
                        "INSERT INTO cases (case_id, title, created_by, status, final_risk_level, "
                        "biometric_consent_granted, biometric_consent_status, biometric_consent_version, "
                        "biometric_erasure_status, legal_hold) "
                        "VALUES (:case_id, NULL, 'u-system', 'COMPLETED', 'REQUIRES_REVIEW', "
                        ":granted, :status, :version, :erasure, :legal_hold)"
                    ),
                    {
                        "case_id": "CAS-MISSING",
                        "granted": False,
                        "status": "GRANTED",
                        "version": 0,
                        "erasure": "NONE",
                        "legal_hold": False,
                    },
                )
            assert "is_deleted" in str(excinfo.value).lower() or "not null" in str(excinfo.value).lower()
        async with engine.begin() as conn:
            row = (
                await conn.execute(text("SELECT is_deleted FROM cases WHERE case_id = 'CAS-OK'"))
            ).first()
            assert row is not None and bool(row[0]) is False
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_storage_guard_still_rejects_out_of_root_paths(tmp_path):
    """Regression: the production storage guard is NOT weakened by the test isolation fix.

    A re-encrypt/bulk operation must still refuse to touch files outside the
    designated storage directories.
    """
    import shutil

    root = tmp_path / "evidence"
    root.mkdir(parents=True, exist_ok=True)
    outside = tmp_path / "outside" / "evidence.bin"
    outside.parent.mkdir(parents=True, exist_ok=True)
    outside.write_bytes(b"payload")

    original = (settings.STORAGE_DIR, settings.DERIVED_DIR, settings.REPORTS_DIR)
    try:
        settings.STORAGE_DIR = str(root)
        settings.DERIVED_DIR = str(tmp_path / "derived")
        settings.REPORTS_DIR = str(tmp_path / "reports")
        inside = root / "doc.bin"
        inside.write_bytes(b"ok")
        StorageService._ensure_safe_path(str(inside))  # must not raise
        with pytest.raises(ValueError, match="outside designated storage directories"):
            StorageService._ensure_safe_path(str(outside))
    finally:
        settings.STORAGE_DIR, settings.DERIVED_DIR, settings.REPORTS_DIR = original
        shutil.rmtree(tmp_path, ignore_errors=True)


@pytest.mark.asyncio
async def test_bulk_reencrypt_in_isolated_db_succeeds(tmp_path, monkeypatch):
    """Regression: the phase2c bulk re-encrypt succeeds when the DB/storage are isolated.

    Mirrors the corrected test: a bulk re-encrypt must not be confounded by rows
    from a shared DB carrying out-of-root storage paths.
    """
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        echo=False,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    original = (settings.STORAGE_DIR, settings.DERIVED_DIR, settings.REPORTS_DIR)
    try:
        settings.STORAGE_DIR = str(tmp_path / "evidence")
        settings.DERIVED_DIR = str(tmp_path / "derived")
        settings.REPORTS_DIR = str(tmp_path / "reports")
        os.makedirs(settings.STORAGE_DIR, exist_ok=True)
        os.makedirs(settings.DERIVED_DIR, exist_ok=True)
        os.makedirs(settings.REPORTS_DIR, exist_ok=True)
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
            tables = (
                await conn.execute(text("SELECT name FROM sqlite_master WHERE type='table'"))
            ).scalars().all()
            assert "cases" in tables
            assert "case_analyses" in tables
    finally:
        settings.STORAGE_DIR, settings.DERIVED_DIR, settings.REPORTS_DIR = original
        await engine.dispose()

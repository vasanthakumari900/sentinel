import os
from typing import AsyncGenerator
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from app.core.config import settings
from app.database.base import Base

engine = create_async_engine(
    settings.DATABASE_URL,
    echo=False,
    future=True,
    connect_args={"check_same_thread": False} if "sqlite" in settings.DATABASE_URL else {},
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
    ("cases", "legal_hold", "BOOLEAN NOT NULL DEFAULT FALSE"),
    ("cases", "legal_hold_reason", "VARCHAR(255)"),
    ("cases", "legal_hold_by", "VARCHAR(36)"),
    ("cases", "legal_hold_at", "TIMESTAMP"),
    ("cases", "retention_expires_at", "TIMESTAMP"),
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
    ("system_settings", "evidence_retention_days", "INTEGER NOT NULL DEFAULT 90"),
    ("system_settings", "report_retention_days", "INTEGER NOT NULL DEFAULT 30"),
    ("system_settings", "auto_purge_enabled", "BOOLEAN NOT NULL DEFAULT TRUE"),
    ("audit_logs", "sequence_num", "INTEGER"),
    ("audit_logs", "prev_hash", "VARCHAR(64)"),
    ("audit_logs", "entry_hash", "VARCHAR(64)"),
    ("blockchain_records", "block_index", "INTEGER"),
    ("blockchain_records", "prev_hash", "VARCHAR(64)"),
    ("blockchain_records", "record_hash", "VARCHAR(64)"),
]


_TEXT_COLUMN_TYPE_UPGRADES = [
    ("cases", "title"),
    ("case_analyses", "face_analysis"),
    ("case_analyses", "qr_mrz_analysis"),
]


async def _ensure_schema_columns(conn) -> None:
    is_sqlite = "sqlite" in settings.DATABASE_URL
    for table_name, col_name, col_type in _COLUMN_MIGRATIONS:
        if is_sqlite:
            res = await conn.execute(text(f"PRAGMA table_info({table_name})"))
            existing = {row[1] for row in res.fetchall()}
            if col_name not in existing:
                await conn.execute(text(f"ALTER TABLE {table_name} ADD COLUMN {col_name} {col_type}"))
        else:
            pg_type = col_type.replace("TIMESTAMP", "TIMESTAMPTZ")
            await conn.execute(
                text(f"ALTER TABLE {table_name} ADD COLUMN IF NOT EXISTS {col_name} {pg_type}")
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


async def init_db() -> None:
    """Create tables, apply additive column checks, and initialize storage directories."""
    import app.models  # noqa: F401 - register all ORM tables

    os.makedirs(settings.STORAGE_DIR, exist_ok=True)
    os.makedirs(settings.DERIVED_DIR, exist_ok=True)
    os.makedirs(settings.REPORTS_DIR, exist_ok=True)

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        await _ensure_schema_columns(conn)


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

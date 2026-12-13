import os
from typing import Any, AsyncGenerator, Dict, List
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


async def _ensure_schema_columns(conn) -> List[Dict[str, Any]]:
    is_sqlite = conn.dialect.name == "sqlite"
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

    from app.models.consent import BiometricErasureStatus

    await conn.execute(
        text("CREATE INDEX IF NOT EXISTS ix_cases_biometric_consent_status ON cases (biometric_consent_status)")
    )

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

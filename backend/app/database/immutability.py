"""Shared ORM, Core, raw-SQL, and cross-dialect DB-trigger immutability controls (Phase D.1).

Protects all four append-only evidentiary/audit tables:
- `trust_assessments` (Phase C)
- `case_decisions` (Phase B/B.1)
- `biometric_consent_events` (Stage 2A/2B)
- `audit_logs` (HMAC audit chain)

Also blocks hard `DELETE` of `cases` rows that carry protected historical records
in `trust_assessments`, `case_decisions`, or `biometric_consent_events` so legitimate
retention flows must use soft-delete (`is_deleted = True`).
"""
import re
from typing import Dict, Tuple

from sqlalchemy import event, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session
from sqlalchemy.sql.dml import Delete, Update
from sqlalchemy.sql.elements import TextClause

APPEND_ONLY_TABLES: Tuple[str, ...] = (
    "trust_assessments",
    "case_decisions",
    "biometric_consent_events",
    "audit_logs",
)

PROTECTED_CASE_CHILD_TABLES: Tuple[str, ...] = (
    "trust_assessments",
    "case_decisions",
    "biometric_consent_events",
)


class ImmutableAuditLogError(RuntimeError):
    """Raised when application code attempts to mutate or delete an AuditLog row."""


_SQL_COMMENT_RE = re.compile(r"--[^\n]*|/\*.*?\*/", re.DOTALL)
_SQL_STRING_RE = re.compile(r"'(?:''|[^'])*'")
_APPEND_ONLY_SQL_RE = re.compile(
    r"(?:^|;)\s*(?:UPDATE|DELETE\s+FROM|TRUNCATE(?:\s+TABLE)?)\s+"
    r"(?:[\"`\[]?[a-zA-Z0-9_]+[\"`\]]?\.)?"
    r"[\"`\[]?(trust_assessments|case_decisions|biometric_consent_events|audit_logs)[\"`\]]?(?=\s|;|$)",
    re.IGNORECASE,
)

_LISTENERS_REGISTERED = False


def _error_for_table(table_name: str, detail: str) -> Exception:
    # Lazy imports avoid circular dependency with model modules.
    if table_name == "biometric_consent_events":
        from app.models.consent import ImmutableConsentEventError

        return ImmutableConsentEventError(detail)
    if table_name == "case_decisions":
        from app.models.decision import ImmutableDecisionError

        return ImmutableDecisionError(detail)
    if table_name == "trust_assessments":
        from app.models.trust_assessment import ImmutableTrustAssessmentError

        return ImmutableTrustAssessmentError(detail)
    return ImmutableAuditLogError(detail)


def _strip_sql_literals_and_comments(sql_text: str) -> str:
    cleaned = _SQL_COMMENT_RE.sub(" ", sql_text)
    cleaned = _SQL_STRING_RE.sub("''", cleaned)
    return cleaned


def _detect_raw_sql_mutation(sql_text: str) -> str | None:
    stripped = _strip_sql_literals_and_comments(sql_text or "")
    match = _APPEND_ONLY_SQL_RE.search(stripped)
    return match.group(1).lower() if match else None


def register_append_only_listeners() -> None:
    """Register idempotent SQLAlchemy session and engine immutability listeners once."""
    global _LISTENERS_REGISTERED
    if _LISTENERS_REGISTERED:
        return
    _LISTENERS_REGISTERED = True

    @event.listens_for(Session, "do_orm_execute")
    def _block_bulk_append_only_dml(execute_state) -> None:
        if execute_state.is_update or execute_state.is_delete:
            statement = execute_state.statement
            table = getattr(statement, "table", None)
            if table is not None and table.name in APPEND_ONLY_TABLES:
                raise _error_for_table(
                    table.name,
                    f"{table.name} table is append-only; bulk ORM UPDATE/DELETE is forbidden.",
                )
        elif isinstance(execute_state.statement, TextClause):
            target = _detect_raw_sql_mutation(str(execute_state.statement.text))
            if target is not None:
                raise _error_for_table(
                    target,
                    f"{target} table is append-only; raw SQL UPDATE/DELETE/TRUNCATE is forbidden.",
                )

    @event.listens_for(Engine, "before_execute")
    def _block_engine_append_only_dml(conn, clauseelement, multiparams, params, execution_options) -> None:
        if isinstance(clauseelement, (Update, Delete)):
            target_table = getattr(clauseelement, "table", None)
            if target_table is not None and target_table.name in APPEND_ONLY_TABLES:
                raise _error_for_table(
                    target_table.name,
                    f"{target_table.name} table is append-only; Core UPDATE/DELETE is forbidden.",
                )
        elif isinstance(clauseelement, TextClause):
            target = _detect_raw_sql_mutation(str(clauseelement.text))
            if target is not None:
                raise _error_for_table(
                    target,
                    f"{target} table is append-only; raw SQL UPDATE/DELETE/TRUNCATE is forbidden.",
                )


def sqlite_trigger_ddl_statements() -> list[str]:
    """Idempotent SQLite BEFORE UPDATE / BEFORE DELETE append-only trigger DDL."""
    stmts: list[str] = []
    for tbl in APPEND_ONLY_TABLES:
        stmts.append(
            f"CREATE TRIGGER IF NOT EXISTS trg_{tbl}_no_update "
            f"BEFORE UPDATE ON {tbl} "
            f"BEGIN SELECT RAISE(ABORT, '{tbl} is append-only and cannot be updated'); END"
        )
        stmts.append(
            f"CREATE TRIGGER IF NOT EXISTS trg_{tbl}_no_delete "
            f"BEFORE DELETE ON {tbl} "
            f"BEGIN SELECT RAISE(ABORT, '{tbl} is append-only and cannot be deleted'); END"
        )
    exists_checks = " OR ".join(
        f"EXISTS (SELECT 1 FROM {child} WHERE case_id = OLD.case_id)"
        for child in PROTECTED_CASE_CHILD_TABLES
    )
    stmts.append(
        "CREATE TRIGGER IF NOT EXISTS trg_cases_no_hard_delete_with_history "
        "BEFORE DELETE ON cases "
        f"WHEN {exists_checks} "
        "BEGIN SELECT RAISE(ABORT, 'Cannot hard-delete case with protected verification history; use soft-delete (is_deleted=True)'); END"
    )
    return stmts


def sqlite_drop_trigger_ddl_statements() -> list[str]:
    stmts: list[str] = []
    for tbl in APPEND_ONLY_TABLES:
        stmts.append(f"DROP TRIGGER IF EXISTS trg_{tbl}_no_update")
        stmts.append(f"DROP TRIGGER IF EXISTS trg_{tbl}_no_delete")
    stmts.append("DROP TRIGGER IF EXISTS trg_cases_no_hard_delete_with_history")
    return stmts


def postgres_trigger_ddl_statements() -> list[str]:
    """Idempotent PostgreSQL trigger functions and BEFORE UPDATE/DELETE triggers."""
    stmts: list[str] = [
        """
        CREATE OR REPLACE FUNCTION sentinel_block_append_only_mutation()
        RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION '% is append-only and cannot be %d', TG_TABLE_NAME, lower(TG_OP);
        END;
        $$
        """.strip(),
        """
        CREATE OR REPLACE FUNCTION sentinel_block_case_hard_delete()
        RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF EXISTS (SELECT 1 FROM trust_assessments WHERE case_id = OLD.case_id)
               OR EXISTS (SELECT 1 FROM case_decisions WHERE case_id = OLD.case_id)
               OR EXISTS (SELECT 1 FROM biometric_consent_events WHERE case_id = OLD.case_id) THEN
                RAISE EXCEPTION 'Cannot hard-delete case % with protected verification history; use soft-delete (is_deleted=true)', OLD.case_id;
            END IF;
            RETURN OLD;
        END;
        $$
        """.strip(),
    ]
    for tbl in APPEND_ONLY_TABLES:
        stmts.append(f"DROP TRIGGER IF EXISTS trg_{tbl}_append_only ON {tbl}")
        stmts.append(
            f"CREATE TRIGGER trg_{tbl}_append_only "
            f"BEFORE UPDATE OR DELETE ON {tbl} "
            f"FOR EACH ROW EXECUTE FUNCTION sentinel_block_append_only_mutation()"
        )
    stmts.append("DROP TRIGGER IF EXISTS trg_cases_no_hard_delete_with_history ON cases")
    stmts.append(
        "CREATE TRIGGER trg_cases_no_hard_delete_with_history "
        "BEFORE DELETE ON cases "
        "FOR EACH ROW EXECUTE FUNCTION sentinel_block_case_hard_delete()"
    )
    return stmts


def postgres_drop_trigger_ddl_statements() -> list[str]:
    stmts: list[str] = []
    for tbl in APPEND_ONLY_TABLES:
        stmts.append(f"DROP TRIGGER IF EXISTS trg_{tbl}_append_only ON {tbl}")
    stmts.append("DROP TRIGGER IF EXISTS trg_cases_no_hard_delete_with_history ON cases")
    stmts.append("DROP FUNCTION IF EXISTS sentinel_block_append_only_mutation()")
    stmts.append("DROP FUNCTION IF EXISTS sentinel_block_case_hard_delete()")
    return stmts


def get_trigger_ddl_for_dialect(dialect_name: str) -> Dict[str, list[str]]:
    if dialect_name == "sqlite":
        return {
            "upgrade": sqlite_trigger_ddl_statements(),
            "downgrade": sqlite_drop_trigger_ddl_statements(),
        }
    if dialect_name == "postgresql":
        return {
            "upgrade": postgres_trigger_ddl_statements(),
            "downgrade": postgres_drop_trigger_ddl_statements(),
        }
    raise RuntimeError(f"Append-only triggers unsupported for dialect {dialect_name!r}.")


async def install_append_only_triggers(conn) -> None:
    """Idempotently install DB-level append-only triggers on SQLite or PostgreSQL."""
    dialect_name = conn.dialect.name
    if dialect_name not in ("sqlite", "postgresql"):
        return
    if dialect_name == "sqlite":
        existing_tables = {
            r[0]
            for r in (
                await conn.execute(text("SELECT name FROM sqlite_master WHERE type='table'"))
            ).fetchall()
        }
        if not set(APPEND_ONLY_TABLES).issubset(existing_tables) or "cases" not in existing_tables:
            return
    for ddl in get_trigger_ddl_for_dialect(dialect_name)["upgrade"]:
        await conn.execute(text(ddl))

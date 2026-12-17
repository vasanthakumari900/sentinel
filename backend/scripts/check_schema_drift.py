"""Read-only SQLAlchemy schema drift detector for SQLite and PostgreSQL.

Compares live database tables and columns against Base.metadata without
modifying data or schema. Exit code 0 = no drift; 1 = drift detected.
"""
import argparse
import json
import os
import sys
from typing import Any, Dict, List

from sqlalchemy import create_engine, inspect

BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

os.environ.setdefault("ENVIRONMENT", "test")

import app.models  # noqa: F401 - register all ORM models on Base.metadata
from app.database.base import Base


def _to_sync_url(raw_url: str) -> str:
    if raw_url.startswith("sqlite+aiosqlite://"):
        return raw_url.replace("sqlite+aiosqlite://", "sqlite://", 1)
    if raw_url.startswith("postgresql+asyncpg://"):
        return raw_url.replace("postgresql+asyncpg://", "postgresql+psycopg2://", 1)
    return raw_url


def detect_schema_drift(database_url: str) -> Dict[str, Any]:
    sync_url = _to_sync_url(database_url)
    connect_args = {"check_same_thread": False} if sync_url.startswith("sqlite") else {}
    engine = create_engine(sync_url, connect_args=connect_args)
    try:
        inspector = inspect(engine)
        live_tables = set(inspector.get_table_names()) - {"alembic_version"}
        expected_tables = set(Base.metadata.tables.keys())

        missing_tables = sorted(expected_tables - live_tables)
        extra_tables = sorted(live_tables - expected_tables)
        column_drift: Dict[str, Dict[str, List[str]]] = {}

        for table_name in sorted(expected_tables & live_tables):
            expected_cols = {c.name for c in Base.metadata.tables[table_name].columns}
            live_cols = {c["name"] for c in inspector.get_columns(table_name)}
            missing_cols = sorted(expected_cols - live_cols)
            extra_cols = sorted(live_cols - expected_cols)
            if missing_cols or extra_cols:
                column_drift[table_name] = {
                    "missing_columns": missing_cols,
                    "extra_columns": extra_cols,
                }

        has_drift = bool(missing_tables or extra_tables or column_drift)
        return {
            "has_drift": has_drift,
            "dialect": engine.dialect.name,
            "expected_table_count": len(expected_tables),
            "live_table_count": len(live_tables),
            "missing_tables": missing_tables,
            "extra_tables": extra_tables,
            "column_drift": column_drift,
        }
    finally:
        engine.dispose()


def main() -> int:
    parser = argparse.ArgumentParser(description="Check database schema drift against ORM metadata.")
    parser.add_argument("--database-url", required=True, help="SQLAlchemy URL (read-only check).")
    args = parser.parse_args()
    report = detect_schema_drift(args.database_url)
    print(json.dumps(report, indent=2))
    return 1 if report["has_drift"] else 0


if __name__ == "__main__":
    raise SystemExit(main())

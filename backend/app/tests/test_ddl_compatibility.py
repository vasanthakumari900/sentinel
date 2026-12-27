"""SQLite and PostgreSQL DDL compatibility and Alembic baseline parity regression tests."""
import importlib.util
import pathlib
import sys
import types

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.schema import CreateIndex, CreateTable

import app.models  # noqa: F401 - register all ORM models on Base.metadata
from app.database.base import Base

MIGRATIONS_DIR = pathlib.Path(__file__).resolve().parents[2] / "alembic" / "versions"


def _load_baseline_migration_objects():
    meta = sa.MetaData()
    created_tables = []
    created_indexes = []
    fake_alembic = types.ModuleType("alembic")

    class _FakeBatchOp:
        @staticmethod
        def drop_constraint(*args, **kwargs):
            return None

        @staticmethod
        def create_check_constraint(*args, **kwargs):
            return None

    class _FakeBatchCtx:
        def __enter__(self):
            return _FakeBatchOp

        def __exit__(self, *args):
            return False

    class _FakeOp:
        @staticmethod
        def create_table(name, *args):
            table = sa.Table(name, meta, *args)
            created_tables.append(table)
            return table

        @staticmethod
        def create_index(iname, tname, cols, unique=False):
            idx = sa.Index(iname, *[meta.tables[tname].c[c] for c in cols], unique=unique)
            created_indexes.append(idx)
            return idx

        @staticmethod
        def add_column(tname, col):
            meta.tables[tname].append_column(col)
            return col

        @staticmethod
        def batch_alter_table(*args, **kwargs):
            return _FakeBatchCtx()

        @staticmethod
        def drop_column(*args, **kwargs):
            return None

        @staticmethod
        def drop_index(*args, **kwargs):
            return None

        @staticmethod
        def drop_table(*args, **kwargs):
            return None

        @staticmethod
        def get_bind():
            return types.SimpleNamespace(dialect=sqlite.dialect())

        @staticmethod
        def execute(*args, **kwargs):
            return None

    fake_alembic.op = _FakeOp
    prev = sys.modules.get("alembic")
    sys.modules["alembic"] = fake_alembic
    try:
        for mig_file in sorted(MIGRATIONS_DIR.glob("*.py")):
            spec = importlib.util.spec_from_file_location(f"sentinel_mig_{mig_file.stem}", str(mig_file))
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            mod.upgrade()
    finally:
        if prev is not None:
            sys.modules["alembic"] = prev
        else:
            sys.modules.pop("alembic", None)
    return meta, created_tables, created_indexes


def test_no_boolean_column_uses_integer_server_default():
    for table in Base.metadata.sorted_tables:
        for col in table.columns:
            if isinstance(col.type, sa.Boolean) and col.server_default is not None:
                arg = getattr(col.server_default, "arg", None)
                rendered = str(arg).strip().lower()
                assert rendered not in {"0", "1", "'0'", "'1'"}, (
                    f"{table.name}.{col.name} uses PostgreSQL-incompatible integer server_default={rendered!r}"
                )


def test_risk_downgrade_blocked_default_compiles_for_sqlite_and_postgresql():
    cases_table = Base.metadata.tables["cases"]
    pg_ddl = str(CreateTable(cases_table).compile(dialect=postgresql.dialect()))
    sq_ddl = str(CreateTable(cases_table).compile(dialect=sqlite.dialect()))

    assert "risk_downgrade_blocked BOOLEAN DEFAULT false NOT NULL" in pg_ddl
    assert "risk_downgrade_blocked BOOLEAN DEFAULT 0 NOT NULL" in sq_ddl


def test_all_orm_tables_compile_and_create_cleanly_across_dialects():
    pg = postgresql.dialect()
    sq = sqlite.dialect()
    eng = sa.create_engine("sqlite:///:memory:")
    try:
        Base.metadata.create_all(eng)
        for table in Base.metadata.sorted_tables:
            assert str(CreateTable(table).compile(dialect=pg))
            assert str(CreateTable(table).compile(dialect=sq))
            for idx in table.indexes:
                assert str(CreateIndex(idx).compile(dialect=pg))
                assert str(CreateIndex(idx).compile(dialect=sq))
    finally:
        eng.dispose()


def test_alembic_0001_matches_orm_metadata_and_executes_on_sqlite():
    mig_meta, mig_tables, mig_indexes = _load_baseline_migration_objects()
    assert set(mig_meta.tables.keys()) == set(Base.metadata.tables.keys())

    for table_name, orm_table in Base.metadata.tables.items():
        mig_table = mig_meta.tables[table_name]
        assert {c.name for c in mig_table.columns} == {c.name for c in orm_table.columns}, (
            f"Column mismatch in Alembic baseline for table {table_name}"
        )

    pg = postgresql.dialect()
    eng = sa.create_engine("sqlite:///:memory:")
    try:
        with eng.begin() as conn:
            for table in mig_tables:
                assert str(CreateTable(table).compile(dialect=pg))
                conn.execute(CreateTable(table))
            for idx in mig_indexes:
                assert str(CreateIndex(idx).compile(dialect=pg))
                conn.execute(CreateIndex(idx))
    finally:
        eng.dispose()

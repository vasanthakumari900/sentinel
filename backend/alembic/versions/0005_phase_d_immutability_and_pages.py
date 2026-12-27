"""Add screening stage telemetry columns and DB-level append-only triggers (Phase D.1).

Revision ID: 0005_phase_d_immutability_and_pages
Revises: 0004_phase_c_trust_assessments
Create Date: 2026-12-27

Additive cross-dialect migration:
- Adds nullable screening stage metadata columns to `cases`.
- Installs idempotent BEFORE UPDATE / BEFORE DELETE append-only triggers on:
  `trust_assessments`, `case_decisions`, `biometric_consent_events`, `audit_logs`.
- Installs a BEFORE DELETE guard on `cases` preventing hard deletion when
  protected verification history exists (soft-delete via `is_deleted` remains supported).
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

from app.database.immutability import get_trigger_ddl_for_dialect

revision: str = "0005_phase_d_immutability_and_pages"
down_revision: Union[str, None] = "0004_phase_c_trust_assessments"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _dialect_name() -> str:
    bind = op.get_bind()
    return bind.dialect.name if bind is not None else "sqlite"


def upgrade() -> None:
    op.add_column("cases", sa.Column("screening_stage", sa.String(length=60), nullable=True))
    op.add_column("cases", sa.Column("screening_stage_detail", sa.String(length=255), nullable=True))
    op.add_column("cases", sa.Column("screening_stage_updated_at", sa.DateTime(timezone=True), nullable=True))

    ddl = get_trigger_ddl_for_dialect(_dialect_name())["upgrade"]
    for stmt in ddl:
        op.execute(sa.text(stmt))


def downgrade() -> None:
    ddl = get_trigger_ddl_for_dialect(_dialect_name())["downgrade"]
    for stmt in ddl:
        op.execute(sa.text(stmt))

    op.drop_column("cases", "screening_stage_updated_at")
    op.drop_column("cases", "screening_stage_detail")
    op.drop_column("cases", "screening_stage")

"""Add append-only case_decisions table for Phase B explainable decision framework.

Revision ID: 0002_phase_b_case_decisions
Revises: 0001_initial_schema
Create Date: 2026-12-26

Additive migration creating `case_decisions` (table #18). Does NOT alter or drop
any existing table, column, or record.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0002_phase_b_case_decisions"
down_revision: Union[str, None] = "0001_initial_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "case_decisions",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("case_id", sa.String(length=50), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("decision_type", sa.String(length=30), nullable=False),
        sa.Column("decision", sa.String(length=10), nullable=False),
        sa.Column("previous_decision", sa.String(length=10), nullable=True),
        sa.Column("decision_code", sa.String(length=80), nullable=False),
        sa.Column("decision_reason", sa.Text(), nullable=False),
        sa.Column("confidence_level", sa.String(length=30), nullable=False),
        sa.Column("policy_version", sa.String(length=40), nullable=False),
        sa.Column("evidence_summary", sa.JSON(), nullable=True),
        sa.Column("positive_evidence", sa.JSON(), nullable=True),
        sa.Column("negative_evidence", sa.JSON(), nullable=True),
        sa.Column("missing_evidence", sa.JSON(), nullable=True),
        sa.Column("conflicting_evidence", sa.JSON(), nullable=True),
        sa.Column("mandatory_review_reasons", sa.JSON(), nullable=True),
        sa.Column("rule_results", sa.JSON(), nullable=True),
        sa.Column("evidence_items", sa.JSON(), nullable=True),
        sa.Column("analysis_run_id", sa.String(length=36), nullable=True),
        sa.Column("trust_score_snapshot", sa.Float(), nullable=True),
        sa.Column("risk_level_snapshot", sa.String(length=40), nullable=True),
        sa.Column("decided_by", sa.String(length=36), nullable=True),
        sa.Column("decided_by_name", sa.String(length=120), nullable=True),
        sa.Column("decided_by_role", sa.String(length=40), nullable=True),
        sa.Column("review_comment", sa.Text(), nullable=True),
        sa.Column("override_reason", sa.Text(), nullable=True),
        sa.Column("supersedes_decision_id", sa.String(length=36), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("decision IN ('PASS', 'REVIEW', 'FAIL')", name="ck_case_decisions_outcome"),
        sa.CheckConstraint(
            "decision_type IN ('AUTOMATED', 'HUMAN_REVIEW', 'HUMAN_OVERRIDE')",
            name="ck_case_decisions_type",
        ),
        sa.CheckConstraint("version_number >= 1", name="ck_case_decisions_version_pos"),
        sa.ForeignKeyConstraint(["case_id"], ["cases.case_id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["decided_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("case_id", "version_number", name="uq_case_decisions_case_version"),
    )
    op.create_index("ix_case_decisions_case_id", "case_decisions", ["case_id"], unique=False)
    op.create_index("ix_case_decisions_version_number", "case_decisions", ["version_number"], unique=False)
    op.create_index("ix_case_decisions_decision", "case_decisions", ["decision"], unique=False)
    op.create_index("ix_case_decisions_policy_version", "case_decisions", ["policy_version"], unique=False)
    op.create_index("ix_case_decisions_created_at", "case_decisions", ["created_at"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_case_decisions_created_at", table_name="case_decisions")
    op.drop_index("ix_case_decisions_policy_version", table_name="case_decisions")
    op.drop_index("ix_case_decisions_decision", table_name="case_decisions")
    op.drop_index("ix_case_decisions_version_number", table_name="case_decisions")
    op.drop_index("ix_case_decisions_case_id", table_name="case_decisions")
    op.drop_table("case_decisions")

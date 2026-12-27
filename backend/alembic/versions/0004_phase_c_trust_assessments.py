"""Add append-only trust_assessments table for Phase C evidence-based trust scoring.

Revision ID: 0004_phase_c_trust_assessments
Revises: 0003_phase_b1_decision_hardening
Create Date: 2026-12-26

Additive migration creating `trust_assessments` (table #19). Preserves all
existing tables, rows, constraints, and indexes.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0004_phase_c_trust_assessments"
down_revision: Union[str, None] = "0003_phase_b1_decision_hardening"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "trust_assessments",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("case_id", sa.String(length=50), nullable=False),
        sa.Column("document_id", sa.String(length=36), nullable=True),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("trust_score", sa.Float(), nullable=True),
        sa.Column("score_interpretation", sa.String(length=50), nullable=False),
        sa.Column("evidence_completeness", sa.Float(), nullable=False),
        sa.Column("verification_coverage", sa.Float(), nullable=False),
        sa.Column("confidence_indicator", sa.String(length=30), nullable=False),
        sa.Column(
            "authenticity_verified",
            sa.Boolean(),
            server_default=sa.false(),
            nullable=False,
        ),
        sa.Column("category_scores", sa.JSON(), nullable=True),
        sa.Column("evidence_items", sa.JSON(), nullable=True),
        sa.Column("coverage_summary", sa.JSON(), nullable=True),
        sa.Column("limitations", sa.JSON(), nullable=True),
        sa.Column("policy_version", sa.String(length=40), nullable=False),
        sa.Column("engine_version", sa.String(length=40), nullable=False),
        sa.Column("source_screening_run_id", sa.String(length=36), nullable=True),
        sa.Column("source_decision_id", sa.String(length=36), nullable=True),
        sa.Column("previous_assessment_id", sa.String(length=36), nullable=True),
        sa.Column("created_by", sa.String(length=36), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("version_number >= 1", name="ck_trust_assessments_version_pos"),
        sa.CheckConstraint(
            "trust_score IS NULL OR (trust_score >= 0.0 AND trust_score <= 100.0)",
            name="ck_trust_assessments_score_range",
        ),
        sa.CheckConstraint(
            "evidence_completeness >= 0.0 AND evidence_completeness <= 100.0",
            name="ck_trust_assessments_completeness_range",
        ),
        sa.CheckConstraint(
            "verification_coverage >= 0.0 AND verification_coverage <= 100.0",
            name="ck_trust_assessments_coverage_range",
        ),
        sa.ForeignKeyConstraint(["case_id"], ["cases.case_id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("case_id", "version_number", name="uq_trust_assessments_case_version"),
    )
    op.create_index("ix_trust_assessments_case_id", "trust_assessments", ["case_id"], unique=False)
    op.create_index("ix_trust_assessments_document_id", "trust_assessments", ["document_id"], unique=False)
    op.create_index("ix_trust_assessments_version_number", "trust_assessments", ["version_number"], unique=False)
    op.create_index("ix_trust_assessments_policy_version", "trust_assessments", ["policy_version"], unique=False)
    op.create_index("ix_trust_assessments_created_at", "trust_assessments", ["created_at"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_trust_assessments_created_at", table_name="trust_assessments")
    op.drop_index("ix_trust_assessments_policy_version", table_name="trust_assessments")
    op.drop_index("ix_trust_assessments_version_number", table_name="trust_assessments")
    op.drop_index("ix_trust_assessments_document_id", table_name="trust_assessments")
    op.drop_index("ix_trust_assessments_case_id", table_name="trust_assessments")
    op.drop_table("trust_assessments")

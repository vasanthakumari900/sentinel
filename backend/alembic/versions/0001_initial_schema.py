"""Initial baseline schema matching ORM metadata (17 tables).

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-17

Reviewed baseline migration generated directly from app.database.base.Base.metadata.
Do NOT execute against pre-existing production databases without taking a verified
backup and checking schema drift first (see docs/BACKUP_AND_RECOVERY.md).
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0001_initial_schema"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'audit_chain_heads',
        sa.Column('chain_name', sa.String(length=50), nullable=False),
        sa.Column('last_sequence', sa.Integer(), nullable=False),
        sa.Column('last_hash', sa.String(length=64), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint('chain_name'),
    )
    op.create_table(
        'audit_legacy_anchors',
        sa.Column('anchor_key', sa.String(length=64), nullable=False),
        sa.Column('anchor_version', sa.Integer(), nullable=False),
        sa.Column('record_count', sa.Integer(), nullable=False),
        sa.Column('snapshot_fingerprint_sha256', sa.String(length=64), nullable=False),
        sa.Column('status', sa.String(length=32), nullable=False),
        sa.Column('anchored_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('chained_prefix_count', sa.Integer(), nullable=False),
        sa.Column('chained_prefix_fingerprint_sha256', sa.String(length=64), nullable=False),
        sa.Column('attribution_snapshot_fingerprint_sha256', sa.String(length=64), nullable=True),
        sa.Column('audit_event_id', sa.String(length=36), nullable=True),
        sa.PrimaryKeyConstraint('anchor_key'),
        sa.UniqueConstraint('audit_event_id'),
    )
    op.create_table(
        'audit_logs',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('sequence_num', sa.Integer(), nullable=True),
        sa.Column('user_id', sa.String(length=36), nullable=True),
        sa.Column('user_name', sa.String(length=100), nullable=True),
        sa.Column('user_role', sa.String(length=50), nullable=True),
        sa.Column('action', sa.String(length=100), nullable=False),
        sa.Column('resource', sa.String(length=100), nullable=True),
        sa.Column('status', sa.String(length=30), nullable=True),
        sa.Column('ip_address', sa.String(length=50), nullable=True),
        sa.Column('details', sa.String(), nullable=True),
        sa.Column('prev_hash', sa.String(length=64), nullable=True),
        sa.Column('entry_hash', sa.String(length=64), nullable=True),
        sa.Column('timestamp', sa.DateTime(timezone=True), nullable=True),
        sa.Column('canonical_version', sa.Integer(), nullable=True),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_audit_logs_action', 'audit_logs', ['action'], unique=False)
    op.create_index('ix_audit_logs_entry_hash', 'audit_logs', ['entry_hash'], unique=False)
    op.create_index('ix_audit_logs_sequence_num', 'audit_logs', ['sequence_num'], unique=False)
    op.create_index('ix_audit_logs_timestamp', 'audit_logs', ['timestamp'], unique=False)
    op.create_index('ix_audit_logs_user_id', 'audit_logs', ['user_id'], unique=False)
    op.create_table(
        'blockchain_records',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('block_index', sa.Integer(), nullable=True),
        sa.Column('document_id', sa.String(length=36), nullable=False),
        sa.Column('document_hash', sa.String(length=64), nullable=False),
        sa.Column('case_reference', sa.String(length=50), nullable=False),
        sa.Column('prev_hash', sa.String(length=64), nullable=True),
        sa.Column('record_hash', sa.String(length=64), nullable=True),
        sa.Column('tx_hash', sa.String(length=100), nullable=True),
        sa.Column('block_number', sa.Integer(), nullable=True),
        sa.Column('network', sa.String(length=50), nullable=True),
        sa.Column('verification_result', sa.String(length=50), nullable=True),
        sa.Column('integrity_status', sa.String(length=50), nullable=True),
        sa.Column('timestamp', sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_blockchain_records_block_index', 'blockchain_records', ['block_index'], unique=False)
    op.create_index('ix_blockchain_records_case_reference', 'blockchain_records', ['case_reference'], unique=False)
    op.create_index('ix_blockchain_records_document_hash', 'blockchain_records', ['document_hash'], unique=False)
    op.create_index('ix_blockchain_records_document_id', 'blockchain_records', ['document_id'], unique=False)
    op.create_index('ix_blockchain_records_record_hash', 'blockchain_records', ['record_hash'], unique=False)
    op.create_index('ix_blockchain_records_timestamp', 'blockchain_records', ['timestamp'], unique=False)
    op.create_table(
        'scheduler_locks',
        sa.Column('job_name', sa.String(length=64), nullable=False),
        sa.Column('owner_id', sa.String(length=64), nullable=True),
        sa.Column('locked_until', sa.DateTime(timezone=True), nullable=True),
        sa.Column('next_eligible_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('last_started_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('last_completed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('last_run_status', sa.String(length=30), nullable=True),
        sa.Column('last_error', sa.String(length=400), nullable=True),
        sa.Column('consecutive_failures', sa.Integer(), nullable=False),
        sa.Column('attempt_count', sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint('job_name'),
    )
    op.create_index('ix_scheduler_locks_locked_until', 'scheduler_locks', ['locked_until'], unique=False)
    op.create_index('ix_scheduler_locks_next_eligible_at', 'scheduler_locks', ['next_eligible_at'], unique=False)
    op.create_table(
        'system_settings',
        sa.Column('key', sa.String(length=50), nullable=False),
        sa.Column('face_similarity_threshold', sa.Float(), nullable=False),
        sa.Column('ela_anomaly_threshold', sa.Float(), nullable=False),
        sa.Column('noise_anomaly_threshold', sa.Float(), nullable=False),
        sa.Column('preferred_ocr_engine', sa.String(length=40), nullable=False),
        sa.Column('blockchain_rpc_url', sa.String(length=255), nullable=True),
        sa.Column('evidence_retention_days', sa.Integer(), nullable=False),
        sa.Column('report_retention_days', sa.Integer(), nullable=False),
        sa.Column('auto_purge_enabled', sa.Boolean(), nullable=False),
        sa.Column('updated_by', sa.String(length=36), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint('key'),
    )
    op.create_table(
        'users',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('name', sa.String(length=100), nullable=False),
        sa.Column('email', sa.String(length=255), nullable=False),
        sa.Column('password_hash', sa.String(length=255), nullable=False),
        sa.Column('role', sa.String(length=30), nullable=False),
        sa.Column('is_active', sa.Boolean(), nullable=False),
        sa.Column('token_version', sa.Integer(), nullable=False),
        sa.Column('failed_login_attempts', sa.Integer(), nullable=False),
        sa.Column('locked_until', sa.DateTime(timezone=True), nullable=True),
        sa.Column('must_change_password', sa.Boolean(), nullable=False),
        sa.Column('mfa_enabled', sa.Boolean(), nullable=False),
        sa.Column('totp_secret', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('last_login', sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_users_email', 'users', ['email'], unique=True)
    op.create_table(
        'cases',
        sa.Column('case_id', sa.String(length=50), nullable=False),
        sa.Column('title', sa.Text(), nullable=True),
        sa.Column('created_by', sa.String(length=36), nullable=False),
        sa.Column('assigned_to', sa.String(length=36), nullable=True),
        sa.Column('status', sa.String(length=30), nullable=True),
        sa.Column('final_risk_level', sa.String(length=40), nullable=True),
        sa.Column('trust_score', sa.Float(), nullable=True),
        sa.Column('summary_notes', sa.Text(), nullable=True),
        sa.Column('biometric_consent_granted', sa.Boolean(), nullable=False),
        sa.Column('biometric_consent_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('biometric_consent_status', sa.String(length=30), nullable=False),
        sa.Column('biometric_consent_version', sa.Integer(), nullable=False),
        sa.Column('biometric_consent_granted_by', sa.String(length=36), nullable=True),
        sa.Column('biometric_consent_withdrawn_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('biometric_consent_withdrawn_by', sa.String(length=36), nullable=True),
        sa.Column('biometric_consent_withdrawal_reason', sa.String(length=255), nullable=True),
        sa.Column('biometric_erasure_status', sa.String(length=30), nullable=False),
        sa.Column('legal_hold', sa.Boolean(), nullable=False),
        sa.Column('legal_hold_reason', sa.String(length=255), nullable=True),
        sa.Column('legal_hold_by', sa.String(length=36), nullable=True),
        sa.Column('legal_hold_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('retention_expires_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('is_deleted', sa.Boolean(), nullable=False),
        sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('deleted_by', sa.String(length=36), nullable=True),
        sa.Column('deletion_status', sa.String(length=30), nullable=True),
        sa.Column('analysis_run_count', sa.Integer(), server_default=sa.text('0'), nullable=False),
        sa.Column('risk_downgrade_blocked', sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint('case_id'),
        sa.CheckConstraint('biometric_consent_version >= 0', name='ck_cases_biometric_consent_version_nonneg'),
        sa.ForeignKeyConstraint(['assigned_to'], ['users.id']),
        sa.ForeignKeyConstraint(['biometric_consent_granted_by'], ['users.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['biometric_consent_withdrawn_by'], ['users.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['created_by'], ['users.id']),
    )
    op.create_index('ix_cases_assigned_to', 'cases', ['assigned_to'], unique=False)
    op.create_index('ix_cases_biometric_consent_status', 'cases', ['biometric_consent_status'], unique=False)
    op.create_index('ix_cases_created_by', 'cases', ['created_by'], unique=False)
    op.create_index('ix_cases_is_deleted', 'cases', ['is_deleted'], unique=False)
    op.create_index('ix_cases_status', 'cases', ['status'], unique=False)
    op.create_table(
        'revoked_tokens',
        sa.Column('jti', sa.String(length=64), nullable=False),
        sa.Column('user_id', sa.String(length=36), nullable=False),
        sa.Column('token_type', sa.String(length=20), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('revoked_at', sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint('jti'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    )
    op.create_index('ix_revoked_tokens_expires_at', 'revoked_tokens', ['expires_at'], unique=False)
    op.create_index('ix_revoked_tokens_user_id', 'revoked_tokens', ['user_id'], unique=False)
    op.create_table(
        'biometric_consent_events',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('case_id', sa.String(length=50), nullable=False),
        sa.Column('action', sa.String(length=30), nullable=False),
        sa.Column('status_before', sa.String(length=30), nullable=False),
        sa.Column('status_after', sa.String(length=30), nullable=False),
        sa.Column('consent_version', sa.Integer(), nullable=False),
        sa.Column('actor_user_id', sa.String(length=36), nullable=True),
        sa.Column('reason', sa.String(length=255), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('retention_action', sa.String(length=50), nullable=False),
        sa.Column('legal_hold_active', sa.Boolean(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.CheckConstraint('consent_version >= 0', name='ck_consent_events_version_nonneg'),
        sa.ForeignKeyConstraint(['actor_user_id'], ['users.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['case_id'], ['cases.case_id'], ondelete='CASCADE'),
    )
    op.create_index('ix_biometric_consent_events_action', 'biometric_consent_events', ['action'], unique=False)
    op.create_index('ix_biometric_consent_events_actor_user_id', 'biometric_consent_events', ['actor_user_id'], unique=False)
    op.create_index('ix_biometric_consent_events_case_id', 'biometric_consent_events', ['case_id'], unique=False)
    op.create_index('ix_biometric_consent_events_created_at', 'biometric_consent_events', ['created_at'], unique=False)
    op.create_table(
        'case_analyses',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('case_id', sa.String(length=50), nullable=False),
        sa.Column('face_analysis', sa.Text(), nullable=True),
        sa.Column('qr_mrz_analysis', sa.Text(), nullable=True),
        sa.Column('cross_document_analysis', sa.Text(), nullable=True),
        sa.Column('synthetic_media_analysis', sa.JSON(), nullable=True),
        sa.Column('risk_breakdown', sa.JSON(), nullable=True),
        sa.Column('trust_score', sa.Float(), nullable=True),
        sa.Column('final_risk_level', sa.String(length=40), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('case_id'),
        sa.ForeignKeyConstraint(['case_id'], ['cases.case_id'], ondelete='CASCADE'),
    )
    op.create_table(
        'case_analysis_runs',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('case_id', sa.String(length=50), nullable=False),
        sa.Column('run_number', sa.Integer(), nullable=False),
        sa.Column('trigger', sa.String(length=40), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_by', sa.String(length=36), nullable=True),
        sa.Column('evidence_fingerprint', sa.String(length=64), nullable=True),
        sa.Column('evidence_fingerprint_version', sa.Integer(), nullable=False),
        sa.Column('evidence_manifest_json', sa.JSON(), nullable=True),
        sa.Column('biometric_manifest_minimized', sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column('evidence_count', sa.Integer(), nullable=False),
        sa.Column('document_ids_json', sa.JSON(), nullable=True),
        sa.Column('consent_version', sa.Integer(), nullable=False),
        sa.Column('risk_level', sa.String(length=40), nullable=False),
        sa.Column('trust_score', sa.Float(), nullable=True),
        sa.Column('effective_risk_level', sa.String(length=40), nullable=True),
        sa.Column('effective_trust_score', sa.Float(), nullable=True),
        sa.Column('assurance_level', sa.String(length=60), nullable=True),
        sa.Column('sufficiency_state', sa.String(length=60), nullable=True),
        sa.Column('summary', sa.String(length=500), nullable=True),
        sa.Column('supersedes_run_id', sa.String(length=36), nullable=True),
        sa.Column('downgrade_blocked', sa.Boolean(), nullable=False),
        sa.Column('blocked_reason', sa.String(length=500), nullable=True),
        sa.Column('contains_biometric_reference', sa.Boolean(), nullable=False),
        sa.Column('biometric_scrub_state', sa.String(length=30), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('case_id', 'run_number', name='uq_case_analysis_runs_case_run'),
        sa.ForeignKeyConstraint(['case_id'], ['cases.case_id'], ondelete='CASCADE'),
    )
    op.create_index('ix_case_analysis_runs_case_id', 'case_analysis_runs', ['case_id'], unique=False)
    op.create_index('ix_case_analysis_runs_created_at', 'case_analysis_runs', ['created_at'], unique=False)
    op.create_index('ix_case_analysis_runs_run_number', 'case_analysis_runs', ['run_number'], unique=False)
    op.create_table(
        'documents',
        sa.Column('document_id', sa.String(length=36), nullable=False),
        sa.Column('case_id', sa.String(length=50), nullable=False),
        sa.Column('original_filename', sa.String(length=255), nullable=False),
        sa.Column('storage_path', sa.String(length=500), nullable=False),
        sa.Column('derived_path', sa.String(length=500), nullable=True),
        sa.Column('mime_type', sa.String(length=100), nullable=False),
        sa.Column('file_size', sa.Integer(), nullable=False),
        sa.Column('sha256_hash', sa.String(length=64), nullable=False),
        sa.Column('encryption_key_id', sa.String(length=32), nullable=True),
        sa.Column('doc_type', sa.String(length=50), nullable=True),
        sa.Column('processing_status', sa.String(length=30), nullable=True),
        sa.Column('upload_timestamp', sa.DateTime(timezone=True), nullable=True),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('legal_hold', sa.Boolean(), nullable=False),
        sa.Column('legal_hold_reason', sa.String(length=255), nullable=True),
        sa.Column('legal_hold_by', sa.String(length=36), nullable=True),
        sa.Column('legal_hold_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('is_deleted', sa.Boolean(), nullable=False),
        sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('deleted_by', sa.String(length=36), nullable=True),
        sa.Column('deletion_reason', sa.String(length=255), nullable=True),
        sa.PrimaryKeyConstraint('document_id'),
        sa.ForeignKeyConstraint(['case_id'], ['cases.case_id'], ondelete='CASCADE'),
    )
    op.create_index('ix_documents_case_id', 'documents', ['case_id'], unique=False)
    op.create_index('ix_documents_encryption_key_id', 'documents', ['encryption_key_id'], unique=False)
    op.create_index('ix_documents_expires_at', 'documents', ['expires_at'], unique=False)
    op.create_index('ix_documents_is_deleted', 'documents', ['is_deleted'], unique=False)
    op.create_index('ix_documents_sha256_hash', 'documents', ['sha256_hash'], unique=False)
    op.create_table(
        'manual_risk_overrides',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('case_id', sa.String(length=50), nullable=False),
        sa.Column('original_risk_level', sa.String(length=40), nullable=False),
        sa.Column('requested_risk_level', sa.String(length=40), nullable=False),
        sa.Column('reason', sa.String(), nullable=False),
        sa.Column('requested_by', sa.String(length=36), nullable=False),
        sa.Column('requested_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('status', sa.String(length=20), nullable=False),
        sa.Column('approved_by', sa.String(length=36), nullable=True),
        sa.Column('rejected_by', sa.String(length=36), nullable=True),
        sa.Column('decided_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('decision_reason', sa.String(), nullable=True),
        sa.PrimaryKeyConstraint('id'),
        sa.CheckConstraint("status IN ('PENDING', 'APPROVED', 'REJECTED')", name='ck_manual_risk_overrides_status'),
        sa.ForeignKeyConstraint(['approved_by'], ['users.id']),
        sa.ForeignKeyConstraint(['case_id'], ['cases.case_id'], ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['rejected_by'], ['users.id']),
        sa.ForeignKeyConstraint(['requested_by'], ['users.id']),
    )
    op.create_index('ix_manual_risk_overrides_case_id', 'manual_risk_overrides', ['case_id'], unique=False)
    op.create_index('ix_manual_risk_overrides_status', 'manual_risk_overrides', ['status'], unique=False)
    op.create_index('uq_manual_risk_override_pending_case', 'manual_risk_overrides', ['case_id'], unique=True)
    op.create_table(
        'report_artifacts',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('case_id', sa.String(length=50), nullable=False),
        sa.Column('filename', sa.String(length=255), nullable=False),
        sa.Column('file_path', sa.String(length=500), nullable=True),
        sa.Column('sha256_hash', sa.String(length=64), nullable=True),
        sa.Column('file_size', sa.Integer(), nullable=False),
        sa.Column('encryption_key_id', sa.String(length=32), nullable=True),
        sa.Column('created_by', sa.String(length=36), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('is_deleted', sa.Boolean(), nullable=False),
        sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('deleted_by', sa.String(length=36), nullable=True),
        sa.Column('deletion_reason', sa.String(length=255), nullable=True),
        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['case_id'], ['cases.case_id'], ondelete='CASCADE'),
    )
    op.create_index('ix_report_artifacts_case_id', 'report_artifacts', ['case_id'], unique=False)
    op.create_index('ix_report_artifacts_expires_at', 'report_artifacts', ['expires_at'], unique=False)
    op.create_index('ix_report_artifacts_is_deleted', 'report_artifacts', ['is_deleted'], unique=False)
    op.create_table(
        'document_forensics',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('document_id', sa.String(length=36), nullable=False),
        sa.Column('ela_score', sa.Float(), nullable=True),
        sa.Column('ela_anomaly_detected', sa.String(length=64), nullable=True),
        sa.Column('ela_heatmap_path', sa.String(length=500), nullable=True),
        sa.Column('noise_variance', sa.Float(), nullable=True),
        sa.Column('noise_status', sa.String(length=64), nullable=True),
        sa.Column('copy_move_clones_found', sa.Float(), nullable=True),
        sa.Column('compression_artifacts', sa.JSON(), nullable=True),
        sa.Column('suspicious_regions', sa.JSON(), nullable=True),
        sa.Column('blur_score', sa.Float(), nullable=True),
        sa.Column('image_quality', sa.String(length=30), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('document_id'),
        sa.ForeignKeyConstraint(['document_id'], ['documents.document_id'], ondelete='CASCADE'),
    )
    op.create_table(
        'ocr_results',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('document_id', sa.String(length=36), nullable=False),
        sa.Column('extracted_text', sa.Text(), nullable=True),
        sa.Column('structured_fields', sa.Text(), nullable=True),
        sa.Column('ocr_confidence', sa.Float(), nullable=True),
        sa.Column('processing_metadata', sa.JSON(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('document_id'),
        sa.ForeignKeyConstraint(['document_id'], ['documents.document_id'], ondelete='CASCADE'),
    )


def downgrade() -> None:
    op.drop_table('ocr_results')
    op.drop_table('document_forensics')
    op.drop_index('ix_report_artifacts_is_deleted', table_name='report_artifacts')
    op.drop_index('ix_report_artifacts_expires_at', table_name='report_artifacts')
    op.drop_index('ix_report_artifacts_case_id', table_name='report_artifacts')
    op.drop_table('report_artifacts')
    op.drop_index('uq_manual_risk_override_pending_case', table_name='manual_risk_overrides')
    op.drop_index('ix_manual_risk_overrides_status', table_name='manual_risk_overrides')
    op.drop_index('ix_manual_risk_overrides_case_id', table_name='manual_risk_overrides')
    op.drop_table('manual_risk_overrides')
    op.drop_index('ix_documents_sha256_hash', table_name='documents')
    op.drop_index('ix_documents_is_deleted', table_name='documents')
    op.drop_index('ix_documents_expires_at', table_name='documents')
    op.drop_index('ix_documents_encryption_key_id', table_name='documents')
    op.drop_index('ix_documents_case_id', table_name='documents')
    op.drop_table('documents')
    op.drop_index('ix_case_analysis_runs_run_number', table_name='case_analysis_runs')
    op.drop_index('ix_case_analysis_runs_created_at', table_name='case_analysis_runs')
    op.drop_index('ix_case_analysis_runs_case_id', table_name='case_analysis_runs')
    op.drop_table('case_analysis_runs')
    op.drop_table('case_analyses')
    op.drop_index('ix_biometric_consent_events_created_at', table_name='biometric_consent_events')
    op.drop_index('ix_biometric_consent_events_case_id', table_name='biometric_consent_events')
    op.drop_index('ix_biometric_consent_events_actor_user_id', table_name='biometric_consent_events')
    op.drop_index('ix_biometric_consent_events_action', table_name='biometric_consent_events')
    op.drop_table('biometric_consent_events')
    op.drop_index('ix_revoked_tokens_user_id', table_name='revoked_tokens')
    op.drop_index('ix_revoked_tokens_expires_at', table_name='revoked_tokens')
    op.drop_table('revoked_tokens')
    op.drop_index('ix_cases_status', table_name='cases')
    op.drop_index('ix_cases_is_deleted', table_name='cases')
    op.drop_index('ix_cases_created_by', table_name='cases')
    op.drop_index('ix_cases_biometric_consent_status', table_name='cases')
    op.drop_index('ix_cases_assigned_to', table_name='cases')
    op.drop_table('cases')
    op.drop_index('ix_users_email', table_name='users')
    op.drop_table('users')
    op.drop_table('system_settings')
    op.drop_index('ix_scheduler_locks_next_eligible_at', table_name='scheduler_locks')
    op.drop_index('ix_scheduler_locks_locked_until', table_name='scheduler_locks')
    op.drop_table('scheduler_locks')
    op.drop_index('ix_blockchain_records_timestamp', table_name='blockchain_records')
    op.drop_index('ix_blockchain_records_record_hash', table_name='blockchain_records')
    op.drop_index('ix_blockchain_records_document_id', table_name='blockchain_records')
    op.drop_index('ix_blockchain_records_document_hash', table_name='blockchain_records')
    op.drop_index('ix_blockchain_records_case_reference', table_name='blockchain_records')
    op.drop_index('ix_blockchain_records_block_index', table_name='blockchain_records')
    op.drop_table('blockchain_records')
    op.drop_index('ix_audit_logs_user_id', table_name='audit_logs')
    op.drop_index('ix_audit_logs_timestamp', table_name='audit_logs')
    op.drop_index('ix_audit_logs_sequence_num', table_name='audit_logs')
    op.drop_index('ix_audit_logs_entry_hash', table_name='audit_logs')
    op.drop_index('ix_audit_logs_action', table_name='audit_logs')
    op.drop_table('audit_logs')
    op.drop_table('audit_legacy_anchors')
    op.drop_table('audit_chain_heads')

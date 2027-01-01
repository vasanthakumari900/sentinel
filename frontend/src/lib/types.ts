export interface SuspiciousRegion {
  x: number;
  y: number;
  w: number;
  h: number;
  reason?: string;
}

export type AuthenticityAssuranceLevel =
  | "CRYPTOGRAPHICALLY_VERIFIED"
  | "CONSISTENCY_CORROBORATED"
  | "SYNTACTIC_AND_HEURISTIC_ONLY"
  | "UNVERIFIED_INSUFFICIENT"
  | "COMPROMISED_OR_CONTRADICTORY";

export type EvidenceSufficiencyState =
  | "INSUFFICIENT_USABLE_EVIDENCE"
  | "CONTRADICTION_DETECTED"
  | "INCOMPLETE_VERIFICATION_SIGNAL"
  | "HEURISTIC_ONLY_NO_INDEPENDENT_PROOF"
  | "SUFFICIENT_INDEPENDENT_VALIDATION";

export interface OCRProcessingMetadata {
  engine?: string | null;
  boxes?: unknown[];
  errors?: string[];
  confidence_type?: string | null;
  extraction_scope?: string | null;
  calibrated_probability?: boolean;
  analysis_state?: string | null;
  pdf_stream_extracted?: boolean;
  status_note?: string | null;
  extraction_confidence?: number | null;
}

export interface OCRResult {
  id: string;
  document_id: string;
  extracted_text?: string | null;
  structured_fields?: Record<string, unknown>;
  ocr_confidence?: number | null;
  processing_metadata?: OCRProcessingMetadata;
}

export interface ForensicCompressionArtifacts {
  analysis_executed?: boolean;
  error?: string | null;
  calibrated_probability?: boolean;
  authenticity_verified?: boolean;
  ela_calibrated?: boolean;
  ela_scoring_eligible?: boolean;
  noise_calibrated?: boolean;
  noise_scoring_eligible?: boolean;
  copy_move_calibrated?: boolean;
  copy_move_scoring_eligible?: boolean;
  diagnostic_signals?: Record<string, unknown>;
  preprocessing?: {
    status?: string;
    perspective_correction_applied?: boolean;
    perspective_correction_status?: string;
    deskew_applied?: boolean;
    deskew_angle_deg?: number;
    deskew_method?: string;
    coarse_orientation_note?: string;
    boundary?: {
      boundary_detected?: boolean;
      ordered_corners?: number[][];
      bounding_box_area_ratio?: number;
      confidence?: number;
      boundary_confidence_type?: string;
      method?: string;
      aspect_ratio?: number | null;
      notes?: string;
    };
    boundary_confidence?: number;
    boundary_confidence_type?: string;
    original_resolution?: { width: number; height: number } | null;
    processed_resolution?: { width: number; height: number } | null;
    quality_original?: {
      laplacian_blur_score?: number;
      is_blurry?: boolean;
      brightness?: number;
      contrast?: number;
      low_resolution?: boolean;
      has_glare_risk?: boolean;
      is_underexposed?: boolean;
      is_blank_or_uniform?: boolean;
      quality_status?: string;
    };
    quality_processed?: {
      laplacian_blur_score?: number;
      is_blurry?: boolean;
      brightness?: number;
      contrast?: number;
      low_resolution?: boolean;
      has_glare_risk?: boolean;
      is_underexposed?: boolean;
      is_blank_or_uniform?: boolean;
      quality_status?: string;
    };
    warnings?: string[];
    error?: string | null;
    original_bytes_modified?: boolean;
    preprocessed_preview_available?: boolean;
    ocr_source_image?: string;
  } | null;
  classification?: {
    document_type?: string;
    classification_state?:
      | "PASSPORT"
      | "NATIONAL_ID"
      | "DRIVING_LICENSE"
      | "OTHER_SUPPORTED_ID"
      | "NON_ID_UNSUPPORTED"
      | "UNKNOWN"
      | string;
    confidence?: number;
    signals_count?: number;
    requires_review?: boolean;
    authenticity_verified?: boolean;
    classification_scope?: string;
    reason?: string;
    features_matched?: string[];
  } | null;
}

export interface DocumentForensic {
  id: string;
  document_id: string;
  ela_score: number | null;
  ela_anomaly_detected: string;
  ela_heatmap_path?: string | null;
  noise_variance: number | null;
  noise_status: string;
  copy_move_clones_found: number | null;
  compression_artifacts?: ForensicCompressionArtifacts;
  suspicious_regions: SuspiciousRegion[];
  blur_score: number | null;
  image_quality: string;
}

export interface DocumentItem {
  document_id: string;
  case_id: string;
  original_filename: string;
  mime_type: string;
  file_size: number;
  sha256_hash: string;
  doc_type: string;
  processing_status: string;
  upload_timestamp: string;
  expires_at?: string | null;
  legal_hold?: boolean;
  legal_hold_reason?: string | null;
  is_deleted?: boolean;
  derived_path?: string | null;
  ocr_result?: OCRResult | null;
  forensic_result?: DocumentForensic | null;
}

export interface RiskPillar {
  name: string;
  display_name?: string;
  weight: number;
  score: number;
  status: string;
  evidence: string;
  confidence?: number | null;
}

export interface ScoreDimensions {
  evidence_coverage_score?: number | null;
  technical_validity_score?: number | null;
  consistency_score?: number | null;
  authenticity_assurance_level?: AuthenticityAssuranceLevel | string | null;
  evidence_sufficiency_state?: EvidenceSufficiencyState | string | null;
  identity_trust_score?: number | null;
}

export interface EvidenceCheckItem {
  check_id: string;
  document_id: string;
  document_type: string;
  dimension: string;
  required_for_coverage?: boolean;
  applicable?: boolean;
  availability: string;
  evidence_tier: string;
  outcome: string;
  normalized_score?: number | null;
  scoring_eligible: boolean;
  weight: number;
  points_earned: number;
  calibration_status: string;
  calibrated_probability?: boolean;
  explanation: string;
}

export interface ExcludedDiagnosticSignal {
  check_id: string;
  document_id: string;
  weight: number;
  reason: string;
}

export interface ImageQualityTelemetryItem {
  document_id: string;
  document_type: string;
  laplacian_blur_score?: number | null;
  quality_status?: string | null;
  is_blurry?: boolean | null;
  scoring_eligible?: boolean;
}

export interface PerDocumentQR {
  document_id?: string;
  doc_index?: number;
  doc_type?: string;
  qr_required?: boolean;
  applicable_for_doc_type?: boolean;
  qr_applicability_policy?: string;
  detected?: boolean;
  payload_decoded?: boolean;
  code_type?: string;
  payload_format?: string;
  structure_valid?: boolean;
  cryptographic_verification?: string;
  decoded_text?: string | null;
  payload_preview_redacted?: boolean;
  consistency_status?: string;
  matched_fields?: string[];
  mismatched_fields?: string[];
  verification_details?: Record<string, unknown>;
  notes?: string;
  disclaimer?: string;
}

export interface PerDocumentMRZ {
  document_id?: string;
  doc_index?: number;
  doc_type?: string;
  mrz_required?: boolean;
  applicable_for_doc_type?: boolean;
  mrz_detected?: boolean;
  mrz_format?: string | null;
  structure_valid?: boolean;
  mrz_raw_lines?: string[];
  checksum_valid?: boolean | null;
  ocr_consistency_status?: string;
  document_authenticity_verified?: boolean;
  verification_scope?: string;
  field_comparisons?: Record<string, unknown>;
  parsed_fields?: Record<string, unknown>;
  discrepancies_with_ocr?: string[];
  notes?: string;
}

export interface VerificationPolicySummary {
  qr_status?: string;
  mrz_status_details?: {
    mrz_detected?: boolean;
    structure_valid?: boolean;
    check_digits_valid?: boolean | null;
    ocr_consistency_status?: string;
    document_authenticity_verified?: boolean;
    non_cryptographic_syntax_only?: boolean;
  };
  both_qr_mrz_absent?: boolean;
  independent_identity_sufficient?: boolean;
  insufficient_evidence?: boolean;
  insufficient_usable_evidence?: boolean;
  insufficient_for_assurance?: boolean;
  evidence_sufficiency_state?: EvidenceSufficiencyState | string;
  evidence_state_reason?: string;
  critical_contradiction?: boolean;
  heuristic_anomaly_review?: boolean;
  incomplete_or_unreadable_qr?: boolean;
  selfie_required?: boolean;
  selfie_uploaded?: boolean;
  noise_and_orb_excluded?: boolean;
  escalation_reasons?: string[];
}

export interface CaseRiskBreakdown {
  final_trust_score?: number | null;
  identity_trust_score?: number | null;
  calibrated_probability?: boolean;
  risk_level?: string;
  insufficient_evidence?: boolean;
  insufficient_usable_evidence?: boolean;
  insufficient_for_assurance?: boolean;
  evidence_sufficiency_state?: EvidenceSufficiencyState | string;
  evidence_state_reason?: string;
  authenticity_assurance_level?: AuthenticityAssuranceLevel | string;
  score_dimensions?: ScoreDimensions;
  evidence_checks?: EvidenceCheckItem[];
  image_quality_telemetry?: ImageQualityTelemetryItem[];
  excluded_diagnostic_signals?: ExcludedDiagnosticSignal[];
  summary?: string;
  pillars?: RiskPillar[];
  contributing_factors?: string[];
  verification_policy?: VerificationPolicySummary;
  disclaimer?: string;
}

export interface FaceAnalysisResult {
  match_status?: string;
  analysis_state?: string;
  similarity_score?: number | null;
  confidence?: number | null;
  calibrated?: boolean;
  calibrated_probability?: boolean;
  biometric_identity_verified?: boolean;
  method?: string;
  verification_scope?: string;
  face_detected_document?: boolean;
  document_face_count?: number;
  face_detected_secondary?: boolean;
  selfie_uploaded?: boolean;
  selfie_required?: boolean;
  screening_mode?: string;
  biometric_consent_granted?: boolean;
  biometric_processing_blocked?: boolean;
  details?: string;
}

export interface SyntheticMediaAnalysisResult {
  synthetic_risk?: string;
  analysis_state?: string;
  status?: string;
  applicable?: boolean;
  selfie_uploaded?: boolean;
  selfie_required?: boolean;
  biometric_consent_granted?: boolean;
  biometric_processing_blocked?: boolean;
  confidence?: number | null;
  calibrated?: boolean;
  calibrated_probability?: boolean;
  method?: string;
  onnx_inference_executed?: boolean;
  onnx_model_status?: string;
  high_freq_ratio?: number | null;
  azimuthal_variance?: number | null;
  explanation?: string;
  status_explanation?: string;
  status_text?: string;
  model_info?: string;
}

export interface CaseAnalysis {
  id: string;
  case_id: string;
  face_analysis?: FaceAnalysisResult;
  qr_mrz_analysis?: {
    qr_analysis?: PerDocumentQR;
    mrz_analysis?: PerDocumentMRZ;
    per_document_qr?: PerDocumentQR[];
    per_document_mrz?: PerDocumentMRZ[];
  };
  cross_document_analysis?: {
    cross_check_status?: string;
    summary?: string;
    discrepancies?: string[];
    documents_evaluated_count?: number;
  };
  synthetic_media_analysis?: SyntheticMediaAnalysisResult;
  risk_breakdown?: CaseRiskBreakdown;
  trust_score: number | null;
  final_risk_level: string;
}

export type DecisionOutcome = "PASS" | "REVIEW" | "FAIL";

export interface DecisionEvidenceItem {
  evidence_id: string;
  category: string;
  method: string;
  result: "VERIFIED" | "FAILED" | "INCONCLUSIVE" | "NOT_AVAILABLE" | "NOT_APPLICABLE";
  severity: string;
  reliability: string;
  source_document?: string | null;
  source_service: string;
  timestamp: string;
  verification_details: string;
  related_rule_id?: string | null;
  metadata?: Record<string, unknown>;
  reason_code: string;
}

export interface DecisionRuleResult {
  rule_id: string;
  priority: number;
  category: string;
  description: string;
  outcome: "TRIGGERED" | "SATISFIED" | "NOT_TRIGGERED" | "NOT_APPLICABLE";
  effect: "FAIL" | "REVIEW" | "PASS" | "INFO";
  evidence_ids: string[];
  reason_code: string;
  explanation: string;
}

export interface CaseDecisionItem {
  id: string;
  case_id: string;
  version_number: number;
  decision_type: "AUTOMATED" | "HUMAN_REVIEW" | "HUMAN_ADJUDICATION" | "HUMAN_OVERRIDE" | string;
  decision: DecisionOutcome;
  previous_decision?: DecisionOutcome | null;
  decision_code: string;
  decision_reason: string;
  confidence_level: string;
  policy_version: string;
  evidence_summary: Record<string, unknown>;
  positive_evidence: DecisionEvidenceItem[];
  negative_evidence: DecisionEvidenceItem[];
  missing_evidence: DecisionEvidenceItem[];
  conflicting_evidence: DecisionEvidenceItem[];
  mandatory_review_reasons: Array<{ rule_id: string; reason_code: string; message: string }>;
  rule_results: DecisionRuleResult[];
  evidence_items: DecisionEvidenceItem[];
  evidence_refs?: string[];
  analysis_run_id?: string | null;
  trust_score_snapshot?: number | null;
  risk_level_snapshot?: string | null;
  human_generated?: boolean;
  is_cryptographic_verification?: boolean;
  requires_second_review?: boolean;
  approval_status?: string;
  decided_by?: string | null;
  decided_by_name?: string | null;
  decided_by_role?: string | null;
  second_reviewer_id?: string | null;
  second_reviewer_name?: string | null;
  second_reviewer_role?: string | null;
  review_comment?: string | null;
  override_reason?: string | null;
  supersedes_decision_id?: string | null;
  pending_adjudication?: CaseDecisionItem | null;
  decision_timestamp: string;
}

export type TrustEvidenceStatus =
  | "VERIFIED"
  | "FAILED"
  | "INCONCLUSIVE"
  | "NOT_AVAILABLE"
  | "NOT_APPLICABLE";

export type TrustScoreInterpretation =
  | "HIGH_EVIDENCE_SUPPORT"
  | "MODERATE_EVIDENCE_SUPPORT"
  | "LIMITED_EVIDENCE_SUPPORT"
  | "INSUFFICIENT_EVIDENCE"
  | string;

export interface TrustEvidenceItem {
  evidence_id: string;
  category: string;
  evidence_source: string;
  verification_method: string;
  verification_status: TrustEvidenceStatus;
  verification_timestamp: string;
  independent_verification: boolean;
  cryptographic_verification: boolean;
  reliability_classification: string;
  applicable_document_type: string;
  evidence_reference?: string | null;
  reason: string;
  limitations: string[];
  policy_version: string;
}

export interface TrustCategoryScore {
  category: string;
  label: string;
  status: TrustEvidenceStatus;
  weight: number;
  provisional_weight: boolean;
  max_points: number;
  points_earned: number;
  support_ratio: number;
  applicable_count: number;
  verified_count: number;
  failed_count: number;
  inconclusive_count: number;
  not_available_count: number;
  not_applicable_count: number;
  checked: string[];
  explanation: string;
  what_remains_unverified: string;
  weight_justification: string;
}

export interface TrustCoverageSummary {
  applicable_categories?: string[];
  missing_categories?: string[];
  total_evidence_items?: number;
  applicable_count?: number;
  verified_count?: number;
  failed_count?: number;
  inconclusive_count?: number;
  not_available_count?: number;
  not_applicable_count?: number;
  verification_coverage?: number;
  evidence_completeness?: number;
  document_classifications?: string[];
  authoritative_failure_detected?: boolean;
  engine_error?: string;
}

export interface TrustAssessmentItem {
  id: string;
  case_id: string;
  document_id?: string | null;
  version_number: number;
  trust_score: number | null;
  score_interpretation: TrustScoreInterpretation;
  evidence_completeness: number;
  verification_coverage: number;
  confidence_indicator: string;
  authenticity_verified: boolean;
  category_scores: Record<string, TrustCategoryScore>;
  evidence_items: TrustEvidenceItem[];
  coverage_summary: TrustCoverageSummary;
  limitations: string[];
  policy_version: string;
  engine_version: string;
  source_screening_run_id?: string | null;
  source_decision_id?: string | null;
  previous_assessment_id?: string | null;
  created_by?: string | null;
  assessment_timestamp: string;
}

export interface LatestDecisionSummary {
  id: string;
  version_number: number;
  decision: DecisionOutcome;
  decision_type: string;
  decision_code: string;
  policy_version: string;
  human_generated: boolean;
  is_cryptographic_verification: boolean;
  approval_status: string;
  decision_timestamp?: string | null;
}

export interface LatestTrustAssessmentSummary {
  id: string;
  version_number: number;
  trust_score: number | null;
  score_interpretation: TrustScoreInterpretation;
  evidence_completeness: number;
  verification_coverage: number;
  confidence_indicator: string;
  authenticity_verified: boolean;
  authoritative_failure_detected?: boolean;
  policy_version: string;
  engine_version: string;
  assessment_timestamp?: string | null;
}

export interface ScreeningCaseItem {
  case_id: string;
  title?: string | null;
  created_by: string;
  assigned_to?: string | null;
  status: string;
  final_risk_level: string;
  trust_score: number | null;
  summary_notes?: string | null;
  biometric_consent_granted?: boolean;
  biometric_consent_at?: string | null;
  biometric_consent_status?: BiometricConsentStatusValue;
  biometric_consent_version?: number;
  biometric_erasure_status?: BiometricErasureStatusValue;
  legal_hold?: boolean;
  legal_hold_reason?: string | null;
  legal_hold_at?: string | null;
  retention_expires_at?: string | null;
  screening_stage?: string | null;
  screening_stage_detail?: string | null;
  screening_stage_updated_at?: string | null;
  latest_decision?: LatestDecisionSummary | null;
  latest_trust_assessment?: LatestTrustAssessmentSummary | null;
  created_at: string;
  updated_at: string;
  documents?: DocumentItem[];
  analysis?: CaseAnalysis | null;
}

export interface RiskDistributionCounts {
  LOW_RISK?: number;
  REQUIRES_REVIEW?: number;
  SUSPICIOUS?: number;
  HIGH_FRAUD_RISK?: number;
  INCONCLUSIVE?: number;
  PENDING?: number;
  [key: string]: number | undefined;
}

export interface AnalyticsSummary {
  total_cases: number;
  processed_cases: number;
  pending_cases: number;
  queued_pending_cases?: number;
  processing_cases?: number;
  failed_cases?: number;
  closed_cases?: number;
  inconclusive_cases?: number;
  high_risk_cases: number;
  scored_cases?: number;
  total_documents: number;
  total_ledger_records: number;
  average_trust_score: number | null;
  status_distribution?: Record<string, number>;
  risk_distribution?: RiskDistributionCounts;
  document_type_distribution?: Record<string, number>;
  decision_distribution?: { PASS?: number; REVIEW?: number; FAIL?: number; LEGACY?: number; [key: string]: number | undefined };
  pending_adjudications?: number;
  phase_c_assessed_cases?: number;
  legacy_cases_without_decision?: number;
  legacy_cases_without_trust_assessment?: number;
  trust_score_distribution?: Record<string, number>;
  evidence_coverage_distribution?: Record<string, number>;
  evidence_completeness_distribution?: Record<string, number>;
  category_availability?: Record<string, Record<string, number>>;
  has_data: boolean;
}

export interface AuditLogItem {
  id: string;
  sequence_num?: number | null;
  user_id?: string | null;
  user_name?: string | null;
  user_role?: string | null;
  action: string;
  resource?: string | null;
  status: string;
  ip_address?: string | null;
  details?: string | null;
  timestamp: string;
}

export interface LegacyAuditHistoryVerification {
  status: string;
  record_count: number;
  cryptographically_verified: boolean;
}

export interface ChainVerifyResult {
  valid: boolean;
  checked_entries?: number;
  cryptographically_verified_entries?: number;
  chain_status?: string;
  prev_hash_continuity?: string | null;
  hmac_verification?: string | null;
  failure_classification?: string | null;
  missing_historical_key_possible?: boolean;
  broken_sequence?: number | null;
  unverified_hmac_range?: { start_seq: number; end_seq: number; count: number } | null;
  legacy_history?: LegacyAuditHistoryVerification;
  checked_blocks?: number;
  message: string;
}

export interface LedgerRecordItem {
  id: string;
  block_index?: number | null;
  block_number?: number | null;
  document_id: string;
  document_hash: string;
  case_reference: string;
  tx_hash?: string | null;
  network: string;
  integrity_status: string;
  timestamp: string;
}

export interface LedgerStatusInfo {
  status: string;
  ledger_type: string;
  rpc_configured: boolean;
  rpc_endpoint?: string;
  contract_address?: string | null;
  external_anchoring_implemented?: boolean;
  external_anchoring_status?: string;
  external_tx_created?: boolean;
  anchoring_mode?: string;
  cryptographic_algorithm: string;
  notes?: string;
}

export interface VerifyHashResult {
  sha256_hash: string;
  status: string;
  message: string;
  record?: LedgerRecordItem | null;
}

export type BiometricConsentStatusValue = "NOT_REQUESTED" | "GRANTED" | "WITHDRAWN";

export type BiometricErasureStatusValue =
  | "NONE"
  | "PENDING"
  | "ERASED"
  | "SUSPENDED_LEGAL_HOLD"
  | "PARTIAL_FAILURE";

export type BiometricLegalHoldScope = "NONE" | "CASE" | "DOCUMENT" | "MIXED";

export interface BiometricConsentLifecycleState {
  biometric_consent_granted: boolean;
  biometric_consent_at: string | null;
  biometric_consent_status: BiometricConsentStatusValue;
  biometric_consent_version: number;
  biometric_consent_granted_by: string | null;
  biometric_consent_withdrawn_at: string | null;
  biometric_consent_withdrawn_by: string | null;
  biometric_consent_withdrawal_reason: string | null;
  biometric_erasure_status: BiometricErasureStatusValue;
}

export interface BiometricConsentStatusResponse {
  case_id: string;
  consent_state: BiometricConsentLifecycleState;
  legal_hold_active: boolean;
  legal_hold_scope: BiometricLegalHoldScope;
  active_selfie_count: number;
  deleted_selfie_count: number;
  biometric_processing_allowed: boolean;
}

export interface BiometricConsentEventItem {
  id: string;
  case_id: string;
  action: "GRANTED" | "WITHDRAWN";
  status_before: BiometricConsentStatusValue;
  status_after: BiometricConsentStatusValue;
  consent_version: number;
  actor_user_id?: string | null;
  reason?: string | null;
  created_at: string;
  retention_action?: "NONE" | "IMMEDIATE_BIOMETRIC_PURGE" | "DEFERRED_LEGAL_HOLD";
  legal_hold_active?: boolean;
}

export interface BiometricFailedArtifact {
  artifact_type?: string;
  artifact_id?: string;
  error?: string;
}

export interface BiometricDisposalSummary {
  selfie_documents_erased: number;
  selfie_documents_held: number;
  selfie_documents_failed: number;
  derived_files_erased: number;
  derived_files_held: number;
  derived_files_failed: number;
  ocr_records_deleted: number;
  forensic_records_deleted: number;
  reports_invalidated: number;
  reports_held: number;
  reports_failed: number;
  case_analysis_scrubbed: boolean;
  case_analysis_recalculated: boolean;
  non_biometric_documents_preserved: number;
  ledger_records_preserved: number;
  failed_artifacts: BiometricFailedArtifact[];
}

export interface BiometricConsentWithdrawResponse {
  case_id: string;
  biometric_consent_granted: boolean;
  biometric_consent_status: BiometricConsentStatusValue;
  biometric_consent_version: number;
  biometric_consent_withdrawn_at: string;
  biometric_consent_withdrawn_by?: string | null;
  biometric_consent_withdrawal_reason?: string | null;
  biometric_erasure_status: BiometricErasureStatusValue;
  idempotent_replay: boolean;
  legal_hold_active: boolean;
  legal_hold_scope: BiometricLegalHoldScope;
  erasure_note: string;
  disposal_summary: BiometricDisposalSummary;
  updated_case_risk: {
    status: string;
    final_risk_level: string;
    trust_score?: number | null;
    authenticity_assurance_level?: string | null;
  };
  latest_consent_event?: BiometricConsentEventItem | null;
}

export interface SystemSettingsData {
  face_similarity_threshold: number;
  ela_anomaly_threshold: number;
  noise_anomaly_threshold: number;
  preferred_ocr_engine: string;
  blockchain_rpc_url?: string | null;
  evidence_retention_days?: number;
  report_retention_days?: number;
  auto_purge_enabled?: boolean;
  updated_at?: string | null;
}

export interface AnalysisRunItem {
  id: string;
  case_id: string;
  run_number: number;
  trigger: string;
  created_at: string;
  created_by?: string | null;
  evidence_fingerprint?: string | null;
  evidence_fingerprint_version?: number;
  evidence_count: number;
  consent_version: number;
  candidate_risk_level: string;
  candidate_trust_score: number | null;
  effective_risk_level?: string | null;
  effective_trust_score?: number | null;
  assurance_level?: string | null;
  sufficiency_state?: string | null;
  summary?: string | null;
  downgrade_blocked: boolean;
  blocked_reason?: string | null;
  contains_biometric_reference?: boolean;
  biometric_scrub_state?: string;
}

export interface RiskOverrideItem {
  id: string;
  case_id: string;
  original_risk_level: string;
  requested_risk_level: string;
  reason: string;
  requested_by: string;
  requested_at: string;
  status: string;
  approved_by?: string | null;
  rejected_by?: string | null;
  decided_at?: string | null;
  decision_reason?: string | null;
}

export interface UserListItem {
  id: string;
  name: string;
  email: string;
  role: string;
  is_active: boolean;
  mfa_enabled: boolean;
  must_change_password?: boolean;
  created_at?: string;
  last_login?: string | null;
}

export interface RetentionStatusResponse {
  policy: {
    evidence_retention_days: number;
    report_retention_days: number;
    auto_purge_enabled: boolean;
  };
  scheduler_lock?: Record<string, unknown>;
  documents: {
    active: number;
    expired_pending: number;
    legal_hold: number;
    deleted: number;
  };
  reports: {
    active: number;
    expired_pending: number;
    deleted: number;
  };
  cases_under_legal_hold: number;
}

export interface KeyStatusResponse {
  active_key_id: string;
  configured_key_ids: string[];
  ciphertext_distribution: Record<string, number>;
  pending_reencryption: Record<string, number>;
}

export interface ApiKeyScopeInfo {
  scope: string;
  label: string;
  description: string;
  admin_only: boolean;
  selectable: boolean;
}

export interface ApiKeyScopesResponse {
  scopes: ApiKeyScopeInfo[];
  valid_expiry_days: number[];
}

export interface ApiKeyItem {
  id: string;
  owner_user_id: string;
  owner_email?: string | null;
  name: string;
  key_prefix: string;
  masked_key: string;
  scopes: string[];
  status: string;
  effective_status: "ACTIVE" | "REVOKED" | "EXPIRED" | string;
  rate_limit_per_minute: number;
  expires_at: string;
  last_used_at?: string | null;
  usage_count: number;
  revoked_at?: string | null;
  created_at: string;
}

export interface ApiKeyCreatedResponse extends ApiKeyItem {
  plaintext_key: string;
  warning: string;
}

export interface SuspiciousRegion {
  x: number;
  y: number;
  w: number;
  h: number;
  reason?: string;
}

export interface OCRResult {
  id: string;
  document_id: string;
  extracted_text?: string | null;
  structured_fields?: Record<string, unknown>;
  ocr_confidence?: number;
  processing_metadata?: {
    engine?: string;
    boxes?: unknown[];
    errors?: string[];
  };
}

export interface DocumentForensic {
  id: string;
  document_id: string;
  ela_score: number;
  ela_anomaly_detected: string;
  ela_heatmap_path?: string | null;
  noise_variance: number;
  noise_status: string;
  copy_move_clones_found: number;
  suspicious_regions: SuspiciousRegion[];
  blur_score: number;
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
  confidence: number;
}

export interface CaseAnalysis {
  id: string;
  case_id: string;
  face_analysis?: {
    match_status?: string;
    similarity_score?: number | null;
    face_detected_document?: boolean;
    details?: string;
  };
  qr_mrz_analysis?: {
    qr_analysis?: {
      detected?: boolean;
      payload_decoded?: boolean;
      code_type?: string;
      payload_format?: string;
      structure_valid?: boolean;
      cryptographic_verification?: string;
      consistency_status?: string;
      matched_fields?: string[];
      mismatched_fields?: string[];
      verification_details?: Record<string, unknown>;
      notes?: string;
      disclaimer?: string;
    };
    mrz_analysis?: {
      mrz_detected?: boolean;
      mrz_format?: string | null;
      structure_valid?: boolean;
      checksum_valid?: boolean | null;
      ocr_consistency_status?: string;
      document_authenticity_verified?: boolean;
      verification_scope?: string;
      discrepancies_with_ocr?: string[];
      notes?: string;
    };
  };
  cross_document_analysis?: {
    cross_check_status?: string;
    summary?: string;
    discrepancies?: string[];
  };
  synthetic_media_analysis?: {
    synthetic_risk?: string;
    azimuthal_variance?: number;
    explanation?: string;
    model_info?: string;
  };
  risk_breakdown?: {
    summary?: string;
    pillars?: RiskPillar[];
    contributing_factors?: string[];
    verification_policy?: {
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
      critical_contradiction?: boolean;
      heuristic_anomaly_review?: boolean;
      incomplete_or_unreadable_qr?: boolean;
      escalation_reasons?: string[];
    };
  };
  trust_score: number;
  final_risk_level: string;
}

export interface ScreeningCaseItem {
  case_id: string;
  title?: string | null;
  created_by: string;
  status: string;
  final_risk_level: string;
  trust_score: number | null;
  summary_notes?: string | null;
  created_at: string;
  updated_at: string;
  documents?: DocumentItem[];
  analysis?: CaseAnalysis | null;
}

export interface AnalyticsSummary {
  total_cases: number;
  processed_cases: number;
  pending_cases: number;
  high_risk_cases: number;
  total_documents: number;
  total_ledger_records: number;
  average_trust_score: number;
  risk_distribution?: Record<string, number>;
  document_type_distribution?: Record<string, number>;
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

export interface ChainVerifyResult {
  valid: boolean;
  checked_entries?: number;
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
  cryptographic_algorithm: string;
  notes?: string;
}

export interface VerifyHashResult {
  sha256_hash: string;
  status: string;
  message: string;
  record?: LedgerRecordItem | null;
}

export interface SystemSettingsData {
  face_similarity_threshold: number;
  ela_anomaly_threshold: number;
  noise_anomaly_threshold: number;
  preferred_ocr_engine: string;
  blockchain_rpc_url?: string | null;
}

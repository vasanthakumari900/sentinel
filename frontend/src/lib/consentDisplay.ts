import type {
  BiometricConsentStatusValue,
  BiometricConsentWithdrawResponse,
  BiometricDisposalSummary,
  BiometricErasureStatusValue,
  BiometricLegalHoldScope,
} from "./types";

type BadgeMeta = {
  label: string;
  badgeStyle: string;
  description: string;
};

export type ConsentStatusMeta = BadgeMeta & {
  status: BiometricConsentStatusValue | "UNKNOWN";
  isGranted: boolean;
  isWithdrawn: boolean;
};

const UNKNOWN_META: BadgeMeta = {
  label: "UNKNOWN",
  badgeStyle: "bg-[#101C2C] text-[#9AA9BA] border-[#243449]",
  description: "Consent status could not be interpreted. Biometric processing is treated as blocked.",
};

export function getConsentStatusMeta(status: string | null | undefined): ConsentStatusMeta {
  const normalized = String(status || "").trim().toUpperCase();
  if (normalized === "GRANTED") {
    return {
      status: "GRANTED",
      label: "GRANTED",
      badgeStyle: "bg-[#22C55E]/15 text-[#22C55E] border-[#22C55E]/40",
      description: "Explicit biometric consent is recorded for this case. Biometric processing is permitted.",
      isGranted: true,
      isWithdrawn: false,
    };
  }
  if (normalized === "WITHDRAWN") {
    return {
      status: "WITHDRAWN",
      label: "WITHDRAWN",
      badgeStyle: "bg-[#F87171]/15 text-[#F87171] border-[#F87171]/40",
      description: "Biometric consent is withdrawn. Biometric processing is blocked for this case.",
      isGranted: false,
      isWithdrawn: true,
    };
  }
  if (normalized === "NOT_REQUESTED") {
    return {
      status: "NOT_REQUESTED",
      label: "NOT REQUESTED",
      badgeStyle: "bg-[#101C2C] text-[#CBD5E1] border-[#344A63]",
      description: "No explicit biometric consent is recorded. Biometric processing is blocked.",
      isGranted: false,
      isWithdrawn: false,
    };
  }
  return { ...UNKNOWN_META, status: "UNKNOWN", isGranted: false, isWithdrawn: false };
}

export type ErasureStatusMeta = BadgeMeta & {
  status: BiometricErasureStatusValue | "UNKNOWN";
  isPartialFailure: boolean;
  isLegalHoldSuspended: boolean;
  isErased: boolean;
};

export function getErasureStatusMeta(status: string | null | undefined): ErasureStatusMeta {
  const normalized = String(status || "").trim().toUpperCase();
  if (normalized === "ERASED") {
    return {
      status: "ERASED",
      label: "ERASED",
      badgeStyle: "bg-[#22C55E]/15 text-[#22C55E] border-[#22C55E]/40",
      description: "Application-level biometric records and managed artifacts were verified unlinked or scrubbed.",
      isPartialFailure: false,
      isLegalHoldSuspended: false,
      isErased: true,
    };
  }
  if (normalized === "PARTIAL_FAILURE") {
    return {
      status: "PARTIAL_FAILURE",
      label: "PARTIAL FAILURE",
      badgeStyle: "bg-[#F87171]/15 text-[#F87171] border-[#F87171]/40",
      description:
        "Consent is withdrawn, but one or more biometric artifacts failed deletion verification. Data may remain on storage.",
      isPartialFailure: true,
      isLegalHoldSuspended: false,
      isErased: false,
    };
  }
  if (normalized === "SUSPENDED_LEGAL_HOLD") {
    return {
      status: "SUSPENDED_LEGAL_HOLD",
      label: "SUSPENDED — LEGAL HOLD",
      badgeStyle: "bg-[#FBBF24]/15 text-[#FBBF24] border-[#FBBF24]/40",
      description:
        "Consent is withdrawn and active analysis is scrubbed. Legally held biometric files or reports are preserved with restricted access.",
      isPartialFailure: false,
      isLegalHoldSuspended: true,
      isErased: false,
    };
  }
  if (normalized === "PENDING") {
    return {
      status: "PENDING",
      label: "PENDING",
      badgeStyle: "bg-[#3B82F6]/15 text-[#3B82F6] border-[#D6B36A]/40",
      description: "Erasure is queued but not yet verified.",
      isPartialFailure: false,
      isLegalHoldSuspended: false,
      isErased: false,
    };
  }
  if (normalized === "NONE") {
    return {
      status: "NONE",
      label: "NOT APPLICABLE",
      badgeStyle: "bg-[#101C2C] text-[#CBD5E1] border-[#344A63]",
      description: "No biometric artifacts required erasure for this case.",
      isPartialFailure: false,
      isLegalHoldSuspended: false,
      isErased: false,
    };
  }
  return {
    ...UNKNOWN_META,
    status: "UNKNOWN",
    isPartialFailure: false,
    isLegalHoldSuspended: false,
    isErased: false,
  };
}

export function getLegalHoldScopeLabel(
  scope: BiometricLegalHoldScope | string | null | undefined,
  active: boolean | null | undefined
): string {
  if (!active) return "NO ACTIVE LEGAL HOLD";
  const normalized = String(scope || "").trim().toUpperCase();
  if (normalized === "CASE") return "CASE-LEVEL LEGAL HOLD";
  if (normalized === "DOCUMENT") return "DOCUMENT-LEVEL LEGAL HOLD";
  if (normalized === "MIXED") return "CASE- AND DOCUMENT-LEVEL LEGAL HOLD";
  return "LEGAL HOLD ACTIVE";
}

export function formatConsentTimestamp(value: string | null | undefined): string {
  if (!value) return "NOT RECORDED";
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return "NOT RECORDED";
  return parsed.toUTCString();
}

export type ConsentWithdrawPermission = {
  allowed: boolean;
  reason: string;
};

export function canWithdrawConsent(input: {
  role: string | null | undefined;
  userId: string | null | undefined;
  createdBy: string | null | undefined;
  assignedTo: string | null | undefined;
}): ConsentWithdrawPermission {
  const role = String(input.role || "").trim().toUpperCase();
  if (role === "ADMINISTRATOR") {
    return { allowed: true, reason: "Administrators may withdraw biometric consent on any case." };
  }
  if (role === "INVESTIGATOR") {
    const userId = input.userId || "";
    if (userId && (userId === (input.createdBy || "") || userId === (input.assignedTo || ""))) {
      return { allowed: true, reason: "You are the assigned or creating investigator for this case." };
    }
    return {
      allowed: false,
      reason: "Only the assigned or creating investigator can withdraw consent for this case.",
    };
  }
  return {
    allowed: false,
    reason: "Your role can view this case but cannot withdraw biometric consent.",
  };
}

export type WithdrawalOutcomeMeta = {
  headline: string;
  severity: "SUCCESS" | "WARNING" | "ERROR";
  panelStyle: string;
  isPartialFailure: boolean;
  isLegalHoldSuspended: boolean;
  isIdempotentReplay: boolean;
};

export function getWithdrawalOutcomeMeta(
  result: Pick<
    BiometricConsentWithdrawResponse,
    "biometric_erasure_status" | "idempotent_replay" | "legal_hold_active"
  >
): WithdrawalOutcomeMeta {
  const erasure = getErasureStatusMeta(result.biometric_erasure_status);
  const isPartialFailure = erasure.isPartialFailure;
  const isLegalHoldSuspended = erasure.isLegalHoldSuspended || Boolean(result.legal_hold_active);

  if (isPartialFailure) {
    return {
      headline: "CONSENT WITHDRAWN — ERASURE INCOMPLETE",
      severity: "ERROR",
      panelStyle: "bg-[#F87171]/10 border-[#F87171]/40 text-red-100",
      isPartialFailure: true,
      isLegalHoldSuspended: false,
      isIdempotentReplay: Boolean(result.idempotent_replay),
    };
  }
  if (isLegalHoldSuspended) {
    return {
      headline: "CONSENT WITHDRAWN — LEGALLY HELD BIOMETRIC DATA RETAINED",
      severity: "WARNING",
      panelStyle: "bg-[#FBBF24]/10 border-[#FBBF24]/40 text-amber-100",
      isPartialFailure: false,
      isLegalHoldSuspended: true,
      isIdempotentReplay: Boolean(result.idempotent_replay),
    };
  }
  if (result.idempotent_replay) {
    return {
      headline: "CONSENT ALREADY WITHDRAWN",
      severity: "SUCCESS",
      panelStyle: "bg-[#101C2C] border-[#243449] text-[#E2E8F0]",
      isPartialFailure: false,
      isLegalHoldSuspended: false,
      isIdempotentReplay: true,
    };
  }
  return {
    headline: "BIOMETRIC CONSENT WITHDRAWN",
    severity: "SUCCESS",
    panelStyle: "bg-[#22C55E]/10 border-[#22C55E]/40 text-emerald-100",
    isPartialFailure: false,
    isLegalHoldSuspended: false,
    isIdempotentReplay: false,
  };
}

export type DisposalSummaryRow = {
  label: string;
  value: number;
  tone: "erased" | "held" | "failed" | "preserved";
};

export function getDisposalSummaryRows(disposal: BiometricDisposalSummary): DisposalSummaryRow[] {
  return [
    { label: "SELFIE DOCUMENTS ERASED", value: disposal.selfie_documents_erased, tone: "erased" },
    { label: "SELFIE DOCUMENTS HELD", value: disposal.selfie_documents_held, tone: "held" },
    { label: "SELFIE DOCUMENTS FAILED", value: disposal.selfie_documents_failed, tone: "failed" },
    { label: "DERIVED FILES ERASED", value: disposal.derived_files_erased, tone: "erased" },
    { label: "DERIVED FILES HELD", value: disposal.derived_files_held, tone: "held" },
    { label: "DERIVED FILES FAILED", value: disposal.derived_files_failed, tone: "failed" },
    { label: "OCR RECORDS DELETED", value: disposal.ocr_records_deleted, tone: "erased" },
    { label: "FORENSIC RECORDS DELETED", value: disposal.forensic_records_deleted, tone: "erased" },
    { label: "REPORTS INVALIDATED", value: disposal.reports_invalidated, tone: "erased" },
    { label: "REPORTS HELD", value: disposal.reports_held, tone: "held" },
    { label: "REPORTS FAILED", value: disposal.reports_failed, tone: "failed" },
    { label: "NON-BIOMETRIC DOCUMENTS PRESERVED", value: disposal.non_biometric_documents_preserved, tone: "preserved" },
    { label: "LEDGER RECORDS PRESERVED", value: disposal.ledger_records_preserved, tone: "preserved" },
  ];
}

export function getFailedArtifactLines(disposal: BiometricDisposalSummary): string[] {
  return (disposal.failed_artifacts || []).map((artifact) => {
    const type = artifact.artifact_type || "ARTIFACT";
    const id = artifact.artifact_id || "UNKNOWN";
    const error = artifact.error || "Deletion failed.";
    return `${type} ${id}: ${error}`;
  });
}

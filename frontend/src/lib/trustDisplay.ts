import type { TrustEvidenceStatus, TrustScoreInterpretation } from "./types";

export const TRUST_CATEGORY_ORDER = [
  "CRYPTOGRAPHIC_VERIFICATION",
  "EXTERNAL_VERIFICATION",
  "DOCUMENT_INTEGRITY",
  "IDENTITY_CONSISTENCY",
  "DOCUMENT_STRUCTURE",
  "IMAGE_FORENSICS",
  "BIOMETRIC_VERIFICATION",
] as const;

export interface TrustBandMeta {
  label: string;
  shortLabel: string;
  description: string;
  className: string;
  barClassName: string;
}

export function getTrustBandMeta(
  interpretation: TrustScoreInterpretation | null | undefined,
  authenticityVerified = false
): TrustBandMeta {
  const key = String(interpretation || "").toUpperCase();
  if (key === "HIGH_EVIDENCE_SUPPORT" && authenticityVerified) {
    return {
      label: "High Evidence Support",
      shortLabel: "HIGH SUPPORT",
      description:
        "Independent cryptographic or authoritative evidence supports the evaluated checks. Still does not override Phase B decision rules.",
      className: "bg-[#22C55E]/15 text-[#34D399] border-[#22C55E]/40",
      barClassName: "bg-[#22C55E]",
    };
  }
  if (key === "MODERATE_EVIDENCE_SUPPORT") {
    return {
      label: "Moderate Evidence Support",
      shortLabel: "MODERATE SUPPORT",
      description:
        "Multiple local checks succeeded, though independent cryptographic or external issuer proof remains incomplete.",
      className: "bg-[#55D6C2]/15 text-[#55D6C2] border-[#55D6C2]/40",
      barClassName: "bg-[#55D6C2]",
    };
  }
  if (key === "LIMITED_EVIDENCE_SUPPORT") {
    return {
      label: "Limited Evidence Support",
      shortLabel: "LIMITED SUPPORT",
      description:
        "Only partial structural, integrity, or heuristic evidence was available. Treat as non-conclusive for authenticity.",
      className: "bg-[#FBBF24]/15 text-[#FBBF24] border-[#FBBF24]/40",
      barClassName: "bg-[#FBBF24]",
    };
  }
  return {
    label: "Insufficient Evidence",
    shortLabel: "INSUFFICIENT",
    description:
      "Available evidence is insufficient (or contains a definitive failure). Missing evidence is NOT treated as proof of fraud.",
    className: "bg-[#9AA9BA]/15 text-[#CBD5E1] border-[#64748B]/40",
    barClassName: "bg-[#64748B]",
  };
}

export function getTrustEvidenceStatusBadge(
  status: TrustEvidenceStatus | string | null | undefined,
  displayStatusOverride?: string | null
): {
  label: string;
  className: string;
} {
  const override = String(displayStatusOverride || "").toUpperCase();
  if (override === "UNVERIFIED") {
    return {
      label: "UNVERIFIED",
      className: "bg-[#64748B]/15 text-[#CBD5E1] border-[#64748B]/40",
    };
  }
  const normalized = String(status || "").trim().toUpperCase().replace(/\s+/g, "_");
  switch (normalized) {
    case "VERIFIED":
    case "CHECKS_PASSED":
      return {
        label: "CHECKS PASSED",
        className: "bg-[#22C55E]/15 text-[#34D399] border-[#22C55E]/40",
      };
    case "MATCH":
      return {
        label: "MATCH",
        className: "bg-[#55D6C2]/15 text-[#55D6C2] border-[#55D6C2]/40",
      };
    case "MISMATCH":
      return {
        label: "MISMATCH",
        className: "bg-[#F87171]/15 text-[#F87171] border-[#F87171]/40",
      };
    case "FAILED":
      return {
        label: "FAILED",
        className: "bg-[#F87171]/15 text-[#F87171] border-[#F87171]/40",
      };
    case "INCONCLUSIVE":
      return {
        label: "INCONCLUSIVE",
        className: "bg-[#FBBF24]/15 text-[#FBBF24] border-[#FBBF24]/40",
      };
    case "INSUFFICIENT_EVIDENCE":
      return {
        label: "INSUFFICIENT EVIDENCE",
        className: "bg-[#FBBF24]/15 text-[#FBBF24] border-[#FBBF24]/40",
      };
    case "NOT_AVAILABLE":
      return {
        label: "NOT AVAILABLE",
        className: "bg-[#64748B]/15 text-[#CBD5E1] border-[#64748B]/40",
      };
    case "NOT_APPLICABLE":
      return {
        label: "NOT APPLICABLE",
        className: "bg-[#1E293B] text-[#9AA9BA] border-[#334155]",
      };
    case "UNVERIFIED":
      return {
        label: "UNVERIFIED",
        className: "bg-[#64748B]/15 text-[#CBD5E1] border-[#64748B]/40",
      };
    case "POTENTIAL_INDICATORS":
      return {
        label: "POTENTIAL INDICATORS",
        className: "bg-[#F87171]/15 text-[#F87171] border-[#F87171]/40",
      };
    case "REVIEW_REQUIRED":
      return {
        label: "REVIEW REQUIRED",
        className: "bg-[#FBBF24]/15 text-[#FBBF24] border-[#FBBF24]/40",
      };
    default:
      return {
        label: "UNKNOWN",
        className: "bg-[#1E293B] text-[#9AA9BA] border-[#334155]",
      };
  }
}

export function formatFinalOutcomeMeta(outcome: string | null | undefined): {
  label: string;
  className: string;
} {
  switch (String(outcome || "").toUpperCase()) {
    case "NO_SIGNIFICANT_ANOMALIES_DETECTED":
      return {
        label: "NO SIGNIFICANT ANOMALIES DETECTED",
        className: "bg-[#22C55E]/15 text-[#34D399] border-[#22C55E]/40",
      };
    case "POTENTIAL_MANIPULATION_DETECTED":
      return {
        label: "POTENTIAL MANIPULATION DETECTED",
        className: "bg-[#F87171]/15 text-[#F87171] border-[#F87171]/40",
      };
    case "OFFICIAL_VERIFICATION_PENDING":
      return {
        label: "OFFICIAL VERIFICATION PENDING",
        className: "bg-[#55D6C2]/15 text-[#55D6C2] border-[#55D6C2]/40",
      };
    case "REVIEW_REQUIRED":
    default:
      return {
        label: "REVIEW REQUIRED",
        className: "bg-[#FBBF24]/15 text-[#FBBF24] border-[#FBBF24]/40",
      };
  }
}

export function formatTrustScoreValue(score: number | null | undefined): string {
  if (score === null || score === undefined || Number.isNaN(Number(score))) {
    return "N/A";
  }
  const clamped = Math.max(0, Math.min(100, Number(score)));
  return Number.isInteger(clamped) ? `${clamped}` : clamped.toFixed(1);
}

export function formatPercentage(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(Number(value))) {
    return "0%";
  }
  const clamped = Math.max(0, Math.min(100, Number(value)));
  return `${clamped.toFixed(1).replace(/\.0$/, "")}%`;
}

export function clampBarWidth(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(Number(value))) {
    return "0%";
  }
  return `${Math.max(0, Math.min(100, Number(value))).toFixed(1)}%`;
}

export function formatScoreDelta(
  current: number | null | undefined,
  previous: number | null | undefined
): string {
  if (
    current === null ||
    current === undefined ||
    previous === null ||
    previous === undefined ||
    Number.isNaN(Number(current)) ||
    Number.isNaN(Number(previous))
  ) {
    return "—";
  }
  const delta = Math.round((Number(current) - Number(previous)) * 10) / 10;
  if (delta === 0) return "0.0";
  return delta > 0 ? `+${delta.toFixed(1)}` : delta.toFixed(1);
}

export function formatCategoryName(category: string): string {
  return String(category || "")
    .split("_")
    .filter(Boolean)
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1).toLowerCase())
    .join(" ");
}

export function formatConfidenceBadge(
  confidence: string | null | undefined,
  authoritativeFailureDetected = false
): {
  label: string;
  className: string;
  explanation?: string;
} {
  const key = String(confidence || "").toUpperCase();
  if (key === "HIGH" && authoritativeFailureDetected) {
    return {
      label: "CONFIDENCE: HIGH (FAILURE FINDING)",
      className: "bg-[#F87171]/15 text-[#F87171] border-[#F87171]/40",
      explanation:
        "High confidence refers to confidence in the authoritative failure finding, not confidence that the document is authentic.",
    };
  }
  if (key === "HIGH") {
    return {
      label: "CONFIDENCE: HIGH",
      className: "bg-[#3B82F6]/15 text-[#F0D9A3] border-[#D6B36A]/40",
    };
  }
  if (key === "MODERATE") {
    return {
      label: "CONFIDENCE: MODERATE",
      className: "bg-[#55D6C2]/15 text-[#55D6C2] border-[#55D6C2]/40",
    };
  }
  if (key === "LOW") {
    return {
      label: "CONFIDENCE: LOW",
      className: "bg-[#FBBF24]/15 text-[#FBBF24] border-[#FBBF24]/40",
    };
  }
  return {
    label: "CONFIDENCE: INSUFFICIENT",
    className: "bg-[#64748B]/15 text-[#CBD5E1] border-[#64748B]/40",
  };
}

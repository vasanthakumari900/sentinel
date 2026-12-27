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
      className: "bg-[#10B981]/15 text-[#34D399] border-[#10B981]/40",
      barClassName: "bg-[#10B981]",
    };
  }
  if (key === "MODERATE_EVIDENCE_SUPPORT") {
    return {
      label: "Moderate Evidence Support",
      shortLabel: "MODERATE SUPPORT",
      description:
        "Multiple local checks succeeded, though independent cryptographic or external issuer proof remains incomplete.",
      className: "bg-[#06B6D4]/15 text-[#22D3EE] border-[#06B6D4]/40",
      barClassName: "bg-[#06B6D4]",
    };
  }
  if (key === "LIMITED_EVIDENCE_SUPPORT") {
    return {
      label: "Limited Evidence Support",
      shortLabel: "LIMITED SUPPORT",
      description:
        "Only partial structural, integrity, or heuristic evidence was available. Treat as non-conclusive for authenticity.",
      className: "bg-[#F59E0B]/15 text-[#FBBF24] border-[#F59E0B]/40",
      barClassName: "bg-[#F59E0B]",
    };
  }
  return {
    label: "Insufficient Evidence",
    shortLabel: "INSUFFICIENT",
    description:
      "Available evidence is insufficient (or contains a definitive failure). Missing evidence is NOT treated as proof of fraud.",
    className: "bg-[#94A3B8]/15 text-[#CBD5E1] border-[#64748B]/40",
    barClassName: "bg-[#64748B]",
  };
}

export function getTrustEvidenceStatusBadge(status: TrustEvidenceStatus | string | null | undefined): {
  label: string;
  className: string;
} {
  switch (String(status || "").toUpperCase()) {
    case "VERIFIED":
      return {
        label: "VERIFIED",
        className: "bg-[#10B981]/15 text-[#34D399] border-[#10B981]/40",
      };
    case "FAILED":
      return {
        label: "FAILED",
        className: "bg-[#EF4444]/15 text-[#F87171] border-[#EF4444]/40",
      };
    case "INCONCLUSIVE":
      return {
        label: "INCONCLUSIVE",
        className: "bg-[#F59E0B]/15 text-[#FBBF24] border-[#F59E0B]/40",
      };
    case "NOT_AVAILABLE":
      return {
        label: "NOT AVAILABLE",
        className: "bg-[#64748B]/15 text-[#CBD5E1] border-[#64748B]/40",
      };
    case "NOT_APPLICABLE":
      return {
        label: "NOT APPLICABLE",
        className: "bg-[#1E293B] text-[#94A3B8] border-[#334155]",
      };
    default:
      return {
        label: "UNKNOWN",
        className: "bg-[#1E293B] text-[#94A3B8] border-[#334155]",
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
      className: "bg-[#EF4444]/15 text-[#F87171] border-[#EF4444]/40",
      explanation:
        "High confidence refers to confidence in the authoritative failure finding, not confidence that the document is authentic.",
    };
  }
  if (key === "HIGH") {
    return {
      label: "CONFIDENCE: HIGH",
      className: "bg-[#3B82F6]/15 text-[#60A5FA] border-[#3B82F6]/40",
    };
  }
  if (key === "MODERATE") {
    return {
      label: "CONFIDENCE: MODERATE",
      className: "bg-[#06B6D4]/15 text-[#22D3EE] border-[#06B6D4]/40",
    };
  }
  if (key === "LOW") {
    return {
      label: "CONFIDENCE: LOW",
      className: "bg-[#F59E0B]/15 text-[#FBBF24] border-[#F59E0B]/40",
    };
  }
  return {
    label: "CONFIDENCE: INSUFFICIENT",
    className: "bg-[#64748B]/15 text-[#CBD5E1] border-[#64748B]/40",
  };
}

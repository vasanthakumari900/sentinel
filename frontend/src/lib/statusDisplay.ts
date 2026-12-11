export interface RiskDisplayMeta {
  label: string;
  gaugeBadgeStyle: string;
  tableBadgeStyle: string;
}

export function formatVerificationStatus(status?: string | null): string {
  if (!status) return "NOT PRESENT";
  const normalized = status.toUpperCase();
  if (normalized === "NOT_PRESENT") return "NOT PRESENT";
  if (normalized === "NOT_CONFIGURED") return "NOT CONFIGURED";
  if (normalized === "CODE_UNREADABLE") return "CODE UNREADABLE";
  if (normalized === "INCONCLUSIVE_FORMAT") return "INCONCLUSIVE";
  return normalized.replace(/_/g, " ");
}

export function getGaugeDisplayMeta(score: number, riskLevel?: string | null): RiskDisplayMeta {
  const normalizedScore = Math.max(0, Math.min(100, Number.isFinite(score) ? score : 0));
  const level = (riskLevel || "").toUpperCase();

  if (level === "HIGH_FRAUD_RISK") {
    return {
      label: "HIGH FRAUD RISK",
      gaugeBadgeStyle: "bg-zinc-900 text-white border-red-500/60",
      tableBadgeStyle: "bg-zinc-900 text-white border-red-500/60",
    };
  }
  if (level === "SUSPICIOUS") {
    return {
      label: "SUSPICIOUS",
      gaugeBadgeStyle: "bg-zinc-900 text-white border-zinc-500",
      tableBadgeStyle: "bg-zinc-900 text-zinc-200 border-zinc-500",
    };
  }
  if (level === "REQUIRES_REVIEW") {
    return {
      label: "REQUIRES REVIEW",
      gaugeBadgeStyle: "bg-zinc-900 text-amber-200 border-amber-500/50",
      tableBadgeStyle: "bg-zinc-900 text-zinc-300 border-zinc-600",
    };
  }
  if (level === "INCONCLUSIVE") {
    return {
      label: "INCONCLUSIVE",
      gaugeBadgeStyle: "bg-zinc-900 text-amber-200 border-amber-500/40",
      tableBadgeStyle: "bg-zinc-900 text-amber-200 border-amber-500/40",
    };
  }
  if (level === "PENDING" || !level) {
    return {
      label: "PENDING",
      gaugeBadgeStyle: "bg-zinc-900 text-zinc-400 border-zinc-800",
      tableBadgeStyle: "bg-zinc-900 text-zinc-400 border-zinc-800",
    };
  }
  if (level === "LOW_RISK" && normalizedScore >= 80) {
    return {
      label: "VERIFIED / LOW RISK",
      gaugeBadgeStyle: "bg-zinc-900 text-white border-zinc-700",
      tableBadgeStyle: "bg-zinc-900 text-white border-zinc-700",
    };
  }
  if (level === "LOW_RISK") {
    // Safety fallback if low-risk label arrived with sub-80 score
    return {
      label: normalizedScore < 40 ? "HIGH FRAUD RISK" : normalizedScore < 60 ? "SUSPICIOUS" : "REQUIRES REVIEW",
      gaugeBadgeStyle: "bg-zinc-900 text-amber-200 border-amber-500/50",
      tableBadgeStyle: "bg-zinc-900 text-zinc-300 border-zinc-600",
    };
  }

  return {
    label: formatVerificationStatus(level),
    gaugeBadgeStyle: "bg-zinc-900 text-zinc-300 border-zinc-700",
    tableBadgeStyle: "bg-zinc-900 text-zinc-300 border-zinc-700",
  };
}

export function getCaseBadgeMeta(riskLevel?: string | null): { label: string; badgeClass: string } {
  const level = (riskLevel || "").toUpperCase();
  if (level === "LOW_RISK") {
    return { label: "LOW RISK", badgeClass: "bg-zinc-900 text-white border border-zinc-700" };
  }
  if (level === "REQUIRES_REVIEW") {
    return { label: "REVIEW", badgeClass: "bg-zinc-900 text-zinc-300 border border-zinc-600" };
  }
  if (level === "SUSPICIOUS") {
    return { label: "SUSPICIOUS", badgeClass: "bg-zinc-900 text-zinc-200 border border-zinc-500" };
  }
  if (level === "HIGH_FRAUD_RISK") {
    return { label: "HIGH FRAUD", badgeClass: "bg-zinc-900 text-white border border-red-500/60" };
  }
  if (level === "INCONCLUSIVE") {
    return { label: "INCONCLUSIVE", badgeClass: "bg-zinc-900 text-amber-200 border border-amber-500/40" };
  }
  if (!level || level === "PENDING") {
    return { label: "PENDING", badgeClass: "bg-zinc-900 text-zinc-400 border border-zinc-800" };
  }
  return { label: formatVerificationStatus(level), badgeClass: "bg-zinc-900 text-zinc-300 border border-zinc-700" };
}

export function getQrCryptoDisplayText(cryptoStatus?: string | null): string {
  if (!cryptoStatus || cryptoStatus === "NOT_APPLICABLE") {
    return "NOT APPLICABLE";
  }
  if (cryptoStatus === "VERIFIED") {
    return "VERIFIED";
  }
  return "NOT VERIFIED OFFLINE";
}

export function getMrzCheckDigitDisplayText(checksumValid?: boolean | null, mrzDetected?: boolean): string {
  if (checksumValid === true) {
    return "CHECK DIGITS VALID (NON-CRYPTOGRAPHIC)";
  }
  if (checksumValid === false) {
    return "INVALID CHECK DIGITS";
  }
  if (mrzDetected) {
    return "INCONCLUSIVE";
  }
  return "NOT PRESENT";
}

export function getSyntheticRiskDisplayText(
  syntheticAnalysis?: { synthetic_risk?: string | null } | null
): string {
  if (!syntheticAnalysis || Object.keys(syntheticAnalysis).length === 0) {
    return "NOT PRESENT";
  }
  const risk = syntheticAnalysis.synthetic_risk;
  if (!risk || risk.toUpperCase() === "UNCONFIGURED") {
    return "NOT CONFIGURED";
  }
  return formatVerificationStatus(risk);
}

export function getPillarBadgeStyle(status?: string | null): string {
  const s = (status || "").toUpperCase();
  if (s === "VERIFIED") {
    return "bg-emerald-950/60 text-emerald-300 border-emerald-700/60";
  }
  if (s === "SUSPICIOUS") {
    return "bg-red-950/60 text-red-300 border-red-700/60";
  }
  if (s === "REVIEW" || s === "INCONCLUSIVE") {
    return "bg-amber-950/50 text-amber-200 border-amber-700/50";
  }
  return "bg-zinc-900 text-zinc-400 border-zinc-700";
}

export interface RiskDisplayMeta {
  label: string;
  gaugeBadgeStyle: string;
  tableBadgeStyle: string;
}

export interface GaugeDisplayOptions {
  authenticityAssuranceLevel?: string | null;
  insufficientUsableEvidence?: boolean | null;
  insufficientEvidence?: boolean | null;
  insufficientForAssurance?: boolean | null;
  evidenceSufficiencyState?: string | null;
}

export interface AssuranceDisplayMeta {
  code: string;
  label: string;
  description: string;
  badgeStyle: string;
  isCryptographicallyVerified: boolean;
}

export function formatVerificationStatus(status?: string | null): string {
  if (!status) return "NOT PRESENT";
  const normalized = status.toUpperCase();
  if (normalized === "NOT_PRESENT") return "NOT PRESENT";
  if (normalized === "NOT_CONFIGURED") return "NOT CONFIGURED";
  if (normalized === "NOT_APPLICABLE") return "NOT APPLICABLE";
  if (normalized === "CODE_UNREADABLE") return "CODE UNREADABLE";
  if (normalized === "INCONCLUSIVE_FORMAT") return "INCONCLUSIVE";
  return normalized.replace(/_/g, " ");
}

export function formatNullableNumber(
  value: number | null | undefined,
  suffix = "",
  unavailableLabel = "N/A"
): string {
  if (value === null || value === undefined || typeof value !== "number" || !Number.isFinite(value)) {
    return unavailableLabel;
  }
  return `${value}${suffix}`;
}

export function getAssuranceDisplayMeta(level?: string | null): AssuranceDisplayMeta {
  const code = (level || "").trim().toUpperCase();
  if (code === "CRYPTOGRAPHICALLY_VERIFIED") {
    return {
      code,
      label: "CRYPTOGRAPHICALLY VERIFIED",
      description: "Trusted issuer cryptographic signature or ICAO Passive Authentication validated.",
      badgeStyle: "bg-[#10B981]/15 text-[#10B981] border-[#10B981]/40",
      isCryptographicallyVerified: true,
    };
  }
  if (code === "CONSISTENCY_CORROBORATED") {
    return {
      code,
      label: "CONSISTENCY CORROBORATED",
      description:
        "Available offline signals agree locally without cryptographic issuer signature or calibrated provenance proof.",
      badgeStyle: "bg-[#06B6D4]/15 text-[#06B6D4] border-[#06B6D4]/40",
      isCryptographicallyVerified: false,
    };
  }
  if (code === "SYNTACTIC_AND_HEURISTIC_ONLY") {
    return {
      code,
      label: "SYNTACTIC & HEURISTIC ONLY",
      description:
        "Checks rely on syntactic rules or uncalibrated heuristics; absence of anomalies does not establish issuer origin.",
      badgeStyle: "bg-[#F59E0B]/15 text-[#F59E0B] border-[#F59E0B]/40",
      isCryptographicallyVerified: false,
    };
  }
  if (code === "UNVERIFIED_INSUFFICIENT") {
    return {
      code,
      label: "UNVERIFIED — INSUFFICIENT EVIDENCE",
      description: "Missing, incomplete, or unreadable verification signals prevent identity assurance.",
      badgeStyle: "bg-[#F59E0B]/15 text-[#F59E0B] border-[#F59E0B]/40",
      isCryptographicallyVerified: false,
    };
  }
  if (code === "COMPROMISED_OR_CONTRADICTORY") {
    return {
      code,
      label: "COMPROMISED / CONTRADICTORY",
      description: "Confirmed identity contradiction or corroborated severe anomaly detected.",
      badgeStyle: "bg-[#EF4444]/15 text-[#EF4444] border-[#EF4444]/40",
      isCryptographicallyVerified: false,
    };
  }
  if (!code) {
    return {
      code: "LEGACY_UNRECORDED",
      label: "ASSURANCE NOT RECORDED (LEGACY)",
      description: "Historical screening record created before Stage 3 assurance classification.",
      badgeStyle: "bg-[#0F1A2C] text-[#94A3B8] border-[#24354F]",
      isCryptographicallyVerified: false,
    };
  }
  return {
    code,
    label: formatVerificationStatus(code),
    description: "Assurance state reported by risk engine.",
    badgeStyle: "bg-[#0F1A2C] text-[#CBD5E1] border-[#334B6E]",
    isCryptographicallyVerified: false,
  };
}

export function getSufficiencyStateLabel(state?: string | null): string {
  const normalized = (state || "").trim().toUpperCase();
  if (!normalized) return "NOT RECORDED (LEGACY)";
  if (normalized === "INSUFFICIENT_USABLE_EVIDENCE") return "INSUFFICIENT USABLE EVIDENCE";
  if (normalized === "CONTRADICTION_DETECTED") return "CONTRADICTION DETECTED";
  if (normalized === "INCOMPLETE_VERIFICATION_SIGNAL") return "INCOMPLETE VERIFICATION SIGNAL";
  if (normalized === "HEURISTIC_ONLY_NO_INDEPENDENT_PROOF") {
    return "HEURISTIC ONLY (NO INDEPENDENT PROOF)";
  }
  if (normalized === "SUFFICIENT_INDEPENDENT_VALIDATION") {
    return "SUFFICIENT INDEPENDENT VALIDATION";
  }
  return formatVerificationStatus(normalized);
}

export function formatElaStatusDisplay(status?: string | null): string {
  const normalized = (status || "").trim().toUpperCase();
  if (!normalized) return "NOT RECORDED";
  if (normalized === "NORMAL" || normalized === "NORMAL_AUTHENTIC") {
    return "NO ELA ANOMALY DETECTED (LEGACY RECORD)";
  }
  if (normalized === "NO_ELA_ANOMALY_DETECTED") {
    return "NO ELA ANOMALY DETECTED";
  }
  return formatVerificationStatus(normalized);
}

export function getGaugeDisplayMeta(
  score: number | null | undefined,
  riskLevel?: string | null,
  options?: GaugeDisplayOptions
): RiskDisplayMeta {
  const hasNumericScore = typeof score === "number" && Number.isFinite(score);
  const normalizedScore = hasNumericScore ? Math.max(0, Math.min(100, score)) : 0;
  const level = (riskLevel || "").toUpperCase();
  const insufficientUsable =
    options?.insufficientUsableEvidence === true || options?.insufficientEvidence === true;
  const assuranceUpper = (options?.authenticityAssuranceLevel || "").trim().toUpperCase();
  const cryptoVerified =
    assuranceUpper === "CRYPTOGRAPHICALLY_VERIFIED" && options?.insufficientForAssurance !== true;

  if (level === "HIGH_FRAUD_RISK") {
    return {
      label: "HIGH FRAUD RISK",
      gaugeBadgeStyle: "bg-[#EF4444]/15 text-[#EF4444] border-[#EF4444]/40",
      tableBadgeStyle: "bg-[#EF4444]/15 text-[#EF4444] border-[#EF4444]/40",
    };
  }
  if (level === "SUSPICIOUS") {
    return {
      label: "SUSPICIOUS",
      gaugeBadgeStyle: "bg-[#F59E0B]/15 text-[#F59E0B] border-[#F59E0B]/45",
      tableBadgeStyle: "bg-[#F59E0B]/15 text-[#F59E0B] border-[#F59E0B]/45",
    };
  }
  if (level === "INCONCLUSIVE" || insufficientUsable) {
    return {
      label: "INCONCLUSIVE",
      gaugeBadgeStyle: "bg-[#06B6D4]/15 text-[#06B6D4] border-[#06B6D4]/40",
      tableBadgeStyle: "bg-[#06B6D4]/15 text-[#06B6D4] border-[#06B6D4]/40",
    };
  }
  if (level === "REQUIRES_REVIEW") {
    return {
      label: "REQUIRES REVIEW",
      gaugeBadgeStyle: "bg-[#F59E0B]/15 text-[#F59E0B] border-[#F59E0B]/40",
      tableBadgeStyle: "bg-[#F59E0B]/15 text-[#F59E0B] border-[#F59E0B]/40",
    };
  }
  if (level === "PENDING" || !level) {
    return {
      label: "PENDING",
      gaugeBadgeStyle: "bg-[#0F1A2C] text-[#94A3B8] border-[#24354F]",
      tableBadgeStyle: "bg-[#0F1A2C] text-[#94A3B8] border-[#24354F]",
    };
  }
  if (level === "LOW_RISK" && hasNumericScore && normalizedScore >= 80) {
    if (cryptoVerified) {
      return {
        label: "CRYPTOGRAPHICALLY VERIFIED / LOW RISK",
        gaugeBadgeStyle: "bg-[#10B981]/15 text-[#10B981] border-[#10B981]/40",
        tableBadgeStyle: "bg-[#10B981]/15 text-[#10B981] border-[#10B981]/40",
      };
    }
    return {
      label: "LOW INDICATIVE RISK",
      gaugeBadgeStyle: "bg-[#3B82F6]/15 text-[#3B82F6] border-[#3B82F6]/40",
      tableBadgeStyle: "bg-[#3B82F6]/15 text-[#3B82F6] border-[#3B82F6]/40",
    };
  }
  if (level === "LOW_RISK") {
    if (!hasNumericScore) {
      return {
        label: "INCONCLUSIVE",
        gaugeBadgeStyle: "bg-[#F59E0B]/15 text-[#F59E0B] border-[#F59E0B]/40",
        tableBadgeStyle: "bg-[#F59E0B]/15 text-[#F59E0B] border-[#F59E0B]/40",
      };
    }
    return {
      label: normalizedScore < 40 ? "HIGH FRAUD RISK" : normalizedScore < 60 ? "SUSPICIOUS" : "REQUIRES REVIEW",
      gaugeBadgeStyle: "bg-[#F59E0B]/15 text-[#F59E0B] border-[#F59E0B]/40",
      tableBadgeStyle: "bg-[#F59E0B]/15 text-[#F59E0B] border-[#F59E0B]/40",
    };
  }

  return {
    label: formatVerificationStatus(level),
    gaugeBadgeStyle: "bg-[#0F1A2C] text-[#CBD5E1] border-[#24354F]",
    tableBadgeStyle: "bg-[#0F1A2C] text-[#CBD5E1] border-[#24354F]",
  };
}

/**
 * @deprecated Legacy risk badge helper without assurance-level or workflow-state awareness.
 * Retained for backward compatibility; prefer `getGaugeDisplayMeta()` and `getAssuranceDisplayMeta()`.
 */
export function getCaseBadgeMeta(riskLevel?: string | null): { label: string; badgeClass: string } {
  const level = (riskLevel || "").toUpperCase();
  if (level === "LOW_RISK") {
    return { label: "LOW RISK", badgeClass: "bg-[#3B82F6]/15 text-[#3B82F6] border border-[#3B82F6]/40" };
  }
  if (level === "REQUIRES_REVIEW") {
    return { label: "REVIEW", badgeClass: "bg-[#F59E0B]/15 text-[#F59E0B] border border-[#F59E0B]/40" };
  }
  if (level === "SUSPICIOUS") {
    return { label: "SUSPICIOUS", badgeClass: "bg-[#F59E0B]/20 text-[#F59E0B] border border-[#F59E0B]/50" };
  }
  if (level === "HIGH_FRAUD_RISK") {
    return { label: "HIGH FRAUD", badgeClass: "bg-[#EF4444]/15 text-[#EF4444] border border-[#EF4444]/40" };
  }
  if (level === "INCONCLUSIVE") {
    return { label: "INCONCLUSIVE", badgeClass: "bg-[#06B6D4]/15 text-[#06B6D4] border border-[#06B6D4]/40" };
  }
  if (!level || level === "PENDING") {
    return { label: "PENDING", badgeClass: "bg-[#0F1A2C] text-[#94A3B8] border border-[#24354F]" };
  }
  return { label: formatVerificationStatus(level), badgeClass: "bg-[#0F1A2C] text-[#CBD5E1] border border-[#24354F]" };
}

export function getQrCryptoDisplayText(
  cryptoStatus?: string | null,
  assuranceLevel?: string | null
): string {
  if (!cryptoStatus || cryptoStatus === "NOT_APPLICABLE") {
    return "NOT APPLICABLE";
  }
  if (
    cryptoStatus.toUpperCase() === "VERIFIED" &&
    (assuranceLevel || "").trim().toUpperCase() === "CRYPTOGRAPHICALLY_VERIFIED"
  ) {
    return "CRYPTOGRAPHICALLY VERIFIED";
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
  syntheticAnalysis?: {
    synthetic_risk?: string | null;
    analysis_state?: string | null;
    status?: string | null;
    applicable?: boolean | null;
    biometric_processing_blocked?: boolean | null;
  } | null
): string {
  if (!syntheticAnalysis || Object.keys(syntheticAnalysis).length === 0) {
    return "NOT PRESENT";
  }
  const state = (syntheticAnalysis.analysis_state || "").trim().toUpperCase();
  const status = (syntheticAnalysis.status || "").trim().toUpperCase();
  const risk = (syntheticAnalysis.synthetic_risk || "").trim().toUpperCase();

  if (
    state === "CONSENT_REQUIRED" ||
    status === "CONSENT_REQUIRED" ||
    risk === "CONSENT_REQUIRED" ||
    syntheticAnalysis.biometric_processing_blocked === true
  ) {
    return "CONSENT REQUIRED";
  }
  if (status === "MISSING_REQUIRED_SELFIE" || state === "NOT_PRESENT") {
    return status === "MISSING_REQUIRED_SELFIE"
      ? "NOT PRESENT (MISSING REQUIRED SELFIE)"
      : "NOT PRESENT";
  }
  if (
    state === "NOT_APPLICABLE" ||
    status === "NOT_APPLICABLE_NO_SELFIE" ||
    syntheticAnalysis.applicable === false
  ) {
    return "NOT APPLICABLE";
  }
  if (state === "NOT_CONFIGURED") {
    return "NOT CONFIGURED";
  }
  if (state === "EXECUTED") {
    if (!risk || risk === "UNCONFIGURED") {
      return "EXECUTED";
    }
    return formatVerificationStatus(risk);
  }
  if (!risk || risk === "UNCONFIGURED") {
    return "NOT CONFIGURED";
  }
  return formatVerificationStatus(risk);
}

export function getPillarBadgeStyle(status?: string | null): string {
  const s = (status || "").toUpperCase();
  if (s === "PASSED") {
    return "bg-[#10B981]/15 text-[#10B981] border-[#10B981]/40";
  }
  if (s === "VERIFIED") {
    return "bg-[#06B6D4]/15 text-[#06B6D4] border-[#06B6D4]/40";
  }
  if (s === "SUSPICIOUS" || s === "SUSPICIOUS_ANOMALY" || s === "FAILED_CONTRADICTION") {
    return "bg-[#EF4444]/15 text-[#EF4444] border-[#EF4444]/40";
  }
  if (s === "REVIEW" || s === "INCONCLUSIVE") {
    return "bg-[#F59E0B]/15 text-[#F59E0B] border-[#F59E0B]/40";
  }
  return "bg-[#0F1A2C] text-[#94A3B8] border-[#24354F]";
}

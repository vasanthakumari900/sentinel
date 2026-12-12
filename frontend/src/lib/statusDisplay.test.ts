import assert from "node:assert/strict";
import test from "node:test";
import {
  formatElaStatusDisplay,
  formatNullableNumber,
  formatVerificationStatus,
  getAssuranceDisplayMeta,
  getCaseBadgeMeta,
  getGaugeDisplayMeta,
  getMrzCheckDigitDisplayText,
  getQrCryptoDisplayText,
  getSufficiencyStateLabel,
  getSyntheticRiskDisplayText,
} from "./statusDisplay";

test("TrustScoreGauge displays non-verifying LOW RISK labels without cryptographic assurance", () => {
  const highScoreInconclusive = getGaugeDisplayMeta(92, "INCONCLUSIVE");
  assert.equal(highScoreInconclusive.label, "INCONCLUSIVE");
  assert.notEqual(highScoreInconclusive.label, "VERIFIED / LOW RISK");

  const zeroScoreInconclusive = getGaugeDisplayMeta(0, "INCONCLUSIVE");
  assert.equal(zeroScoreInconclusive.label, "INCONCLUSIVE");
  assert.notEqual(zeroScoreInconclusive.label, "HIGH FRAUD RISK");

  const reviewCase = getGaugeDisplayMeta(74, "REQUIRES_REVIEW");
  assert.equal(reviewCase.label, "REQUIRES REVIEW");

  // High score with LOW_RISK without cryptographic assurance must never say VERIFIED
  const legacyLowRisk = getGaugeDisplayMeta(89, "LOW_RISK");
  assert.equal(legacyLowRisk.label, "LOW INDICATIVE RISK");
  assert.equal(legacyLowRisk.label.includes("VERIFIED"), false);

  const corroboratedLowRisk = getGaugeDisplayMeta(92, "LOW_RISK", {
    authenticityAssuranceLevel: "CONSISTENCY_CORROBORATED",
    insufficientForAssurance: false,
  });
  assert.equal(corroboratedLowRisk.label, "LOW INDICATIVE RISK");
  assert.equal(corroboratedLowRisk.label.includes("VERIFIED"), false);

  const syntacticLowRisk = getGaugeDisplayMeta(90, "LOW_RISK", {
    authenticityAssuranceLevel: "SYNTACTIC_AND_HEURISTIC_ONLY",
  });
  assert.equal(syntacticLowRisk.label, "LOW INDICATIVE RISK");
  assert.equal(syntacticLowRisk.label.includes("VERIFIED"), false);

  // Only exact CRYPTOGRAPHICALLY_VERIFIED assurance without insufficiency permits cryptographic label
  const cryptoVerifiedLowRisk = getGaugeDisplayMeta(95, "LOW_RISK", {
    authenticityAssuranceLevel: "CRYPTOGRAPHICALLY_VERIFIED",
    insufficientForAssurance: false,
    insufficientUsableEvidence: false,
  });
  assert.equal(cryptoVerifiedLowRisk.label, "CRYPTOGRAPHICALLY VERIFIED / LOW RISK");
});

test("Assurance level helper handles all five Stage 3 levels and missing/legacy values", () => {
  const crypto = getAssuranceDisplayMeta("CRYPTOGRAPHICALLY_VERIFIED");
  assert.equal(crypto.isCryptographicallyVerified, true);
  assert.equal(crypto.label, "CRYPTOGRAPHICALLY VERIFIED");

  const corroborated = getAssuranceDisplayMeta("CONSISTENCY_CORROBORATED");
  assert.equal(corroborated.isCryptographicallyVerified, false);
  assert.equal(corroborated.label, "CONSISTENCY CORROBORATED");
  assert.equal(corroborated.description.toLowerCase().includes("without cryptographic"), true);

  const syntactic = getAssuranceDisplayMeta("SYNTACTIC_AND_HEURISTIC_ONLY");
  assert.equal(syntactic.isCryptographicallyVerified, false);
  assert.equal(syntactic.label, "SYNTACTIC & HEURISTIC ONLY");

  const insufficient = getAssuranceDisplayMeta("UNVERIFIED_INSUFFICIENT");
  assert.equal(insufficient.isCryptographicallyVerified, false);
  assert.equal(insufficient.label, "UNVERIFIED — INSUFFICIENT EVIDENCE");

  const compromised = getAssuranceDisplayMeta("COMPROMISED_OR_CONTRADICTORY");
  assert.equal(compromised.isCryptographicallyVerified, false);
  assert.equal(compromised.label, "COMPROMISED / CONTRADICTORY");

  for (const missingVal of [null, undefined, ""]) {
    const legacy = getAssuranceDisplayMeta(missingVal);
    assert.equal(legacy.isCryptographicallyVerified, false);
    assert.equal(legacy.code, "LEGACY_UNRECORDED");
    assert.equal(legacy.label, "ASSURANCE NOT RECORDED (LEGACY)");
  }
});

test("Evidence sufficiency state helper maps all Stage 3 states and legacy missing states", () => {
  assert.equal(
    getSufficiencyStateLabel("INSUFFICIENT_USABLE_EVIDENCE"),
    "INSUFFICIENT USABLE EVIDENCE"
  );
  assert.equal(getSufficiencyStateLabel("CONTRADICTION_DETECTED"), "CONTRADICTION DETECTED");
  assert.equal(
    getSufficiencyStateLabel("INCOMPLETE_VERIFICATION_SIGNAL"),
    "INCOMPLETE VERIFICATION SIGNAL"
  );
  assert.equal(
    getSufficiencyStateLabel("HEURISTIC_ONLY_NO_INDEPENDENT_PROOF"),
    "HEURISTIC ONLY (NO INDEPENDENT PROOF)"
  );
  assert.equal(
    getSufficiencyStateLabel("SUFFICIENT_INDEPENDENT_VALIDATION"),
    "SUFFICIENT INDEPENDENT VALIDATION"
  );
  assert.equal(getSufficiencyStateLabel(null), "NOT RECORDED (LEGACY)");
  assert.equal(getSufficiencyStateLabel(undefined), "NOT RECORDED (LEGACY)");
});

test("Historical ELA status normalization suppresses legacy AUTHENTIC wording", () => {
  assert.equal(formatElaStatusDisplay("NORMAL"), "NO ELA ANOMALY DETECTED (LEGACY RECORD)");
  assert.equal(
    formatElaStatusDisplay("NORMAL_AUTHENTIC"),
    "NO ELA ANOMALY DETECTED (LEGACY RECORD)"
  );
  assert.equal(
    formatElaStatusDisplay("NORMAL_AUTHENTIC").toUpperCase().includes("AUTHENTIC"),
    false
  );
  assert.equal(formatElaStatusDisplay("NO_ELA_ANOMALY_DETECTED"), "NO ELA ANOMALY DETECTED");
  assert.equal(
    formatElaStatusDisplay("ANOMALOUS_TAMPERING_INDICATOR"),
    "ANOMALOUS TAMPERING INDICATOR"
  );
  assert.equal(formatElaStatusDisplay(null), "NOT RECORDED");
});

test("Synthetic media, QR crypto gating, MRZ syntax, badges, and nullable metrics", () => {
  assert.equal(getCaseBadgeMeta("INCONCLUSIVE").label, "INCONCLUSIVE");
  assert.equal(getCaseBadgeMeta("REQUIRES_REVIEW").label, "REVIEW");
  assert.equal(getCaseBadgeMeta("LOW_RISK").label, "LOW RISK");
  assert.equal(getCaseBadgeMeta("PENDING").label, "PENDING");
  assert.equal(getCaseBadgeMeta("").label, "PENDING");

  assert.equal(formatVerificationStatus("NOT_PRESENT"), "NOT PRESENT");
  assert.equal(formatVerificationStatus("NOT_CONFIGURED"), "NOT CONFIGURED");
  assert.equal(formatVerificationStatus("NOT_APPLICABLE"), "NOT APPLICABLE");
  assert.equal(formatVerificationStatus("CODE_UNREADABLE"), "CODE UNREADABLE");
  assert.equal(formatVerificationStatus("INCONCLUSIVE"), "INCONCLUSIVE");

  // QR crypto wording only allowed when assurance level is CRYPTOGRAPHICALLY_VERIFIED
  assert.equal(getQrCryptoDisplayText("NOT_SUPPORTED_PLAIN_PAYLOAD"), "NOT VERIFIED OFFLINE");
  assert.equal(getQrCryptoDisplayText("NOT_SUPPORTED_UNVERIFIED_SIGNATURE"), "NOT VERIFIED OFFLINE");
  assert.equal(getQrCryptoDisplayText("NOT_APPLICABLE"), "NOT APPLICABLE");
  assert.equal(getQrCryptoDisplayText("VERIFIED"), "NOT VERIFIED OFFLINE");
  assert.equal(getQrCryptoDisplayText("VERIFIED", "CONSISTENCY_CORROBORATED"), "NOT VERIFIED OFFLINE");
  assert.equal(getQrCryptoDisplayText("VERIFIED", "CRYPTOGRAPHICALLY_VERIFIED"), "CRYPTOGRAPHICALLY VERIFIED");

  // MRZ check digits must never claim cryptographic authenticity
  const mrzValidLabel = getMrzCheckDigitDisplayText(true, true);
  assert.equal(mrzValidLabel, "CHECK DIGITS VALID (NON-CRYPTOGRAPHIC)");
  assert.equal(mrzValidLabel.toLowerCase().includes("cryptographically"), false);
  assert.equal(getMrzCheckDigitDisplayText(false, true), "INVALID CHECK DIGITS");
  assert.equal(getMrzCheckDigitDisplayText(null, false), "NOT PRESENT");

  // Synthetic media covers NOT_APPLICABLE, missing required selfie, NOT_CONFIGURED, EXECUTED
  assert.equal(getSyntheticRiskDisplayText(null), "NOT PRESENT");
  assert.equal(getSyntheticRiskDisplayText(undefined), "NOT PRESENT");
  assert.equal(getSyntheticRiskDisplayText({}), "NOT PRESENT");
  assert.equal(
    getSyntheticRiskDisplayText({
      synthetic_risk: "UNCONFIGURED",
      analysis_state: "NOT_APPLICABLE",
      status: "NOT_APPLICABLE_NO_SELFIE",
      applicable: false,
    }),
    "NOT APPLICABLE"
  );
  assert.equal(
    getSyntheticRiskDisplayText({
      synthetic_risk: "UNCONFIGURED",
      analysis_state: "NOT_PRESENT",
      status: "MISSING_REQUIRED_SELFIE",
      applicable: false,
    }),
    "NOT PRESENT (MISSING REQUIRED SELFIE)"
  );
  assert.equal(
    getSyntheticRiskDisplayText({ synthetic_risk: "UNCONFIGURED", analysis_state: "NOT_CONFIGURED" }),
    "NOT CONFIGURED"
  );
  assert.equal(
    getSyntheticRiskDisplayText({ synthetic_risk: "LOW_SYNTHETIC_RISK", analysis_state: "EXECUTED" }),
    "LOW SYNTHETIC RISK"
  );
  assert.equal(
    getSyntheticRiskDisplayText({ synthetic_risk: "HIGH_SYNTHETIC_RISK", analysis_state: "EXECUTED" }),
    "HIGH SYNTHETIC RISK"
  );

  // Nullable numbers and missing/unscored values must not convert null to 0
  assert.equal(formatNullableNumber(null, "%"), "N/A");
  assert.equal(formatNullableNumber(undefined, " PTS"), "N/A");
  assert.equal(formatNullableNumber(0, "%"), "0%");
  assert.equal(getGaugeDisplayMeta(null, "LOW_RISK").label, "INCONCLUSIVE");
  assert.equal(
    getGaugeDisplayMeta(85, "LOW_RISK", { insufficientUsableEvidence: true }).label,
    "INCONCLUSIVE"
  );
});

test("Stage 4B.3F regression: consent-blocked synthetic media overrides applicable=false and preserves legacy helpers", () => {
  // 1. CONSENT_REQUIRED with applicable=false must return CONSENT REQUIRED, never NOT APPLICABLE
  assert.equal(
    getSyntheticRiskDisplayText({
      synthetic_risk: "CONSENT_REQUIRED",
      analysis_state: "CONSENT_REQUIRED",
      status: "CONSENT_REQUIRED",
      applicable: false,
      biometric_processing_blocked: true,
    }),
    "CONSENT REQUIRED"
  );
  assert.equal(
    getSyntheticRiskDisplayText({
      synthetic_risk: "UNCONFIGURED",
      analysis_state: "CONSENT_REQUIRED",
      status: "CONSENT_REQUIRED",
      applicable: false,
    }),
    "CONSENT REQUIRED"
  );
  assert.equal(
    getSyntheticRiskDisplayText({
      applicable: false,
      biometric_processing_blocked: true,
    }),
    "CONSENT REQUIRED"
  );

  // 2. CONSENT_REQUIRED with applicable=true
  assert.equal(
    getSyntheticRiskDisplayText({
      synthetic_risk: "CONSENT_REQUIRED",
      analysis_state: "CONSENT_REQUIRED",
      status: "CONSENT_REQUIRED",
      applicable: true,
    }),
    "CONSENT REQUIRED"
  );

  // 3. NOT_APPLICABLE
  assert.equal(
    getSyntheticRiskDisplayText({
      synthetic_risk: "UNCONFIGURED",
      analysis_state: "NOT_APPLICABLE",
      status: "NOT_APPLICABLE_NO_SELFIE",
      applicable: false,
    }),
    "NOT APPLICABLE"
  );

  // 4. NOT_PRESENT
  assert.equal(
    getSyntheticRiskDisplayText({
      analysis_state: "NOT_PRESENT",
    }),
    "NOT PRESENT"
  );
  assert.equal(
    getSyntheticRiskDisplayText({
      analysis_state: "NOT_PRESENT",
      status: "MISSING_REQUIRED_SELFIE",
      applicable: false,
    }),
    "NOT PRESENT (MISSING REQUIRED SELFIE)"
  );

  // 5. NOT_CONFIGURED
  assert.equal(
    getSyntheticRiskDisplayText({
      synthetic_risk: "UNCONFIGURED",
      analysis_state: "NOT_CONFIGURED",
    }),
    "NOT CONFIGURED"
  );

  // 6. EXECUTED
  assert.equal(
    getSyntheticRiskDisplayText({
      synthetic_risk: "LOW_SYNTHETIC_RISK",
      analysis_state: "EXECUTED",
    }),
    "LOW SYNTHETIC RISK"
  );
  assert.equal(
    getSyntheticRiskDisplayText({
      synthetic_risk: "UNCONFIGURED",
      analysis_state: "EXECUTED",
    }),
    "EXECUTED"
  );

  // 7. Legacy getCaseBadgeMeta compatibility retained (deprecated for new UI)
  assert.equal(getCaseBadgeMeta("INCONCLUSIVE").label, "INCONCLUSIVE");
  assert.equal(getCaseBadgeMeta("REQUIRES_REVIEW").label, "REVIEW");
  assert.equal(getCaseBadgeMeta("LOW_RISK").label, "LOW RISK");
  assert.equal(getCaseBadgeMeta("SUSPICIOUS").label, "SUSPICIOUS");
  assert.equal(getCaseBadgeMeta("HIGH_FRAUD_RISK").label, "HIGH FRAUD");
  assert.equal(getCaseBadgeMeta("PENDING").label, "PENDING");
  assert.equal(getCaseBadgeMeta(null).label, "PENDING");
});

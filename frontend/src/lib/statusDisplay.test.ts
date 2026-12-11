import assert from "node:assert/strict";
import test from "node:test";
import {
  formatVerificationStatus,
  getCaseBadgeMeta,
  getGaugeDisplayMeta,
  getMrzCheckDigitDisplayText,
  getQrCryptoDisplayText,
  getSyntheticRiskDisplayText,
} from "./statusDisplay";

test("TrustScoreGauge displays INCONCLUSIVE accurately without returning VERIFIED / LOW RISK", () => {
  const highScoreInconclusive = getGaugeDisplayMeta(92, "INCONCLUSIVE");
  assert.equal(highScoreInconclusive.label, "INCONCLUSIVE");
  assert.notEqual(highScoreInconclusive.label, "VERIFIED / LOW RISK");

  const zeroScoreInconclusive = getGaugeDisplayMeta(0, "INCONCLUSIVE");
  assert.equal(zeroScoreInconclusive.label, "INCONCLUSIVE");
  assert.notEqual(zeroScoreInconclusive.label, "HIGH FRAUD RISK");

  const reviewCase = getGaugeDisplayMeta(74, "REQUIRES_REVIEW");
  assert.equal(reviewCase.label, "REQUIRES REVIEW");

  const genuineLowRisk = getGaugeDisplayMeta(89, "LOW_RISK");
  assert.equal(genuineLowRisk.label, "VERIFIED / LOW RISK");
});

test("Dashboard and History badges display INCONCLUSIVE rather than PENDING", () => {
  assert.equal(getCaseBadgeMeta("INCONCLUSIVE").label, "INCONCLUSIVE");
  assert.equal(getCaseBadgeMeta("REQUIRES_REVIEW").label, "REVIEW");
  assert.equal(getCaseBadgeMeta("LOW_RISK").label, "LOW RISK");
  assert.equal(getCaseBadgeMeta("PENDING").label, "PENDING");
  assert.equal(getCaseBadgeMeta("").label, "PENDING");
});

test("Verification status helpers distinguish missing, unconfigured, unreadable, MRZ syntax, and synthetic risk", () => {
  assert.equal(formatVerificationStatus("NOT_PRESENT"), "NOT PRESENT");
  assert.equal(formatVerificationStatus("NOT_CONFIGURED"), "NOT CONFIGURED");
  assert.equal(formatVerificationStatus("CODE_UNREADABLE"), "CODE UNREADABLE");
  assert.equal(formatVerificationStatus("INCONCLUSIVE"), "INCONCLUSIVE");

  assert.equal(getQrCryptoDisplayText("NOT_SUPPORTED_PLAIN_PAYLOAD"), "NOT VERIFIED OFFLINE");
  assert.equal(getQrCryptoDisplayText("NOT_SUPPORTED_UNVERIFIED_SIGNATURE"), "NOT VERIFIED OFFLINE");
  assert.equal(getQrCryptoDisplayText("NOT_APPLICABLE"), "NOT APPLICABLE");
  assert.equal(getQrCryptoDisplayText("VERIFIED"), "VERIFIED");

  // MRZ check digits must never claim cryptographic authenticity
  const mrzValidLabel = getMrzCheckDigitDisplayText(true, true);
  assert.equal(mrzValidLabel, "CHECK DIGITS VALID (NON-CRYPTOGRAPHIC)");
  assert.equal(mrzValidLabel.toLowerCase().includes("cryptographically"), false);
  assert.equal(getMrzCheckDigitDisplayText(false, true), "INVALID CHECK DIGITS");
  assert.equal(getMrzCheckDigitDisplayText(null, false), "NOT PRESENT");

  // Missing or unconfigured synthetic-media analysis must NEVER fall back to LOW
  assert.equal(getSyntheticRiskDisplayText(null), "NOT PRESENT");
  assert.equal(getSyntheticRiskDisplayText(undefined), "NOT PRESENT");
  assert.equal(getSyntheticRiskDisplayText({}), "NOT PRESENT");
  assert.equal(getSyntheticRiskDisplayText({ synthetic_risk: "UNCONFIGURED" }), "NOT CONFIGURED");
  assert.equal(getSyntheticRiskDisplayText({ synthetic_risk: "LOW_SYNTHETIC_RISK" }), "LOW SYNTHETIC RISK");
});

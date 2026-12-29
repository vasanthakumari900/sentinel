import assert from "node:assert/strict";
import test from "node:test";
import {
  TRUST_CATEGORY_ORDER,
  clampBarWidth,
  formatCategoryName,
  formatConfidenceBadge,
  formatFinalOutcomeMeta,
  formatPercentage,
  formatScoreDelta,
  formatTrustScoreValue,
  getTrustBandMeta,
  getTrustEvidenceStatusBadge,
} from "./trustDisplay";

test("getTrustBandMeta never shows High Evidence Support unless authenticityVerified is true", () => {
  const unverifiedHigh = getTrustBandMeta("HIGH_EVIDENCE_SUPPORT", false);
  assert.equal(unverifiedHigh.shortLabel, "INSUFFICIENT");

  const verifiedHigh = getTrustBandMeta("HIGH_EVIDENCE_SUPPORT", true);
  assert.equal(verifiedHigh.shortLabel, "HIGH SUPPORT");
  assert.match(verifiedHigh.description, /Phase B/i);
});

test("getTrustBandMeta renders moderate, limited, and insufficient bands honestly", () => {
  assert.equal(getTrustBandMeta("MODERATE_EVIDENCE_SUPPORT").shortLabel, "MODERATE SUPPORT");
  assert.equal(getTrustBandMeta("LIMITED_EVIDENCE_SUPPORT").shortLabel, "LIMITED SUPPORT");
  const ins = getTrustBandMeta("INSUFFICIENT_EVIDENCE");
  assert.equal(ins.shortLabel, "INSUFFICIENT");
  assert.match(ins.description, /NOT treated as proof of fraud/i);
});

test("getTrustEvidenceStatusBadge supports all evidence and display states without UNKNOWN fallback", () => {
  assert.equal(getTrustEvidenceStatusBadge("VERIFIED").label, "CHECKS PASSED");
  assert.equal(getTrustEvidenceStatusBadge("CHECKS PASSED").label, "CHECKS PASSED");
  assert.equal(getTrustEvidenceStatusBadge("NOT_AVAILABLE", "UNVERIFIED").label, "UNVERIFIED");
  assert.equal(getTrustEvidenceStatusBadge("UNVERIFIED").label, "UNVERIFIED");
  assert.equal(getTrustEvidenceStatusBadge("MATCH").label, "MATCH");
  assert.equal(getTrustEvidenceStatusBadge("MISMATCH").label, "MISMATCH");
  assert.equal(getTrustEvidenceStatusBadge("FAILED").label, "FAILED");
  assert.equal(getTrustEvidenceStatusBadge("INCONCLUSIVE").label, "INCONCLUSIVE");
  assert.equal(getTrustEvidenceStatusBadge("INSUFFICIENT EVIDENCE").label, "INSUFFICIENT EVIDENCE");
  assert.equal(getTrustEvidenceStatusBadge("INSUFFICIENT_EVIDENCE").label, "INSUFFICIENT EVIDENCE");
  assert.equal(getTrustEvidenceStatusBadge("NOT AVAILABLE").label, "NOT AVAILABLE");
  assert.equal(getTrustEvidenceStatusBadge("NOT_AVAILABLE").label, "NOT AVAILABLE");
  assert.equal(getTrustEvidenceStatusBadge("NOT APPLICABLE").label, "NOT APPLICABLE");
  assert.equal(getTrustEvidenceStatusBadge("NOT_APPLICABLE").label, "NOT APPLICABLE");
  assert.equal(getTrustEvidenceStatusBadge("REVIEW REQUIRED").label, "REVIEW REQUIRED");
  assert.equal(getTrustEvidenceStatusBadge("POTENTIAL INDICATORS").label, "POTENTIAL INDICATORS");
  assert.equal(getTrustEvidenceStatusBadge("UNKNOWN_X").label, "UNKNOWN");
  assert.equal(formatFinalOutcomeMeta("OFFICIAL_VERIFICATION_PENDING").label, "OFFICIAL VERIFICATION PENDING");
  assert.equal(formatFinalOutcomeMeta("POTENTIAL_MANIPULATION_DETECTED").label, "POTENTIAL MANIPULATION DETECTED");
  assert.equal(formatFinalOutcomeMeta("NO_SIGNIFICANT_ANOMALIES_DETECTED").label, "NO SIGNIFICANT ANOMALIES DETECTED");
  assert.equal(formatFinalOutcomeMeta("REVIEW_REQUIRED").label, "REVIEW REQUIRED");
});

test("score, percentage, bar width, and history delta formatting handle bounds and nulls", () => {
  assert.equal(formatTrustScoreValue(null), "N/A");
  assert.equal(formatTrustScoreValue(undefined), "N/A");
  assert.equal(formatTrustScoreValue(120), "100");
  assert.equal(formatTrustScoreValue(-5), "0");
  assert.equal(formatTrustScoreValue(23.5), "23.5");
  assert.equal(formatPercentage(50.0), "50%");
  assert.equal(formatPercentage(33.34), "33.3%");
  assert.equal(clampBarWidth(150), "100.0%");
  assert.equal(clampBarWidth(-10), "0.0%");
  assert.equal(formatScoreDelta(28.5, 22.0), "+6.5");
  assert.equal(formatScoreDelta(18.0, 22.5), "-4.5");
  assert.equal(formatScoreDelta(20.0, 20.0), "0.0");
  assert.equal(formatScoreDelta(20.0, null), "—");
});

test("category order includes all 7 categories and helpers format cleanly", () => {
  assert.equal(TRUST_CATEGORY_ORDER.length, 7);
  assert.equal(formatCategoryName("CRYPTOGRAPHIC_VERIFICATION"), "Cryptographic Verification");
  assert.equal(formatConfidenceBadge("HIGH").label, "CONFIDENCE: HIGH");
  const authFailBadge = formatConfidenceBadge("HIGH", true);
  assert.equal(authFailBadge.label, "CONFIDENCE: HIGH (FAILURE FINDING)");
  assert.match(authFailBadge.explanation || "", /not confidence that the document is authentic/i);
  assert.equal(formatConfidenceBadge("LOW").label, "CONFIDENCE: LOW");
  assert.equal(formatConfidenceBadge("INSUFFICIENT").label, "CONFIDENCE: INSUFFICIENT");
});

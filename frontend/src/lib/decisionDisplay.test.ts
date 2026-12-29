import assert from "node:assert/strict";
import test from "node:test";
import {
  canConfirmPendingAdjudication,
  canOverrideDecision,
  canSubmitDecisionReview,
  formatDecisionTransition,
  getDecisionBadgeMeta,
  getDecisionOriginLabel,
  getEvidenceResultBadge,
} from "./decisionDisplay";

test("PASS badge explicitly warns it does not guarantee absolute legal authenticity", () => {
  const meta = getDecisionBadgeMeta("PASS");
  assert.equal(meta.label, "PASS");
  assert.match(meta.summaryHint, /does not guarantee/i);
});

test("REVIEW is safe default for unknown or missing decision values", () => {
  assert.equal(getDecisionBadgeMeta("REVIEW").label, "REVIEW");
  assert.equal(getDecisionBadgeMeta(undefined).label, "REVIEW");
  assert.equal(getDecisionBadgeMeta("UNKNOWN").label, "REVIEW");
});

test("FAIL badge uses distinct failure styling", () => {
  const meta = getDecisionBadgeMeta("FAIL");
  assert.equal(meta.label, "FAIL");
  assert.match(meta.badgeStyle, /F87171/);
});

test("decision review, dual-control confirmation, and override RBAC helpers follow least privilege", () => {
  assert.equal(canSubmitDecisionReview("ADMINISTRATOR", "u1", "u2", "u3"), true);
  assert.equal(canSubmitDecisionReview("INVESTIGATOR", "u2", "u2", "u3"), true);
  assert.equal(canSubmitDecisionReview("INVESTIGATOR", "u3", "u2", "u3"), true);
  assert.equal(canSubmitDecisionReview("INVESTIGATOR", "u9", "u2", "u3"), false);
  assert.equal(canSubmitDecisionReview("VERIFICATION_OFFICER", "u2", "u2", "u2"), false);

  assert.equal(canOverrideDecision("ADMINISTRATOR"), true);
  assert.equal(canOverrideDecision("INVESTIGATOR"), false);
  assert.equal(canOverrideDecision("VERIFICATION_OFFICER"), false);

  assert.equal(canConfirmPendingAdjudication("ADMINISTRATOR", "adm2", "adm1"), true);
  assert.equal(canConfirmPendingAdjudication("ADMINISTRATOR", "adm1", "adm1"), false);
  assert.equal(canConfirmPendingAdjudication("INVESTIGATOR", "inv1", "adm1"), false);
});

test("origin labels and transitions distinguish automated, adjudication, and override records", () => {
  assert.equal(
    getDecisionOriginLabel({ decision_type: "AUTOMATED", human_generated: false }),
    "AUTOMATED ENGINE"
  );
  assert.equal(
    getDecisionOriginLabel({
      decision_type: "HUMAN_ADJUDICATION",
      human_generated: true,
      approval_status: "PENDING_SECOND_REVIEW",
    }),
    "HUMAN ADJUDICATION (PENDING 2ND REVIEW)"
  );
  assert.equal(
    getDecisionOriginLabel({ decision_type: "HUMAN_OVERRIDE", human_generated: true }),
    "ADMIN OVERRIDE (HUMAN)"
  );
  assert.equal(
    formatDecisionTransition({
      decision_type: "HUMAN_ADJUDICATION",
      previous_decision: "REVIEW",
      decision: "FAIL",
      approval_status: "PENDING_SECOND_REVIEW",
    }),
    "Pending: REVIEW → FAIL"
  );
  assert.equal(
    formatDecisionTransition({
      decision_type: "HUMAN_OVERRIDE",
      previous_decision: "REVIEW",
      decision: "FAIL",
    }),
    "REVIEW → FAIL"
  );
  assert.equal(
    formatDecisionTransition({
      decision_type: "HUMAN_REVIEW",
      previous_decision: "REVIEW",
      decision: "REVIEW",
    }),
    "Reviewed (REVIEW)"
  );
  assert.match(getEvidenceResultBadge("VERIFIED"), /22C55E/);
  assert.match(getEvidenceResultBadge("FAILED"), /F87171/);
  assert.match(getEvidenceResultBadge("INCONCLUSIVE"), /FBBF24/);
  assert.match(getEvidenceResultBadge("NOT_AVAILABLE"), /9AA9BA/);
});

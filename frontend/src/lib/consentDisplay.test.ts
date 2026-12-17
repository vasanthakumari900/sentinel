import assert from "node:assert/strict";
import test from "node:test";
import {
  canWithdrawConsent,
  formatConsentTimestamp,
  getConsentStatusMeta,
  getDisposalSummaryRows,
  getErasureStatusMeta,
  getFailedArtifactLines,
  getLegalHoldScopeLabel,
  getWithdrawalOutcomeMeta,
} from "./consentDisplay";
import type { BiometricConsentWithdrawResponse } from "./types";

function buildWithdrawResult(
  overrides: Partial<BiometricConsentWithdrawResponse> = {}
): BiometricConsentWithdrawResponse {
  return {
    case_id: "CASE-1",
    biometric_consent_granted: false,
    biometric_consent_status: "WITHDRAWN",
    biometric_consent_version: 2,
    biometric_consent_withdrawn_at: "2026-12-13T10:00:00Z",
    biometric_consent_withdrawn_by: "user-1",
    biometric_consent_withdrawal_reason: "Subject request",
    biometric_erasure_status: "ERASED",
    idempotent_replay: false,
    legal_hold_active: false,
    legal_hold_scope: "NONE",
    erasure_note: "Biometric consent is WITHDRAWN.",
    disposal_summary: {
      selfie_documents_erased: 1,
      selfie_documents_held: 0,
      selfie_documents_failed: 0,
      derived_files_erased: 2,
      derived_files_held: 0,
      derived_files_failed: 0,
      ocr_records_deleted: 1,
      forensic_records_deleted: 1,
      reports_invalidated: 0,
      reports_held: 0,
      reports_failed: 0,
      case_analysis_scrubbed: true,
      case_analysis_recalculated: true,
      non_biometric_documents_preserved: 1,
      ledger_records_preserved: 2,
      failed_artifacts: [],
    },
    updated_case_risk: {
      status: "COMPLETED",
      final_risk_level: "REQUIRES_REVIEW",
      trust_score: 61,
      authenticity_assurance_level: "UNVERIFIED_INSUFFICIENT",
    },
    latest_consent_event: null,
    ...overrides,
  };
}

test("granted consent display shows GRANTED and permits biometric processing", () => {
  const meta = getConsentStatusMeta("GRANTED");
  assert.equal(meta.label, "GRANTED");
  assert.equal(meta.isGranted, true);
  assert.equal(meta.isWithdrawn, false);
  assert.equal(meta.description.includes("permitted"), true);
});

test("withdrawn and not-requested consent display stays blocked", () => {
  const withdrawn = getConsentStatusMeta("WITHDRAWN");
  assert.equal(withdrawn.label, "WITHDRAWN");
  assert.equal(withdrawn.isGranted, false);
  assert.equal(withdrawn.isWithdrawn, true);

  const notRequested = getConsentStatusMeta("NOT_REQUESTED");
  assert.equal(notRequested.label, "NOT REQUESTED");
  assert.equal(notRequested.isGranted, false);

  const unreadable = getConsentStatusMeta(undefined);
  assert.equal(unreadable.status, "UNKNOWN");
  assert.equal(unreadable.isGranted, false, "Unreadable state must never display as granted");
});

test("successful withdrawal reports a new transition and successful erasure", () => {
  const meta = getWithdrawalOutcomeMeta(buildWithdrawResult());
  assert.equal(meta.headline, "BIOMETRIC CONSENT WITHDRAWN");
  assert.equal(meta.severity, "SUCCESS");
  assert.equal(meta.isPartialFailure, false);
  assert.equal(meta.isIdempotentReplay, false);
});

test("repeated withdrawal reports an idempotent replay without claiming a new transition", () => {
  const meta = getWithdrawalOutcomeMeta(buildWithdrawResult({ idempotent_replay: true }));
  assert.equal(meta.headline, "CONSENT ALREADY WITHDRAWN");
  assert.equal(meta.isIdempotentReplay, true);
  assert.equal(meta.severity, "SUCCESS");
});

test("partial erasure failure is reported as an error, never as fully erased", () => {
  const result = buildWithdrawResult({
    biometric_erasure_status: "PARTIAL_FAILURE",
    legal_hold_active: false,
    erasure_note: "One or more artifacts failed deletion verification.",
  });
  const meta = getWithdrawalOutcomeMeta(result);
  assert.equal(meta.headline, "CONSENT WITHDRAWN — ERASURE INCOMPLETE");
  assert.equal(meta.severity, "ERROR");
  assert.equal(meta.isPartialFailure, true);

  const erasure = getErasureStatusMeta("PARTIAL_FAILURE");
  assert.equal(erasure.isPartialFailure, true);
  assert.equal(erasure.isErased, false);
  assert.equal(erasure.description.includes("may remain"), true);
});

test("legal hold suspension preserves held data and is not treated as erased", () => {
  const result = buildWithdrawResult({
    biometric_erasure_status: "SUSPENDED_LEGAL_HOLD",
    legal_hold_active: true,
    legal_hold_scope: "DOCUMENT",
  });
  const meta = getWithdrawalOutcomeMeta(result);
  assert.equal(meta.headline, "CONSENT WITHDRAWN — LEGALLY HELD BIOMETRIC DATA RETAINED");
  assert.equal(meta.severity, "WARNING");
  assert.equal(meta.isLegalHoldSuspended, true);
  assert.equal(getErasureStatusMeta("SUSPENDED_LEGAL_HOLD").isErased, false);
});

test("legal hold scope labels never hide an active hold", () => {
  assert.equal(getLegalHoldScopeLabel("NONE", false), "NO ACTIVE LEGAL HOLD");
  assert.equal(getLegalHoldScopeLabel("CASE", true), "CASE-LEVEL LEGAL HOLD");
  assert.equal(getLegalHoldScopeLabel("DOCUMENT", true), "DOCUMENT-LEVEL LEGAL HOLD");
  assert.equal(getLegalHoldScopeLabel("MIXED", true), "CASE- AND DOCUMENT-LEVEL LEGAL HOLD");
  assert.equal(getLegalHoldScopeLabel("NONE", true), "LEGAL HOLD ACTIVE");
});

test("withdraw permission follows administrator and assigned investigator roles", () => {
  const admin = canWithdrawConsent({
    role: "ADMINISTRATOR",
    userId: "admin-1",
    createdBy: "user-1",
    assignedTo: null,
  });
  assert.equal(admin.allowed, true);

  const owner = canWithdrawConsent({
    role: "INVESTIGATOR",
    userId: "user-1",
    createdBy: "user-1",
    assignedTo: null,
  });
  assert.equal(owner.allowed, true);

  const assignee = canWithdrawConsent({
    role: "INVESTIGATOR",
    userId: "user-2",
    createdBy: "user-1",
    assignedTo: "user-2",
  });
  assert.equal(assignee.allowed, true);

  const unassigned = canWithdrawConsent({
    role: "INVESTIGATOR",
    userId: "user-9",
    createdBy: "user-1",
    assignedTo: "user-2",
  });
  assert.equal(unassigned.allowed, false);
  assert.equal(unassigned.reason.includes("assigned"), true);

  const officer = canWithdrawConsent({
    role: "VERIFICATION_OFFICER",
    userId: "officer-1",
    createdBy: "officer-1",
    assignedTo: "officer-1",
  });
  assert.equal(officer.allowed, false);

  const anonymous = canWithdrawConsent({ role: undefined, userId: undefined, createdBy: null, assignedTo: null });
  assert.equal(anonymous.allowed, false);
});

test("disposal summary and failed artifacts expose honest counts", () => {
  const rows = getDisposalSummaryRows(buildWithdrawResult().disposal_summary);
  assert.equal(rows.length, 13);
  assert.equal(rows.find((r) => r.label === "SELFIE DOCUMENTS ERASED")?.value, 1);
  assert.equal(rows.find((r) => r.label === "NON-BIOMETRIC DOCUMENTS PRESERVED")?.value, 1);

  const failed = getFailedArtifactLines(
    buildWithdrawResult({
      disposal_summary: {
        ...buildWithdrawResult().disposal_summary,
        selfie_documents_failed: 1,
        failed_artifacts: [{ artifact_type: "SELFIE_FILE", artifact_id: "DOC-1", error: "Access denied." }],
      },
    }).disposal_summary
  );
  assert.deepEqual(failed, ["SELFIE_FILE DOC-1: Access denied."]);
});

test("consent timestamps render truthfully and reject empty values", () => {
  assert.equal(formatConsentTimestamp(null), "NOT RECORDED");
  assert.equal(formatConsentTimestamp(""), "NOT RECORDED");
  assert.equal(formatConsentTimestamp("not-a-date"), "NOT RECORDED");
  assert.equal(formatConsentTimestamp("2026-12-13T10:00:00Z"), "Sun, 13 Dec 2026 10:00:00 GMT");
});

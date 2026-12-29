"use client";

import React, { useCallback, useEffect, useState } from "react";
import { apiRequest, getErrorMessage } from "@/lib/api";
import { formatLocalDateTime, parseUtcTimestamp } from "@/lib/clientHelpers";
import { useAuth } from "@/lib/auth-context";
import {
  formatNullableNumber,
  formatVerificationStatus,
} from "@/lib/statusDisplay";
import {
  AnalysisRunItem,
  RiskOverrideItem,
  ScreeningCaseItem,
  UserListItem,
} from "@/lib/types";
import {
  AlertCircle,
  Check,
  History,
  Lock,
  ShieldAlert,
  UserCheck,
} from "lucide-react";

const RISK_LEVEL_OPTIONS = [
  "LOW_RISK",
  "INCONCLUSIVE",
  "REQUIRES_REVIEW",
  "SUSPICIOUS",
  "HIGH_FRAUD_RISK",
];

interface CaseGovernancePanelProps {
  caseData: ScreeningCaseItem;
  onUpdated: () => Promise<void> | void;
}

export default function CaseGovernancePanel({ caseData, onUpdated }: CaseGovernancePanelProps) {
  const { user, isAdmin } = useAuth();
  const [runs, setRuns] = useState<AnalysisRunItem[]>([]);
  const [overrides, setOverrides] = useState<RiskOverrideItem[]>([]);
  const [users, setUsers] = useState<UserListItem[]>([]);

  const [loadError, setLoadError] = useState("");
  const [actionMsg, setActionMsg] = useState("");
  const [actionErr, setActionErr] = useState("");

  const [reqRiskLevel, setReqRiskLevel] = useState("REQUIRES_REVIEW");
  const [reqReason, setReqReason] = useState("");
  const [decisionNote, setDecisionNote] = useState("");
  const [assignDraft, setAssignDraft] = useState<string | null>(null);
  const [holdReasonDraft, setHoldReasonDraft] = useState<string | null>(null);
  const [titleDraft, setTitleDraft] = useState<string | null>(null);
  const [notesDraft, setNotesDraft] = useState<string | null>(null);
  const [duplicateSummary, setDuplicateSummary] = useState<
    Record<
      string,
      {
        duplicate_detected_other_cases: boolean;
        authorized_match_count: number;
        restricted_match_count: number;
        note: string;
      }
    >
  >({});
  const [submitting, setSubmitting] = useState(false);
  const [nowMs, setNowMs] = useState<number | null>(null);

  useEffect(() => {
    const id = window.setTimeout(() => setNowMs(Date.now()), 0);
    return () => window.clearTimeout(id);
  }, []);

  const assignUserId = assignDraft ?? (caseData.assigned_to || "");
  const holdReason = holdReasonDraft ?? (caseData.legal_hold_reason || "");
  const caseTitle = titleDraft ?? (caseData.title || "");
  const caseNotes = notesDraft ?? (caseData.summary_notes || "");

  const legalHoldActive = Boolean(
    caseData.legal_hold || (caseData.documents || []).some((doc) => doc.legal_hold)
  );
  const expiryCandidates = [
    caseData.retention_expires_at,
    ...(caseData.documents || []).map((doc) => doc.expires_at),
  ]
    .map((raw) => {
      const dt = parseUtcTimestamp(raw);
      return raw && dt ? { raw, ms: dt.getTime() } : null;
    })
    .filter((entry): entry is { raw: string; ms: number } => entry !== null);
  const latestExpiry =
    expiryCandidates.length > 0
      ? expiryCandidates.reduce((max, item) => (item.ms > max.ms ? item : max))
      : null;
  const activeRetentionExpiry =
    nowMs !== null && latestExpiry !== null && latestExpiry.ms > nowMs
      ? latestExpiry.raw
      : null;

  const loadGovernanceData = useCallback(async () => {
    const [runsRes, overridesRes, usersRes] = await Promise.allSettled([
      apiRequest<AnalysisRunItem[]>(`/api/v1/cases/${caseData.case_id}/analysis-runs`),
      apiRequest<RiskOverrideItem[]>(`/api/v1/cases/${caseData.case_id}/risk-overrides`),
      isAdmin ? apiRequest<UserListItem[]>("/api/v1/users") : Promise.resolve([]),
    ]);

    const errs: string[] = [];
    if (runsRes.status === "fulfilled") {
      setRuns(runsRes.value);
    } else {
      errs.push(getErrorMessage(runsRes.reason, "Analysis history unavailable."));
    }
    if (overridesRes.status === "fulfilled") {
      setOverrides(overridesRes.value);
    } else {
      errs.push(getErrorMessage(overridesRes.reason, "Override requests unavailable."));
    }
    if (usersRes.status === "fulfilled") {
      setUsers(usersRes.value);
    }
    setLoadError(errs.join(" "));
  }, [caseData.case_id, isAdmin]);

  useEffect(() => {
    let active = true;
    Promise.allSettled([
      apiRequest<AnalysisRunItem[]>(`/api/v1/cases/${caseData.case_id}/analysis-runs`),
      apiRequest<RiskOverrideItem[]>(`/api/v1/cases/${caseData.case_id}/risk-overrides`),
      isAdmin ? apiRequest<UserListItem[]>("/api/v1/users") : Promise.resolve([]),
    ]).then(([runsRes, overridesRes, usersRes]) => {
      if (!active) return;
      const errs: string[] = [];
      if (runsRes.status === "fulfilled") {
        setRuns(runsRes.value);
      } else {
        errs.push(getErrorMessage(runsRes.reason, "Analysis history unavailable."));
      }
      if (overridesRes.status === "fulfilled") {
        setOverrides(overridesRes.value);
      } else {
        errs.push(getErrorMessage(overridesRes.reason, "Override requests unavailable."));
      }
      if (usersRes.status === "fulfilled") {
        setUsers(usersRes.value);
      }
      setLoadError(errs.join(" "));
    });
    return () => {
      active = false;
    };
  }, [caseData.case_id, isAdmin]);

  const canRequestOverride =
    isAdmin || (user?.role === "INVESTIGATOR" && caseData.assigned_to === user.id);

  const handleRequestOverride = async (e: React.FormEvent) => {
    e.preventDefault();
    setActionMsg("");
    setActionErr("");
    setSubmitting(true);
    try {
      await apiRequest(`/api/v1/cases/${caseData.case_id}/risk-overrides`, {
        method: "POST",
        body: JSON.stringify({
          requested_risk_level: reqRiskLevel,
          reason: reqReason.trim(),
        }),
      });
      setReqReason("");
      setActionMsg("Manual risk override request submitted for independent administrator review.");
      await loadGovernanceData();
    } catch (err: unknown) {
      setActionErr(getErrorMessage(err, "Failed to submit risk override request."));
    } finally {
      setSubmitting(false);
    }
  };

  const handleDecision = async (overrideId: string, decision: "approve" | "reject") => {
    setActionMsg("");
    setActionErr("");
    setSubmitting(true);
    try {
      await apiRequest(`/api/v1/cases/risk-overrides/${overrideId}/${decision}`, {
        method: "POST",
        body: JSON.stringify({
          decision_reason: decisionNote.trim() || null,
        }),
      });
      setDecisionNote("");
      setActionMsg(`Risk override ${decision === "approve" ? "approved" : "rejected"}.`);
      await loadGovernanceData();
      await onUpdated();
    } catch (err: unknown) {
      setActionErr(getErrorMessage(err, `Failed to ${decision} risk override.`));
    } finally {
      setSubmitting(false);
    }
  };

  const handleAssignCase = async () => {
    setActionMsg("");
    setActionErr("");
    setSubmitting(true);
    try {
      await apiRequest(`/api/v1/cases/${caseData.case_id}/assign`, {
        method: "PATCH",
        body: JSON.stringify({ assigned_to: assignUserId || null }),
      });
      setAssignDraft(null);
      setActionMsg("Case assignment updated and audited.");
      await onUpdated();
    } catch (err: unknown) {
      setActionErr(getErrorMessage(err, "Failed to assign case."));
    } finally {
      setSubmitting(false);
    }
  };

  const handleToggleLegalHold = async () => {
    setActionMsg("");
    setActionErr("");
    setSubmitting(true);
    const nextHold = !caseData.legal_hold;
    try {
      await apiRequest(`/api/v1/retention/cases/${caseData.case_id}/legal-hold`, {
        method: "POST",
        body: JSON.stringify({
          hold: nextHold,
          reason: holdReason.trim() || null,
        }),
      });
      setHoldReasonDraft(null);
      setActionMsg(nextHold ? "Case legal hold enabled." : "Case legal hold released.");
      await onUpdated();
    } catch (err: unknown) {
      setActionErr(getErrorMessage(err, "Failed to update case legal hold."));
    } finally {
      setSubmitting(false);
    }
  };

  const handleCloseCase = async () => {
    setActionMsg("");
    setActionErr("");
    setSubmitting(true);
    try {
      await apiRequest(`/api/v1/cases/${caseData.case_id}/close`, {
        method: "POST",
      });
      setActionMsg("Case closed. All evidence, reports, and audit records remain retained.");
      await onUpdated();
    } catch (err: unknown) {
      setActionErr(getErrorMessage(err, "Failed to close case."));
    } finally {
      setSubmitting(false);
    }
  };

  const handleReopenCase = async () => {
    setActionMsg("");
    setActionErr("");
    setSubmitting(true);
    try {
      await apiRequest(`/api/v1/cases/${caseData.case_id}/reopen`, {
        method: "POST",
      });
      setActionMsg("Case reopened and returned to active workflow.");
      await onUpdated();
    } catch (err: unknown) {
      setActionErr(getErrorMessage(err, "Failed to reopen case."));
    } finally {
      setSubmitting(false);
    }
  };

  const handleUpdateMetadata = async (e: React.FormEvent) => {
    e.preventDefault();
    setActionMsg("");
    setActionErr("");
    setSubmitting(true);
    try {
      await apiRequest(`/api/v1/cases/${caseData.case_id}`, {
        method: "PATCH",
        body: JSON.stringify({
          title: caseTitle.trim(),
          summary_notes: caseNotes.trim() || null,
        }),
      });
      setTitleDraft(null);
      setNotesDraft(null);
      setActionMsg("Case metadata updated (note content excluded from audit log details).");
      await onUpdated();
    } catch (err: unknown) {
      setActionErr(getErrorMessage(err, "Failed to update case metadata."));
    } finally {
      setSubmitting(false);
    }
  };

  const handleCheckDuplicates = async (documentId: string) => {
    setActionErr("");
    try {
      const res = await apiRequest<{
        duplicate_detected_other_cases: boolean;
        authorized_match_count: number;
        restricted_match_count: number;
        note: string;
      }>(`/api/v1/documents/${documentId}/duplicates`);
      setDuplicateSummary((prev) => ({ ...prev, [documentId]: res }));
    } catch (err: unknown) {
      setActionErr(getErrorMessage(err, "Failed to check cross-case duplicate fingerprints."));
    }
  };

  return (
    <div className="p-6 rounded-xl bg-[#1B2A3C] border border-[#243449] space-y-5 font-mono text-xs">
      <div className="border-b border-[#243449] pb-3 flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="font-bold text-white uppercase tracking-wider flex items-center space-x-2">
            <History className="w-4 h-4 text-[#CBD5E1]" />
            <span>CASE GOVERNANCE, RUN HISTORY &amp; OVERRIDES</span>
          </h2>
          <p className="text-[11px] text-[#9AA9BA] mt-0.5">
            Append-only screening runs, two-person risk override workflow, assignment, and legal-hold controls.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {caseData.legal_hold && (
            <span className="px-2 py-0.5 rounded border border-[#FBBF24]/40 bg-[#FBBF24]/15 text-[#FCD34D] text-[10px] font-bold">
              LEGAL HOLD ACTIVE
            </span>
          )}
          {canRequestOverride && caseData.status !== "CLOSED" && caseData.status !== "PROCESSING" && (
            <button
              type="button"
              disabled={submitting}
              onClick={() => void handleCloseCase()}
              className="px-3 py-1 rounded bg-[#101C2C] hover:bg-[#243449] border border-[#344A63] text-[#E2E8F0] text-[10px] font-bold uppercase disabled:opacity-50"
            >
              CLOSE CASE (RETAIN EVIDENCE)
            </button>
          )}
          {isAdmin && caseData.status === "CLOSED" && (
            <button
              type="button"
              disabled={submitting}
              onClick={() => void handleReopenCase()}
              className="px-3 py-1 rounded bg-[#D6B36A] hover:bg-[#F0D9A3] text-[#0A1422] text-[10px] font-bold uppercase disabled:opacity-50"
            >
              REOPEN CASE
            </button>
          )}
        </div>
      </div>

      {loadError && (
        <div className="p-2.5 rounded bg-[#F87171]/15 border border-[#F87171]/40 text-red-200 flex items-center space-x-2">
          <AlertCircle className="w-4 h-4 shrink-0" />
          <span>{loadError}</span>
        </div>
      )}
      {actionMsg && (
        <div className="p-2.5 rounded bg-[#101C2C] border border-[#344A63] text-white flex items-center space-x-2">
          <Check className="w-4 h-4 shrink-0" />
          <span>{actionMsg}</span>
        </div>
      )}
      {actionErr && (
        <div className="p-2.5 rounded bg-[#F87171]/15 border border-[#F87171]/40 text-red-200 flex items-center space-x-2">
          <AlertCircle className="w-4 h-4 shrink-0" />
          <span>{actionErr}</span>
        </div>
      )}

      {/* Analysis Run History */}
      <div className="space-y-2">
        <div className="text-[11px] text-[#9AA9BA] uppercase font-bold">
          ANALYSIS RUN HISTORY ({runs.length})
        </div>
        {runs.length > 0 ? (
          <div className="overflow-x-auto border border-[#243449] rounded-lg">
            <table className="w-full text-left text-[11px]">
              <thead className="bg-[#101C2C] border-b border-[#243449] text-[#9AA9BA]">
                <tr>
                  <th className="p-2">RUN</th>
                  <th className="p-2">TRIGGER</th>
                  <th className="p-2">DOCS</th>
                  <th className="p-2">CANDIDATE</th>
                  <th className="p-2">EFFECTIVE</th>
                  <th className="p-2">DOWNGRADE GUARD</th>
                  <th className="p-2">RECORDED</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#243449]">
                {runs.map((run) => (
                  <tr key={run.id} className="bg-[#0A1422]/60">
                    <td className="p-2 text-white font-bold">#{run.run_number}</td>
                    <td className="p-2 text-[#CBD5E1]">{run.trigger}</td>
                    <td className="p-2 text-[#CBD5E1]">{run.evidence_count}</td>
                    <td className="p-2 text-[#CBD5E1]">
                      {formatVerificationStatus(run.candidate_risk_level)} (
                      {formatNullableNumber(run.candidate_trust_score, "", "N/A")})
                    </td>
                    <td className="p-2 text-white font-semibold">
                      {formatVerificationStatus(run.effective_risk_level || run.candidate_risk_level)} (
                      {formatNullableNumber(run.effective_trust_score ?? run.candidate_trust_score, "", "N/A")})
                    </td>
                    <td className="p-2">
                      {run.downgrade_blocked ? (
                        <span className="px-1.5 py-0.5 rounded bg-[#FBBF24]/15 border border-[#FBBF24]/40 text-[#FCD34D] text-[10px]">
                          BLOCKED
                        </span>
                      ) : (
                        <span className="text-[#9AA9BA]">ALLOWED</span>
                      )}
                    </td>
                    <td className="p-2 text-[#9AA9BA] whitespace-nowrap">
                      {formatLocalDateTime(run.created_at)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <div className="p-3 rounded bg-[#101C2C] border border-[#243449] text-[#9AA9BA] text-[11px]">
            No analysis runs recorded for this case yet.
          </div>
        )}
      </div>

      {/* Cross-Case Duplicate Fingerprint Check */}
      {(caseData.documents?.length || 0) > 0 && (
        <div className="space-y-2 pt-2 border-t border-[#243449]">
          <div className="text-[11px] text-[#9AA9BA] uppercase font-bold">
            PRIVACY-PRESERVING DUPLICATE FINGERPRINT CHECK (SHA-256)
          </div>
          <div className="space-y-2">
            {(caseData.documents || []).map((doc) => {
              const dup = duplicateSummary[doc.document_id];
              return (
                <div
                  key={doc.document_id}
                  className="p-3 rounded-lg bg-[#101C2C] border border-[#243449] flex flex-wrap items-center justify-between gap-2 text-[11px]"
                >
                  <div>
                    <span className="text-[#E2E8F0] font-semibold">{doc.original_filename}</span>
                    {dup && (
                      <div className="text-[#9AA9BA] mt-0.5">
                        {dup.duplicate_detected_other_cases
                          ? `Exact SHA-256 match found in other case(s): authorized=${dup.authorized_match_count}, restricted=${dup.restricted_match_count}.`
                          : "No exact SHA-256 duplicate found in other active cases."}
                      </div>
                    )}
                  </div>
                  <button
                    type="button"
                    onClick={() => void handleCheckDuplicates(doc.document_id)}
                    className="px-2.5 py-1 rounded bg-[#101C2C] hover:bg-[#243449] border border-[#344A63] text-[#E2E8F0] uppercase text-[10px]"
                  >
                    CHECK DUPLICATES
                  </button>
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* Case Metadata Editing */}
      {canRequestOverride && caseData.status !== "CLOSED" && (
        <form
          onSubmit={handleUpdateMetadata}
          className="p-4 rounded-lg bg-[#101C2C] border border-[#243449] grid grid-cols-1 md:grid-cols-4 gap-3 items-end"
        >
          <div>
            <label htmlFor="governance-case-title" className="block text-[10px] text-[#9AA9BA] uppercase mb-1">
              CASE TITLE
            </label>
            <input
              id="governance-case-title"
              type="text"
              required
              maxLength={200}
              value={caseTitle}
              onChange={(e) => setTitleDraft(e.target.value)}
              className="w-full bg-[#1B2A3C] border border-[#243449] rounded px-2.5 py-1.5 text-[#E2E8F0] outline-none"
            />
          </div>
          <div className="md:col-span-2">
            <label htmlFor="governance-case-notes" className="block text-[10px] text-[#9AA9BA] uppercase mb-1">
              SUMMARY NOTES (ENCRYPTED AT REST)
            </label>
            <input
              id="governance-case-notes"
              type="text"
              value={caseNotes}
              onChange={(e) => setNotesDraft(e.target.value)}
              placeholder="Optional case notes..."
              className="w-full bg-[#1B2A3C] border border-[#243449] rounded px-2.5 py-1.5 text-[#E2E8F0] outline-none"
            />
          </div>
          <button
            type="submit"
            disabled={submitting}
            className="py-1.5 px-3 rounded bg-[#101C2C] hover:bg-[#243449] border border-[#344A63] text-white font-bold uppercase disabled:opacity-50"
          >
            SAVE DETAILS
          </button>
        </form>
      )}

      {/* Admin Controls: Assignment & Legal Hold */}
      {isAdmin && (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4 pt-2 border-t border-[#243449]">
          <div className="p-4 rounded-lg bg-[#101C2C] border border-[#243449] space-y-2.5">
            <div className="flex items-center space-x-2 text-white font-bold uppercase text-[11px]">
              <UserCheck className="w-3.5 h-3.5 text-[#9AA9BA]" />
              <span>CASE ASSIGNMENT</span>
            </div>
            <div className="flex items-center gap-2">
              <select
                aria-label="Assign case operator"
                value={assignUserId}
                onChange={(e) => setAssignDraft(e.target.value)}
                className="flex-1 bg-[#1B2A3C] border border-[#243449] rounded px-2 py-1.5 text-[#E2E8F0] outline-none"
              >
                <option value="">Unassigned</option>
                {users
                  .filter((u) => u.is_active)
                  .map((u) => (
                    <option key={u.id} value={u.id}>
                      {u.name} ({u.role})
                    </option>
                  ))}
              </select>
              <button
                type="button"
                disabled={submitting}
                onClick={() => void handleAssignCase()}
                className="px-3 py-1.5 rounded bg-[#D6B36A] hover:bg-[#F0D9A3] text-[#0A1422] font-bold uppercase disabled:opacity-50"
              >
                SAVE
              </button>
            </div>
          </div>

          <div className="p-4 rounded-lg bg-[#101C2C] border border-[#243449] space-y-2.5">
            <div className="flex items-center space-x-2 text-white font-bold uppercase text-[11px]">
              <Lock className="w-3.5 h-3.5 text-[#9AA9BA]" />
              <span>CASE LEGAL HOLD</span>
            </div>
            <div className="flex items-center gap-2">
              <input
                type="text"
                aria-label="Reason for legal hold or release"
                value={holdReason}
                onChange={(e) => setHoldReasonDraft(e.target.value)}
                placeholder="Reason for hold / release (optional)"
                className="flex-1 bg-[#1B2A3C] border border-[#243449] rounded px-2 py-1.5 text-[#E2E8F0] outline-none"
              />
              <button
                type="button"
                disabled={submitting}
                onClick={() => void handleToggleLegalHold()}
                className="px-3 py-1.5 rounded bg-[#101C2C] hover:bg-[#243449] border border-[#344A63] text-white font-bold uppercase disabled:opacity-50 whitespace-nowrap"
              >
                {caseData.legal_hold ? "RELEASE HOLD" : "ENABLE HOLD"}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Manual Risk Overrides */}
      <div className="space-y-3 pt-2 border-t border-[#243449]">
        <div className="flex items-center space-x-2 text-[11px] text-[#9AA9BA] uppercase font-bold">
          <ShieldAlert className="w-3.5 h-3.5 text-[#9AA9BA]" />
          <span>MANUAL RISK OVERRIDES ({overrides.length})</span>
        </div>

        {overrides.length > 0 && (
          <div className="space-y-2">
            {overrides.map((ov) => {
              const canDecide = isAdmin && ov.status === "PENDING" && ov.requested_by !== user?.id;
              return (
                <div
                  key={ov.id}
                  className="p-3 rounded-lg bg-[#101C2C] border border-[#243449] space-y-2 text-[11px]"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="text-white font-bold">
                      {formatVerificationStatus(ov.original_risk_level)} →{" "}
                      {formatVerificationStatus(ov.requested_risk_level)}
                    </span>
                    <span className="px-2 py-0.5 rounded border border-[#344A63] bg-[#101C2C] text-[#E2E8F0] text-[10px]">
                      {ov.status}
                    </span>
                  </div>
                  <div className="text-[#CBD5E1]">{ov.reason}</div>
                  {ov.decision_reason && (
                    <div className="text-[#9AA9BA]">Decision note: {ov.decision_reason}</div>
                  )}
                  <div className="text-[#9AA9BA]">
                    Requested {formatLocalDateTime(ov.requested_at)}
                    {ov.requested_by === user?.id && ov.status === "PENDING"
                      ? " • Self-approval prohibited (requires another Administrator)."
                      : ""}
                  </div>
                  {canDecide && (
                    <div className="flex flex-wrap items-center gap-2 pt-1">
                      <input
                        type="text"
                        aria-label="Override decision note"
                        value={decisionNote}
                        onChange={(e) => setDecisionNote(e.target.value)}
                        placeholder="Decision note (optional)"
                        className="flex-1 min-w-[180px] bg-[#1B2A3C] border border-[#243449] rounded px-2 py-1 text-[#E2E8F0] outline-none"
                      />
                      <button
                        type="button"
                        disabled={submitting}
                        onClick={() => void handleDecision(ov.id, "approve")}
                        className="px-3 py-1 rounded bg-[#D6B36A] hover:bg-[#F0D9A3] text-[#0A1422] font-bold uppercase disabled:opacity-50"
                      >
                        APPROVE
                      </button>
                      <button
                        type="button"
                        disabled={submitting}
                        onClick={() => void handleDecision(ov.id, "reject")}
                        className="px-3 py-1 rounded bg-[#101C2C] border border-[#344A63] text-white uppercase disabled:opacity-50"
                      >
                        REJECT
                      </button>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}

        {canRequestOverride && legalHoldActive && (
          <div
            role="status"
            className="p-3 rounded-lg bg-[#FBBF24]/15 border border-[#FBBF24]/40 text-[#FCD34D] text-[11px] flex items-start space-x-2"
          >
            <Lock className="w-4 h-4 shrink-0 mt-0.5 text-[#FBBF24]" />
            <span>
              Legal hold is active on this case or its evidence. Manual risk overrides are blocked by the server (HTTP 423) while a legal hold remains in place.
            </span>
          </div>
        )}

        {canRequestOverride && !legalHoldActive && activeRetentionExpiry && (
          <div
            role="status"
            className="p-3 rounded-lg bg-[#FBBF24]/15 border border-[#FBBF24]/40 text-[#FCD34D] text-[11px] flex items-start space-x-2"
          >
            <AlertCircle className="w-4 h-4 shrink-0 mt-0.5 text-[#FBBF24]" />
            <span>
              Retention policy active until {formatLocalDateTime(activeRetentionExpiry)}. Manual risk overrides are blocked by the server (HTTP 409) until configured retention expires. Report retention windows are also enforced server-side.
            </span>
          </div>
        )}

        {canRequestOverride && (
          <form
            onSubmit={handleRequestOverride}
            className="p-4 rounded-lg bg-[#101C2C] border border-[#243449] grid grid-cols-1 md:grid-cols-4 gap-3 items-end"
          >
            <div>
              <label htmlFor="governance-requested-risk" className="block text-[10px] text-[#9AA9BA] uppercase mb-1">
                REQUESTED RISK LEVEL
              </label>
              <select
                id="governance-requested-risk"
                value={reqRiskLevel}
                onChange={(e) => setReqRiskLevel(e.target.value)}
                className="w-full bg-[#1B2A3C] border border-[#243449] rounded px-2.5 py-2 text-[#E2E8F0] outline-none"
              >
                {RISK_LEVEL_OPTIONS.map((lvl) => (
                  <option key={lvl} value={lvl}>
                    {lvl}
                  </option>
                ))}
              </select>
            </div>
            <div className="md:col-span-2">
              <label htmlFor="governance-override-reason" className="block text-[10px] text-[#9AA9BA] uppercase mb-1">
                JUSTIFICATION (MIN 10 ALPHANUMERIC CHARS)
              </label>
              <input
                id="governance-override-reason"
                type="text"
                required
                minLength={10}
                value={reqReason}
                onChange={(e) => setReqReason(e.target.value)}
                placeholder="State objective evidence supporting this override request..."
                className="w-full bg-[#1B2A3C] border border-[#243449] rounded px-2.5 py-2 text-[#E2E8F0] outline-none"
              />
            </div>
            <button
              type="submit"
              disabled={submitting}
              className="py-2 px-3 rounded bg-[#D6B36A] hover:bg-[#F0D9A3] text-[#0A1422] font-bold uppercase disabled:opacity-50"
            >
              REQUEST OVERRIDE
            </button>
          </form>
        )}
      </div>
    </div>
  );
}

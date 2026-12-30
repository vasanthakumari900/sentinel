"use client";

import React, { useCallback, useEffect, useState } from "react";
import { apiRequest, ApiError, getErrorMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import { formatLocalDateTime } from "@/lib/clientHelpers";
import {
  canConfirmPendingAdjudication,
  canOverrideDecision,
  canSubmitDecisionReview,
  formatDecisionTransition,
  getDecisionBadgeMeta,
  getDecisionOriginLabel,
  getEvidenceResultBadge,
} from "@/lib/decisionDisplay";
import type { CaseDecisionItem, DecisionEvidenceItem, DecisionOutcome } from "@/lib/types";
import {
  AlertCircle,
  CheckCircle2,
  ClipboardCheck,
  History,
  Info,
  Scale,
  ShieldAlert,
  UserCheck,
} from "lucide-react";

interface DecisionPanelProps {
  caseId: string;
  caseStatus: string;
  assignedTo?: string | null;
  createdBy?: string | null;
}

type EvidenceBucketKey = "verified" | "failed" | "inconclusive" | "missing" | "conflicting";

function parseRefs(raw: string): string[] {
  return raw
    .split(/[,\n]+/)
    .map((s) => s.trim())
    .filter(Boolean);
}

export default function DecisionPanel({
  caseId,
  caseStatus,
  assignedTo,
  createdBy,
}: DecisionPanelProps) {
  const { user } = useAuth();
  const [decision, setDecision] = useState<CaseDecisionItem | null>(null);
  const [history, setHistory] = useState<CaseDecisionItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState("");
  const [activeBucket, setActiveBucket] = useState<EvidenceBucketKey>("verified");
  const [showAllRules, setShowAllRules] = useState(false);

  const [reviewComment, setReviewComment] = useState("");
  const [adjTarget, setAdjTarget] = useState<DecisionOutcome>("REVIEW");
  const [adjReason, setAdjReason] = useState("");
  const [adjRefs, setAdjRefs] = useState("");
  const [confirmComment, setConfirmComment] = useState("");
  const [overrideTarget, setOverrideTarget] = useState<DecisionOutcome>("REVIEW");
  const [overrideReason, setOverrideReason] = useState("");
  const [overrideRefs, setOverrideRefs] = useState("");
  const [overrideComment, setOverrideComment] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [actionMsg, setActionMsg] = useState("");
  const [actionErr, setActionErr] = useState("");

  const loadDecision = useCallback(async () => {
    if (!caseId) return;
    setLoading(true);
    setErrorMsg("");
    try {
      const [latest, hist] = await Promise.all([
        apiRequest<CaseDecisionItem>(`/api/v1/cases/${caseId}/decision`),
        apiRequest<CaseDecisionItem[]>(`/api/v1/cases/${caseId}/decision/history`),
      ]);
      setDecision(latest);
      setHistory(hist);
      setOverrideTarget(latest.decision === "REVIEW" ? "PASS" : "REVIEW");
    } catch (err: unknown) {
      if (err instanceof ApiError && err.status === 404) {
        setDecision(null);
        setHistory([]);
      } else {
        setErrorMsg(getErrorMessage(err, "Unable to load screening decision."));
      }
    } finally {
      setLoading(false);
    }
  }, [caseId]);

  useEffect(() => {
    let active = true;
    const isCompleted = String(caseStatus || "").toUpperCase() === "COMPLETED";
    if (!caseId || !isCompleted) {
      return () => {
        active = false;
      };
    }

    async function fetchInitial() {
      try {
        const [latest, hist] = await Promise.all([
          apiRequest<CaseDecisionItem>(`/api/v1/cases/${caseId}/decision`),
          apiRequest<CaseDecisionItem[]>(`/api/v1/cases/${caseId}/decision/history`),
        ]);
        if (!active) return;
        setDecision(latest);
        setHistory(hist);
        setOverrideTarget(latest.decision === "REVIEW" ? "PASS" : "REVIEW");
        setErrorMsg("");
      } catch (err: unknown) {
        if (!active) return;
        if (err instanceof ApiError && err.status === 404) {
          setDecision(null);
          setHistory([]);
          setErrorMsg("");
        } else {
          setErrorMsg(getErrorMessage(err, "Unable to load screening decision."));
        }
      } finally {
        if (active) setLoading(false);
      }
    }

    void fetchInitial();
    return () => {
      active = false;
    };
  }, [caseId, caseStatus]);

  const allowReview = canSubmitDecisionReview(user?.role, user?.id, assignedTo, createdBy);
  const allowOverride = canOverrideDecision(user?.role);
  const pendingAdj = decision?.pending_adjudication || null;
  const allowConfirmPending = Boolean(
    pendingAdj && canConfirmPendingAdjudication(user?.role, user?.id, pendingAdj.decided_by)
  );

  const handleSubmitReview = async (e: React.FormEvent) => {
    e.preventDefault();
    setActionMsg("");
    setActionErr("");
    if (reviewComment.trim().length < 5) {
      setActionErr("Please enter a review comment of at least 5 characters.");
      return;
    }
    setSubmitting(true);
    try {
      await apiRequest<CaseDecisionItem>(`/api/v1/cases/${caseId}/decision/review`, {
        method: "POST",
        body: JSON.stringify({ comment: reviewComment.trim() }),
      });
      setReviewComment("");
      setActionMsg("Human review comment recorded in decision history.");
      await loadDecision();
    } catch (err: unknown) {
      setActionErr(getErrorMessage(err, "Failed to submit human review."));
    } finally {
      setSubmitting(false);
    }
  };

  const handleSubmitAdjudication = async (e: React.FormEvent) => {
    e.preventDefault();
    setActionMsg("");
    setActionErr("");
    const refs = parseRefs(adjRefs);
    if (adjReason.trim().length < 10) {
      setActionErr("Adjudication explanation must be at least 10 characters.");
      return;
    }
    if (adjTarget === "FAIL" && refs.length === 0) {
      setActionErr("Human FAIL adjudication requires at least one supporting evidence reference (e.g. EV-CLS-001 or EXT:ref).");
      return;
    }
    setSubmitting(true);
    try {
      const created = await apiRequest<CaseDecisionItem>(`/api/v1/cases/${caseId}/decision/adjudicate`, {
        method: "POST",
        body: JSON.stringify({
          decision: adjTarget,
          reason: adjReason.trim(),
          evidence_refs: refs,
        }),
      });
      setAdjReason("");
      setAdjRefs("");
      setActionMsg(
        created.approval_status === "PENDING_SECOND_REVIEW"
          ? "FAIL adjudication proposed and held pending confirmation by a second distinct administrator."
          : `Human adjudication recorded (${created.decision}). Automated decision preserved in history.`
      );
      await loadDecision();
    } catch (err: unknown) {
      setActionErr(getErrorMessage(err, "Failed to submit human adjudication."));
    } finally {
      setSubmitting(false);
    }
  };

  const handleConfirmPending = async (approved: boolean) => {
    if (!pendingAdj) return;
    setActionMsg("");
    setActionErr("");
    if (confirmComment.trim().length < 5) {
      setActionErr("Please enter a confirmation or rejection comment (minimum 5 characters).");
      return;
    }
    setSubmitting(true);
    try {
      await apiRequest<CaseDecisionItem>(
        `/api/v1/cases/${caseId}/decision/adjudicate/${pendingAdj.id}/confirm`,
        {
          method: "POST",
          body: JSON.stringify({ approved, comment: confirmComment.trim() }),
        }
      );
      setConfirmComment("");
      setActionMsg(
        approved
          ? "Second-reviewer confirmation recorded. Human FAIL adjudication is now active."
          : "Pending FAIL adjudication rejected. Previous active decision preserved."
      );
      await loadDecision();
    } catch (err: unknown) {
      setActionErr(getErrorMessage(err, "Failed to resolve pending adjudication."));
    } finally {
      setSubmitting(false);
    }
  };

  const handleSubmitOverride = async (e: React.FormEvent) => {
    e.preventDefault();
    setActionMsg("");
    setActionErr("");
    const refs = parseRefs(overrideRefs);
    if (overrideReason.trim().length < 10) {
      setActionErr("Override reason must be at least 10 characters.");
      return;
    }
    if (overrideTarget === "FAIL" && refs.length === 0) {
      setActionErr("Overriding to FAIL requires at least one supporting evidence reference (e.g. EV-CLS-001 or EXT:ref).");
      return;
    }
    setSubmitting(true);
    try {
      await apiRequest<CaseDecisionItem>(`/api/v1/cases/${caseId}/decision/override`, {
        method: "POST",
        body: JSON.stringify({
          new_decision: overrideTarget,
          reason: overrideReason.trim(),
          evidence_refs: refs,
          comment: overrideComment.trim() || undefined,
        }),
      });
      setOverrideReason("");
      setOverrideRefs("");
      setOverrideComment("");
      setActionMsg(`Administrative override recorded (${overrideTarget}). Prior decisions preserved in history.`);
      await loadDecision();
    } catch (err: unknown) {
      setActionErr(getErrorMessage(err, "Failed to record decision override."));
    } finally {
      setSubmitting(false);
    }
  };

  if (String(caseStatus || "").toUpperCase() !== "COMPLETED") {
    return null;
  }

  if (loading) {
    return (
      <div className="p-6 bg-[#1B2A3C] border border-[#243449] rounded-xl font-mono text-xs text-[#9AA9BA]">
        Loading explainable decision evaluation...
      </div>
    );
  }

  if (errorMsg) {
    return (
      <div className="p-4 bg-[#F87171]/15 border border-[#F87171]/40 rounded-xl font-mono text-xs text-red-200 flex items-center space-x-2">
        <AlertCircle className="w-4 h-4 text-[#F87171] shrink-0" />
        <span>{errorMsg}</span>
      </div>
    );
  }

  if (!decision) {
    return (
      <div className="p-5 bg-[#1B2A3C] border border-[#243449] rounded-xl font-mono text-xs text-[#9AA9BA] flex items-center space-x-2">
        <Info className="w-4 h-4 shrink-0" />
        <span>No Phase B decision record exists for this historical case yet. Re-run screening to evaluate under the current decision policy.</span>
      </div>
    );
  }

  const meta = getDecisionBadgeMeta(decision.decision);
  const inconclusiveItems = (decision.evidence_items || []).filter((e) => e.result === "INCONCLUSIVE");
  const buckets: Record<EvidenceBucketKey, { label: string; items: DecisionEvidenceItem[] }> = {
    verified: { label: "CHECKS PASSED", items: decision.positive_evidence || [] },
    failed: { label: "FAILED", items: decision.negative_evidence || [] },
    inconclusive: { label: "INCONCLUSIVE", items: inconclusiveItems },
    missing: { label: "MISSING / N/A", items: decision.missing_evidence || [] },
    conflicting: { label: "CONFLICTING", items: decision.conflicting_evidence || [] },
  };
  const visibleBucketItems = buckets[activeBucket].items;
  const displayedRules = showAllRules
    ? decision.rule_results || []
    : (decision.rule_results || []).filter(
        (r) => r.outcome === "TRIGGERED" || r.outcome === "SATISFIED"
      );
  const isHumanOutcome = Boolean(decision.human_generated || decision.decision_type !== "AUTOMATED");

  return (
    <section
      aria-label="Explainable Screening Decision"
      className={`p-6 bg-[#1B2A3C] border ${meta.panelBorder} rounded-xl space-y-6`}
    >
      {/* 1. Decision Summary */}
      <div className="flex flex-col lg:flex-row lg:items-start lg:justify-between gap-4 border-b border-[#243449] pb-4">
        <div className="space-y-2">
          <div className="flex flex-wrap items-center gap-2 font-mono text-xs">
            <Scale className="w-4 h-4 text-[#55D6C2]" />
            <span className="text-white font-bold tracking-wider">EXPLAINABLE SCREENING DECISION</span>
            <span className={`px-2.5 py-0.5 rounded border text-[11px] font-bold ${meta.badgeStyle}`}>
              {meta.label}
            </span>
            <span className="px-2 py-0.5 rounded border border-[#344A63] bg-[#101C2C] text-[10px] text-[#CBD5E1]">
              {getDecisionOriginLabel(decision)} • v{decision.version_number}
            </span>
            {isHumanOutcome && (
              <span className="px-2 py-0.5 rounded border border-[#FBBF24]/40 bg-[#FBBF24]/10 text-[10px] text-[#FCD34D] font-bold">
                HUMAN-GENERATED — NOT CRYPTOGRAPHIC VERIFICATION
              </span>
            )}
          </div>
          <p className="text-xs font-mono text-[#E2E8F0] leading-relaxed max-w-4xl">
            {decision.decision_reason}
          </p>
          <p className="text-[11px] font-mono text-[#9AA9BA] flex items-center space-x-1.5">
            <Info className="w-3.5 h-3.5 shrink-0 text-[#55D6C2]" />
            <span>{meta.summaryHint}</span>
          </p>
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-2 gap-2 font-mono text-[11px] shrink-0">
          <div className="p-2.5 rounded-lg bg-[#101C2C] border border-[#243449]">
            <div className="text-[11px] text-[#9AA9BA]">DECISION CODE</div>
            <div className="text-white font-bold break-all">{decision.decision_code}</div>
          </div>
          <div className="p-2.5 rounded-lg bg-[#101C2C] border border-[#243449]">
            <div className="text-[11px] text-[#9AA9BA]">EVIDENCE SUFFICIENCY</div>
            <div className="text-white font-bold">{decision.confidence_level}</div>
          </div>
          <div className="p-2.5 rounded-lg bg-[#101C2C] border border-[#243449]">
            <div className="text-[11px] text-[#9AA9BA]">POLICY VERSION</div>
            <div className="text-[#CBD5E1]">{decision.policy_version}</div>
          </div>
          <div className="p-2.5 rounded-lg bg-[#101C2C] border border-[#243449]">
            <div className="text-[11px] text-[#9AA9BA]">DECISION TIMESTAMP</div>
            <div className="text-[#CBD5E1]">{formatLocalDateTime(decision.decision_timestamp)}</div>
          </div>
        </div>
      </div>

      {/* Pending Dual-Control FAIL Adjudication Banner */}
      {pendingAdj && (
        <div className="p-4 rounded-lg bg-[#FBBF24]/10 border border-[#FBBF24]/40 space-y-2.5 font-mono text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2 text-[#FCD34D] font-bold">
            <span className="flex items-center space-x-2">
              <UserCheck className="w-4 h-4" />
              <span>PENDING SECOND-REVIEWER CONFIRMATION: HUMAN FAIL ADJUDICATION (v{pendingAdj.version_number})</span>
            </span>
            <span className="text-[10px]">Proposed by {pendingAdj.decided_by_name} ({pendingAdj.decided_by_role})</span>
          </div>
          <div className="text-[11px] text-[#E2E8F0]">Reason: {pendingAdj.override_reason}</div>
          <div className="text-[10px] text-[#CBD5E1]">
            Evidence refs: {(pendingAdj.evidence_refs || []).join(", ") || "NONE"}
          </div>
          <div className="text-[10px] text-[#9AA9BA]">
            Active decision remains <strong>{decision.decision}</strong> until a second distinct administrator confirms or rejects this proposal.
          </div>
          {allowConfirmPending && (
            <div className="pt-1 space-y-2">
              <label htmlFor="decision-confirm-comment" className="sr-only">
                Second reviewer confirmation comment
              </label>
              <input
                id="decision-confirm-comment"
                type="text"
                value={confirmComment}
                onChange={(e) => setConfirmComment(e.target.value)}
                placeholder="Second reviewer note (minimum 5 characters)..."
                className="w-full rounded bg-[#101C2C] border border-[#243449] p-2 text-xs font-mono text-white placeholder-[#9AA9BA]"
              />
              <div className="flex gap-2">
                <button
                  type="button"
                  disabled={submitting}
                  onClick={() => handleConfirmPending(true)}
                  className="px-3 py-1.5 rounded bg-[#F87171] hover:bg-[#DC2626] text-white text-[11px] font-bold transition disabled:opacity-50"
                >
                  CONFIRM FAIL ADJUDICATION
                </button>
                <button
                  type="button"
                  disabled={submitting}
                  onClick={() => handleConfirmPending(false)}
                  className="px-3 py-1.5 rounded bg-[#344A63] hover:bg-[#475569] text-white text-[11px] font-bold transition disabled:opacity-50"
                >
                  REJECT PROPOSAL
                </button>
              </div>
            </div>
          )}
        </div>
      )}

      {/* 2. Evidence Breakdown */}
      <div className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-xs font-mono font-bold text-white uppercase tracking-wider">
            Evidence Breakdown
          </h3>
          <div className="flex flex-wrap gap-1.5 font-mono text-[10px]">
            {(Object.keys(buckets) as EvidenceBucketKey[]).map((key) => {
              const b = buckets[key];
              const isSelected = activeBucket === key;
              return (
                <button
                  key={key}
                  type="button"
                  onClick={() => setActiveBucket(key)}
                  className={`px-2.5 py-1 rounded border transition ${
                    isSelected
                      ? "bg-[#3B82F6]/20 border-[#D6B36A] text-white font-bold"
                      : "bg-[#101C2C] border-[#243449] text-[#9AA9BA] hover:text-white"
                  }`}
                >
                  {b.label} ({b.items.length})
                </button>
              );
            })}
          </div>
        </div>

        {visibleBucketItems.length === 0 ? (
          <div className="p-3 rounded-lg bg-[#101C2C] border border-[#243449] font-mono text-[11px] text-[#9AA9BA]">
            No evidence items in the {buckets[activeBucket].label} category.
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
            {visibleBucketItems.map((item) => (
              <div
                key={item.evidence_id}
                className="p-3 rounded-lg bg-[#101C2C] border border-[#243449] font-mono text-[11px] space-y-1"
              >
                <div className="flex flex-wrap items-center justify-between gap-1">
                  <span className="text-white font-bold">{item.evidence_id} • {item.category}</span>
                  <span className={`px-1.5 py-0.5 rounded border text-[11px] font-bold ${getEvidenceResultBadge(item.result)}`}>
                    {item.result}
                  </span>
                </div>
                <div className="text-[#CBD5E1]">{item.verification_details}</div>
                <div className="text-[10px] text-[#9AA9BA] flex flex-wrap gap-x-3 gap-y-0.5">
                  <span>Method: {item.method}</span>
                  <span>Reliability: {item.reliability}</span>
                  <span>Service: {item.source_service}</span>
                  <span>Code: {item.reason_code}</span>
                  {item.related_rule_id && <span>Rule: {item.related_rule_id}</span>}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* 3. Rule Explanation */}
      <div className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-xs font-mono font-bold text-white uppercase tracking-wider">
            Rule Evaluation ({displayedRules.length} shown)
          </h3>
          <button
            type="button"
            onClick={() => setShowAllRules((prev) => !prev)}
            className="text-[10px] font-mono px-2.5 py-1 rounded border border-[#243449] bg-[#101C2C] text-[#9AA9BA] hover:text-white transition"
          >
            {showAllRules ? "SHOW TRIGGERED ONLY" : `SHOW ALL RULES (${(decision.rule_results || []).length})`}
          </button>
        </div>

        <div className="overflow-x-auto rounded-lg border border-[#243449]">
          <table className="w-full text-left font-mono text-[11px]">
            <thead className="bg-[#101C2C] text-[#9AA9BA] text-[10px] uppercase">
              <tr>
                <th className="px-3 py-2">Rule</th>
                <th className="px-3 py-2">Result</th>
                <th className="px-3 py-2">Description &amp; Explanation</th>
                <th className="px-3 py-2">Evidence Ref</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#243449] bg-[#101C2C]">
              {displayedRules.map((rule) => (
                <tr key={`${rule.rule_id}-${rule.priority}`}>
                  <td className="px-3 py-2 whitespace-nowrap">
                    <div className="text-white font-bold">{rule.rule_id}</div>
                    <div className="text-[11px] text-[#9AA9BA]">P{rule.priority} • {rule.effect}</div>
                  </td>
                  <td className="px-3 py-2 whitespace-nowrap">
                    <span
                      className={`px-1.5 py-0.5 rounded border text-[11px] font-bold ${
                        rule.outcome === "TRIGGERED" && rule.effect === "FAIL"
                          ? "bg-[#F87171]/15 text-[#FCA5A5] border-[#F87171]/40"
                          : rule.outcome === "TRIGGERED" && rule.effect === "REVIEW"
                          ? "bg-[#FBBF24]/15 text-[#FCD34D] border-[#FBBF24]/40"
                          : rule.outcome === "SATISFIED"
                          ? "bg-[#22C55E]/15 text-[#34D399] border-[#22C55E]/40"
                          : "bg-[#101C2C] text-[#9AA9BA] border-[#344A63]"
                      }`}
                    >
                      {rule.outcome}
                    </span>
                  </td>
                  <td className="px-3 py-2">
                    <div className="text-[#E2E8F0]">{rule.description}</div>
                    <div className="text-[10px] text-[#9AA9BA] mt-0.5">{rule.explanation}</div>
                  </td>
                  <td className="px-3 py-2 text-[#CBD5E1] text-[10px]">
                    {rule.evidence_ids.length > 0 ? rule.evidence_ids.join(", ") : "—"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* 4. Human Review, Adjudication, Override & Decision History */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 pt-2 border-t border-[#243449]">
        <div className="space-y-4">
          {actionMsg && (
            <div className="p-2.5 rounded bg-[#22C55E]/15 border border-[#22C55E]/40 font-mono text-[11px] text-[#6EE7B7] flex items-center space-x-2">
              <CheckCircle2 className="w-4 h-4 shrink-0" />
              <span>{actionMsg}</span>
            </div>
          )}
          {actionErr && (
            <div className="p-2.5 rounded bg-[#F87171]/15 border border-[#F87171]/40 font-mono text-[11px] text-red-200 flex items-center space-x-2">
              <ShieldAlert className="w-4 h-4 shrink-0" />
              <span>{actionErr}</span>
            </div>
          )}

          {allowReview && (
            <form onSubmit={handleSubmitReview} className="p-4 rounded-lg bg-[#101C2C] border border-[#243449] space-y-2.5">
              <div className="flex items-center space-x-2 font-mono text-xs text-white font-bold">
                <ClipboardCheck className="w-4 h-4 text-[#55D6C2]" />
                <span>RECORD HUMAN REVIEW COMMENT</span>
              </div>
              <label htmlFor="decision-review-comment" className="sr-only">
                Human review comment
              </label>
              <textarea
                id="decision-review-comment"
                value={reviewComment}
                onChange={(e) => setReviewComment(e.target.value)}
                placeholder="Document your verification observation (minimum 5 characters)..."
                rows={2}
                className="w-full rounded bg-[#101C2C] border border-[#243449] p-2 text-xs font-mono text-white placeholder-[#9AA9BA] focus:outline-none focus:border-[#D6B36A]"
              />
              <button
                type="submit"
                disabled={submitting}
                className="px-3 py-1.5 rounded bg-[#D6B36A] hover:bg-[#F0D9A3] text-[#0A1422] font-mono text-[11px] font-bold transition disabled:opacity-50"
              >
                SUBMIT REVIEW
              </button>
            </form>
          )}

          {allowReview && (
            <form onSubmit={handleSubmitAdjudication} className="p-4 rounded-lg bg-[#101C2C] border border-[#55D6C2]/30 space-y-2.5">
              <div className="flex items-center space-x-2 font-mono text-xs text-[#67E8F9] font-bold">
                <UserCheck className="w-4 h-4" />
                <span>HUMAN ADJUDICATION (DUAL-CONTROL FOR FAIL)</span>
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                <div>
                  <label htmlFor="decision-adj-target" className="block text-[10px] font-mono text-[#9AA9BA] mb-1">
                    ADJUDICATION OUTCOME
                  </label>
                  <select
                    id="decision-adj-target"
                    value={adjTarget}
                    onChange={(e) => setAdjTarget(e.target.value as DecisionOutcome)}
                    className="w-full rounded bg-[#101C2C] border border-[#243449] p-2 text-xs font-mono text-white"
                  >
                    <option value="REVIEW">REVIEW</option>
                    <option value="PASS">PASS</option>
                    <option value="FAIL">FAIL (requires 2nd admin)</option>
                  </select>
                </div>
                <div>
                  <label htmlFor="decision-adj-refs" className="block text-[10px] font-mono text-[#9AA9BA] mb-1">
                    EVIDENCE REFS {adjTarget === "FAIL" ? "(REQUIRED)" : "(OPTIONAL)"}
                  </label>
                  <input
                    id="decision-adj-refs"
                    type="text"
                    value={adjRefs}
                    onChange={(e) => setAdjRefs(e.target.value)}
                    placeholder="e.g. EV-CLS-001, EXT:case-note"
                    className="w-full rounded bg-[#101C2C] border border-[#243449] p-2 text-xs font-mono text-white placeholder-[#9AA9BA]"
                  />
                </div>
              </div>
              <div>
                <label htmlFor="decision-adj-reason" className="block text-[10px] font-mono text-[#9AA9BA] mb-1">
                  MANDATORY EXPLANATION
                </label>
                <textarea
                  id="decision-adj-reason"
                  value={adjReason}
                  onChange={(e) => setAdjReason(e.target.value)}
                  placeholder="Provide factual adjudication rationale (minimum 10 characters)..."
                  rows={2}
                  className="w-full rounded bg-[#101C2C] border border-[#243449] p-2 text-xs font-mono text-white placeholder-[#9AA9BA]"
                />
              </div>
              <button
                type="submit"
                disabled={submitting}
                className="px-3 py-1.5 rounded bg-[#55D6C2] hover:bg-[#0891B2] text-[#0A1422] font-mono text-[11px] font-bold transition disabled:opacity-50"
              >
                SUBMIT ADJUDICATION
              </button>
            </form>
          )}

          {allowOverride && (
            <form onSubmit={handleSubmitOverride} className="p-4 rounded-lg bg-[#101C2C] border border-[#FBBF24]/30 space-y-2.5">
              <div className="flex items-center space-x-2 font-mono text-xs text-[#FCD34D] font-bold">
                <ShieldAlert className="w-4 h-4" />
                <span>ADMINISTRATOR DECISION OVERRIDE</span>
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                <div>
                  <label htmlFor="decision-override-target" className="block text-[10px] font-mono text-[#9AA9BA] mb-1">
                    NEW DECISION
                  </label>
                  <select
                    id="decision-override-target"
                    value={overrideTarget}
                    onChange={(e) => setOverrideTarget(e.target.value as DecisionOutcome)}
                    className="w-full rounded bg-[#101C2C] border border-[#243449] p-2 text-xs font-mono text-white"
                  >
                    <option value="PASS">PASS</option>
                    <option value="REVIEW">REVIEW</option>
                    <option value="FAIL">FAIL</option>
                  </select>
                </div>
                <div>
                  <label htmlFor="decision-override-refs" className="block text-[10px] font-mono text-[#9AA9BA] mb-1">
                    EVIDENCE REFS {overrideTarget === "FAIL" ? "(REQUIRED)" : "(OPTIONAL)"}
                  </label>
                  <input
                    id="decision-override-refs"
                    type="text"
                    value={overrideRefs}
                    onChange={(e) => setOverrideRefs(e.target.value)}
                    placeholder="e.g. EV-CLS-001, EXT:audit-ref"
                    className="w-full rounded bg-[#101C2C] border border-[#243449] p-2 text-xs font-mono text-white placeholder-[#9AA9BA]"
                  />
                </div>
              </div>
              <div>
                <label htmlFor="decision-override-reason" className="block text-[10px] font-mono text-[#9AA9BA] mb-1">
                  MANDATORY OVERRIDE REASON
                </label>
                <textarea
                  id="decision-override-reason"
                  value={overrideReason}
                  onChange={(e) => setOverrideReason(e.target.value)}
                  placeholder="Explain why the decision is being overridden (minimum 10 characters)..."
                  rows={2}
                  className="w-full rounded bg-[#101C2C] border border-[#243449] p-2 text-xs font-mono text-white placeholder-[#9AA9BA]"
                />
              </div>
              <div>
                <label htmlFor="decision-override-comment" className="block text-[10px] font-mono text-[#9AA9BA] mb-1">
                  OPTIONAL NOTE
                </label>
                <input
                  id="decision-override-comment"
                  type="text"
                  value={overrideComment}
                  onChange={(e) => setOverrideComment(e.target.value)}
                  placeholder="Optional reviewer note"
                  className="w-full rounded bg-[#101C2C] border border-[#243449] p-2 text-xs font-mono text-white placeholder-[#9AA9BA]"
                />
              </div>
              <button
                type="submit"
                disabled={submitting}
                className="px-3 py-1.5 rounded bg-[#FBBF24] hover:bg-[#D97706] text-[#0A1422] font-mono text-[11px] font-bold transition disabled:opacity-50"
              >
                RECORD OVERRIDE
              </button>
            </form>
          )}
        </div>

        <div className="p-4 rounded-lg bg-[#101C2C] border border-[#243449] space-y-3">
          <div className="flex items-center space-x-2 font-mono text-xs text-white font-bold">
            <History className="w-4 h-4 text-[#55D6C2]" />
            <span>DECISION HISTORY ({history.length})</span>
          </div>
          <div className="space-y-2 max-h-96 overflow-y-auto pr-1">
            {history.map((entry) => {
              const entryMeta = getDecisionBadgeMeta(entry.decision);
              return (
                <div
                  key={entry.id}
                  className="p-2.5 rounded bg-[#101C2C] border border-[#243449] font-mono text-[11px] space-y-1"
                >
                  <div className="flex flex-wrap items-center justify-between gap-1">
                    <span className="text-white font-bold">
                      v{entry.version_number} • {getDecisionOriginLabel(entry)}
                    </span>
                    <span className={`px-1.5 py-0.5 rounded border text-[11px] font-bold ${entryMeta.badgeStyle}`}>
                      {formatDecisionTransition(entry)}
                    </span>
                  </div>
                  <div className="text-[10px] text-[#9AA9BA]">
                    {entry.decided_by_name || "SYSTEM"} ({entry.decided_by_role || "SYSTEM"}) •{" "}
                    {formatLocalDateTime(entry.decision_timestamp)}
                    {entry.second_reviewer_name && (
                      <span> • 2nd reviewer: {entry.second_reviewer_name} ({entry.second_reviewer_role})</span>
                    )}
                  </div>
                  {entry.human_generated && (
                    <div className="text-[11px] text-[#FCD34D]">Human-generated (not cryptographic verification)</div>
                  )}
                  {entry.evidence_refs && entry.evidence_refs.length > 0 && (
                    <div className="text-[10px] text-[#CBD5E1]">Refs: {entry.evidence_refs.join(", ")}</div>
                  )}
                  {entry.override_reason && (
                    <div className="text-[#FCD34D] text-[10px]">Reason: {entry.override_reason}</div>
                  )}
                  {entry.review_comment && (
                    <div className="text-[#E2E8F0] text-[10px]">Comment: {entry.review_comment}</div>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      </div>
    </section>
  );
}

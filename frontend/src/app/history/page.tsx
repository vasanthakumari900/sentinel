"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import AppShell from "@/components/AppShell";
import { apiRequest, downloadProtectedFile, getErrorMessage } from "@/lib/api";
import { formatLocalDateTime } from "@/lib/clientHelpers";
import { useAuth } from "@/lib/auth-context";
import {
  formatNullableNumber,
  getAssuranceDisplayMeta,
  getGaugeDisplayMeta,
  getSufficiencyStateLabel,
} from "@/lib/statusDisplay";
import { getDecisionBadgeMeta } from "@/lib/decisionDisplay";
import { formatPercentage, formatTrustScoreValue } from "@/lib/trustDisplay";
import { ScreeningCaseItem } from "@/lib/types";
import { Info, Search, Trash2 } from "lucide-react";

async function fetchCasesList(
  search: string,
  riskFilter: string,
  statusFilter: string,
  decisionFilter: string
): Promise<ScreeningCaseItem[]> {
  const params = new URLSearchParams();
  if (search) params.set("search", search);
  if (riskFilter) params.set("risk_level", riskFilter);
  if (statusFilter) params.set("status", statusFilter);
  if (decisionFilter) params.set("decision", decisionFilter);
  const query = params.toString();
  return apiRequest<ScreeningCaseItem[]>(query ? `/api/v1/cases?${query}` : "/api/v1/cases");
}

export default function HistoryPage() {
  const [cases, setCases] = useState<ScreeningCaseItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState("");
  const [riskFilter, setRiskFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [decisionFilter, setDecisionFilter] = useState("");
  const [hideEmptyPending, setHideEmptyPending] = useState(true);
  const [actionError, setActionError] = useState("");
  const { isInvestigator, isAdmin } = useAuth();

  const loadCases = useCallback(async () => {
    setLoading(true);
    setActionError("");
    try {
      const data = await fetchCasesList(search, riskFilter, statusFilter, decisionFilter);
      setCases(data);
    } catch (e: unknown) {
      setActionError(getErrorMessage(e, "Failed to load history."));
    } finally {
      setLoading(false);
    }
  }, [search, riskFilter, statusFilter, decisionFilter]);

  useEffect(() => {
    let active = true;
    fetchCasesList(search, riskFilter, statusFilter, decisionFilter)
      .then((data) => {
        if (active) {
          setCases(data);
          setActionError("");
        }
      })
      .catch((e: unknown) => {
        if (active) {
          setActionError(getErrorMessage(e, "Failed to load history."));
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [search, riskFilter, statusFilter, decisionFilter]);

  const handleDelete = async (caseId: string) => {
    if (
      !confirm(
        `Delete screening case ${caseId}? Unless protected by an authorized legal hold, this removes the case and attached evidence artifacts from active API access under backend retention and cryptographic-erasure policies (audit logs remain retained; physical media erasure on SSD/cloud storage cannot be guaranteed).`
      )
    ) {
      return;
    }
    try {
      await apiRequest(`/api/v1/cases/${caseId}`, { method: "DELETE" });
      setCases((prev) => prev.filter((c) => c.case_id !== caseId));
    } catch (e: unknown) {
      setActionError(getErrorMessage(e, "Failed to delete case."));
    }
  };

  const handlePdfDownload = async (caseId: string) => {
    setActionError("");
    try {
      await downloadProtectedFile(
        `/api/v1/reports/${caseId}/download`,
        `SENTINEL_DOSSIER_${caseId}.pdf`
      );
    } catch (e: unknown) {
      setActionError(getErrorMessage(e, "Failed to download PDF report."));
    }
  };

  const visibleCases = hideEmptyPending
    ? cases.filter((c) => !(c.status === "PENDING" && (c.documents?.length ?? 0) === 0))
    : cases;
  const hiddenEmptyCount = cases.length - visibleCases.length;

  const getStatusAndOutcomeCell = (caseItem: ScreeningCaseItem) => {
    const workflowStatus = (caseItem.status || "").trim().toUpperCase();
    const riskLevel = (caseItem.final_risk_level || "").trim().toUpperCase();

    if (workflowStatus === "FAILED") {
      return (
        <div className="space-y-1">
          <span className="inline-block px-2 py-0.5 rounded border text-[10px] font-mono font-bold bg-[#EF4444]/15 text-[#FCA5A5] border-[#EF4444]/40">
            FAILED
          </span>
          <div className="text-[10px] font-mono text-[#94A3B8]">Pipeline execution error</div>
        </div>
      );
    }

    if (workflowStatus === "PROCESSING") {
      return (
        <div className="space-y-1">
          <span className="inline-block px-2 py-0.5 rounded border text-[10px] font-mono font-bold bg-[#0F1A2C] text-[#38BDF8] border-[#06B6D4]/60">
            PROCESSING
          </span>
          <div className="text-[10px] font-mono text-[#94A3B8]">Analysis in progress</div>
        </div>
      );
    }

    if (workflowStatus === "CLOSED") {
      return (
        <div className="space-y-1">
          <span className="inline-block px-2 py-0.5 rounded border text-[10px] font-mono font-bold bg-[#0F1A2C] text-[#E2E8F0] border-[#334B6E]">
            CLOSED
          </span>
          <div className="text-[10px] font-mono text-[#94A3B8]">Evidence retained</div>
        </div>
      );
    }

    if (workflowStatus === "PENDING" || !riskLevel || riskLevel === "PENDING") {
      return (
        <div className="space-y-1">
          <span className="inline-block px-2 py-0.5 rounded border text-[10px] font-mono font-bold bg-[#0F1A2C] text-[#94A3B8] border-[#24354F]">
            PENDING
          </span>
          <div className="text-[10px] font-mono text-[#94A3B8]">Awaiting execution</div>
        </div>
      );
    }

    const rb = caseItem.analysis?.risk_breakdown;
    const resolvedScore =
      caseItem.trust_score ?? rb?.identity_trust_score ?? rb?.final_trust_score ?? null;
    const meta = getGaugeDisplayMeta(resolvedScore, caseItem.final_risk_level, {
      authenticityAssuranceLevel: rb?.authenticity_assurance_level,
      insufficientUsableEvidence: rb?.insufficient_usable_evidence,
      insufficientEvidence: rb?.insufficient_evidence,
      insufficientForAssurance: rb?.insufficient_for_assurance,
      evidenceSufficiencyState: rb?.evidence_sufficiency_state,
    });

    return (
      <div className="space-y-1">
        <span className={`inline-block px-2 py-0.5 rounded border text-[10px] font-mono font-bold ${meta.tableBadgeStyle}`}>
          {meta.label}
        </span>
        <div className="text-[10px] font-mono text-[#94A3B8]">
          Workflow: {workflowStatus || "COMPLETED"}
        </div>
      </div>
    );
  };

  return (
    <AppShell>
      <div className="max-w-7xl mx-auto space-y-6">
        <div className="border-b border-[#24354F] pb-4">
          <div className="text-[11px] font-mono text-[#94A3B8] tracking-widest uppercase">
            CASE ARCHIVE &amp; SCREENING LOGS
          </div>
          <h1 className="text-2xl font-black text-white tracking-wide">Screening History</h1>
        </div>

        <div className="p-3.5 rounded-lg bg-[#172438] border border-[#24354F] flex items-start space-x-3 text-xs font-mono text-[#94A3B8]">
          <Info className="w-4 h-4 text-[#94A3B8] shrink-0 mt-0.5" />
          <span>
            Identity Trust Scores are non-probabilistic technical assessment indices, not calibrated fraud or authenticity probabilities. A LOW INDICATIVE RISK classification reflects local consistency checks only and never proves cryptographic issuer authenticity without validated signature verification.
          </span>
        </div>

        {actionError && (
          <div className="p-3 rounded-lg bg-[#0F1A2C] border border-[#334B6E] text-xs font-mono text-white">
            {actionError}
          </div>
        )}

        <div className="p-4 rounded-xl bg-[#172438] border border-[#24354F] flex flex-wrap items-center justify-between gap-4 font-mono text-xs">
          <div className="flex items-center space-x-2 bg-[#0F1A2C] border border-[#24354F] rounded-lg px-3 py-1.5 flex-1 max-w-sm">
            <Search className="w-4 h-4 text-[#94A3B8]" />
            <input
              type="text"
              aria-label="Search Case ID or title"
              placeholder="Search Case ID or title..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && loadCases()}
              className="bg-transparent text-white outline-none w-full placeholder-[#64748B]"
            />
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <select
              aria-label="Filter cases by decision"
              value={decisionFilter}
              onChange={(e) => setDecisionFilter(e.target.value)}
              className="bg-[#0F1A2C] border border-[#24354F] text-[#CBD5E1] rounded px-2.5 py-1.5 outline-none"
            >
              <option value="">ALL DECISIONS</option>
              <option value="PASS">PASS</option>
              <option value="REVIEW">REVIEW</option>
              <option value="FAIL">FAIL</option>
              <option value="LEGACY">LEGACY (NO DECISION)</option>
            </select>

            <select
              aria-label="Filter cases by risk level"
              value={riskFilter}
              onChange={(e) => setRiskFilter(e.target.value)}
              className="bg-[#0F1A2C] border border-[#24354F] text-[#CBD5E1] rounded px-2.5 py-1.5 outline-none"
            >
              <option value="">ALL RISK LEVELS</option>
              <option value="LOW_RISK">LOW INDICATIVE RISK</option>
              <option value="REQUIRES_REVIEW">REQUIRES REVIEW</option>
              <option value="INCONCLUSIVE">INCONCLUSIVE</option>
              <option value="SUSPICIOUS">SUSPICIOUS</option>
              <option value="HIGH_FRAUD_RISK">HIGH FRAUD RISK</option>
            </select>

            <select
              aria-label="Filter cases by workflow status"
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="bg-[#0F1A2C] border border-[#24354F] text-[#CBD5E1] rounded px-2.5 py-1.5 outline-none"
            >
              <option value="">ALL STATUSES</option>
              <option value="COMPLETED">COMPLETED</option>
              <option value="CLOSED">CLOSED</option>
              <option value="PENDING">PENDING</option>
              <option value="PROCESSING">PROCESSING</option>
              <option value="FAILED">FAILED</option>
            </select>

            <label className="inline-flex items-center space-x-1.5 text-[11px] text-[#94A3B8] cursor-pointer select-none whitespace-nowrap">
              <input
                type="checkbox"
                checked={hideEmptyPending}
                onChange={(e) => setHideEmptyPending(e.target.checked)}
                className="rounded border-[#334B6E] bg-[#0F1A2C] text-white"
              />
              <span>Hide 0-file drafts</span>
            </label>

            <button
              onClick={loadCases}
              className="px-3 py-1.5 rounded bg-[#3B82F6] text-white hover:bg-[#2563EB] font-bold tracking-wide transition"
            >
              REFRESH
            </button>
          </div>
        </div>

        {hiddenEmptyCount > 0 && (
          <div className="text-[11px] font-mono text-[#94A3B8] flex items-center justify-between px-1">
            <span>
              Hiding {hiddenEmptyCount} empty 0-file PENDING draft case(s). Screened documents appear immediately at the top.
            </span>
            <button
              type="button"
              onClick={() => setHideEmptyPending(false)}
              className="text-[#CBD5E1] underline hover:text-[#F8FAFC]"
            >
              Show all
            </button>
          </div>
        )}

        <div className="p-6 rounded-xl bg-[#172438] border border-[#24354F]">
          {loading ? (
            <div className="py-12 text-center text-xs font-mono text-[#94A3B8]">QUERYING ARCHIVES...</div>
          ) : visibleCases.length > 0 ? (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs font-mono">
                <thead>
                  <tr className="border-b border-[#24354F] text-[#94A3B8]">
                    <th className="pb-3 pr-3">CASE</th>
                    <th className="pb-3 pr-3">DATE</th>
                    <th className="pb-3 pr-3">FILES</th>
                    <th className="pb-3 pr-3">DECISION</th>
                    <th className="pb-3 pr-3">SCORE / EVIDENCE</th>
                    <th className="pb-3 pr-3">ASSURANCE</th>
                    <th className="pb-3 pr-3">STATUS</th>
                    <th className="pb-3 text-right">ACTIONS</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#24354F]/80">
                  {visibleCases.map((c) => {
                    const workflowStatus = (c.status || "").trim().toUpperCase();
                    const isNonCompletedWorkflow =
                      workflowStatus === "FAILED" ||
                      workflowStatus === "PROCESSING" ||
                      workflowStatus === "PENDING";
                    const rb = c.analysis?.risk_breakdown;
                    const resolvedScore =
                      c.trust_score ?? rb?.identity_trust_score ?? rb?.final_trust_score ?? null;
                    const hasScore =
                      !isNonCompletedWorkflow &&
                      typeof resolvedScore === "number" &&
                      Number.isFinite(resolvedScore) &&
                      resolvedScore >= 0 &&
                      resolvedScore <= 100;
                    const assuranceMeta = !isNonCompletedWorkflow
                      ? rb?.authenticity_assurance_level
                        ? getAssuranceDisplayMeta(rb.authenticity_assurance_level)
                        : rb || workflowStatus === "COMPLETED"
                        ? getAssuranceDisplayMeta(null)
                        : null
                      : null;
                    const hasUsableEvidenceGap =
                      rb?.insufficient_usable_evidence === true || rb?.insufficient_evidence === true;
                    const hasAssuranceGap = rb?.insufficient_for_assurance === true;

                    return (
                      <tr key={c.case_id} className="hover:bg-[#1E2F4A]/60 transition">
                        <td className="py-3 pr-3 max-w-[210px]">
                          <div className="font-semibold text-white whitespace-nowrap">{c.case_id}</div>
                          <div className="text-[11px] text-[#94A3B8] truncate">{c.title || "Untitled"}</div>
                        </td>
                        <td className="py-3 pr-3 text-[#94A3B8] whitespace-nowrap">
                          {formatLocalDateTime(c.created_at)}
                        </td>
                        <td className="py-3 pr-3 text-[#94A3B8] whitespace-nowrap">
                          {c.documents?.length ?? 0}
                        </td>
                        <td className="py-3 pr-3 whitespace-nowrap">
                          {c.latest_decision ? (
                            <div className="space-y-0.5">
                              <span
                                className={`inline-block px-2 py-0.5 rounded border text-[10px] font-bold ${
                                  getDecisionBadgeMeta(c.latest_decision.decision).badgeStyle
                                }`}
                              >
                                {c.latest_decision.decision}
                              </span>
                              <div className="text-[9px] text-[#94A3B8]">
                                {c.latest_decision.human_generated ? "HUMAN" : "AUTO"} v{c.latest_decision.version_number}
                              </div>
                            </div>
                          ) : (
                            <span className="px-2 py-0.5 rounded border border-[#334155] bg-[#0F1A2C] text-[10px] text-[#94A3B8]">
                              LEGACY
                            </span>
                          )}
                        </td>
                        <td className="py-3 pr-3 whitespace-nowrap">
                          {c.latest_trust_assessment ? (
                            <div className="space-y-0.5">
                              <span className="font-bold text-[#06B6D4]">
                                {formatTrustScoreValue(c.latest_trust_assessment.trust_score)}/100
                              </span>
                              <div className="text-[9px] text-[#94A3B8]">
                                COV {formatPercentage(c.latest_trust_assessment.verification_coverage)} • CMP{" "}
                                {formatPercentage(c.latest_trust_assessment.evidence_completeness)}
                              </div>
                            </div>
                          ) : hasScore ? (
                            <div className="space-y-0.5">
                              <span className="font-bold text-white">
                                {formatNullableNumber(resolvedScore, "/100", "N/A")}
                              </span>
                              <div className="text-[9px] text-[#94A3B8]">V9 LEGACY</div>
                            </div>
                          ) : (
                            <span className="text-[#94A3B8]">N/A</span>
                          )}
                        </td>
                        <td className="py-3 pr-3">
                          {assuranceMeta ? (
                            <div className="space-y-0.5">
                              <span
                                className={`inline-block px-1.5 py-0.5 rounded border text-[10px] font-bold ${assuranceMeta.badgeStyle}`}
                              >
                                {assuranceMeta.label}
                              </span>
                              {hasUsableEvidenceGap ? (
                                <div className="text-[10px] text-[#F59E0B]">Insufficient baseline evidence</div>
                              ) : hasAssuranceGap ? (
                                <div className="text-[10px] text-[#FCD34D]/80">No issuer assurance</div>
                              ) : rb?.evidence_sufficiency_state ? (
                                <div className="text-[10px] text-[#94A3B8]">
                                  {getSufficiencyStateLabel(rb.evidence_sufficiency_state)}
                                </div>
                              ) : null}
                            </div>
                          ) : (
                            <span className="text-[#94A3B8]">
                              {isNonCompletedWorkflow ? "—" : "N/A"}
                            </span>
                          )}
                        </td>
                        <td className="py-3 pr-3">{getStatusAndOutcomeCell(c)}</td>
                        <td className="py-3 text-right space-x-2 whitespace-nowrap">
                          <Link
                            href={`/screening/${c.case_id}`}
                            className="px-2 py-1 rounded bg-[#0F1A2C] hover:bg-[#24354F] text-white border border-[#334B6E] text-[11px] transition"
                          >
                            DOSSIER
                          </Link>
                          {c.status === "COMPLETED" && (
                            <button
                              onClick={() => handlePdfDownload(c.case_id)}
                              className="px-2 py-1 rounded bg-[#0F1A2C] hover:bg-[#24354F] text-[#CBD5E1] hover:text-[#F8FAFC] border border-[#334B6E] text-[11px] transition"
                              title="Download Encrypted PDF"
                            >
                              PDF
                            </button>
                          )}
                          {(isAdmin || isInvestigator) && (
                            <button
                              onClick={() => handleDelete(c.case_id)}
                              className="px-2 py-1 rounded bg-[#172438] hover:bg-[#1E2F4A] text-[#94A3B8] hover:text-[#F8FAFC] border border-[#24354F] text-[11px] transition"
                              title="Delete Case"
                            >
                              <Trash2 className="w-3 h-3 inline" />
                            </button>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          ) : (
            <div className="py-12 text-center text-xs font-mono text-[#94A3B8]">
              No matching screening cases located in archive.
            </div>
          )}
        </div>
      </div>
    </AppShell>
  );
}

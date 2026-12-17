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
import { ScreeningCaseItem } from "@/lib/types";
import { Info, Search, Trash2 } from "lucide-react";

async function fetchCasesList(
  search: string,
  riskFilter: string,
  statusFilter: string
): Promise<ScreeningCaseItem[]> {
  const params = new URLSearchParams();
  if (search) params.set("search", search);
  if (riskFilter) params.set("risk_level", riskFilter);
  if (statusFilter) params.set("status", statusFilter);
  const query = params.toString();
  return apiRequest<ScreeningCaseItem[]>(query ? `/api/v1/cases?${query}` : "/api/v1/cases");
}

export default function HistoryPage() {
  const [cases, setCases] = useState<ScreeningCaseItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState("");
  const [riskFilter, setRiskFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [hideEmptyPending, setHideEmptyPending] = useState(true);
  const [actionError, setActionError] = useState("");
  const { isInvestigator, isAdmin } = useAuth();

  const loadCases = useCallback(async () => {
    setLoading(true);
    setActionError("");
    try {
      const data = await fetchCasesList(search, riskFilter, statusFilter);
      setCases(data);
    } catch (e: unknown) {
      setActionError(getErrorMessage(e, "Failed to load history."));
    } finally {
      setLoading(false);
    }
  }, [search, riskFilter, statusFilter]);

  useEffect(() => {
    let active = true;
    fetchCasesList(search, riskFilter, statusFilter)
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
  }, [search, riskFilter, statusFilter]);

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
          <span className="inline-block px-2 py-0.5 rounded border text-[10px] font-mono font-bold bg-red-950/60 text-red-300 border-red-700/60">
            FAILED
          </span>
          <div className="text-[10px] font-mono text-zinc-500">Pipeline execution error</div>
        </div>
      );
    }

    if (workflowStatus === "PROCESSING") {
      return (
        <div className="space-y-1">
          <span className="inline-block px-2 py-0.5 rounded border text-[10px] font-mono font-bold bg-zinc-900 text-sky-300 border-sky-700/60">
            PROCESSING
          </span>
          <div className="text-[10px] font-mono text-zinc-500">Analysis in progress</div>
        </div>
      );
    }

    if (workflowStatus === "CLOSED") {
      return (
        <div className="space-y-1">
          <span className="inline-block px-2 py-0.5 rounded border text-[10px] font-mono font-bold bg-zinc-900 text-zinc-200 border-zinc-600">
            CLOSED
          </span>
          <div className="text-[10px] font-mono text-zinc-500">Evidence retained</div>
        </div>
      );
    }

    if (workflowStatus === "PENDING" || !riskLevel || riskLevel === "PENDING") {
      return (
        <div className="space-y-1">
          <span className="inline-block px-2 py-0.5 rounded border text-[10px] font-mono font-bold bg-zinc-900 text-zinc-400 border-zinc-800">
            PENDING
          </span>
          <div className="text-[10px] font-mono text-zinc-500">Awaiting execution</div>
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
        <div className="text-[10px] font-mono text-zinc-500">
          Workflow: {workflowStatus || "COMPLETED"}
        </div>
      </div>
    );
  };

  return (
    <AppShell>
      <div className="max-w-7xl mx-auto space-y-6">
        <div className="border-b border-zinc-800 pb-4">
          <div className="text-[11px] font-mono text-zinc-400 tracking-widest uppercase">
            CASE ARCHIVE &amp; SCREENING LOGS
          </div>
          <h1 className="text-2xl font-black text-white tracking-wide">Screening History</h1>
        </div>

        <div className="p-3.5 rounded-lg bg-zinc-950 border border-zinc-800 flex items-start space-x-3 text-xs font-mono text-zinc-400">
          <Info className="w-4 h-4 text-zinc-400 shrink-0 mt-0.5" />
          <span>
            Identity Trust Scores are non-probabilistic technical assessment indices, not calibrated fraud or authenticity probabilities. A LOW INDICATIVE RISK classification reflects local consistency checks only and never proves cryptographic issuer authenticity without validated signature verification.
          </span>
        </div>

        {actionError && (
          <div className="p-3 rounded-lg bg-zinc-900 border border-zinc-700 text-xs font-mono text-white">
            {actionError}
          </div>
        )}

        <div className="p-4 rounded-xl bg-zinc-950 border border-zinc-800 flex flex-wrap items-center justify-between gap-4 font-mono text-xs">
          <div className="flex items-center space-x-2 bg-black border border-zinc-800 rounded-lg px-3 py-1.5 flex-1 max-w-sm">
            <Search className="w-4 h-4 text-zinc-500" />
            <input
              type="text"
              placeholder="Search Case ID or title..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && loadCases()}
              className="bg-transparent text-white outline-none w-full placeholder-zinc-600"
            />
          </div>

          <div className="flex items-center space-x-3">
            <select
              value={riskFilter}
              onChange={(e) => setRiskFilter(e.target.value)}
              className="bg-black border border-zinc-800 text-zinc-300 rounded px-2.5 py-1.5 outline-none"
            >
              <option value="">ALL RISK LEVELS</option>
              <option value="LOW_RISK">LOW INDICATIVE RISK</option>
              <option value="REQUIRES_REVIEW">REQUIRES REVIEW</option>
              <option value="INCONCLUSIVE">INCONCLUSIVE</option>
              <option value="SUSPICIOUS">SUSPICIOUS</option>
              <option value="HIGH_FRAUD_RISK">HIGH FRAUD RISK</option>
            </select>

            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="bg-black border border-zinc-800 text-zinc-300 rounded px-2.5 py-1.5 outline-none"
            >
              <option value="">ALL STATUSES</option>
              <option value="COMPLETED">COMPLETED</option>
              <option value="CLOSED">CLOSED</option>
              <option value="PENDING">PENDING</option>
              <option value="PROCESSING">PROCESSING</option>
              <option value="FAILED">FAILED</option>
            </select>

            <label className="inline-flex items-center space-x-1.5 text-[11px] text-zinc-400 cursor-pointer select-none whitespace-nowrap">
              <input
                type="checkbox"
                checked={hideEmptyPending}
                onChange={(e) => setHideEmptyPending(e.target.checked)}
                className="rounded border-zinc-700 bg-black text-white"
              />
              <span>Hide 0-file drafts</span>
            </label>

            <button
              onClick={loadCases}
              className="px-3 py-1.5 rounded bg-white text-black hover:bg-zinc-200 font-bold tracking-wide transition"
            >
              REFRESH
            </button>
          </div>
        </div>

        {hiddenEmptyCount > 0 && (
          <div className="text-[11px] font-mono text-zinc-500 flex items-center justify-between px-1">
            <span>
              Hiding {hiddenEmptyCount} empty 0-file PENDING draft case(s). Screened documents appear immediately at the top.
            </span>
            <button
              type="button"
              onClick={() => setHideEmptyPending(false)}
              className="text-zinc-300 underline hover:text-white"
            >
              Show all
            </button>
          </div>
        )}

        <div className="p-6 rounded-xl bg-zinc-950 border border-zinc-800">
          {loading ? (
            <div className="py-12 text-center text-xs font-mono text-zinc-400">QUERYING ARCHIVES...</div>
          ) : visibleCases.length > 0 ? (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs font-mono">
                <thead>
                  <tr className="border-b border-zinc-800 text-zinc-400">
                    <th className="pb-3 pr-3">CASE</th>
                    <th className="pb-3 pr-3">DATE</th>
                    <th className="pb-3 pr-3">FILES</th>
                    <th className="pb-3 pr-3">SCORE</th>
                    <th className="pb-3 pr-3">ASSURANCE</th>
                    <th className="pb-3 pr-3">STATUS</th>
                    <th className="pb-3 text-right">ACTIONS</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-zinc-800/80">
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
                      <tr key={c.case_id} className="hover:bg-zinc-900/60 transition">
                        <td className="py-3 pr-3 max-w-[210px]">
                          <div className="font-semibold text-white whitespace-nowrap">{c.case_id}</div>
                          <div className="text-[11px] text-zinc-400 truncate">{c.title || "Untitled"}</div>
                        </td>
                        <td className="py-3 pr-3 text-zinc-400 whitespace-nowrap">
                          {formatLocalDateTime(c.created_at)}
                        </td>
                        <td className="py-3 pr-3 text-zinc-400 whitespace-nowrap">
                          {c.documents?.length ?? 0}
                        </td>
                        <td className="py-3 pr-3 whitespace-nowrap">
                          {hasScore ? (
                            <span className="font-bold text-white">
                              {formatNullableNumber(resolvedScore, "/100", "N/A")}
                            </span>
                          ) : (
                            <span className="text-zinc-500">N/A</span>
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
                                <div className="text-[10px] text-amber-300">Insufficient baseline evidence</div>
                              ) : hasAssuranceGap ? (
                                <div className="text-[10px] text-amber-200/80">No issuer assurance</div>
                              ) : rb?.evidence_sufficiency_state ? (
                                <div className="text-[10px] text-zinc-500">
                                  {getSufficiencyStateLabel(rb.evidence_sufficiency_state)}
                                </div>
                              ) : null}
                            </div>
                          ) : (
                            <span className="text-zinc-500">
                              {isNonCompletedWorkflow ? "—" : "N/A"}
                            </span>
                          )}
                        </td>
                        <td className="py-3 pr-3">{getStatusAndOutcomeCell(c)}</td>
                        <td className="py-3 text-right space-x-2 whitespace-nowrap">
                          <Link
                            href={`/screening/${c.case_id}`}
                            className="px-2 py-1 rounded bg-zinc-900 hover:bg-zinc-800 text-white border border-zinc-700 text-[11px] transition"
                          >
                            DOSSIER
                          </Link>
                          {c.status === "COMPLETED" && (
                            <button
                              onClick={() => handlePdfDownload(c.case_id)}
                              className="px-2 py-1 rounded bg-zinc-900 hover:bg-zinc-800 text-zinc-300 hover:text-white border border-zinc-700 text-[11px] transition"
                              title="Download Encrypted PDF"
                            >
                              PDF
                            </button>
                          )}
                          {(isAdmin || isInvestigator) && (
                            <button
                              onClick={() => handleDelete(c.case_id)}
                              className="px-2 py-1 rounded bg-zinc-950 hover:bg-zinc-900 text-zinc-400 hover:text-white border border-zinc-800 text-[11px] transition"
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
            <div className="py-12 text-center text-xs font-mono text-zinc-500">
              No matching screening cases located in archive.
            </div>
          )}
        </div>
      </div>
    </AppShell>
  );
}

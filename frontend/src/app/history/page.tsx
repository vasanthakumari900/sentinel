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
import { Search, Trash2, ChevronLeft, ChevronRight, X } from "lucide-react";
import { EmptyState } from "@/components/ui/EmptyState";
import { TableSkeleton } from "@/components/ui/Skeleton";
import { Alert } from "@/components/ui/Alert";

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
  const [sortBy, setSortBy] = useState<"newest" | "oldest" | "score_desc" | "score_asc">("newest");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(10);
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

  const sortedCases = [...visibleCases].sort((a, b) => {
    if (sortBy === "oldest") return String(a.created_at || "").localeCompare(String(b.created_at || ""));
    if (sortBy === "score_desc") {
      const sa = a.latest_trust_assessment?.trust_score ?? a.trust_score ?? -1;
      const sb = b.latest_trust_assessment?.trust_score ?? b.trust_score ?? -1;
      return sb - sa;
    }
    if (sortBy === "score_asc") {
      const sa = a.latest_trust_assessment?.trust_score ?? a.trust_score ?? 999;
      const sb = b.latest_trust_assessment?.trust_score ?? b.trust_score ?? 999;
      return sa - sb;
    }
    return String(b.created_at || "").localeCompare(String(a.created_at || ""));
  });
  const totalPages = Math.max(1, Math.ceil(sortedCases.length / pageSize));
  const safePage = Math.min(page, totalPages);
  const paginatedCases = sortedCases.slice((safePage - 1) * pageSize, safePage * pageSize);

  const getStatusAndOutcomeCell = (caseItem: ScreeningCaseItem) => {
    const workflowStatus = (caseItem.status || "").trim().toUpperCase();
    const riskLevel = (caseItem.final_risk_level || "").trim().toUpperCase();

    if (workflowStatus === "FAILED") {
      return (
        <div className="space-y-1">
          <span className="inline-block px-2 py-0.5 rounded border text-[10px] font-mono font-bold bg-[#F87171]/15 text-[#FCA5A5] border-[#F87171]/40">
            FAILED
          </span>
          <div className="text-[10px] font-mono text-[#9AA9BA]">Pipeline execution error</div>
        </div>
      );
    }

    if (workflowStatus === "PROCESSING") {
      return (
        <div className="space-y-1">
          <span className="inline-block px-2 py-0.5 rounded border text-[10px] font-mono font-bold bg-[#101C2C] text-[#55D6C2] border-[#55D6C2]/60">
            PROCESSING
          </span>
          <div className="text-[10px] font-mono text-[#9AA9BA]">Analysis in progress</div>
        </div>
      );
    }

    if (workflowStatus === "CLOSED") {
      return (
        <div className="space-y-1">
          <span className="inline-block px-2 py-0.5 rounded border text-[10px] font-mono font-bold bg-[#101C2C] text-[#E2E8F0] border-[#344A63]">
            CLOSED
          </span>
          <div className="text-[10px] font-mono text-[#9AA9BA]">Evidence retained</div>
        </div>
      );
    }

    if (workflowStatus === "PENDING" || !riskLevel || riskLevel === "PENDING") {
      return (
        <div className="space-y-1">
          <span className="inline-block px-2 py-0.5 rounded border text-[10px] font-mono font-bold bg-[#101C2C] text-[#9AA9BA] border-[#243449]">
            PENDING
          </span>
          <div className="text-[10px] font-mono text-[#9AA9BA]">Awaiting execution</div>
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
        <span className={`inline-block px-2 py-0.5 rounded border text-[10px] font-mono font-bold whitespace-nowrap ${meta.tableBadgeStyle}`}>
          {meta.label}
        </span>
        <div className="text-[10px] font-mono text-[#9AA9BA]">
          Workflow: {workflowStatus || "COMPLETED"}
        </div>
      </div>
    );
  };

  return (
    <AppShell>
      <div className="max-w-7xl mx-auto space-y-6">
        <div className="rounded-2xl aurelion-3d-stage-bg border border-[#22D3EE]/25 px-5 py-4">
          <div className="text-[11px] font-mono text-[#22D3EE] tracking-widest uppercase">
            Screening Archive
          </div>
          <h1 className="font-display text-xl sm:text-2xl font-bold text-text-primary tracking-tight mt-0.5">Screening History</h1>
          <p className="text-xs sm:text-[13px] text-text-muted mt-1">
            Search, filter, sort, and export completed or in-progress screening dossiers.
          </p>
        </div>

        <Alert variant="info">
          Identity Trust Scores are non-probabilistic technical assessment indices, not calibrated fraud or authenticity probabilities. A LOW INDICATIVE RISK classification reflects local consistency checks only and never proves cryptographic issuer authenticity without validated signature verification.
        </Alert>

        {actionError && <Alert variant="error">{actionError}</Alert>}

        <div className="p-4 rounded-xl bg-card border border-border-subtle flex flex-wrap items-center justify-between gap-3 text-xs">
          <div className="flex items-center space-x-2 bg-inset border border-border-subtle rounded-lg px-3 py-2 flex-1 min-w-[200px] max-w-sm">
            <Search className="w-4 h-4 text-text-muted shrink-0" />
            <input
              type="text"
              aria-label="Search Case ID or title"
              placeholder="Search Case ID or title..."
              value={search}
              onChange={(e) => {
                setSearch(e.target.value);
                setPage(1);
              }}
              onKeyDown={(e) => e.key === "Enter" && loadCases()}
              className="bg-transparent text-text-primary outline-none w-full placeholder:text-text-muted text-xs sm:text-[13px]"
            />
          </div>

          <div className="flex flex-wrap items-center gap-2.5">
            <select
              aria-label="Filter cases by decision"
              value={decisionFilter}
              onChange={(e) => {
                setDecisionFilter(e.target.value);
                setPage(1);
              }}
              className="bg-inset border border-border-subtle text-text-secondary rounded-lg px-2.5 py-2 outline-none"
            >
              <option value="">All decisions</option>
              <option value="PASS">PASS</option>
              <option value="REVIEW">REVIEW</option>
              <option value="FAIL">FAIL</option>
              <option value="LEGACY">Legacy (no decision)</option>
            </select>

            <select
              aria-label="Filter cases by risk level"
              value={riskFilter}
              onChange={(e) => {
                setRiskFilter(e.target.value);
                setPage(1);
              }}
              className="bg-inset border border-border-subtle text-text-secondary rounded-lg px-2.5 py-2 outline-none"
            >
              <option value="">All risk levels</option>
              <option value="LOW_RISK">Low indicative risk</option>
              <option value="REQUIRES_REVIEW">Requires review</option>
              <option value="INCONCLUSIVE">Inconclusive</option>
              <option value="SUSPICIOUS">Suspicious</option>
              <option value="HIGH_FRAUD_RISK">High fraud risk</option>
            </select>

            <select
              aria-label="Filter cases by workflow status"
              value={statusFilter}
              onChange={(e) => {
                setStatusFilter(e.target.value);
                setPage(1);
              }}
              className="bg-inset border border-border-subtle text-text-secondary rounded-lg px-2.5 py-2 outline-none"
            >
              <option value="">All statuses</option>
              <option value="COMPLETED">Completed</option>
              <option value="CLOSED">Closed</option>
              <option value="PENDING">Pending</option>
              <option value="PROCESSING">Processing</option>
              <option value="FAILED">Failed</option>
            </select>

            <select
              aria-label="Sort cases"
              value={sortBy}
              onChange={(e) => {
                setSortBy(e.target.value as "newest" | "oldest" | "score_desc" | "score_asc");
                setPage(1);
              }}
              className="bg-inset border border-border-subtle text-text-secondary rounded-lg px-2.5 py-2 outline-none"
            >
              <option value="newest">Sort: Newest</option>
              <option value="oldest">Sort: Oldest</option>
              <option value="score_desc">Sort: Highest score</option>
              <option value="score_asc">Sort: Lowest score</option>
            </select>

            <label className="inline-flex items-center space-x-1.5 text-xs text-text-muted cursor-pointer select-none whitespace-nowrap">
              <input
                type="checkbox"
                checked={hideEmptyPending}
                onChange={(e) => {
                  setHideEmptyPending(e.target.checked);
                  setPage(1);
                }}
                className="rounded border-border-strong bg-inset text-primary"
              />
              <span>Hide 0-file drafts</span>
            </label>

            <button
              onClick={loadCases}
              className="px-3.5 py-2 rounded-lg bg-primary text-[#0A1422] hover:bg-primary-hover font-semibold transition-colors"
            >
              Refresh
            </button>

            {(search || decisionFilter || riskFilter || statusFilter) && (
              <button
                type="button"
                onClick={() => {
                  setSearch("");
                  setDecisionFilter("");
                  setRiskFilter("");
                  setStatusFilter("");
                  setPage(1);
                }}
                className="inline-flex items-center gap-1 px-3 py-2 rounded-lg bg-inset border border-border-subtle hover:border-[#D6B36A]/50 text-text-secondary hover:text-text-primary transition-colors"
              >
                <X className="w-3.5 h-3.5" />
                <span>Clear filters</span>
              </button>
            )}
          </div>
        </div>

        {hiddenEmptyCount > 0 && (
          <div className="text-[11px] font-mono text-[#9AA9BA] flex items-center justify-between gap-3 px-1">
            <span>
              Hiding {hiddenEmptyCount} empty 0-file PENDING draft case(s). Screened documents appear immediately at the top.
            </span>
            <button
              type="button"
              onClick={() => setHideEmptyPending(false)}
              className="text-[#CBD5E1] underline hover:text-[#F5F7FA] whitespace-nowrap shrink-0"
            >
              Show all
            </button>
          </div>
        )}

        <div className="p-5 sm:p-6 rounded-xl bg-card border border-border-subtle">
          {loading ? (
            <TableSkeleton rows={6} cols={6} />
          ) : paginatedCases.length > 0 ? (
            <>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-border-subtle text-text-muted">
                    <th className="pb-3 pr-3 font-semibold">Case</th>
                    <th className="pb-3 pr-3 font-semibold">Date</th>
                    <th className="pb-3 pr-3 font-semibold">Files</th>
                    <th className="pb-3 pr-3 font-semibold">Decision</th>
                    <th className="pb-3 pr-3 font-semibold">Score / Evidence</th>
                    <th className="pb-3 pr-3 font-semibold">Assurance</th>
                    <th className="pb-3 pr-3 font-semibold">Status</th>
                    <th className="pb-3 text-right font-semibold">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border-subtle/80">
                  {paginatedCases.map((c) => {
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
                      <tr key={c.case_id} className="hover:bg-[#243449]/60 transition">
                        <td className="py-3 pr-3 max-w-[210px]">
                          <div className="font-semibold text-white whitespace-nowrap">{c.case_id}</div>
                          <div className="text-[11px] text-[#9AA9BA] truncate">{c.title || "Untitled"}</div>
                        </td>
                        <td className="py-3 pr-3 text-[#9AA9BA] whitespace-nowrap">
                          {formatLocalDateTime(c.created_at)}
                        </td>
                        <td className="py-3 pr-3 text-[#9AA9BA] whitespace-nowrap">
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
                              <div className="text-[11px] text-text-muted">
                                {c.latest_decision.human_generated ? "Human" : "Auto"} v{c.latest_decision.version_number}
                              </div>
                            </div>
                          ) : (
                            <span className="px-2 py-0.5 rounded border border-[#334155] bg-[#101C2C] text-[10px] text-[#9AA9BA]">
                              LEGACY
                            </span>
                          )}
                        </td>
                        <td className="py-3 pr-3 whitespace-nowrap">
                          {c.latest_trust_assessment ? (
                            <div className="space-y-0.5">
                              <span className="font-bold text-[#55D6C2]">
                                {formatTrustScoreValue(c.latest_trust_assessment.trust_score)}/100
                              </span>
                              <div className="text-[11px] text-text-muted tabular-nums">
                                COV {formatPercentage(c.latest_trust_assessment.verification_coverage)} • CMP{" "}
                                {formatPercentage(c.latest_trust_assessment.evidence_completeness)}
                              </div>
                            </div>
                          ) : hasScore ? (
                            <div className="space-y-0.5">
                              <span className="font-bold font-mono tabular-nums text-text-primary">
                                {formatNullableNumber(resolvedScore, "/100", "N/A")}
                              </span>
                              <div className="text-[11px] text-text-muted">Legacy</div>
                            </div>
                          ) : (
                            <span className="text-[#9AA9BA]">N/A</span>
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
                                <div className="text-[10px] text-[#FBBF24]">Insufficient baseline evidence</div>
                              ) : hasAssuranceGap ? (
                                <div className="text-[10px] text-[#FCD34D]/80">No issuer assurance</div>
                              ) : rb?.evidence_sufficiency_state ? (
                                <div className="text-[10px] text-[#9AA9BA]">
                                  {getSufficiencyStateLabel(rb.evidence_sufficiency_state)}
                                </div>
                              ) : null}
                            </div>
                          ) : (
                            <span className="text-[#9AA9BA]">
                              {isNonCompletedWorkflow ? "—" : "N/A"}
                            </span>
                          )}
                        </td>
                        <td className="py-3 pr-3">{getStatusAndOutcomeCell(c)}</td>
                        <td className="py-3 text-right space-x-2 whitespace-nowrap">
                          <Link
                            href={`/screening/${c.case_id}`}
                            className="px-2 py-1 rounded bg-[#101C2C] hover:bg-[#243449] text-white border border-[#344A63] text-[11px] transition"
                          >
                            DOSSIER
                          </Link>
                          {c.status === "COMPLETED" && (
                            <button
                              onClick={() => handlePdfDownload(c.case_id)}
                              className="px-2 py-1 rounded bg-[#101C2C] hover:bg-[#243449] text-[#CBD5E1] hover:text-[#F5F7FA] border border-[#344A63] text-[11px] transition"
                              title="Download Encrypted PDF"
                            >
                              PDF
                            </button>
                          )}
                          {(isAdmin || isInvestigator) && (
                            <button
                              onClick={() => handleDelete(c.case_id)}
                              className="px-2 py-1 rounded bg-[#1B2A3C] hover:bg-[#243449] text-[#9AA9BA] hover:text-[#F5F7FA] border border-[#243449] text-[11px] transition"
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
            <div className="mt-4 pt-4 border-t border-border-subtle flex flex-wrap items-center justify-between gap-3 text-xs text-text-muted">
              <span className="tabular-nums">
                Showing {(safePage - 1) * pageSize + 1}–{Math.min(safePage * pageSize, sortedCases.length)} of {sortedCases.length} case(s)
              </span>
              <div className="flex items-center gap-2">
                <select
                  aria-label="Cases per page"
                  value={pageSize}
                  onChange={(e) => {
                    setPageSize(Number(e.target.value));
                    setPage(1);
                  }}
                  className="bg-inset border border-border-subtle rounded-lg px-2 py-1 text-text-secondary outline-none"
                >
                  <option value={10}>10 / page</option>
                  <option value={25}>25 / page</option>
                  <option value={50}>50 / page</option>
                </select>
                <button
                  type="button"
                  disabled={safePage <= 1}
                  onClick={() => setPage((p) => Math.max(1, p - 1))}
                  aria-label="Previous page"
                  className="p-1.5 rounded-lg bg-inset border border-border-subtle text-text-secondary hover:text-text-primary disabled:opacity-40 transition"
                >
                  <ChevronLeft className="w-4 h-4" />
                </button>
                <span className="tabular-nums px-1 text-text-primary">
                  {safePage} / {totalPages}
                </span>
                <button
                  type="button"
                  disabled={safePage >= totalPages}
                  onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                  aria-label="Next page"
                  className="p-1.5 rounded-lg bg-inset border border-border-subtle text-text-secondary hover:text-text-primary disabled:opacity-40 transition"
                >
                  <ChevronRight className="w-4 h-4" />
                </button>
              </div>
            </div>
            </>
          ) : (
            <EmptyState
              illustrationSrc="/images/sentinel/empty-state-security.svg"
              title="No matching screening cases"
              description="Adjust your search or filters, or start a new document screening case."
            />
          )}
        </div>
      </div>
    </AppShell>
  );
}

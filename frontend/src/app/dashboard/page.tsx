"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import AppShell from "@/components/AppShell";
import { apiRequest } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import {
  formatNullableNumber,
  getAssuranceDisplayMeta,
  getGaugeDisplayMeta,
  getSufficiencyStateLabel,
} from "@/lib/statusDisplay";
import { AnalyticsSummary, ScreeningCaseItem } from "@/lib/types";
import {
  ShieldAlert,
  ShieldCheck,
  Clock,
  FileText,
  PlusCircle,
  ArrowRight,
  FolderOpen,
  Activity,
  AlertTriangle,
  Info,
} from "lucide-react";

export default function DashboardPage() {
  const [stats, setStats] = useState<AnalyticsSummary | null>(null);
  const [recentCases, setRecentCases] = useState<ScreeningCaseItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [summaryError, setSummaryError] = useState<string | null>(null);
  const [casesError, setCasesError] = useState<string | null>(null);
  const { user, isInvestigator } = useAuth();

  useEffect(() => {
    if (!user) {
      // Only load dashboard telemetry once an authenticated session is established.
      return;
    }
    async function loadDashboardData() {
      setSummaryError(null);
      setCasesError(null);
      const [summaryRes, casesRes] = await Promise.allSettled([
        apiRequest<AnalyticsSummary>("/api/v1/analytics/summary"),
        apiRequest<ScreeningCaseItem[]>("/api/v1/cases?limit=5"),
      ]);

      if (summaryRes.status === "fulfilled") {
        setStats(summaryRes.value ?? null);
      } else {
        console.error("Error loading dashboard summary", summaryRes.reason);
        setStats(null);
        setSummaryError(
          summaryRes.reason instanceof Error
            ? summaryRes.reason.message
            : "Failed to load dashboard summary."
        );
      }

      if (casesRes.status === "fulfilled") {
        setRecentCases(Array.isArray(casesRes.value) ? casesRes.value : []);
      } else {
        console.error("Error loading recent cases", casesRes.reason);
        setRecentCases([]);
        setCasesError(
          casesRes.reason instanceof Error
            ? casesRes.reason.message
            : "Failed to load recent screening cases."
        );
      }

      setLoading(false);
    }
    loadDashboardData();
  }, [user]);

  const getStatusAndRiskBadge = (caseItem: ScreeningCaseItem) => {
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

    if (workflowStatus === "PENDING" || riskLevel === "PENDING" || !riskLevel) {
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

  const hasSummary = stats !== null;
  const totalCasesCount = hasSummary && typeof stats.total_cases === "number" ? stats.total_cases : null;
  const processedCount = hasSummary && typeof stats.processed_cases === "number" ? stats.processed_cases : null;
  const pendingQueueCount = hasSummary && typeof stats.pending_cases === "number" ? stats.pending_cases : null;
  const totalDocumentsCount = hasSummary && typeof stats.total_documents === "number" ? stats.total_documents : null;
  const highRiskCasesCount = hasSummary && typeof stats.high_risk_cases === "number" ? stats.high_risk_cases : null;
  const scoredCasesCount =
    hasSummary && typeof stats.scored_cases === "number" && Number.isFinite(stats.scored_cases)
      ? Math.max(0, stats.scored_cases)
      : null;

  const hasStatusDist =
    hasSummary && stats.status_distribution !== undefined && stats.status_distribution !== null;
  const completedLifecycleCount =
    processedCount ??
    (hasStatusDist && typeof stats.status_distribution?.COMPLETED === "number"
      ? stats.status_distribution.COMPLETED
      : null);
  const queuedPendingCount = hasSummary
    ? typeof stats.queued_pending_cases === "number" && Number.isFinite(stats.queued_pending_cases)
      ? Math.max(0, stats.queued_pending_cases)
      : hasStatusDist && typeof stats.status_distribution?.PENDING === "number"
      ? Math.max(0, stats.status_distribution.PENDING)
      : null
    : null;
  const processingLifecycleCount = hasSummary
    ? typeof stats.processing_cases === "number" && Number.isFinite(stats.processing_cases)
      ? Math.max(0, stats.processing_cases)
      : hasStatusDist && typeof stats.status_distribution?.PROCESSING === "number"
      ? Math.max(0, stats.status_distribution.PROCESSING)
      : null
    : null;
  const failedLifecycleCount = hasSummary
    ? typeof stats.failed_cases === "number" && Number.isFinite(stats.failed_cases)
      ? Math.max(0, stats.failed_cases)
      : hasStatusDist && typeof stats.status_distribution?.FAILED === "number"
      ? Math.max(0, stats.status_distribution.FAILED)
      : totalCasesCount !== null && processedCount !== null && pendingQueueCount !== null
      ? Math.max(0, totalCasesCount - processedCount - pendingQueueCount)
      : null
    : null;
  const otherStatusCount =
    hasStatusDist && typeof stats.status_distribution?.OTHER === "number"
      ? Math.max(0, stats.status_distribution.OTHER)
      : 0;
  const lifecycleTotalCount = hasStatusDist
    ? Object.values(stats.status_distribution || {}).reduce(
        (acc, v) => (typeof v === "number" && Number.isFinite(v) && v > 0 ? acc + v : acc),
        0
      )
    : totalCasesCount;

  const rawInconclusive = hasSummary
    ? stats.inconclusive_cases ?? stats.risk_distribution?.INCONCLUSIVE ?? 0
    : null;
  const inconclusiveCount =
    typeof rawInconclusive === "number" && Number.isFinite(rawInconclusive)
      ? Math.max(0, rawInconclusive)
      : null;

  const rawAvgScore = hasSummary ? stats.average_trust_score : null;
  const validAvgScore =
    typeof rawAvgScore === "number" &&
    Number.isFinite(rawAvgScore) &&
    rawAvgScore >= 0 &&
    rawAvgScore <= 100
      ? rawAvgScore
      : null;
  const averageTrustDisplay =
    !hasSummary ||
    processedCount === null ||
    processedCount === 0 ||
    scoredCasesCount === 0 ||
    validAvgScore === null
      ? "N/A"
      : formatNullableNumber(validAvgScore, "/100", "N/A");

  const lowRiskCount = hasSummary ? Math.max(0, stats.risk_distribution?.LOW_RISK ?? 0) : 0;
  const reviewCount = hasSummary ? Math.max(0, stats.risk_distribution?.REQUIRES_REVIEW ?? 0) : 0;
  const suspiciousCount = hasSummary ? Math.max(0, stats.risk_distribution?.SUSPICIOUS ?? 0) : 0;
  const highRiskDistCount = hasSummary ? Math.max(0, stats.risk_distribution?.HIGH_FRAUD_RISK ?? 0) : 0;
  const safeInconclusiveDistCount = inconclusiveCount ?? 0;

  const extraDistSum =
    hasSummary && stats.risk_distribution
      ? Object.entries(stats.risk_distribution).reduce((acc, [key, val]) => {
          const upper = key.toUpperCase();
          if (
            ["LOW_RISK", "REQUIRES_REVIEW", "SUSPICIOUS", "HIGH_FRAUD_RISK", "INCONCLUSIVE", "PENDING"].includes(
              upper
            )
          ) {
            return acc;
          }
          return typeof val === "number" && Number.isFinite(val) && val > 0 ? acc + val : acc;
        }, 0)
      : 0;

  const knownOutcomeSum =
    lowRiskCount + reviewCount + suspiciousCount + highRiskDistCount + safeInconclusiveDistCount;
  const unclassifiedCompletedCount =
    hasSummary && processedCount !== null
      ? Math.max(extraDistSum, Math.max(0, processedCount - knownOutcomeSum))
      : 0;
  const riskDistributionTotal = knownOutcomeSum + unclassifiedCompletedCount;
  const staleRiskLeakCount =
    hasSummary && processedCount !== null ? Math.max(0, riskDistributionTotal - processedCount) : 0;

  const outcomeRows = [
    {
      key: "LOW_RISK",
      label: "LOW INDICATIVE RISK",
      count: lowRiskCount,
      color: "bg-white",
    },
    {
      key: "REQUIRES_REVIEW",
      label: "REQUIRES REVIEW",
      count: reviewCount,
      color: "bg-zinc-400",
    },
    {
      key: "SUSPICIOUS",
      label: "SUSPICIOUS",
      count: suspiciousCount,
      color: "bg-zinc-600",
    },
    {
      key: "HIGH_FRAUD_RISK",
      label: "HIGH FRAUD RISK",
      count: highRiskDistCount,
      color: "bg-red-500",
    },
    {
      key: "INCONCLUSIVE",
      label: "INCONCLUSIVE",
      count: safeInconclusiveDistCount,
      color: "bg-amber-400/80",
    },
    ...(unclassifiedCompletedCount > 0
      ? [
          {
            key: "OTHER_UNCLASSIFIED",
            label: "OTHER / UNCLASSIFIED",
            count: unclassifiedCompletedCount,
            color: "bg-zinc-500",
          },
        ]
      : []),
  ];

  const combinedErrors = [summaryError, casesError].filter((msg): msg is string => Boolean(msg));

  return (
    <AppShell>
      <div className="max-w-7xl mx-auto space-y-6">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-zinc-800 pb-5">
          <div>
            <div className="text-[11px] font-mono text-zinc-400 tracking-widest uppercase font-semibold">
              OPERATIONAL INTELLIGENCE COMMAND
            </div>
            <h1 className="text-2xl font-black text-white tracking-wide">
              Document Screening Dashboard
            </h1>
          </div>

          {isInvestigator && (
            <Link
              href="/screening/new"
              className="inline-flex items-center space-x-2 px-4 py-2.5 rounded bg-white hover:bg-zinc-200 text-black font-mono font-bold text-xs tracking-wider transition shrink-0 shadow"
            >
              <PlusCircle className="w-4 h-4" />
              <span>NEW SCREENING CASE</span>
            </Link>
          )}
        </div>

        <div className="p-3.5 rounded-lg bg-zinc-950 border border-zinc-800 flex items-start space-x-3 text-xs font-mono text-zinc-400">
          <Info className="w-4 h-4 text-zinc-400 shrink-0 mt-0.5" />
          <span>
            Identity Trust Scores are non-probabilistic technical assessment indices. A LOW INDICATIVE RISK classification reflects local signal consistency or absence of detected heuristic anomalies and never establishes cryptographic issuer authenticity without validated issuer-signature verification.
          </span>
        </div>

        {combinedErrors.length > 0 && (
          <div className="p-4 rounded-xl bg-red-950/30 border border-red-800/60 flex items-center space-x-3 text-xs font-mono text-red-200">
            <AlertTriangle className="w-4 h-4 text-red-400 shrink-0" />
            <span>Unable to retrieve live dashboard telemetry: {combinedErrors.join(" | ")}</span>
          </div>
        )}

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          <div className="p-5 rounded-xl bg-zinc-950 border border-zinc-800">
            <div className="flex items-center justify-between">
              <span className="text-xs font-mono text-zinc-400">TOTAL SCREENINGS</span>
              <FileText className="w-4 h-4 text-zinc-500" />
            </div>
            <div className="text-3xl font-black font-mono text-white mt-2">
              {loading ? "..." : formatNullableNumber(totalCasesCount)}
            </div>
            <div className="text-[11px] text-zinc-500 mt-1 font-mono">
              {loading
                ? "Loading documents..."
                : hasSummary
                ? `${formatNullableNumber(totalDocumentsCount)} uploaded document(s)`
                : "Document telemetry unavailable"}
            </div>
          </div>

          <div className="p-5 rounded-xl bg-zinc-950 border border-zinc-800">
            <div className="flex items-center justify-between">
              <span className="text-xs font-mono text-zinc-400">COMPLETED SCREENINGS</span>
              <ShieldCheck className="w-4 h-4 text-zinc-500" />
            </div>
            <div className="text-3xl font-black font-mono text-white mt-2">
              {loading ? "..." : formatNullableNumber(processedCount)}
            </div>
            <div className="text-[11px] text-zinc-500 mt-1 font-mono">
              Mean Technical Score: {loading ? "..." : averageTrustDisplay}
              {!loading && scoredCasesCount !== null && ` (${scoredCasesCount} scored)`} • non-probabilistic
            </div>
          </div>

          <div className="p-5 rounded-xl bg-zinc-950 border border-zinc-800">
            <div className="flex items-center justify-between">
              <span className="text-xs font-mono text-zinc-400">HIGH FRAUD RISKS</span>
              <ShieldAlert className="w-4 h-4 text-zinc-500" />
            </div>
            <div className="text-3xl font-black font-mono text-white mt-2">
              {loading ? "..." : formatNullableNumber(highRiskCasesCount)}
            </div>
            <div className="text-[11px] text-zinc-500 mt-1 font-mono">
              Inconclusive outcomes: {loading ? "..." : formatNullableNumber(inconclusiveCount)}
            </div>
          </div>

          <div className="p-5 rounded-xl bg-zinc-950 border border-zinc-800">
            <div className="flex items-center justify-between">
              <span className="text-xs font-mono text-zinc-400">PENDING / PROCESSING</span>
              <Clock className="w-4 h-4 text-zinc-500" />
            </div>
            <div className="text-3xl font-black font-mono text-zinc-300 mt-2">
              {loading ? "..." : formatNullableNumber(pendingQueueCount)}
            </div>
            <div className="text-[11px] text-zinc-500 mt-1 font-mono">
              {loading
                ? "Checking queue..."
                : hasSummary
                ? queuedPendingCount !== null && processingLifecycleCount !== null
                  ? `Pending: ${formatNullableNumber(queuedPendingCount)} • Processing: ${formatNullableNumber(processingLifecycleCount)} • Failed: ${formatNullableNumber(failedLifecycleCount)}`
                  : `Queue telemetry (legacy combined API) • Failed: ${formatNullableNumber(failedLifecycleCount)}`
                : "Queue telemetry unavailable"}
            </div>
          </div>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
          <div className="p-6 rounded-xl bg-zinc-950 border border-zinc-800 space-y-4">
            <div className="flex items-center justify-between">
              <div className="flex items-center space-x-2 text-sm font-bold text-white font-mono">
                <Activity className="w-4 h-4 text-zinc-400" />
                <span>COMPLETED OUTCOME DISTRIBUTION</span>
              </div>
              <span className="text-[10px] font-mono text-zinc-500">
                {loading
                  ? "..."
                  : hasSummary
                  ? `${riskDistributionTotal} classified`
                  : "N/A"}
              </span>
            </div>

            {loading ? (
              <div className="p-8 text-center text-xs font-mono text-zinc-500">
                Loading distribution telemetry...
              </div>
            ) : !hasSummary ? (
              <div className="p-6 text-center text-xs font-mono text-red-200/80 bg-red-950/20 border border-red-900/40 rounded">
                Outcome distribution unavailable because the analytics summary API request failed.
              </div>
            ) : (totalCasesCount ?? 0) > 0 || riskDistributionTotal > 0 ? (
              <div className="space-y-4 pt-1">
                {riskDistributionTotal > 0 ? (
                  <div className="space-y-3">
                    <div className="text-[11px] font-mono text-zinc-500">
                      {staleRiskLeakCount > 0
                        ? `Reconciled over ${riskDistributionTotal} risk-classified case(s) (${processedCount ?? 0} completed + ${staleRiskLeakCount} non-completed with retained prior risk label).`
                        : `Percentages reconciled across ${riskDistributionTotal} completed screening(s) only. Pending/processing cases are excluded.`}
                    </div>
                    {outcomeRows.map((item) => {
                      const pct =
                        riskDistributionTotal > 0
                          ? Math.min(100, Math.round((item.count / riskDistributionTotal) * 100))
                          : 0;
                      return (
                        <div key={item.key} className="space-y-1">
                          <div className="flex justify-between text-xs font-mono">
                            <span className="text-zinc-300">{item.label}</span>
                            <span className="text-white font-bold">
                              {item.count} ({pct}%)
                            </span>
                          </div>
                          <div className="w-full h-2 bg-zinc-900 rounded-full overflow-hidden">
                            <div className={`h-full ${item.color}`} style={{ width: `${pct}%` }} />
                          </div>
                        </div>
                      );
                    })}
                    <div className="flex justify-between text-[11px] font-mono text-zinc-400 pt-1 border-t border-zinc-900">
                      <span>DISPLAYED CLASSIFICATION TOTAL</span>
                      <span className="text-white font-bold">{riskDistributionTotal}</span>
                    </div>
                    {staleRiskLeakCount > 0 && (
                      <div className="p-2.5 rounded bg-amber-950/30 border border-amber-700/50 text-[10px] font-mono text-amber-200">
                        Notice: {staleRiskLeakCount} non-completed case(s) retain a prior risk classification in `/api/v1/analytics/summary` without per-bucket attribution; see workflow queue below for non-completed totals.
                      </div>
                    )}
                  </div>
                ) : (
                  <div className="p-4 rounded bg-zinc-900/50 border border-zinc-800 text-xs font-mono text-zinc-400">
                    No completed screening outcomes yet. Active cases remain in workflow execution.
                  </div>
                )}

                <div className="pt-3 border-t border-zinc-800 space-y-1.5 text-[11px] font-mono">
                  <div className="flex items-center justify-between text-zinc-400 font-bold uppercase tracking-wider">
                    <span>Workflow Lifecycle Totals</span>
                    <span className="text-zinc-300">{formatNullableNumber(lifecycleTotalCount)} total</span>
                  </div>
                  <div className="flex justify-between text-zinc-400">
                    <span>COMPLETED (INCL. INCONCLUSIVE)</span>
                    <span className="text-white font-bold">{formatNullableNumber(completedLifecycleCount)}</span>
                  </div>
                  <div className="flex justify-between text-zinc-400">
                    <span>PENDING</span>
                    <span className="text-zinc-200 font-bold">{formatNullableNumber(queuedPendingCount)}</span>
                  </div>
                  <div className="flex justify-between text-zinc-400">
                    <span>PROCESSING</span>
                    <span className="text-sky-300 font-bold">{formatNullableNumber(processingLifecycleCount)}</span>
                  </div>
                  <div className="flex justify-between text-red-300/90">
                    <span>FAILED</span>
                    <span className="font-bold">{formatNullableNumber(failedLifecycleCount)}</span>
                  </div>
                  {otherStatusCount > 0 && (
                    <div className="flex justify-between text-zinc-400">
                      <span>OTHER STATUS</span>
                      <span className="font-bold">{otherStatusCount}</span>
                    </div>
                  )}
                  {(queuedPendingCount === null || processingLifecycleCount === null) && (
                    <div className="text-[10px] text-zinc-500 pt-1">
                      Legacy API response combines PENDING and PROCESSING ({formatNullableNumber(pendingQueueCount)}).
                    </div>
                  )}
                </div>
              </div>
            ) : (
              <div className="p-8 text-center text-xs font-mono text-zinc-500">
                No screenings recorded yet. Submit a case to generate live verification analytics.
              </div>
            )}
          </div>

          <div className="lg:col-span-2 p-6 rounded-xl bg-zinc-950 border border-zinc-800 flex flex-col justify-between">
            <div>
              <div className="flex items-center justify-between mb-4">
                <div className="flex items-center space-x-2 text-sm font-bold text-white font-mono">
                  <FolderOpen className="w-4 h-4 text-zinc-400" />
                  <span>RECENT SCREENING CASES</span>
                </div>
                <Link href="/history" className="text-xs font-mono text-zinc-300 hover:text-white flex items-center space-x-1">
                  <span>VIEW ALL</span>
                  <ArrowRight className="w-3 h-3" />
                </Link>
              </div>

              {loading ? (
                <div className="py-12 text-center text-xs font-mono text-zinc-500">
                  Loading recent screening cases...
                </div>
              ) : casesError ? (
                <div className="py-8 px-4 rounded bg-red-950/20 border border-red-900/40 text-center text-xs font-mono text-red-200/80">
                  Recent screening cases unavailable: {casesError}
                </div>
              ) : recentCases.length > 0 ? (
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs font-mono">
                    <thead>
                      <tr className="border-b border-zinc-800 text-zinc-500">
                        <th className="pb-2 pr-3">CASE ID</th>
                        <th className="pb-2 pr-3">TITLE</th>
                        <th className="pb-2 pr-3">DOCUMENTS</th>
                        <th className="pb-2 pr-3">TECHNICAL SCORE</th>
                        <th className="pb-2 pr-3">ASSURANCE &amp; EVIDENCE</th>
                        <th className="pb-2 pr-3">STATUS</th>
                        <th className="pb-2 text-right">ACTION</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-zinc-900">
                      {recentCases.map((c) => {
                        const rb = c.analysis?.risk_breakdown;
                        const resolvedScore =
                          c.trust_score ?? rb?.identity_trust_score ?? rb?.final_trust_score ?? null;
                        const hasScore =
                          typeof resolvedScore === "number" &&
                          Number.isFinite(resolvedScore) &&
                          resolvedScore >= 0 &&
                          resolvedScore <= 100;
                        const assuranceMeta = rb?.authenticity_assurance_level
                          ? getAssuranceDisplayMeta(rb.authenticity_assurance_level)
                          : rb
                          ? getAssuranceDisplayMeta(null)
                          : null;
                        const hasUsableEvidenceGap =
                          rb?.insufficient_usable_evidence === true || rb?.insufficient_evidence === true;
                        const hasAssuranceGap = rb?.insufficient_for_assurance === true;

                        return (
                          <tr key={c.case_id} className="hover:bg-zinc-900/60 transition">
                            <td className="py-3 pr-3 font-semibold text-white whitespace-nowrap">{c.case_id}</td>
                            <td className="py-3 pr-3 text-zinc-300 truncate max-w-[140px]">
                              {c.title || "Untitled"}
                            </td>
                            <td className="py-3 pr-3 text-zinc-500 whitespace-nowrap">
                              {c.documents?.length ?? 0} file(s)
                            </td>
                            <td className="py-3 pr-3 whitespace-nowrap">
                              {hasScore ? (
                                <div>
                                  <span className="font-bold text-white">
                                    {formatNullableNumber(resolvedScore, "/100", "N/A")}
                                  </span>
                                  <div className="text-[10px] text-zinc-500">Technical index</div>
                                </div>
                              ) : (
                                <div>
                                  <span className="text-zinc-400 font-semibold">N/A</span>
                                  <div className="text-[10px] text-zinc-500">Not scored</div>
                                </div>
                              )}
                            </td>
                            <td className="py-3 pr-3">
                              {assuranceMeta ? (
                                <div className="space-y-1">
                                  <span
                                    className={`inline-block px-1.5 py-0.5 rounded border text-[10px] font-bold ${assuranceMeta.badgeStyle}`}
                                  >
                                    {assuranceMeta.label}
                                  </span>
                                  {rb?.evidence_sufficiency_state && (
                                    <div className="text-[10px] text-zinc-400">
                                      {getSufficiencyStateLabel(rb.evidence_sufficiency_state)}
                                    </div>
                                  )}
                                  {hasUsableEvidenceGap ? (
                                    <div className="text-[10px] text-amber-300">
                                      Insufficient usable baseline evidence
                                    </div>
                                  ) : hasAssuranceGap ? (
                                    <div className="text-[10px] text-amber-200/80">
                                      Insufficient for independent assurance
                                    </div>
                                  ) : null}
                                </div>
                              ) : (
                                <span className="text-zinc-500">NOT AVAILABLE</span>
                              )}
                            </td>
                            <td className="py-3 pr-3">{getStatusAndRiskBadge(c)}</td>
                            <td className="py-3 text-right whitespace-nowrap">
                              <Link
                                href={`/screening/${c.case_id}`}
                                className="px-2.5 py-1 rounded bg-zinc-900 hover:bg-zinc-800 text-white text-[11px] font-mono border border-zinc-700 transition"
                              >
                                OPEN
                              </Link>
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              ) : (
                <div className="py-12 flex flex-col items-center justify-center text-center">
                  <div className="w-12 h-12 rounded-full bg-zinc-900 border border-zinc-800 flex items-center justify-center text-zinc-500 mb-3">
                    <FolderOpen className="w-6 h-6" />
                  </div>
                  <h4 className="text-sm font-bold text-white font-mono">NO ACTIVE CASES IN DATABASE</h4>
                  <p className="text-xs text-zinc-400 max-w-sm mt-1 mb-4">
                    Create a new screening case and upload identity documents to execute the multi-layer AI forensic pipeline.
                  </p>
                  {isInvestigator && (
                    <Link
                      href="/screening/new"
                      className="px-4 py-2 rounded bg-white text-black text-xs font-mono font-bold tracking-wider hover:bg-zinc-200 transition"
                    >
                      CREATE FIRST CASE
                    </Link>
                  )}
                </div>
              )}
            </div>
          </div>
        </div>
      </div>
    </AppShell>
  );
}

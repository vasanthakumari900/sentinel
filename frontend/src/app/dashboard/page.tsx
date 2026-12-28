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
  const canScreen = isInvestigator || user?.role === "CUSTOMER";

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

    if (workflowStatus === "PENDING" || riskLevel === "PENDING" || !riskLevel) {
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
      color: "bg-[#3B82F6]",
    },
    {
      key: "REQUIRES_REVIEW",
      label: "REQUIRES REVIEW",
      count: reviewCount,
      color: "bg-[#F59E0B]",
    },
    {
      key: "SUSPICIOUS",
      label: "SUSPICIOUS",
      count: suspiciousCount,
      color: "bg-[#F97316]",
    },
    {
      key: "HIGH_FRAUD_RISK",
      label: "HIGH FRAUD RISK",
      count: highRiskDistCount,
      color: "bg-[#EF4444]",
    },
    {
      key: "INCONCLUSIVE",
      label: "INCONCLUSIVE",
      count: safeInconclusiveDistCount,
      color: "bg-[#06B6D4]",
    },
    ...(unclassifiedCompletedCount > 0
      ? [
          {
            key: "OTHER_UNCLASSIFIED",
            label: "OTHER / UNCLASSIFIED",
            count: unclassifiedCompletedCount,
            color: "bg-[#64748B]",
          },
        ]
      : []),
  ];

  const combinedErrors = [summaryError, casesError].filter((msg): msg is string => Boolean(msg));

  return (
    <AppShell>
      <div className="max-w-7xl mx-auto space-y-6">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-[#24354F] pb-5">
          <div>
            <div className="text-[11px] font-mono text-[#94A3B8] tracking-widest uppercase font-semibold">
              OPERATIONAL INTELLIGENCE COMMAND
            </div>
            <h1 className="text-2xl font-black text-white tracking-wide">
              Document Screening Dashboard
            </h1>
          </div>

          {canScreen && (
            <Link
              href="/screening/new"
              className="inline-flex items-center space-x-2 px-4 py-2.5 rounded bg-[#3B82F6] hover:bg-[#2563EB] text-white font-mono font-bold text-xs tracking-wider transition shrink-0 shadow"
            >
              <PlusCircle className="w-4 h-4" />
              <span>NEW SCREENING CASE</span>
            </Link>
          )}
        </div>

        <div className="p-3.5 rounded-lg bg-[#172438] border border-[#24354F] flex items-start space-x-3 text-xs font-mono text-[#94A3B8]">
          <Info className="w-4 h-4 text-[#94A3B8] shrink-0 mt-0.5" />
          <span>
            Identity Trust Scores are non-probabilistic technical assessment indices. A LOW INDICATIVE RISK classification reflects local signal consistency or absence of detected heuristic anomalies and never establishes cryptographic issuer authenticity without validated issuer-signature verification.
          </span>
        </div>

        {combinedErrors.length > 0 && (
          <div className="p-4 rounded-xl bg-[#EF4444]/15 border border-[#EF4444]/40 flex items-center space-x-3 text-xs font-mono text-red-200">
            <AlertTriangle className="w-4 h-4 text-[#EF4444] shrink-0" />
            <span>Unable to retrieve live dashboard telemetry: {combinedErrors.join(" | ")}</span>
          </div>
        )}

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          <div className="p-5 rounded-xl bg-[#172438] border border-[#24354F]">
            <div className="flex items-center justify-between">
              <span className="text-xs font-mono text-[#94A3B8]">TOTAL SCREENINGS</span>
              <FileText className="w-4 h-4 text-[#94A3B8]" />
            </div>
            <div className="text-3xl font-black font-mono text-white mt-2">
              {loading ? "..." : formatNullableNumber(totalCasesCount)}
            </div>
            <div className="text-[11px] text-[#94A3B8] mt-1 font-mono">
              {loading
                ? "Loading documents..."
                : hasSummary
                ? `${formatNullableNumber(totalDocumentsCount)} uploaded document(s)`
                : "Document telemetry unavailable"}
            </div>
          </div>

          <div className="p-5 rounded-xl bg-[#172438] border border-[#24354F]">
            <div className="flex items-center justify-between">
              <span className="text-xs font-mono text-[#94A3B8]">COMPLETED SCREENINGS</span>
              <ShieldCheck className="w-4 h-4 text-[#94A3B8]" />
            </div>
            <div className="text-3xl font-black font-mono text-white mt-2">
              {loading ? "..." : formatNullableNumber(processedCount)}
            </div>
            <div className="text-[11px] text-[#94A3B8] mt-1 font-mono">
              Mean Technical Score: {loading ? "..." : averageTrustDisplay}
              {!loading && scoredCasesCount !== null && ` (${scoredCasesCount} scored)`} • non-probabilistic
            </div>
          </div>

          <div className="p-5 rounded-xl bg-[#172438] border border-[#24354F]">
            <div className="flex items-center justify-between">
              <span className="text-xs font-mono text-[#94A3B8]">HIGH FRAUD RISKS</span>
              <ShieldAlert className="w-4 h-4 text-[#94A3B8]" />
            </div>
            <div className="text-3xl font-black font-mono text-white mt-2">
              {loading ? "..." : formatNullableNumber(highRiskCasesCount)}
            </div>
            <div className="text-[11px] text-[#94A3B8] mt-1 font-mono">
              Inconclusive outcomes: {loading ? "..." : formatNullableNumber(inconclusiveCount)}
            </div>
          </div>

          <div className="p-5 rounded-xl bg-[#172438] border border-[#24354F]">
            <div className="flex items-center justify-between">
              <span className="text-xs font-mono text-[#94A3B8]">PENDING / PROCESSING</span>
              <Clock className="w-4 h-4 text-[#94A3B8]" />
            </div>
            <div className="text-3xl font-black font-mono text-[#CBD5E1] mt-2">
              {loading ? "..." : formatNullableNumber(pendingQueueCount)}
            </div>
            <div className="text-[11px] text-[#94A3B8] mt-1 font-mono">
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

        {hasSummary && stats?.decision_distribution && (
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-5 gap-4 font-mono">
            <div className="p-4 rounded-xl bg-[#172438] border border-[#10B981]/30">
              <div className="text-[10px] text-[#94A3B8]">PHASE B: PASS</div>
              <div className="text-2xl font-black text-[#34D399] mt-1">
                {stats.decision_distribution.PASS ?? 0}
              </div>
              <div className="text-[10px] text-[#94A3B8] mt-1">Verified evidence policy</div>
            </div>
            <div className="p-4 rounded-xl bg-[#172438] border border-[#F59E0B]/30">
              <div className="text-[10px] text-[#94A3B8]">PHASE B: REVIEW</div>
              <div className="text-2xl font-black text-[#FBBF24] mt-1">
                {stats.decision_distribution.REVIEW ?? 0}
              </div>
              <div className="text-[10px] text-[#94A3B8] mt-1">Awaiting operator review</div>
            </div>
            <div className="p-4 rounded-xl bg-[#172438] border border-[#EF4444]/30">
              <div className="text-[10px] text-[#94A3B8]">PHASE B: FAIL</div>
              <div className="text-2xl font-black text-[#F87171] mt-1">
                {stats.decision_distribution.FAIL ?? 0}
              </div>
              <div className="text-[10px] text-[#94A3B8] mt-1">Authoritative / adjudicated fail</div>
            </div>
            <div className="p-4 rounded-xl bg-[#172438] border border-[#24354F]">
              <div className="text-[10px] text-[#94A3B8]">PENDING ADJUDICATIONS</div>
              <div className="text-2xl font-black text-[#60A5FA] mt-1">
                {stats.pending_adjudications ?? 0}
              </div>
              <div className="text-[10px] text-[#94A3B8] mt-1">Dual-control FAIL queue</div>
            </div>
            <div className="p-4 rounded-xl bg-[#172438] border border-[#06B6D4]/30">
              <div className="text-[10px] text-[#94A3B8]">PHASE C ASSESSED</div>
              <div className="text-2xl font-black text-[#22D3EE] mt-1">
                {stats.phase_c_assessed_cases ?? 0}
              </div>
              <div className="text-[10px] text-[#94A3B8] mt-1">
                Legacy w/o C: {stats.legacy_cases_without_trust_assessment ?? 0}
              </div>
            </div>
          </div>
        )}

        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
          <div className="p-6 rounded-xl bg-[#172438] border border-[#24354F] space-y-4">
            <div className="flex items-center justify-between">
              <div className="flex items-center space-x-2 text-sm font-bold text-white font-mono">
                <Activity className="w-4 h-4 text-[#94A3B8]" />
                <span>COMPLETED OUTCOME DISTRIBUTION</span>
              </div>
              <span className="text-[10px] font-mono text-[#94A3B8]">
                {loading
                  ? "..."
                  : hasSummary
                  ? `${riskDistributionTotal} classified`
                  : "N/A"}
              </span>
            </div>

            {loading ? (
              <div className="p-8 text-center text-xs font-mono text-[#94A3B8]">
                Loading distribution telemetry...
              </div>
            ) : !hasSummary ? (
              <div className="p-6 text-center text-xs font-mono text-red-200/80 bg-[#EF4444]/15 border border-[#EF4444]/40 rounded">
                Outcome distribution unavailable because the analytics summary API request failed.
              </div>
            ) : (totalCasesCount ?? 0) > 0 || riskDistributionTotal > 0 ? (
              <div className="space-y-4 pt-1">
                {riskDistributionTotal > 0 ? (
                  <div className="space-y-3">
                    <div className="text-[11px] font-mono text-[#94A3B8]">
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
                            <span className="text-[#CBD5E1]">{item.label}</span>
                            <span className="text-white font-bold">
                              {item.count} ({pct}%)
                            </span>
                          </div>
                          <div className="w-full h-2 bg-[#0F1A2C] rounded-full overflow-hidden">
                            <div className={`h-full ${item.color}`} style={{ width: `${pct}%` }} />
                          </div>
                        </div>
                      );
                    })}
                    <div className="flex justify-between text-[11px] font-mono text-[#94A3B8] pt-1 border-t border-[#24354F]">
                      <span>DISPLAYED CLASSIFICATION TOTAL</span>
                      <span className="text-white font-bold">{riskDistributionTotal}</span>
                    </div>
                    {staleRiskLeakCount > 0 && (
                      <div className="p-2.5 rounded bg-[#F59E0B]/15 border border-[#F59E0B]/40 text-[10px] font-mono text-[#FCD34D]">
                        Notice: {staleRiskLeakCount} non-completed case(s) retain a prior risk classification in `/api/v1/analytics/summary` without per-bucket attribution; see workflow queue below for non-completed totals.
                      </div>
                    )}
                  </div>
                ) : (
                  <div className="p-4 rounded bg-[#0F1A2C]/50 border border-[#24354F] text-xs font-mono text-[#94A3B8]">
                    No completed screening outcomes yet. Active cases remain in workflow execution.
                  </div>
                )}

                <div className="pt-3 border-t border-[#24354F] space-y-1.5 text-[11px] font-mono">
                  <div className="flex items-center justify-between text-[#94A3B8] font-bold uppercase tracking-wider">
                    <span>Workflow Lifecycle Totals</span>
                    <span className="text-[#CBD5E1]">{formatNullableNumber(lifecycleTotalCount)} total</span>
                  </div>
                  <div className="flex justify-between text-[#94A3B8]">
                    <span>COMPLETED (INCL. INCONCLUSIVE)</span>
                    <span className="text-white font-bold">{formatNullableNumber(completedLifecycleCount)}</span>
                  </div>
                  <div className="flex justify-between text-[#94A3B8]">
                    <span>PENDING</span>
                    <span className="text-[#E2E8F0] font-bold">{formatNullableNumber(queuedPendingCount)}</span>
                  </div>
                  <div className="flex justify-between text-[#94A3B8]">
                    <span>PROCESSING</span>
                    <span className="text-[#38BDF8] font-bold">{formatNullableNumber(processingLifecycleCount)}</span>
                  </div>
                  <div className="flex justify-between text-[#FCA5A5]/90">
                    <span>FAILED</span>
                    <span className="font-bold">{formatNullableNumber(failedLifecycleCount)}</span>
                  </div>
                  {otherStatusCount > 0 && (
                    <div className="flex justify-between text-[#94A3B8]">
                      <span>OTHER STATUS</span>
                      <span className="font-bold">{otherStatusCount}</span>
                    </div>
                  )}
                  {(queuedPendingCount === null || processingLifecycleCount === null) && (
                    <div className="text-[10px] text-[#94A3B8] pt-1">
                      Legacy API response combines PENDING and PROCESSING ({formatNullableNumber(pendingQueueCount)}).
                    </div>
                  )}
                </div>
              </div>
            ) : (
              <div className="p-8 text-center text-xs font-mono text-[#94A3B8]">
                No screenings recorded yet. Submit a case to generate live verification analytics.
              </div>
            )}
          </div>

          <div className="lg:col-span-2 p-6 rounded-xl bg-[#172438] border border-[#24354F] flex flex-col justify-between">
            <div>
              <div className="flex items-center justify-between mb-4">
                <div className="flex items-center space-x-2 text-sm font-bold text-white font-mono">
                  <FolderOpen className="w-4 h-4 text-[#94A3B8]" />
                  <span>RECENT SCREENING CASES</span>
                </div>
                <Link href="/history" className="text-xs font-mono text-[#CBD5E1] hover:text-[#F8FAFC] flex items-center space-x-1">
                  <span>VIEW ALL</span>
                  <ArrowRight className="w-3 h-3" />
                </Link>
              </div>

              {loading ? (
                <div className="py-12 text-center text-xs font-mono text-[#94A3B8]">
                  Loading recent screening cases...
                </div>
              ) : casesError ? (
                <div className="py-8 px-4 rounded bg-[#EF4444]/15 border border-[#EF4444]/40 text-center text-xs font-mono text-red-200/80">
                  Recent screening cases unavailable: {casesError}
                </div>
              ) : recentCases.length > 0 ? (
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs font-mono">
                    <thead>
                      <tr className="border-b border-[#24354F] text-[#94A3B8]">
                        <th className="pb-2 pr-3">CASE ID</th>
                        <th className="pb-2 pr-3">TITLE</th>
                        <th className="pb-2 pr-3">DOCUMENTS</th>
                        <th className="pb-2 pr-3">TECHNICAL SCORE</th>
                        <th className="pb-2 pr-3">ASSURANCE &amp; EVIDENCE</th>
                        <th className="pb-2 pr-3">STATUS</th>
                        <th className="pb-2 text-right">ACTION</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[#24354F]">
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
                          <tr key={c.case_id} className="hover:bg-[#1E2F4A]/60 transition">
                            <td className="py-3 pr-3 font-semibold text-white whitespace-nowrap">{c.case_id}</td>
                            <td className="py-3 pr-3 text-[#CBD5E1] truncate max-w-[140px]">
                              {c.title || "Untitled"}
                            </td>
                            <td className="py-3 pr-3 text-[#94A3B8] whitespace-nowrap">
                              {c.documents?.length ?? 0} file(s)
                            </td>
                            <td className="py-3 pr-3 whitespace-nowrap">
                              {hasScore ? (
                                <div>
                                  <span className="font-bold text-white">
                                    {formatNullableNumber(resolvedScore, "/100", "N/A")}
                                  </span>
                                  <div className="text-[10px] text-[#94A3B8]">Technical index</div>
                                </div>
                              ) : (
                                <div>
                                  <span className="text-[#94A3B8] font-semibold">N/A</span>
                                  <div className="text-[10px] text-[#94A3B8]">Not scored</div>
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
                                    <div className="text-[10px] text-[#94A3B8]">
                                      {getSufficiencyStateLabel(rb.evidence_sufficiency_state)}
                                    </div>
                                  )}
                                  {hasUsableEvidenceGap ? (
                                    <div className="text-[10px] text-[#F59E0B]">
                                      Insufficient usable baseline evidence
                                    </div>
                                  ) : hasAssuranceGap ? (
                                    <div className="text-[10px] text-[#FCD34D]/80">
                                      Insufficient for independent assurance
                                    </div>
                                  ) : null}
                                </div>
                              ) : (
                                <span className="text-[#94A3B8]">NOT AVAILABLE</span>
                              )}
                            </td>
                            <td className="py-3 pr-3">{getStatusAndRiskBadge(c)}</td>
                            <td className="py-3 text-right whitespace-nowrap">
                              <Link
                                href={`/screening/${c.case_id}`}
                                className="px-2.5 py-1 rounded bg-[#0F1A2C] hover:bg-[#24354F] text-white text-[11px] font-mono border border-[#334B6E] transition"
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
                  <div className="w-12 h-12 rounded-full bg-[#0F1A2C] border border-[#24354F] flex items-center justify-center text-[#94A3B8] mb-3">
                    <FolderOpen className="w-6 h-6" />
                  </div>
                  <h4 className="text-sm font-bold text-white font-mono">NO ACTIVE CASES IN DATABASE</h4>
                  <p className="text-xs text-[#94A3B8] max-w-sm mt-1 mb-4">
                    Create a new screening case and upload identity documents to execute the multi-layer AI forensic pipeline.
                  </p>
                  {canScreen && (
                    <Link
                      href="/screening/new"
                      className="px-4 py-2 rounded bg-[#3B82F6] text-white text-xs font-mono font-bold tracking-wider hover:bg-[#2563EB] transition"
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

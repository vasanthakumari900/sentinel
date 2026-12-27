"use client";

import React, { useEffect, useState } from "react";
import AppShell from "@/components/AppShell";
import { apiRequest } from "@/lib/api";
import { formatNullableNumber, formatVerificationStatus } from "@/lib/statusDisplay";
import { AnalyticsSummary } from "@/lib/types";
import { ShieldAlert, FileText, Info, AlertTriangle, Clock, ShieldCheck } from "lucide-react";

export default function AnalyticsPage() {
  const [data, setData] = useState<AnalyticsSummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  useEffect(() => {
    async function loadStats() {
      setLoadError(null);
      try {
        const res = await apiRequest<AnalyticsSummary>("/api/v1/analytics/summary");
        setData(res ?? null);
      } catch (e) {
        console.error("Failed to load analytics", e);
        setData(null);
        setLoadError(e instanceof Error ? e.message : "Failed to load analytics summary.");
      } finally {
        setLoading(false);
      }
    }
    loadStats();
  }, []);

  const hasSummary = data !== null;
  const totalCases = hasSummary && typeof data.total_cases === "number" ? data.total_cases : null;
  const processedCases =
    hasSummary && typeof data.processed_cases === "number" ? data.processed_cases : null;
  const pendingQueueCases =
    hasSummary && typeof data.pending_cases === "number" ? data.pending_cases : null;
  const scoredCases =
    hasSummary && typeof data.scored_cases === "number" && Number.isFinite(data.scored_cases)
      ? Math.max(0, data.scored_cases)
      : null;

  const hasStatusDist =
    hasSummary && data.status_distribution !== undefined && data.status_distribution !== null;
  const completedLifecycleCases =
    processedCases ??
    (hasStatusDist && typeof data.status_distribution?.COMPLETED === "number"
      ? data.status_distribution.COMPLETED
      : null);
  const queuedPendingCases = hasSummary
    ? typeof data.queued_pending_cases === "number" && Number.isFinite(data.queued_pending_cases)
      ? Math.max(0, data.queued_pending_cases)
      : hasStatusDist && typeof data.status_distribution?.PENDING === "number"
      ? Math.max(0, data.status_distribution.PENDING)
      : null
    : null;
  const processingCases = hasSummary
    ? typeof data.processing_cases === "number" && Number.isFinite(data.processing_cases)
      ? Math.max(0, data.processing_cases)
      : hasStatusDist && typeof data.status_distribution?.PROCESSING === "number"
      ? Math.max(0, data.status_distribution.PROCESSING)
      : null
    : null;
  const failedCases = hasSummary
    ? typeof data.failed_cases === "number" && Number.isFinite(data.failed_cases)
      ? Math.max(0, data.failed_cases)
      : hasStatusDist && typeof data.status_distribution?.FAILED === "number"
      ? Math.max(0, data.status_distribution.FAILED)
      : totalCases !== null && processedCases !== null && pendingQueueCases !== null
      ? Math.max(0, totalCases - processedCases - pendingQueueCases)
      : null
    : null;
  const closedCases = hasSummary
    ? typeof data.closed_cases === "number" && Number.isFinite(data.closed_cases)
      ? Math.max(0, data.closed_cases)
      : hasStatusDist && typeof data.status_distribution?.CLOSED === "number"
      ? Math.max(0, data.status_distribution.CLOSED)
      : 0
    : 0;
  const otherStatusCases =
    hasStatusDist && typeof data.status_distribution?.OTHER === "number"
      ? Math.max(0, data.status_distribution.OTHER)
      : 0;
  const lifecycleTotal = hasStatusDist
    ? Object.values(data.status_distribution || {}).reduce(
        (acc, v) => (typeof v === "number" && Number.isFinite(v) && v > 0 ? acc + v : acc),
        0
      )
    : totalCases;

  const rawInconclusive = hasSummary
    ? data.inconclusive_cases ?? data.risk_distribution?.INCONCLUSIVE ?? 0
    : null;
  const inconclusiveCases =
    typeof rawInconclusive === "number" && Number.isFinite(rawInconclusive)
      ? Math.max(0, rawInconclusive)
      : null;
  const highRiskCases =
    hasSummary && typeof data.high_risk_cases === "number" ? data.high_risk_cases : null;
  const totalLedgerRecords =
    hasSummary && typeof data.total_ledger_records === "number" ? data.total_ledger_records : null;

  const rawAvgScore = hasSummary ? data.average_trust_score : null;
  const validAvgScore =
    typeof rawAvgScore === "number" &&
    Number.isFinite(rawAvgScore) &&
    rawAvgScore >= 0 &&
    rawAvgScore <= 100
      ? rawAvgScore
      : null;
  const avgScoreDisplay =
    !hasSummary ||
    processedCases === null ||
    processedCases === 0 ||
    scoredCases === 0 ||
    validAvgScore === null
      ? "N/A"
      : formatNullableNumber(validAvgScore, "", "N/A");

  let highRiskRateDisplay = "N/A";
  let highRiskSubtext = "Telemetry unavailable due to API error";
  if (hasSummary) {
    if (processedCases === null || processedCases === 0 || highRiskCases === null) {
      highRiskRateDisplay = "N/A";
      highRiskSubtext = "No completed screenings recorded";
    } else if (highRiskCases > processedCases) {
      highRiskRateDisplay = "N/A";
      highRiskSubtext = `Unavailable: reported ${highRiskCases} flagged exceeds ${processedCases} completed case(s)`;
    } else {
      highRiskRateDisplay = `${Math.min(100, Math.round((highRiskCases / processedCases) * 100))}%`;
      highRiskSubtext = `${highRiskCases} of ${processedCases} completed case(s) • ${inconclusiveCases ?? 0} inconclusive`;
    }
  }

  const lowRiskCount = hasSummary ? Math.max(0, data.risk_distribution?.LOW_RISK ?? 0) : 0;
  const reviewCount = hasSummary ? Math.max(0, data.risk_distribution?.REQUIRES_REVIEW ?? 0) : 0;
  const suspiciousCount = hasSummary ? Math.max(0, data.risk_distribution?.SUSPICIOUS ?? 0) : 0;
  const highRiskDistCount = hasSummary ? Math.max(0, data.risk_distribution?.HIGH_FRAUD_RISK ?? 0) : 0;
  const safeInconclusiveCount = inconclusiveCases ?? 0;

  const extraDistSum =
    hasSummary && data.risk_distribution
      ? Object.entries(data.risk_distribution).reduce((acc, [key, val]) => {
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
    lowRiskCount + reviewCount + suspiciousCount + highRiskDistCount + safeInconclusiveCount;
  const unclassifiedCompletedCount =
    hasSummary && processedCases !== null
      ? Math.max(extraDistSum, Math.max(0, processedCases - knownOutcomeSum))
      : 0;
  const completedOutcomeSum = knownOutcomeSum + unclassifiedCompletedCount;
  const staleRiskLeakCount =
    hasSummary && processedCases !== null ? Math.max(0, completedOutcomeSum - processedCases) : 0;

  const outcomeCategories = [
    {
      key: "LOW_RISK",
      label: "LOW INDICATIVE RISK",
      note: "Local consistency without issuer provenance proof",
      count: lowRiskCount,
      barColor: "bg-[#3B82F6]",
    },
    {
      key: "REQUIRES_REVIEW",
      label: "REQUIRES REVIEW",
      note: "Manual inspection or missing independent evidence",
      count: reviewCount,
      barColor: "bg-[#F59E0B]",
    },
    {
      key: "SUSPICIOUS",
      label: "SUSPICIOUS",
      note: "Contradiction or elevated anomaly cap applied",
      count: suspiciousCount,
      barColor: "bg-[#F97316]",
    },
    {
      key: "HIGH_FRAUD_RISK",
      label: "HIGH FRAUD RISK",
      note: "Confirmed multiple contradictions or severe markers",
      count: highRiskDistCount,
      barColor: "bg-[#EF4444]",
    },
    {
      key: "INCONCLUSIVE",
      label: "INCONCLUSIVE",
      note: "Insufficient or unreadable baseline evidence",
      count: safeInconclusiveCount,
      barColor: "bg-[#06B6D4]",
    },
    ...(unclassifiedCompletedCount > 0
      ? [
          {
            key: "OTHER_UNCLASSIFIED",
            label: "OTHER / UNCLASSIFIED",
            note: "Completed screening(s) with unrecognized or legacy classification",
            count: unclassifiedCompletedCount,
            barColor: "bg-[#64748B]",
          },
        ]
      : []),
  ];

  const completedHeaderLabel = loading
    ? "..."
    : !hasSummary
    ? "N/A"
    : staleRiskLeakCount > 0
    ? `${completedOutcomeSum} categorized (${processedCases ?? 0} completed)`
    : `${completedOutcomeSum} completed`;

  const queueTotalCount = hasSummary
    ? Math.max(0, data.risk_distribution?.PENDING ?? pendingQueueCases ?? 0)
    : 0;

  return (
    <AppShell>
      <div className="max-w-6xl mx-auto space-y-6">
        <div className="border-b border-[#24354F] pb-4">
          <div className="text-[11px] font-mono text-[#94A3B8] tracking-widest uppercase">
            STATISTICAL INTELLIGENCE
          </div>
          <h1 className="text-2xl font-black text-white tracking-wide">
            Screening Outcomes &amp; Evidence Analytics
          </h1>
          <p className="text-xs text-[#94A3B8] mt-1">
            Telemetry computed strictly from recorded backend cases. Numeric scores are non-probabilistic technical assessment indices.
          </p>
        </div>

        <div className="p-3.5 rounded-lg bg-[#172438] border border-[#24354F] flex items-start space-x-3 text-xs font-mono text-[#94A3B8]">
          <Info className="w-4 h-4 text-[#94A3B8] shrink-0 mt-0.5" />
          <span>
            Technical Trust Scores do not represent calibrated fraud or authenticity probabilities, and LOW INDICATIVE RISK outcomes never establish issuer-verified identity authenticity on their own.
          </span>
        </div>

        {loadError && (
          <div className="p-4 rounded-xl bg-[#EF4444]/15 border border-[#EF4444]/40 flex items-center space-x-3 text-xs font-mono text-red-200">
            <AlertTriangle className="w-4 h-4 text-[#EF4444] shrink-0" />
            <span>Unable to load analytics summary: {loadError}</span>
          </div>
        )}

        <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
          <div className="p-5 rounded-xl bg-[#172438] border border-[#24354F]">
            <div className="text-xs font-mono text-[#94A3B8]">MEAN TECHNICAL TRUST SCORE</div>
            <div className="text-3xl font-black font-mono text-white mt-2">
              {loading ? "..." : avgScoreDisplay}{" "}
              {!loading && avgScoreDisplay !== "N/A" && (
                <span className="text-sm font-normal text-[#94A3B8]">/ 100</span>
              )}
            </div>
            <div className="text-[11px] text-[#94A3B8] font-mono mt-1">
              {loading
                ? "Loading telemetry..."
                : !hasSummary
                ? "Telemetry unavailable due to API error"
                : processedCases === null || processedCases === 0
                ? "Unavailable until at least one screening completes"
                : scoredCases === 0 || validAvgScore === null
                ? "No scored completed screenings available"
                : scoredCases !== null
                ? `Mean across ${scoredCases} scored of ${processedCases} completed screening(s) • Non-probabilistic`
                : `Mean across ${processedCases} completed screening(s) • Non-probabilistic`}
            </div>
          </div>

          <div className="p-5 rounded-xl bg-[#172438] border border-[#24354F]">
            <div className="text-xs font-mono text-[#94A3B8]">HIGH FRAUD RISK SHARE</div>
            <div className="text-3xl font-black font-mono text-white mt-2">
              {loading ? "..." : highRiskRateDisplay}
            </div>
            <div className="text-[11px] text-[#94A3B8] font-mono mt-1">
              {loading ? "Loading telemetry..." : highRiskSubtext}
            </div>
          </div>

          <div className="p-5 rounded-xl bg-[#172438] border border-[#24354F]">
            <div className="text-xs font-mono text-[#94A3B8]">INTERNAL INTEGRITY LEDGER</div>
            <div className="text-3xl font-black font-mono text-white mt-2">
              {loading ? "..." : formatNullableNumber(totalLedgerRecords)}
            </div>
            <div className="text-[11px] text-[#94A3B8] font-mono mt-1">
              {loading
                ? "Loading ledger count..."
                : hasSummary
                ? `Hash-chained case integrity records across ${formatNullableNumber(totalCases)} total case(s)`
                : "Integrity ledger telemetry unavailable"}
            </div>
          </div>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
          <div className="p-6 rounded-xl bg-[#172438] border border-[#24354F] space-y-4">
            <div className="flex items-center justify-between gap-2">
              <h3 className="text-sm font-bold font-mono text-white flex items-center space-x-2">
                <ShieldAlert className="w-4 h-4 text-[#CBD5E1]" />
                <span>COMPLETED OUTCOME CLASSIFICATION</span>
              </h3>
              <span className="text-[10px] font-mono text-[#94A3B8] text-right">
                {completedHeaderLabel}
              </span>
            </div>

            {loading ? (
              <div className="py-8 text-center text-xs font-mono text-[#94A3B8]">
                Loading outcome classifications...
              </div>
            ) : !hasSummary ? (
              <div className="py-8 px-4 rounded bg-[#EF4444]/15 border border-[#EF4444]/40 text-center text-xs font-mono text-red-200/80">
                Completed outcome distribution unavailable because the analytics summary API request failed.
              </div>
            ) : completedOutcomeSum > 0 ? (
              <div className="space-y-3 pt-1">
                <div className="text-[11px] font-mono text-[#94A3B8]">
                  {staleRiskLeakCount > 0
                    ? `Proportions reconciled across ${completedOutcomeSum} risk-classified case(s) (${processedCases ?? 0} completed + ${staleRiskLeakCount} non-completed with retained prior risk label). INCONCLUSIVE remains separate from PENDING.`
                    : "Proportions reconciled over completed screenings only; INCONCLUSIVE is reported independently from PENDING cases."}
                </div>
                {outcomeCategories.map((item) => {
                  const pct =
                    completedOutcomeSum > 0
                      ? Math.min(100, Math.round((item.count / completedOutcomeSum) * 100))
                      : 0;
                  return (
                    <div key={item.key} className="space-y-1">
                      <div className="flex justify-between text-xs font-mono">
                        <span className="text-[#CBD5E1]">{item.label}</span>
                        <span className="text-white font-bold">
                          {item.count} ({pct}%)
                        </span>
                      </div>
                      <div className="w-full h-2.5 bg-[#0F1A2C] border border-[#24354F] rounded-full overflow-hidden">
                        <div className={`h-full ${item.barColor}`} style={{ width: `${pct}%` }} />
                      </div>
                      <div className="text-[10px] font-mono text-[#94A3B8]">{item.note}</div>
                    </div>
                  );
                })}
                <div className="flex justify-between text-[11px] font-mono text-[#94A3B8] pt-2 border-t border-[#24354F]">
                  <span>DISPLAYED CLASSIFICATION TOTAL</span>
                  <span className="text-white font-bold">{completedOutcomeSum}</span>
                </div>
                {staleRiskLeakCount > 0 && (
                  <div className="p-2.5 rounded bg-[#F59E0B]/15 border border-[#F59E0B]/40 text-[10px] font-mono text-[#FCD34D]">
                    Notice: {staleRiskLeakCount} non-completed case(s) retain a prior risk label in `/api/v1/analytics/summary` without per-category attribution and also appear in Workflow Lifecycle totals.
                  </div>
                )}
              </div>
            ) : (
              <div className="py-8 text-center text-xs font-mono text-[#94A3B8]">
                {(totalCases ?? 0) > 0
                  ? "No completed screening outcomes recorded yet; cases are still awaiting completion."
                  : "No database records available yet."}
              </div>
            )}
          </div>

          <div className="p-6 rounded-xl bg-[#172438] border border-[#24354F] space-y-4">
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-bold font-mono text-white flex items-center space-x-2">
                <Clock className="w-4 h-4 text-[#CBD5E1]" />
                <span>WORKFLOW QUEUE &amp; LIFECYCLE TOTALS</span>
              </h3>
              <span className="text-[10px] font-mono text-[#94A3B8]">
                {loading ? "..." : formatNullableNumber(lifecycleTotal, " total", "N/A")}
              </span>
            </div>

            {loading ? (
              <div className="py-8 text-center text-xs font-mono text-[#94A3B8]">
                Loading workflow lifecycle totals...
              </div>
            ) : !hasSummary ? (
              <div className="py-8 px-4 rounded bg-[#EF4444]/15 border border-[#EF4444]/40 text-center text-xs font-mono text-red-200/80">
                Workflow queue telemetry unavailable because the analytics summary API request failed.
              </div>
            ) : (lifecycleTotal ?? 0) > 0 ? (
              <div className="space-y-3 pt-1">
                {(queuedPendingCases !== null && processingCases !== null
                  ? [
                      {
                        label: "COMPLETED (INCLUDES INCONCLUSIVE)",
                        count: completedLifecycleCases ?? 0,
                        barColor: "bg-[#10B981]",
                        note: `${inconclusiveCases ?? 0} completed outcome(s) marked INCONCLUSIVE`,
                      },
                      {
                        label: "PENDING",
                        count: queuedPendingCases,
                        barColor: "bg-[#64748B]",
                        note: "Queued cases awaiting worker pickup",
                      },
                      {
                        label: "PROCESSING",
                        count: processingCases,
                        barColor: "bg-[#3B82F6]",
                        note: "Active cases currently executing in pipeline",
                      },
                      {
                        label: "FAILED",
                        count: failedCases ?? 0,
                        barColor: "bg-[#EF4444]",
                        note: "Terminated pipeline errors (excluded from completed risk counts)",
                      },
                      ...(closedCases > 0
                        ? [
                            {
                              label: "CLOSED (EVIDENCE RETAINED)",
                              count: closedCases,
                              barColor: "bg-[#334B6E]",
                              note: "Closed cases excluded from active completed risk counts; evidence retained",
                            },
                          ]
                        : []),
                      ...(otherStatusCases > 0
                        ? [
                            {
                              label: "OTHER STATUS",
                              count: otherStatusCases,
                              barColor: "bg-[#94A3B8]",
                              note: "Other unrecognized lifecycle state",
                            },
                          ]
                        : []),
                    ]
                  : [
                      {
                        label: "COMPLETED (INCLUDES INCONCLUSIVE)",
                        count: completedLifecycleCases ?? 0,
                        barColor: "bg-[#10B981]",
                        note: `${inconclusiveCases ?? 0} completed outcome(s) marked INCONCLUSIVE`,
                      },
                      {
                        label: "PENDING / PROCESSING QUEUE",
                        count: queueTotalCount,
                        barColor: "bg-[#3B82F6]",
                        note: "Legacy summary payload aggregates PENDING and PROCESSING together",
                      },
                      ...(failedCases !== null && failedCases > 0
                        ? [
                            {
                              label: "FAILED / OTHER NON-COMPLETED",
                              count: failedCases,
                              barColor: "bg-[#EF4444]",
                              note: "Cases in total count neither completed nor in active queue",
                            },
                          ]
                        : []),
                    ]
                ).map((item, idx) => {
                  const denom = lifecycleTotal ?? 0;
                  const pct =
                    denom > 0 ? Math.min(100, Math.round((item.count / denom) * 100)) : 0;
                  return (
                    <div key={idx} className="space-y-1">
                      <div className="flex justify-between text-xs font-mono">
                        <span className="text-[#CBD5E1]">{item.label}</span>
                        <span className="text-white font-bold">
                          {item.count} ({pct}%)
                        </span>
                      </div>
                      <div className="w-full h-2.5 bg-[#0F1A2C] border border-[#24354F] rounded-full overflow-hidden">
                        <div className={`h-full ${item.barColor}`} style={{ width: `${pct}%` }} />
                      </div>
                      <div className="text-[10px] font-mono text-[#94A3B8]">{item.note}</div>
                    </div>
                  );
                })}
                <div className="flex justify-between text-[11px] font-mono text-[#94A3B8] pt-2 border-t border-[#24354F]">
                  <span>DISPLAYED LIFECYCLE TOTAL</span>
                  <span className="text-white font-bold">{lifecycleTotal ?? 0}</span>
                </div>
              </div>
            ) : (
              <div className="py-8 text-center text-xs font-mono text-[#94A3B8]">
                No case lifecycle records available yet.
              </div>
            )}
          </div>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
          <div className="p-6 rounded-xl bg-[#172438] border border-[#24354F] space-y-4">
            <h3 className="text-sm font-bold font-mono text-white flex items-center space-x-2">
              <ShieldCheck className="w-4 h-4 text-[#CBD5E1]" />
              <span>PHASE B DECISION &amp; ADJUDICATION SUMMARY</span>
            </h3>
            {hasSummary && data.decision_distribution ? (
              <div className="space-y-3 text-xs font-mono">
                {(["PASS", "REVIEW", "FAIL", "LEGACY"] as const).map((dk) => {
                  const count = data.decision_distribution?.[dk] ?? 0;
                  const total = Object.values(data.decision_distribution || {}).reduce<number>(
                    (acc, v) => acc + (typeof v === "number" ? v : 0),
                    0
                  );
                  const pct = total > 0 ? Math.min(100, Math.round((count / total) * 100)) : 0;
                  const barCol =
                    dk === "PASS"
                      ? "bg-[#10B981]"
                      : dk === "REVIEW"
                      ? "bg-[#F59E0B]"
                      : dk === "FAIL"
                      ? "bg-[#EF4444]"
                      : "bg-[#64748B]";
                  return (
                    <div key={dk} className="space-y-1">
                      <div className="flex justify-between">
                        <span className="text-[#CBD5E1]">{dk}</span>
                        <span className="text-white font-bold">
                          {count} ({pct}%)
                        </span>
                      </div>
                      <div className="w-full h-2.5 bg-[#0F1A2C] border border-[#24354F] rounded-full overflow-hidden">
                        <div className={`h-full ${barCol}`} style={{ width: `${pct}%` }} />
                      </div>
                    </div>
                  );
                })}
                <div className="pt-2 border-t border-[#24354F] flex flex-wrap justify-between gap-2 text-[11px] text-[#94A3B8]">
                  <span>PENDING DUAL-CONTROL ADJUDICATIONS: <strong className="text-white">{data.pending_adjudications ?? 0}</strong></span>
                  <span>LEGACY W/O PHASE B: <strong className="text-white">{data.legacy_cases_without_decision ?? 0}</strong></span>
                </div>
              </div>
            ) : (
              <div className="py-6 text-center text-xs font-mono text-[#94A3B8]">
                No Phase B decision distribution data available.
              </div>
            )}
          </div>

          <div className="p-6 rounded-xl bg-[#172438] border border-[#24354F] space-y-4">
            <h3 className="text-sm font-bold font-mono text-white flex items-center space-x-2">
              <FileText className="w-4 h-4 text-[#CBD5E1]" />
              <span>DOCUMENT CLASSIFICATION VOLUMES</span>
            </h3>

            {loading ? (
              <div className="py-8 text-center text-xs font-mono text-[#94A3B8]">
                Loading document volumes...
              </div>
            ) : !hasSummary ? (
              <div className="py-8 px-4 rounded bg-[#EF4444]/15 border border-[#EF4444]/40 text-center text-xs font-mono text-red-200/80">
                Document classification telemetry unavailable because the analytics summary API request failed.
              </div>
            ) : data.document_type_distribution && Object.keys(data.document_type_distribution).length > 0 ? (
              <div className="space-y-3 pt-2">
                {Object.entries(data.document_type_distribution).map(([type, count], idx) => {
                  const totalDocs = data.total_documents > 0 ? data.total_documents : 0;
                  const pct =
                    totalDocs > 0 ? Math.min(100, Math.round((count / totalDocs) * 100)) : 0;
                  return (
                    <div key={idx} className="space-y-1">
                      <div className="flex justify-between text-xs font-mono">
                        <span className="text-[#94A3B8]">{formatVerificationStatus(type)}</span>
                        <span className="text-white font-bold">
                          {count} ({pct}%)
                        </span>
                      </div>
                      <div className="w-full h-2.5 bg-[#0F1A2C] border border-[#24354F] rounded-full overflow-hidden">
                        <div className="h-full bg-[#06B6D4]" style={{ width: `${pct}%` }} />
                      </div>
                    </div>
                  );
                })}
              </div>
            ) : (
              <div className="py-8 text-center text-xs font-mono text-[#94A3B8]">
                No document classification data available yet.
              </div>
            )}
          </div>
        </div>

        {/* Phase C Evidence-Based Trust Score, Coverage, Completeness & Category Availability */}
        <div className="p-6 rounded-xl bg-[#172438] border border-[#24354F] space-y-5 font-mono">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#24354F] pb-3">
            <h3 className="text-sm font-bold text-white">
              PHASE C — TRUST SCORE, COVERAGE &amp; CATEGORY AVAILABILITY
            </h3>
            <span className="text-[11px] text-[#94A3B8]">
              ASSESSED: <strong className="text-white">{hasSummary ? data.phase_c_assessed_cases ?? 0 : "N/A"}</strong>{" "}
              • LEGACY W/O PHASE C:{" "}
              <strong className="text-white">
                {hasSummary ? data.legacy_cases_without_trust_assessment ?? 0 : "N/A"}
              </strong>
            </span>
          </div>

          {hasSummary && (data.phase_c_assessed_cases ?? 0) > 0 ? (
            <div className="space-y-5">
              <div className="grid grid-cols-1 md:grid-cols-3 gap-4 text-xs">
                {[
                  { title: "TRUST SCORE BANDS", dist: data.trust_score_distribution, color: "bg-[#06B6D4]" },
                  { title: "VERIFICATION COVERAGE", dist: data.evidence_coverage_distribution, color: "bg-[#10B981]" },
                  { title: "EVIDENCE COMPLETENESS", dist: data.evidence_completeness_distribution, color: "bg-[#3B82F6]" },
                ].map((group) => {
                  const entries = Object.entries(group.dist || {});
                  const total = entries.reduce((acc, [, v]) => acc + (v || 0), 0);
                  return (
                    <div key={group.title} className="p-4 rounded-lg bg-[#111C2E] border border-[#24354F] space-y-2">
                      <div className="text-[11px] font-bold text-[#CBD5E1]">{group.title}</div>
                      {entries.map(([bucket, val]) => {
                        const pct = total > 0 ? Math.min(100, Math.round((val / total) * 100)) : 0;
                        return (
                          <div key={bucket} className="space-y-0.5">
                            <div className="flex justify-between text-[10px]">
                              <span className="text-[#94A3B8]">{bucket}</span>
                              <span className="text-white">
                                {val} ({pct}%)
                              </span>
                            </div>
                            <div className="w-full h-1.5 bg-[#0B1220] rounded-full overflow-hidden">
                              <div className={`h-full ${group.color}`} style={{ width: `${pct}%` }} />
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  );
                })}
              </div>

              {data.category_availability && (
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-[11px]">
                    <thead className="text-[10px] text-[#94A3B8] border-b border-[#24354F]">
                      <tr>
                        <th className="py-2 pr-3">CATEGORY</th>
                        <th className="py-2 pr-3">VERIFIED</th>
                        <th className="py-2 pr-3">FAILED</th>
                        <th className="py-2 pr-3">INCONCLUSIVE</th>
                        <th className="py-2 pr-3">NOT AVAILABLE</th>
                        <th className="py-2">NOT APPLICABLE</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[#24354F]/60 text-[#CBD5E1]">
                      {Object.entries(data.category_availability).map(([cat, counts]) => (
                        <tr key={cat}>
                          <td className="py-2 pr-3 font-semibold text-white">{cat}</td>
                          <td className="py-2 pr-3 text-[#34D399]">{counts.VERIFIED ?? 0}</td>
                          <td className="py-2 pr-3 text-[#F87171]">{counts.FAILED ?? 0}</td>
                          <td className="py-2 pr-3 text-[#FBBF24]">{counts.INCONCLUSIVE ?? 0}</td>
                          <td className="py-2 pr-3 text-[#94A3B8]">{counts.NOT_AVAILABLE ?? 0}</td>
                          <td className="py-2 text-[#64748B]">{counts.NOT_APPLICABLE ?? 0}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          ) : (
            <div className="py-6 text-center text-xs text-[#94A3B8]">
              No Phase C trust assessments recorded yet. Screen a case to populate evidence distributions.
            </div>
          )}
        </div>
      </div>
    </AppShell>
  );
}

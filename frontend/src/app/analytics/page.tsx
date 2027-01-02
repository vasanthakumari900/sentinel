"use client";

import React, { useEffect, useMemo, useState } from "react";
import AppShell from "@/components/AppShell";
import { useFacilityWorld } from "@/components/world/FacilityWorldContext";
import { SpatialWorkspaceLayout } from "@/components/world/SpatialWorkspaceLayout";
import { apiRequest } from "@/lib/api";
import { formatNullableNumber, formatVerificationStatus } from "@/lib/statusDisplay";
import { AnalyticsSummary, ScreeningCaseItem } from "@/lib/types";
import { ShieldAlert, FileText, Clock, ShieldCheck } from "lucide-react";
import { KpiGridSkeleton } from "@/components/ui/Skeleton";
import { Alert } from "@/components/ui/Alert";

export default function AnalyticsPage() {
  const [data, setData] = useState<AnalyticsSummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [selectedBucket, setSelectedBucket] = useState<string | null>(null);
  const [timelinePoints, setTimelinePoints] = useState<Array<{ date: string; count: number }>>([]);
  const [timelineError, setTimelineError] = useState<string | null>(null);
  const { setRoomSlice, registerSelectHandler } = useFacilityWorld();

  useEffect(() => {
    const controller = new AbortController();
    async function loadStats() {
      setLoadError(null);
      setTimelineError(null);
      try {
        const [res, casesRes] = await Promise.all([
          apiRequest<AnalyticsSummary>("/api/v1/analytics/summary", {
            cacheTtlMs: 5000,
            signal: controller.signal,
          }),
          apiRequest<ScreeningCaseItem[]>("/api/v1/cases?limit=100", {
            cacheTtlMs: 3000,
            signal: controller.signal,
          }).catch((casesErr: unknown) => {
            if (!(casesErr instanceof DOMException && casesErr.name === "AbortError")) {
              setTimelineError(
                casesErr instanceof Error ? casesErr.message : "Unable to load screening activity timeline."
              );
            }
            return [];
          }),
        ]);
        if (controller.signal.aborted) return;
        setData(res ?? null);
        if (Array.isArray(casesRes) && casesRes.length > 0) {
          const buckets = new Map<string, number>();
          for (const c of casesRes) {
            if (!c.created_at) continue;
            const day = String(c.created_at).slice(0, 10);
            if (/^\d{4}-\d{2}-\d{2}$/.test(day)) {
              buckets.set(day, (buckets.get(day) ?? 0) + 1);
            }
          }
          const ordered = Array.from(buckets.entries())
            .sort((a, b) => a[0].localeCompare(b[0]))
            .slice(-14)
            .map(([date, count]) => ({ date, count }));
          setTimelinePoints(ordered);
        } else {
          setTimelinePoints([]);
        }
      } catch (e) {
        if (e instanceof DOMException && e.name === "AbortError") return;
        console.error("Failed to load analytics", e);
        setData(null);
        setTimelinePoints([]);
        setLoadError(e instanceof Error ? e.message : "Failed to load analytics summary.");
      } finally {
        if (!controller.signal.aborted) setLoading(false);
      }
    }
    loadStats();
    return () => controller.abort();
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
      strokeColor: "#3B82F6",
    },
    {
      key: "REQUIRES_REVIEW",
      label: "REQUIRES REVIEW",
      note: "Manual inspection or missing independent evidence",
      count: reviewCount,
      barColor: "bg-[#FBBF24]",
      strokeColor: "#FBBF24",
    },
    {
      key: "SUSPICIOUS",
      label: "SUSPICIOUS",
      note: "Contradiction or elevated anomaly cap applied",
      count: suspiciousCount,
      barColor: "bg-[#FB923C]",
      strokeColor: "#FB923C",
    },
    {
      key: "HIGH_FRAUD_RISK",
      label: "HIGH FRAUD RISK",
      note: "Confirmed multiple contradictions or severe markers",
      count: highRiskDistCount,
      barColor: "bg-[#F87171]",
      strokeColor: "#F87171",
    },
    {
      key: "INCONCLUSIVE",
      label: "INCONCLUSIVE",
      note: "Insufficient or unreadable baseline evidence",
      count: safeInconclusiveCount,
      barColor: "bg-[#55D6C2]",
      strokeColor: "#55D6C2",
    },
    ...(unclassifiedCompletedCount > 0
      ? [
          {
            key: "OTHER_UNCLASSIFIED",
            label: "OTHER / UNCLASSIFIED",
            note: "Completed screening(s) with unrecognized or legacy classification",
            count: unclassifiedCompletedCount,
            barColor: "bg-[#718096]",
            strokeColor: "#718096",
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

  const outcome3DData = useMemo(
    () => [
      { key: "LOW_RISK", label: "Low Risk", count: lowRiskCount, colorHex: "#3B82F6", colorNum: 0x3b82f6 },
      { key: "REQUIRES_REVIEW", label: "Review", count: reviewCount, colorHex: "#FBBF24", colorNum: 0xfbbf24 },
      { key: "SUSPICIOUS", label: "Suspicious", count: suspiciousCount, colorHex: "#FB923C", colorNum: 0xfb923c },
      { key: "HIGH_FRAUD_RISK", label: "High Risk", count: highRiskDistCount, colorHex: "#F87171", colorNum: 0xf87171 },
      { key: "INCONCLUSIVE", label: "Inconclusive", count: safeInconclusiveCount, colorHex: "#55D6C2", colorNum: 0x55d6c2 },
    ],
    [lowRiskCount, reviewCount, suspiciousCount, highRiskDistCount, safeInconclusiveCount]
  );

  useEffect(() => {
    setRoomSlice("analytics", {
      towers: outcome3DData,
      lifecycle: [
        { label: "Completed", count: completedLifecycleCases ?? 0, colorNum: 0x22c55e },
        { label: "Pending", count: queuedPendingCases ?? 0, colorNum: 0x94a3b8 },
        { label: "Processing", count: processingCases ?? 0, colorNum: 0x22d3ee },
        { label: "Failed", count: failedCases ?? 0, colorNum: 0xf87171 },
      ],
      timelinePoints,
      totalCompleted: completedOutcomeSum,
      meanScoreLabel: avgScoreDisplay,
    });
  }, [setRoomSlice, outcome3DData, completedLifecycleCases, queuedPendingCases, processingCases, failedCases, timelinePoints, completedOutcomeSum, avgScoreDisplay]);

  useEffect(() => {
    registerSelectHandler((k) => {
      if (outcome3DData.some((d) => d.key === k)) {
        setSelectedBucket(k);
      }
    });
    return () => registerSelectHandler(null);
  }, [registerSelectHandler, outcome3DData]);

  return (
    <AppShell>
      <SpatialWorkspaceLayout
        room="analytics"
        hint="Click any proportional 3D data tower in the Observatory to inspect counts"
      >
        <div className="space-y-4">
        <div className="space-y-1">
          <div className="text-[10px] font-mono uppercase tracking-[0.16em] text-[#FBBF24]">
            Assurance Intelligence
          </div>
          <h1 className="font-display text-lg font-bold text-text-primary tracking-tight">
            Outcomes &amp; Evidence Analytics
          </h1>
          <p className="text-[11px] text-text-muted">
            Live telemetry from recorded backend cases (non-probabilistic indices).
          </p>
        </div>

        {!loading && hasSummary && completedOutcomeSum > 0 && (
          <div className="p-3 rounded-xl bg-[#07111F]/80 border border-[#FBBF24]/25 space-y-2">
            <div className="text-[10px] font-mono uppercase tracking-wider text-[#FBBF24]">
              3D Observatory Legend ({completedOutcomeSum} completed)
            </div>
            <div className="flex flex-wrap gap-1.5 text-[10px] font-mono">
              {outcome3DData.map((d) => (
                <button
                  key={d.key}
                  type="button"
                  onClick={() => setSelectedBucket(d.key)}
                  className={`inline-flex items-center gap-1.5 px-2 py-1 rounded border transition-colors ${
                    selectedBucket === d.key
                      ? "bg-[#0C1D33] border-[#FBBF24]/60 text-white"
                      : "bg-[#040812]/70 border-[#1B2D45] text-[#CBD5E1]"
                  }`}
                >
                  <span className="w-2 h-2 rounded-sm" style={{ backgroundColor: d.colorHex }} aria-hidden="true" />
                  <span>{d.label}: {d.count}</span>
                </button>
              ))}
            </div>
          </div>
        )}

        {!loading && timelineError && (
          <Alert variant="warning" title="Timeline partially unavailable">
            {timelineError}
          </Alert>
        )}

        {!loading && timelinePoints.length > 0 && (
          <div className="p-3 rounded-xl bg-[#07111F]/80 border border-[#22D3EE]/25 space-y-2">
            <div className="text-[10px] font-mono uppercase tracking-wider text-[#22D3EE]">
              Screening Activity Over Time (Live /api/v1/cases)
            </div>
            <div className="grid grid-cols-2 gap-1.5 text-[10px] font-mono">
              {timelinePoints.slice(-8).map((pt) => (
                <div key={pt.date} className="flex items-center justify-between px-2 py-1 rounded bg-[#040812]/80 border border-[#1B2D45]">
                  <span className="text-[#9AA9BA]">{pt.date}</span>
                  <span className="text-[#F5F7FA] font-bold">{pt.count}</span>
                </div>
              ))}
            </div>
          </div>
        )}

        <Alert variant="info">
          Technical Trust Scores do not represent calibrated fraud or authenticity probabilities, and LOW INDICATIVE RISK outcomes never establish issuer-verified identity authenticity on their own.
        </Alert>

        {loadError && (
          <Alert variant="error" title="Unable to load analytics summary">
            {loadError}
          </Alert>
        )}

        {loading ? (
          <KpiGridSkeleton count={3} />
        ) : (
        <div className="grid grid-cols-1 gap-3">
          <div className="p-5 rounded-xl bg-card border border-border-subtle">
            <div className="text-xs font-medium text-text-muted">Mean Technical Trust Score</div>
            <div className="text-3xl font-bold font-mono tabular-nums text-text-primary mt-2">
              {avgScoreDisplay}{" "}
              {avgScoreDisplay !== "N/A" && (
                <span className="text-sm font-normal text-text-muted">/ 100</span>
              )}
            </div>
            <div className="text-xs text-text-muted mt-1.5">
              {!hasSummary
                ? "Telemetry unavailable due to API error"
                : processedCases === null || processedCases === 0
                ? "Unavailable until at least one screening completes"
                : scoredCases === 0 || validAvgScore === null
                ? "No scored completed screenings available"
                : scoredCases !== null
                ? `Mean across ${scoredCases} scored of ${processedCases} completed screening(s)`
                : `Mean across ${processedCases} completed screening(s)`}
            </div>
          </div>

          <div className="p-5 rounded-xl bg-card border border-border-subtle">
            <div className="text-xs font-medium text-text-muted">High Fraud Risk Share</div>
            <div className="text-3xl font-bold font-mono tabular-nums text-text-primary mt-2">
              {highRiskRateDisplay}
            </div>
            <div className="text-xs text-text-muted mt-1.5">{highRiskSubtext}</div>
          </div>

          <div className="p-5 rounded-xl bg-card border border-border-subtle">
            <div className="text-xs font-medium text-text-muted">Internal Integrity Ledger</div>
            <div className="text-3xl font-bold font-mono tabular-nums text-text-primary mt-2">
              {formatNullableNumber(totalLedgerRecords)}
            </div>
            <div className="text-xs text-text-muted mt-1.5 tabular-nums">
              {hasSummary
                ? `Hash-chained records across ${formatNullableNumber(totalCases)} total case(s)`
                : "Integrity ledger telemetry unavailable"}
            </div>
          </div>
        </div>
        )}

        <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
          <div className="p-6 rounded-xl bg-[#0C1828] border border-[#1B2D45] space-y-4">
            <div className="flex items-center justify-between gap-2">
              <h3 className="text-sm font-bold font-mono text-white flex items-center space-x-2">
                <ShieldAlert className="w-4 h-4 text-[#CBD5E1]" />
                <span>COMPLETED OUTCOME CLASSIFICATION</span>
              </h3>
              <span className="text-[10px] font-mono text-[#9AA9BA] text-right">
                {completedHeaderLabel}
              </span>
            </div>

            {loading ? (
              <div className="py-8 text-center text-xs font-mono text-[#9AA9BA]">
                Loading outcome classifications...
              </div>
            ) : !hasSummary ? (
              <div className="py-8 px-4 rounded bg-[#F87171]/15 border border-[#F87171]/40 text-center text-xs font-mono text-red-200/80">
                Completed outcome distribution unavailable because the analytics summary API request failed.
              </div>
            ) : completedOutcomeSum > 0 ? (
              <div className="space-y-4 pt-1">
                <div className="flex flex-col sm:flex-row items-center gap-4 p-3.5 rounded-lg bg-[#07111F] border border-[#1B2D45]">
                  {(() => {
                    const radius = 38;
                    const circumference = 2 * Math.PI * radius;
                    let cumulative = 0;
                    return (
                      <svg
                        viewBox="0 0 100 100"
                        className="w-24 h-24 shrink-0"
                        role="img"
                        aria-label={`Completed screening outcome distribution across ${completedOutcomeSum} cases`}
                      >
                        <circle
                          cx="50"
                          cy="50"
                          r={radius}
                          fill="none"
                          stroke="#1B2D45"
                          strokeWidth="12"
                        />
                        {outcomeCategories
                          .filter((c) => c.count > 0)
                          .map((cat) => {
                            const frac = cat.count / completedOutcomeSum;
                            const dash = frac * circumference;
                            const offset = -cumulative * circumference;
                            cumulative += frac;
                            return (
                              <circle
                                key={cat.key}
                                cx="50"
                                cy="50"
                                r={radius}
                                fill="none"
                                stroke={cat.strokeColor}
                                strokeWidth="12"
                                strokeDasharray={`${dash} ${circumference}`}
                                strokeDashoffset={offset}
                                transform="rotate(-90 50 50)"
                              />
                            );
                          })}
                        <text
                          x="50"
                          y="48"
                          textAnchor="middle"
                          className="fill-[#F5F7FA] font-mono text-[16px] font-bold"
                        >
                          {completedOutcomeSum}
                        </text>
                        <text
                          x="50"
                          y="61"
                          textAnchor="middle"
                          className="fill-[#9AA9BA] font-mono text-[7px] uppercase"
                        >
                          CASES
                        </text>
                      </svg>
                    );
                  })()}
                  <div className="text-[11px] font-mono text-[#9AA9BA] leading-relaxed">
                    {staleRiskLeakCount > 0
                      ? `Proportions reconciled across ${completedOutcomeSum} risk-classified case(s) (${processedCases ?? 0} completed + ${staleRiskLeakCount} non-completed with retained prior risk label). INCONCLUSIVE remains separate from PENDING.`
                      : "Proportions reconciled over completed screenings only; INCONCLUSIVE is reported independently from PENDING cases."}
                  </div>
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
                      <div className="w-full h-2.5 bg-[#07111F] border border-[#1B2D45] rounded-full overflow-hidden">
                        <div className={`h-full ${item.barColor}`} style={{ width: `${pct}%` }} />
                      </div>
                      <div className="text-[10px] font-mono text-[#9AA9BA]">{item.note}</div>
                    </div>
                  );
                })}
                <div className="flex justify-between text-[11px] font-mono text-[#9AA9BA] pt-2 border-t border-[#1B2D45]">
                  <span>DISPLAYED CLASSIFICATION TOTAL</span>
                  <span className="text-white font-bold">{completedOutcomeSum}</span>
                </div>
                {staleRiskLeakCount > 0 && (
                  <div className="p-2.5 rounded bg-[#FBBF24]/15 border border-[#FBBF24]/40 text-[10px] font-mono text-[#FCD34D]">
                    Notice: {staleRiskLeakCount} non-completed case(s) retain a prior risk label in `/api/v1/analytics/summary` without per-category attribution and also appear in Workflow Lifecycle totals.
                  </div>
                )}
              </div>
            ) : (
              <div className="py-8 text-center text-xs font-mono text-[#9AA9BA]">
                {(totalCases ?? 0) > 0
                  ? "No completed screening outcomes recorded yet; cases are still awaiting completion."
                  : "No database records available yet."}
              </div>
            )}
          </div>

          <div className="p-6 rounded-xl bg-[#0C1828] border border-[#1B2D45] space-y-4">
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-bold font-mono text-white flex items-center space-x-2">
                <Clock className="w-4 h-4 text-[#CBD5E1]" />
                <span>WORKFLOW QUEUE &amp; LIFECYCLE TOTALS</span>
              </h3>
              <span className="text-[10px] font-mono text-[#9AA9BA]">
                {loading ? "..." : formatNullableNumber(lifecycleTotal, " total", "N/A")}
              </span>
            </div>

            {loading ? (
              <div className="py-8 text-center text-xs font-mono text-[#9AA9BA]">
                Loading workflow lifecycle totals...
              </div>
            ) : !hasSummary ? (
              <div className="py-8 px-4 rounded bg-[#F87171]/15 border border-[#F87171]/40 text-center text-xs font-mono text-red-200/80">
                Workflow queue telemetry unavailable because the analytics summary API request failed.
              </div>
            ) : (lifecycleTotal ?? 0) > 0 ? (
              <div className="space-y-3 pt-1">
                {(queuedPendingCases !== null && processingCases !== null
                  ? [
                      {
                        label: "COMPLETED (INCLUDES INCONCLUSIVE)",
                        count: completedLifecycleCases ?? 0,
                        barColor: "bg-[#22C55E]",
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
                        barColor: "bg-[#F87171]",
                        note: "Terminated pipeline errors (excluded from completed risk counts)",
                      },
                      ...(closedCases > 0
                        ? [
                            {
                              label: "CLOSED (EVIDENCE RETAINED)",
                              count: closedCases,
                              barColor: "bg-[#263B56]",
                              note: "Closed cases excluded from active completed risk counts; evidence retained",
                            },
                          ]
                        : []),
                      ...(otherStatusCases > 0
                        ? [
                            {
                              label: "OTHER STATUS",
                              count: otherStatusCases,
                              barColor: "bg-[#9AA9BA]",
                              note: "Other unrecognized lifecycle state",
                            },
                          ]
                        : []),
                    ]
                  : [
                      {
                        label: "COMPLETED (INCLUDES INCONCLUSIVE)",
                        count: completedLifecycleCases ?? 0,
                        barColor: "bg-[#22C55E]",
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
                              barColor: "bg-[#F87171]",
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
                      <div className="w-full h-2.5 bg-[#07111F] border border-[#1B2D45] rounded-full overflow-hidden">
                        <div className={`h-full ${item.barColor}`} style={{ width: `${pct}%` }} />
                      </div>
                      <div className="text-[10px] font-mono text-[#9AA9BA]">{item.note}</div>
                    </div>
                  );
                })}
                <div className="flex justify-between text-[11px] font-mono text-[#9AA9BA] pt-2 border-t border-[#1B2D45]">
                  <span>DISPLAYED LIFECYCLE TOTAL</span>
                  <span className="text-white font-bold">{lifecycleTotal ?? 0}</span>
                </div>
              </div>
            ) : (
              <div className="py-8 text-center text-xs font-mono text-[#9AA9BA]">
                No case lifecycle records available yet.
              </div>
            )}
          </div>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
          <div className="p-6 rounded-xl bg-[#0C1828] border border-[#1B2D45] space-y-4">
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
                      ? "bg-[#22C55E]"
                      : dk === "REVIEW"
                      ? "bg-[#FBBF24]"
                      : dk === "FAIL"
                      ? "bg-[#F87171]"
                      : "bg-[#64748B]";
                  return (
                    <div key={dk} className="space-y-1">
                      <div className="flex justify-between">
                        <span className="text-[#CBD5E1]">{dk}</span>
                        <span className="text-white font-bold">
                          {count} ({pct}%)
                        </span>
                      </div>
                      <div className="w-full h-2.5 bg-[#07111F] border border-[#1B2D45] rounded-full overflow-hidden">
                        <div className={`h-full ${barCol}`} style={{ width: `${pct}%` }} />
                      </div>
                    </div>
                  );
                })}
                <div className="pt-2 border-t border-[#1B2D45] flex flex-wrap justify-between gap-2 text-[11px] text-[#9AA9BA]">
                  <span>PENDING DUAL-CONTROL ADJUDICATIONS: <strong className="text-white">{data.pending_adjudications ?? 0}</strong></span>
                  <span>LEGACY W/O PHASE B: <strong className="text-white">{data.legacy_cases_without_decision ?? 0}</strong></span>
                </div>
              </div>
            ) : (
              <div className="py-6 text-center text-xs font-mono text-[#9AA9BA]">
                No Phase B decision distribution data available.
              </div>
            )}
          </div>

          <div className="p-6 rounded-xl bg-[#0C1828] border border-[#1B2D45] space-y-4">
            <h3 className="text-sm font-bold font-mono text-white flex items-center space-x-2">
              <FileText className="w-4 h-4 text-[#CBD5E1]" />
              <span>DOCUMENT CLASSIFICATION VOLUMES</span>
            </h3>

            {loading ? (
              <div className="py-8 text-center text-xs font-mono text-[#9AA9BA]">
                Loading document volumes...
              </div>
            ) : !hasSummary ? (
              <div className="py-8 px-4 rounded bg-[#F87171]/15 border border-[#F87171]/40 text-center text-xs font-mono text-red-200/80">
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
                        <span className="text-[#9AA9BA]">{formatVerificationStatus(type)}</span>
                        <span className="text-white font-bold">
                          {count} ({pct}%)
                        </span>
                      </div>
                      <div className="w-full h-2.5 bg-[#07111F] border border-[#1B2D45] rounded-full overflow-hidden">
                        <div className="h-full bg-[#55D6C2]" style={{ width: `${pct}%` }} />
                      </div>
                    </div>
                  );
                })}
              </div>
            ) : (
              <div className="py-8 text-center text-xs font-mono text-[#9AA9BA]">
                No document classification data available yet.
              </div>
            )}
          </div>
        </div>

        {/* Phase C Evidence-Based Trust Score, Coverage, Completeness & Category Availability */}
        <div className="p-6 rounded-xl bg-[#0C1828] border border-[#1B2D45] space-y-5 font-mono">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#1B2D45] pb-3">
            <h3 className="text-sm font-bold text-white">
              PHASE C — TRUST SCORE, COVERAGE &amp; CATEGORY AVAILABILITY
            </h3>
            <span className="text-[11px] text-[#9AA9BA]">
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
                  { title: "TRUST SCORE BANDS", dist: data.trust_score_distribution, color: "bg-[#55D6C2]" },
                  { title: "VERIFICATION COVERAGE", dist: data.evidence_coverage_distribution, color: "bg-[#22C55E]" },
                  { title: "EVIDENCE COMPLETENESS", dist: data.evidence_completeness_distribution, color: "bg-[#3B82F6]" },
                ].map((group) => {
                  const entries = Object.entries(group.dist || {});
                  const total = entries.reduce((acc, [, v]) => acc + (v || 0), 0);
                  return (
                    <div key={group.title} className="p-4 rounded-lg bg-[#07111F] border border-[#1B2D45] space-y-2">
                      <div className="text-[11px] font-bold text-[#CBD5E1]">{group.title}</div>
                      {entries.map(([bucket, val]) => {
                        const pct = total > 0 ? Math.min(100, Math.round((val / total) * 100)) : 0;
                        return (
                          <div key={bucket} className="space-y-0.5">
                            <div className="flex justify-between text-[10px]">
                              <span className="text-[#9AA9BA]">{bucket}</span>
                              <span className="text-white">
                                {val} ({pct}%)
                              </span>
                            </div>
                            <div className="w-full h-1.5 bg-[#040812] rounded-full overflow-hidden">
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
                    <thead className="text-[10px] text-[#9AA9BA] border-b border-[#1B2D45]">
                      <tr>
                        <th className="py-2 pr-3">CATEGORY</th>
                        <th className="py-2 pr-3">CHECKS PASSED</th>
                        <th className="py-2 pr-3">FAILED</th>
                        <th className="py-2 pr-3">INCONCLUSIVE</th>
                        <th className="py-2 pr-3">NOT AVAILABLE</th>
                        <th className="py-2">NOT APPLICABLE</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[#1B2D45]/60 text-[#CBD5E1]">
                      {Object.entries(data.category_availability).map(([cat, counts]) => (
                        <tr key={cat}>
                          <td className="py-2 pr-3 font-semibold text-white">{cat}</td>
                          <td className="py-2 pr-3 text-[#34D399]">{counts.VERIFIED ?? 0}</td>
                          <td className="py-2 pr-3 text-[#F87171]">{counts.FAILED ?? 0}</td>
                          <td className="py-2 pr-3 text-[#FBBF24]">{counts.INCONCLUSIVE ?? 0}</td>
                          <td className="py-2 pr-3 text-[#9AA9BA]">{counts.NOT_AVAILABLE ?? 0}</td>
                          <td className="py-2 text-text-muted">{counts.NOT_APPLICABLE ?? 0}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          ) : (
            <div className="py-6 text-center text-xs text-[#9AA9BA]">
              No Phase C trust assessments recorded yet. Screen a case to populate evidence distributions.
            </div>
          )}
        </div>
        </div>
      </SpatialWorkspaceLayout>
    </AppShell>
  );
}

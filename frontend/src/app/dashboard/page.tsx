"use client";

import React, { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import AppShell from "@/components/AppShell";
import { useFacilityWorld } from "@/components/world/FacilityWorldContext";
import { SpatialWorkspaceLayout } from "@/components/world/SpatialWorkspaceLayout";
import type { CommandStationPayload } from "@/components/world/types";
import { apiRequest } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import { formatLocalDateTime } from "@/lib/clientHelpers";
import { formatFilenameSummary } from "@/lib/documentDisplay";
import {
  formatNullableNumber,
  getAssuranceDisplayMeta,
  getGaugeDisplayMeta,
  getSufficiencyStateLabel,
} from "@/lib/statusDisplay";
import { AnalyticsSummary, ScreeningCaseItem } from "@/lib/types";
import { KpiGridSkeleton, TableSkeleton } from "@/components/ui/Skeleton";
import { Alert } from "@/components/ui/Alert";
import { EmptyState } from "@/components/ui/EmptyState";
import {
  ShieldAlert,
  ShieldCheck,
  Clock,
  FileText,
  PlusCircle,
  ArrowRight,
  FolderOpen,
  Activity,
  Info,
  ChevronDown,
  ChevronUp,
  History,
  Fingerprint,
  BarChart3,
  Microscope,
  Link2,
} from "lucide-react";

export default function DashboardPage() {
  const [stats, setStats] = useState<AnalyticsSummary | null>(null);
  const [recentCases, setRecentCases] = useState<ScreeningCaseItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [showDisclosure, setShowDisclosure] = useState(false);
  const [selectedStationId, setSelectedStationId] = useState("screening");
  const [summaryError, setSummaryError] = useState<string | null>(null);
  const [casesError, setCasesError] = useState<string | null>(null);
  const [runtimeHealth, setRuntimeHealth] = useState<{
    database_dialect?: string;
    environment?: string;
    rate_limiter?: { status?: string; configured_mode?: string };
    ocr_runtime?: { pdf_native_extraction_ready?: boolean; image_ocr_ready?: boolean };
    email_otp_smtp?: { configured?: boolean; status?: string };
    advanced_verification?: { external_blockchain_anchoring?: string };
  } | null>(null);
  const { user, isInvestigator } = useAuth();
  const { setRoomSlice, registerSelectHandler } = useFacilityWorld();
  const isAdmin = user?.role === "ADMINISTRATOR";
  const canScreen = isInvestigator || user?.role === "CUSTOMER";
  const isCustomer = user?.role === "CUSTOMER";
  const roleSubtitle = isCustomer
    ? "Track your submitted screenings, trust assessments, and review status."
    : user?.role === "VERIFICATION_OFFICER"
      ? "Review pending verifications, evidence coverage, and screening outcomes."
      : user?.role === "INVESTIGATOR"
        ? "Monitor assigned investigations, high-risk flags, and recent case activity."
        : "Operational overview across screening volume, decisions, and pending governance reviews.";

  useEffect(() => {
    if (!user) {
      // Only load dashboard telemetry once an authenticated session is established.
      return;
    }
    const controller = new AbortController();
    async function loadDashboardData() {
      setSummaryError(null);
      setCasesError(null);
      const [summaryRes, casesRes] = await Promise.allSettled([
        apiRequest<AnalyticsSummary>("/api/v1/analytics/summary", {
          cacheTtlMs: 5000,
          signal: controller.signal,
        }),
        apiRequest<ScreeningCaseItem[]>("/api/v1/cases?limit=5", {
          cacheTtlMs: 3000,
          signal: controller.signal,
        }),
      ]);
      if (controller.signal.aborted) return;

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
    return () => controller.abort();
  }, [user]);

  useEffect(() => {
    if (!isAdmin) return;
    const controller = new AbortController();
    let active = true;
    apiRequest<{
      database_dialect?: string;
      environment?: string;
      rate_limiter?: { status?: string; configured_mode?: string };
      ocr_runtime?: { pdf_native_extraction_ready?: boolean; image_ocr_ready?: boolean };
      email_otp_smtp?: { configured?: boolean; status?: string };
      advanced_verification?: { external_blockchain_anchoring?: string };
    }>("/api/v1/settings/runtime-health", { cacheTtlMs: 10000, signal: controller.signal })
      .then((res) => {
        if (active) setRuntimeHealth(res ?? null);
      })
      .catch((err: unknown) => {
        if (err instanceof DOMException && err.name === "AbortError") return;
        if (active) setRuntimeHealth(null);
      });
    return () => {
      active = false;
      controller.abort();
    };
  }, [isAdmin]);

  const getStatusAndRiskBadge = (caseItem: ScreeningCaseItem) => {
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
          <span className="inline-block px-2 py-0.5 rounded border text-[10px] font-mono font-bold bg-[#07111F] text-[#55D6C2] border-[#55D6C2]/60">
            PROCESSING
          </span>
          <div className="text-[10px] font-mono text-[#9AA9BA]">Analysis in progress</div>
        </div>
      );
    }

    if (workflowStatus === "CLOSED") {
      return (
        <div className="space-y-1">
          <span className="inline-block px-2 py-0.5 rounded border text-[10px] font-mono font-bold bg-[#07111F] text-[#E2E8F0] border-[#263B56]">
            CLOSED
          </span>
          <div className="text-[10px] font-mono text-[#9AA9BA]">Evidence retained</div>
        </div>
      );
    }

    if (workflowStatus === "PENDING" || riskLevel === "PENDING" || !riskLevel) {
      return (
        <div className="space-y-1">
          <span className="inline-block px-2 py-0.5 rounded border text-[10px] font-mono font-bold bg-[#07111F] text-[#9AA9BA] border-[#1B2D45]">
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
      color: "bg-[#22C55E]",
    },
    {
      key: "REQUIRES_REVIEW",
      label: "REQUIRES REVIEW",
      count: reviewCount,
      color: "bg-[#FB923C]",
    },
    {
      key: "SUSPICIOUS",
      label: "SUSPICIOUS",
      count: suspiciousCount,
      color: "bg-[#FBBF24]",
    },
    {
      key: "HIGH_FRAUD_RISK",
      label: "HIGH FRAUD RISK",
      count: highRiskDistCount,
      color: "bg-[#F87171]",
    },
    {
      key: "INCONCLUSIVE",
      label: "INCONCLUSIVE",
      count: safeInconclusiveDistCount,
      color: "bg-[#55D6C2]",
    },
    ...(unclassifiedCompletedCount > 0
      ? [
          {
            key: "OTHER_UNCLASSIFIED",
            label: "OTHER / UNCLASSIFIED",
            count: unclassifiedCompletedCount,
            color: "bg-[#718096]",
          },
        ]
      : []),
  ];

  const commandStations = useMemo<Array<CommandStationPayload & { description: string }>>(
    () => [
      {
        id: "screening",
        label: "Identity Screening",
        shortLabel: "SCREENING",
        href: canScreen ? "/screening/new" : "/history",
        metric: `${formatNullableNumber(totalCasesCount)} cases`,
        sub: "INTAKE BAY",
        colorHex: "#D6B36A",
        colorNum: 0xd6b36a,
        description: "Enter the 3D Inspection Lab to upload and execute screening.",
      },
      {
        id: "forensics",
        label: "Document Forensics",
        shortLabel: "FORENSICS",
        href: "/forensics",
        metric: `${formatNullableNumber(totalDocumentsCount)} docs`,
        sub: "OPTICS LAB",
        colorHex: "#22D3EE",
        colorNum: 0x22d3ee,
        description: "Inspect ELA, noise, copy-move, and FFT optical layers.",
      },
      {
        id: "trust",
        label: "Trust Assessment",
        shortLabel: "TRUST",
        href: "/analytics",
        metric: `Mean ${averageTrustDisplay}`,
        sub: "EVIDENCE",
        colorHex: "#55D6C2",
        colorNum: 0x55d6c2,
        description: "Evidence-based non-probabilistic trust scoring and coverage.",
      },
      {
        id: "verify",
        label: "Integrity Verification",
        shortLabel: "HASH CHECK",
        href: "/verify",
        metric: "SHA-256",
        sub: "CIPHER VAULT",
        colorHex: "#60A5FA",
        colorNum: 0x60a5fa,
        description: "Match exact file bytes against the internal integrity ledger.",
      },
      {
        id: "ledger",
        label: "Security Ledger",
        shortLabel: "LEDGER",
        href: "/ledger",
        metric: `${formatNullableNumber(hasSummary ? stats?.total_ledger_records ?? 0 : null)} blocks`,
        sub: "CHAIN HALL",
        colorHex: "#22C55E",
        colorNum: 0x22c55e,
        description: "Sequential internal HMAC-SHA256 hash-chain monolith vault.",
      },
      {
        id: "analytics",
        label: "Analytics",
        shortLabel: "ANALYTICS",
        href: "/analytics",
        metric: `${formatNullableNumber(processedCount)} scored`,
        sub: "OBSERVATORY",
        colorHex: "#FBBF24",
        colorNum: 0xfbbf24,
        description: "Full-scale 3D outcome distribution observatory.",
      },
      {
        id: "history",
        label: "Investigation History",
        shortLabel: "HISTORY",
        href: "/history",
        metric: `${formatNullableNumber(pendingQueueCount)} queue`,
        sub: "ARCHIVE HALL",
        colorHex: "#94A3B8",
        colorNum: 0x94a3b8,
        description: "Chronological spatial event gallery of screening dossiers.",
      },
      {
        id: "settings",
        label: "System Settings",
        shortLabel: "SETTINGS",
        href: "/settings",
        metric: user?.mfa_enabled ? "MFA ON" : "MFA OFF",
        sub: "OPS CORE",
        colorHex: "#F0D9A3",
        colorNum: 0xf0d9a3,
        description: "7-station security administration and policy core.",
      },
    ],
    [canScreen, totalCasesCount, totalDocumentsCount, averageTrustDisplay, hasSummary, stats?.total_ledger_records, processedCount, pendingQueueCount, user?.mfa_enabled]
  );

  const commandRiskBars = useMemo(
    () => [
      { key: "LOW_RISK", label: "Low Risk", count: lowRiskCount, colorHex: "#22C55E", colorNum: 0x22c55e },
      { key: "REQUIRES_REVIEW", label: "Review", count: reviewCount, colorHex: "#FBBF24", colorNum: 0xfbbf24 },
      { key: "SUSPICIOUS", label: "Suspicious", count: suspiciousCount, colorHex: "#FB923C", colorNum: 0xfb923c },
      { key: "HIGH_FRAUD_RISK", label: "High Risk", count: highRiskDistCount, colorHex: "#F87171", colorNum: 0xf87171 },
      { key: "INCONCLUSIVE", label: "Inconclusive", count: safeInconclusiveDistCount, colorHex: "#55D6C2", colorNum: 0x55d6c2 },
    ],
    [lowRiskCount, reviewCount, suspiciousCount, highRiskDistCount, safeInconclusiveDistCount]
  );

  const commandRecentCases = useMemo(
    () =>
      recentCases.slice(0, 4).map((rc) => ({
        caseId: rc.case_id,
        status: (rc.status || "PENDING").toUpperCase(),
        riskLabel: (rc.final_risk_level || rc.status || "PENDING").toUpperCase().replace(/_/g, " "),
      })),
    [recentCases]
  );

  const systemLine = useMemo(() => {
    if (isAdmin && runtimeHealth) {
      const pdf = runtimeHealth.ocr_runtime?.pdf_native_extraction_ready ? "PDF OK" : "PDF N/A";
      const ocr = runtimeHealth.ocr_runtime?.image_ocr_ready ? "OCR OK" : "OCR N/A";
      return `${pdf} • ${ocr}`;
    }
    return user?.mfa_enabled ? "MFA ENROLLED" : "MFA NOT SET";
  }, [isAdmin, runtimeHealth, user?.mfa_enabled]);

  const commandApiStatus = useMemo<"CONNECTED" | "DEGRADED" | "OFFLINE" | "LOADING">(() => {
    if (loading) return "LOADING";
    if (summaryError && casesError) return "OFFLINE";
    if (summaryError || casesError) return "DEGRADED";
    return "CONNECTED";
  }, [loading, summaryError, casesError]);

  useEffect(() => {
    setRoomSlice("command", {
      totalCases: totalCasesCount ?? 0,
      processedCases: processedCount ?? 0,
      pendingCases: pendingQueueCount ?? 0,
      totalDocuments: totalDocumentsCount ?? 0,
      ledgerCount: hasSummary ? (stats?.total_ledger_records ?? 0) : null,
      decisions: hasSummary && stats?.decision_distribution
        ? {
            pass: stats.decision_distribution.PASS ?? 0,
            review: stats.decision_distribution.REVIEW ?? 0,
            fail: stats.decision_distribution.FAIL ?? 0,
            pendingAdj: stats.pending_adjudications ?? 0,
          }
        : undefined,
      riskBars: commandRiskBars,
      recentCases: commandRecentCases,
      systemLine,
      apiStatus: commandApiStatus,
      stations: commandStations,
    });
  }, [
    setRoomSlice,
    totalCasesCount,
    processedCount,
    pendingQueueCount,
    totalDocumentsCount,
    hasSummary,
    stats,
    commandRiskBars,
    commandRecentCases,
    systemLine,
    commandApiStatus,
    commandStations,
  ]);

  useEffect(() => {
    registerSelectHandler((id) => {
      if (commandStations.some((s) => s.id === id)) {
        setSelectedStationId(id);
      }
    });
    return () => registerSelectHandler(null);
  }, [registerSelectHandler, commandStations]);

  const activeStation = commandStations.find((s) => s.id === selectedStationId) || commandStations[0];

  const combinedErrors = [summaryError, casesError].filter((msg): msg is string => Boolean(msg));

  return (
    <AppShell>
      <SpatialWorkspaceLayout
        room="command"
        hint="Click any 3D console station • Drag to orbit • Scroll to zoom • Ctrl+K for Portal Hub"
      >
        <div className="space-y-4">
        <div className="space-y-2">
          <div className="flex items-start justify-between gap-3">
            <div className="min-w-0">
              <div className="text-[10px] font-mono uppercase tracking-[0.16em] text-[#22D3EE]">
                {user?.name ? `Welcome, ${user.name}` : "Central Atrium"}
              </div>
              <h1 className="font-display text-lg font-bold text-text-primary tracking-tight">
                Command Centre Telemetry
              </h1>
              <p className="text-[11px] text-text-muted mt-0.5 leading-snug">{roleSubtitle}</p>
            </div>
            {canScreen && (
              <Link
                href="/screening/new"
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-[#D6B36A] hover:bg-[#F0D9A3] text-[#040812] font-semibold text-[11px] transition-colors shrink-0"
              >
                <PlusCircle className="w-3.5 h-3.5" />
                <span>Screen</span>
              </Link>
            )}
          </div>
        </div>

        <div className="rounded-lg bg-card border border-border-subtle">
          <button
            type="button"
            onClick={() => setShowDisclosure((prev) => !prev)}
            aria-expanded={showDisclosure}
            className="w-full px-3.5 py-2.5 flex items-center justify-between gap-3 text-left text-xs text-text-secondary hover:text-text-primary transition-colors"
          >
            <span className="inline-flex items-center gap-2 min-w-0">
              <Info className="w-4 h-4 text-accent shrink-0" aria-hidden="true" />
              <span className="truncate">
                Identity Trust Scores are non-probabilistic technical assessment indices, not proof of issuer authenticity.
              </span>
            </span>
            <span className="inline-flex items-center gap-1 text-text-muted shrink-0 whitespace-nowrap">
              <span>{showDisclosure ? "Hide" : "Details"}</span>
              {showDisclosure ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
            </span>
          </button>
          {showDisclosure && (
            <div className="px-3.5 pb-3 pt-1 text-xs text-text-muted leading-relaxed border-t border-border-subtle">
              A LOW INDICATIVE RISK classification reflects local signal consistency or absence of detected heuristic anomalies and never establishes cryptographic issuer authenticity without validated issuer-signature verification.
            </div>
          )}
        </div>

        {combinedErrors.length > 0 && (
          <Alert variant="error" title="Unable to retrieve live dashboard telemetry">
            {combinedErrors.join(" | ")}
          </Alert>
        )}

        <div className="grid grid-cols-2 gap-2" aria-label="Quick actions">
          {[
            ...(canScreen
              ? [{ href: "/screening/new", label: "New Screening", sub: "Document intake", icon: PlusCircle }]
              : []),
            { href: "/history", label: "Investigations", sub: "Case dossiers", icon: History },
            { href: "/forensics", label: "Forensics Lab", sub: "ELA & diagnostics", icon: Microscope },
            { href: "/verify", label: "Hash Check", sub: "SHA-256 lookup", icon: Fingerprint },
            { href: "/ledger", label: "Integrity Ledger", sub: "Internal hash chain", icon: Link2 },
            { href: "/analytics", label: "Analytics", sub: "Risk & trust trends", icon: BarChart3 },
          ].map((item) => {
            const Icon = item.icon;
            return (
              <Link
                key={item.href}
                href={item.href}
                className="group p-3 rounded-xl bg-[#07111F]/90 hover:bg-[#0D1A2C] border border-[#1B2D45] hover:border-[#22D3EE]/40 flex items-center gap-2.5 min-w-0 transition-colors"
              >
                <div className="w-8 h-8 rounded-lg bg-[#040812] border border-[#1B2D45] group-hover:border-[#22D3EE]/40 flex items-center justify-center text-[#22D3EE] shrink-0 transition-colors">
                  <Icon className="w-4 h-4" aria-hidden="true" />
                </div>
                <div className="min-w-0">
                  <div className="font-display text-xs font-semibold text-[#F5F7FA] truncate">{item.label}</div>
                  <div className="text-[10px] text-[#9AA9BA] truncate">{item.sub}</div>
                </div>
              </Link>
            );
          })}
        </div>

        {loading ? (
          <KpiGridSkeleton count={4} />
        ) : (
        <div className="grid grid-cols-2 gap-3">
          <div className="p-5 rounded-xl aurelion-kpi-card">
            <div className="absolute inset-x-0 top-0 h-px bg-gradient-to-r from-transparent via-[#22D3EE]/55 to-transparent" aria-hidden="true" />
            <div className="flex items-center justify-between">
              <span className="text-xs font-medium text-text-muted">Total Screenings</span>
              <FileText className="w-4 h-4 text-[#22D3EE]" aria-hidden="true" />
            </div>
            <div className="text-3xl font-display font-bold tabular-nums text-text-primary mt-2">
              {formatNullableNumber(totalCasesCount)}
            </div>
            <div className="text-xs text-text-muted mt-1.5">
              {hasSummary
                ? `${formatNullableNumber(totalDocumentsCount)} uploaded document(s)`
                : "Document telemetry unavailable"}
            </div>
          </div>

          <div className="p-5 rounded-xl aurelion-kpi-card">
            <div className="absolute inset-x-0 top-0 h-px bg-gradient-to-r from-transparent via-[#22C55E]/55 to-transparent" aria-hidden="true" />
            <div className="flex items-center justify-between">
              <span className="text-xs font-medium text-text-muted">Completed Screenings</span>
              <ShieldCheck className="w-4 h-4 text-status-success" aria-hidden="true" />
            </div>
            <div className="text-3xl font-display font-bold tabular-nums text-text-primary mt-2">
              {formatNullableNumber(processedCount)}
            </div>
            <div className="text-xs text-text-muted mt-1.5 tabular-nums">
              Mean score: {averageTrustDisplay}
              {scoredCasesCount !== null && ` (${scoredCasesCount} scored)`}
            </div>
          </div>

          <div className="p-5 rounded-xl aurelion-kpi-card">
            <div className="absolute inset-x-0 top-0 h-px bg-gradient-to-r from-transparent via-[#F87171]/55 to-transparent" aria-hidden="true" />
            <div className="flex items-center justify-between">
              <span className="text-xs font-medium text-text-muted">High Fraud Risks</span>
              <ShieldAlert className="w-4 h-4 text-status-error-text" aria-hidden="true" />
            </div>
            <div className="text-3xl font-display font-bold tabular-nums text-text-primary mt-2">
              {formatNullableNumber(highRiskCasesCount)}
            </div>
            <div className="text-xs text-text-muted mt-1.5 tabular-nums">
              Inconclusive outcomes: {formatNullableNumber(inconclusiveCount)}
            </div>
          </div>

          <div className="p-5 rounded-xl aurelion-kpi-card">
            <div className="absolute inset-x-0 top-0 h-px bg-gradient-to-r from-transparent via-[#D6B36A]/55 to-transparent" aria-hidden="true" />
            <div className="flex items-center justify-between">
              <span className="text-xs font-medium text-text-muted">Pending / Processing</span>
              <Clock className="w-4 h-4 text-[#F0D9A3]" aria-hidden="true" />
            </div>
            <div className="text-3xl font-display font-bold tabular-nums text-text-primary mt-2">
              {formatNullableNumber(pendingQueueCount)}
            </div>
            <div className="text-xs text-text-muted mt-1.5 tabular-nums">
              {hasSummary
                ? queuedPendingCount !== null && processingLifecycleCount !== null
                  ? `Pending: ${formatNullableNumber(queuedPendingCount)} • Active: ${formatNullableNumber(processingLifecycleCount)} • Failed: ${formatNullableNumber(failedLifecycleCount)}`
                  : `Failed: ${formatNullableNumber(failedLifecycleCount)}`
                : "Queue telemetry unavailable"}
            </div>
          </div>
        </div>
        )}

        {isAdmin && runtimeHealth && (
          <div
            data-testid="dashboard-runtime-health-strip"
            className="rounded-xl aurelion-glass border-[#1B2D45] px-4 py-3 flex flex-wrap items-center justify-between gap-3 text-[11px] font-mono"
          >
            <div className="flex items-center gap-2 text-[#22D3EE] uppercase tracking-widest font-semibold shrink-0">
              <span className="w-1.5 h-1.5 rounded-full bg-[#22C55E]" aria-hidden="true" />
              <span>Runtime Health</span>
            </div>
            <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5 text-[#CBD5E1]">
              <span>
                DB: <strong className="text-[#F5F7FA] uppercase">{runtimeHealth.database_dialect || "unknown"}</strong>
              </span>
              <span>
                Limiter:{" "}
                <strong className="text-[#F5F7FA] uppercase">
                  {runtimeHealth.rate_limiter?.configured_mode || "unknown"} ({runtimeHealth.rate_limiter?.status || "N/A"})
                </strong>
              </span>
              <span>
                PDF:{" "}
                <strong className={runtimeHealth.ocr_runtime?.pdf_native_extraction_ready ? "text-[#86EFAC]" : "text-[#FDE68A]"}>
                  {runtimeHealth.ocr_runtime?.pdf_native_extraction_ready ? "READY" : "UNAVAILABLE"}
                </strong>
              </span>
              <span>
                OCR:{" "}
                <strong className={runtimeHealth.ocr_runtime?.image_ocr_ready ? "text-[#86EFAC]" : "text-[#FDE68A]"}>
                  {runtimeHealth.ocr_runtime?.image_ocr_ready ? "READY" : "UNAVAILABLE"}
                </strong>
              </span>
              <span>
                Anchoring:{" "}
                <strong className="text-[#F0D9A3]">
                  {runtimeHealth.advanced_verification?.external_blockchain_anchoring === "NOT_IMPLEMENTED"
                    ? "INTERNAL ONLY"
                    : runtimeHealth.advanced_verification?.external_blockchain_anchoring || "N/A"}
                </strong>
              </span>
            </div>
          </div>
        )}

          <section
            aria-label="Selected 3D Station Console"
            className="p-3.5 rounded-xl bg-[#07111F]/85 border border-[#1B2D45] flex items-center justify-between gap-3"
          >
            <div className="min-w-0">
              <div className="text-[10px] font-mono text-[#22D3EE] uppercase tracking-wider">
                Selected 3D Display
              </div>
              <h2 className="font-display text-sm font-bold text-[#F5F7FA] truncate">{activeStation.label}</h2>
              <p className="text-[10px] text-[#9AA9BA] truncate mt-0.5">{activeStation.metric} • {activeStation.sub}</p>
            </div>
            <Link
              href={activeStation.href}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-[#D6B36A] hover:bg-[#F0D9A3] text-[#040812] text-[11px] font-semibold transition-colors shrink-0"
            >
              <span>Open</span>
              <ArrowRight className="w-3.5 h-3.5" />
            </Link>
          </section>

        {hasSummary && stats?.decision_distribution && (
          <div className="grid grid-cols-2 gap-2.5">
            <div className="p-4 rounded-xl bg-card border border-[#22C55E]/35">
              <div className="text-xs font-medium text-text-muted">
                {isCustomer ? "Decision: Pass" : "PHASE B: PASS"}
              </div>
              <div className="text-2xl font-bold font-mono tabular-nums text-[#34D399] mt-1">
                {stats.decision_distribution.PASS ?? 0}
              </div>
              <div className="text-xs text-text-muted mt-1">Policy criteria satisfied</div>
            </div>
            <div className="p-4 rounded-xl bg-card border border-[#FBBF24]/35">
              <div className="text-xs font-medium text-text-muted">
                {isCustomer ? "Decision: Review" : "PHASE B: REVIEW"}
              </div>
              <div className="text-2xl font-bold font-mono tabular-nums text-[#FBBF24] mt-1">
                {stats.decision_distribution.REVIEW ?? 0}
              </div>
              <div className="text-xs text-text-muted mt-1">Requires human review</div>
            </div>
            <div className="p-4 rounded-xl bg-card border border-[#F87171]/35">
              <div className="text-xs font-medium text-text-muted">
                {isCustomer ? "Decision: Fail" : "PHASE B: FAIL"}
              </div>
              <div className="text-2xl font-bold font-mono tabular-nums text-[#F87171] mt-1">
                {stats.decision_distribution.FAIL ?? 0}
              </div>
              <div className="text-xs text-text-muted mt-1">Authoritative / adjudicated fail</div>
            </div>
            <div className="p-4 rounded-xl bg-card border border-border-subtle">
              <div className="text-xs font-medium text-text-muted">
                {isCustomer ? "Pending Reviews" : "PENDING ADJUDICATIONS"}
              </div>
              <div className="text-2xl font-bold font-mono tabular-nums text-[#F0D9A3] mt-1">
                {stats.pending_adjudications ?? 0}
              </div>
              <div className="text-xs text-text-muted mt-1">Dual-control queue</div>
            </div>
            <div className="p-4 rounded-xl bg-card border border-[#55D6C2]/35 col-span-2 sm:col-span-1">
              <div className="text-xs font-medium text-text-muted">
                {isCustomer ? "Trust Assessments" : "PHASE C ASSESSED"}
              </div>
              <div className="text-2xl font-bold font-mono tabular-nums text-[#55D6C2] mt-1">
                {stats.phase_c_assessed_cases ?? 0}
              </div>
              <div className="text-xs text-text-muted mt-1 tabular-nums">
                {isCustomer
                  ? "Evidence-based evaluations"
                  : `Legacy w/o C: ${stats.legacy_cases_without_trust_assessment ?? 0}`}
              </div>
            </div>
          </div>
        )}

        <div className="grid grid-cols-1 gap-4">
          <div className="p-4 rounded-xl aurelion-glass border-[#1B2D45] space-y-3">
            <div className="flex items-center justify-between">
              <div className="flex items-center space-x-2 text-sm font-bold text-white font-mono">
                <Activity className="w-4 h-4 text-[#22D3EE]" />
                <span>COMPLETED OUTCOME DISTRIBUTION</span>
              </div>
              <span className="text-[10px] font-mono text-[#9AA9BA]">
                {loading
                  ? "..."
                  : hasSummary
                  ? `${riskDistributionTotal} classified`
                  : "N/A"}
              </span>
            </div>

            {!loading && hasSummary && (
              <div className="space-y-1.5">
                <div className="rounded-lg bg-[#060E1C] border border-[#1B2D45] px-3 py-2 text-[10px] font-mono text-[#9AA9BA] flex items-center justify-between">
                  <span>Outcome breakdown synced to live backend API</span>
                  <span className="text-[#22D3EE]">
                    {riskDistributionTotal > 0 ? `${riskDistributionTotal} completed` : "Standby"}
                  </span>
                </div>
              </div>
            )}

            {loading ? (
              <div className="p-8 text-center text-xs font-mono text-[#9AA9BA]">
                Loading distribution telemetry...
              </div>
            ) : !hasSummary ? (
              <div className="p-6 text-center text-xs font-mono text-red-200/80 bg-[#F87171]/15 border border-[#F87171]/40 rounded">
                Outcome distribution unavailable because the analytics summary API request failed.
              </div>
            ) : (totalCasesCount ?? 0) > 0 || riskDistributionTotal > 0 ? (
              <div className="space-y-4 pt-1">
                {riskDistributionTotal > 0 ? (
                  <div className="space-y-3">
                    <div className="text-[11px] font-mono text-[#9AA9BA]">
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
                          <div className="w-full h-2 bg-[#07111F] rounded-full overflow-hidden">
                            <div className={`h-full ${item.color}`} style={{ width: `${pct}%` }} />
                          </div>
                        </div>
                      );
                    })}
                    <div className="flex justify-between text-[11px] font-mono text-[#9AA9BA] pt-1 border-t border-[#1B2D45]">
                      <span>DISPLAYED CLASSIFICATION TOTAL</span>
                      <span className="text-white font-bold">{riskDistributionTotal}</span>
                    </div>
                    {staleRiskLeakCount > 0 && (
                      <div className="p-2.5 rounded bg-[#FBBF24]/15 border border-[#FBBF24]/40 text-[10px] font-mono text-[#FCD34D]">
                        Notice: {staleRiskLeakCount} non-completed case(s) retain a prior risk classification in `/api/v1/analytics/summary` without per-bucket attribution; see workflow queue below for non-completed totals.
                      </div>
                    )}
                  </div>
                ) : (
                  <div className="p-4 rounded bg-[#07111F]/50 border border-[#1B2D45] text-xs font-mono text-[#9AA9BA]">
                    No completed screening outcomes yet. Active cases remain in workflow execution.
                  </div>
                )}

                <div className="pt-3 border-t border-[#1B2D45] space-y-1.5 text-[11px] font-mono">
                  <div className="flex items-center justify-between text-[#9AA9BA] font-bold uppercase tracking-wider">
                    <span>Workflow Lifecycle Totals</span>
                    <span className="text-[#CBD5E1]">{formatNullableNumber(lifecycleTotalCount)} total</span>
                  </div>
                  <div className="flex justify-between text-[#9AA9BA]">
                    <span>COMPLETED (INCL. INCONCLUSIVE)</span>
                    <span className="text-white font-bold">{formatNullableNumber(completedLifecycleCount)}</span>
                  </div>
                  <div className="flex justify-between text-[#9AA9BA]">
                    <span>PENDING</span>
                    <span className="text-[#E2E8F0] font-bold">{formatNullableNumber(queuedPendingCount)}</span>
                  </div>
                  <div className="flex justify-between text-[#9AA9BA]">
                    <span>PROCESSING</span>
                    <span className="text-[#55D6C2] font-bold">{formatNullableNumber(processingLifecycleCount)}</span>
                  </div>
                  <div className="flex justify-between text-[#FCA5A5]/90">
                    <span>FAILED</span>
                    <span className="font-bold">{formatNullableNumber(failedLifecycleCount)}</span>
                  </div>
                  {otherStatusCount > 0 && (
                    <div className="flex justify-between text-[#9AA9BA]">
                      <span>OTHER STATUS</span>
                      <span className="font-bold">{otherStatusCount}</span>
                    </div>
                  )}
                  {(queuedPendingCount === null || processingLifecycleCount === null) && (
                    <div className="text-[10px] text-[#9AA9BA] pt-1">
                      Legacy API response combines PENDING and PROCESSING ({formatNullableNumber(pendingQueueCount)}).
                    </div>
                  )}
                </div>
              </div>
            ) : (
              <div className="p-8 text-center text-xs font-mono text-[#9AA9BA]">
                No screenings recorded yet. Submit a case to generate live verification analytics.
              </div>
            )}
          </div>

          <div className="p-4 rounded-xl aurelion-glass border-[#1B2D45] flex flex-col justify-between">
            <div>
              <div className="flex items-center justify-between mb-4">
                <div className="flex items-center space-x-2 text-sm font-bold text-white font-mono">
                  <FolderOpen className="w-4 h-4 text-[#9AA9BA]" />
                  <span>RECENT SCREENING CASES</span>
                </div>
                <Link href="/history" className="text-xs font-mono text-[#CBD5E1] hover:text-[#F5F7FA] flex items-center space-x-1">
                  <span>VIEW ALL</span>
                  <ArrowRight className="w-3 h-3" />
                </Link>
              </div>

              {loading ? (
                <TableSkeleton rows={5} cols={5} />
              ) : casesError ? (
                <div className="py-8 px-4 rounded bg-[#F87171]/15 border border-[#F87171]/40 text-center text-xs font-mono text-red-200/80">
                  Recent screening cases unavailable: {casesError}
                </div>
              ) : recentCases.length > 0 ? (
                <div className="space-y-2.5">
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
                    const docSummary = formatFilenameSummary(c.documents);

                    return (
                      <div
                        key={c.case_id}
                        className="p-3 rounded-lg bg-[#07111F]/90 border border-[#1B2D45] hover:border-[#22D3EE]/35 transition-colors space-y-2"
                      >
                        <div className="flex items-start justify-between gap-2">
                          <div className="min-w-0">
                            <div className="flex flex-wrap items-center gap-2 font-mono">
                              <span className="text-xs font-bold text-[#F5F7FA]">{c.case_id}</span>
                              <span className="text-[10px] text-[#9AA9BA]">
                                {docSummary.count} file(s)
                              </span>
                            </div>
                            <div className="text-[11px] text-[#CBD5E1] truncate mt-0.5">
                              {c.title || "Untitled"}
                            </div>
                            <div
                              title={docSummary.fullTitle}
                              className="flex items-center gap-1.5 text-[10px] font-mono text-[#67E8F9]/90 mt-0.5 min-w-0"
                            >
                              <FileText className="w-3 h-3 shrink-0 text-[#67E8F9]/75" />
                              <span className="truncate">{docSummary.primary}</span>
                              {docSummary.extraCount > 0 && (
                                <span className="px-1 rounded bg-[#0C1D33] border border-[#22D3EE]/30 text-[#CBD5E1] shrink-0">
                                  +{docSummary.extraCount}
                                </span>
                              )}
                            </div>
                            <div className="text-[10px] font-mono text-[#718096] mt-0.5">
                              {formatLocalDateTime(c.created_at)}
                            </div>
                          </div>
                          <Link
                            href={`/screening/${c.case_id}`}
                            className="px-2.5 py-1 rounded bg-[#0C1D33] hover:bg-[#1B2D45] text-[#F5F7FA] text-[10px] font-mono border border-[#263B56] transition shrink-0"
                          >
                            OPEN
                          </Link>
                        </div>

                        <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-[#1B2D45]/70">
                          <div>{getStatusAndRiskBadge(c)}</div>
                          <div className="text-right font-mono">
                            <div className="text-xs font-bold text-[#F5F7FA] tabular-nums">
                              {hasScore ? formatNullableNumber(resolvedScore, "/100", "N/A") : "N/A"}
                            </div>
                            <div className="text-[10px] text-[#9AA9BA]">
                              {hasUsableEvidenceGap
                                ? "Limited evidence"
                                : assuranceMeta
                                ? getSufficiencyStateLabel(rb?.evidence_sufficiency_state || "")
                                : "Technical index"}
                            </div>
                          </div>
                        </div>
                      </div>
                    );
                  })}
                </div>
              ) : (
                <EmptyState
                  illustrationSrc="/images/sentinel/empty-state-security.svg"
                  title="No active cases in database"
                  description="Create a new screening case and upload identity documents to execute the multi-layer AI forensic pipeline."
                  action={
                    canScreen ? (
                      <Link
                        href="/screening/new"
                        className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-[#D6B36A] hover:bg-[#F0D9A3] text-[#040812] text-xs sm:text-[13px] font-semibold transition-colors"
                      >
                        <PlusCircle className="w-4 h-4" />
                        <span>CREATE FIRST CASE</span>
                      </Link>
                    ) : undefined
                  }
                />
              )}
            </div>
          </div>
        </div>
        </div>
      </SpatialWorkspaceLayout>
    </AppShell>
  );
}

"use client";

import React, { useEffect, useMemo, useState } from "react";
import { apiRequest, ApiError, getErrorMessage } from "@/lib/api";
import { useFacilityWorld } from "@/components/world/FacilityWorldContext";
import { formatLocalDateTime } from "@/lib/clientHelpers";
import {
  TRUST_CATEGORY_ORDER,
  clampBarWidth,
  formatCategoryName,
  formatConfidenceBadge,
  formatFinalOutcomeMeta,
  formatPercentage,
  formatScoreDelta,
  formatTrustScoreValue,
  getTrustBandMeta,
  getTrustEvidenceStatusBadge,
} from "@/lib/trustDisplay";
import type { TrustAssessmentItem, TrustCategoryScore, TrustEvidenceItem } from "@/lib/types";
import {
  AlertCircle,
  ChevronDown,
  ChevronUp,
  Gauge,
  History,
  Info,
  ShieldCheck,
  ShieldOff,
} from "lucide-react";

interface TrustAssessmentPanelProps {
  caseId: string;
  caseStatus: string;
}

export default function TrustAssessmentPanel({ caseId, caseStatus }: TrustAssessmentPanelProps) {
  const [assessment, setAssessment] = useState<TrustAssessmentItem | null>(null);
  const [history, setHistory] = useState<TrustAssessmentItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState("");
  const [expandedCategory, setExpandedCategory] = useState<string | null>(null);
  const [selectedGraphKey, setSelectedGraphKey] = useState<string>(TRUST_CATEGORY_ORDER[0]);
  const { setRoomSlice, registerSelectHandler } = useFacilityWorld();

  useEffect(() => {
    let active = true;
    const isCompleted = String(caseStatus || "").toUpperCase() === "COMPLETED";
    if (!caseId || !isCompleted) {
      return () => {
        active = false;
      };
    }

    async function load() {
      setLoading(true);
      setErrorMsg("");
      try {
        const [latest, hist] = await Promise.all([
          apiRequest<TrustAssessmentItem>(`/api/v1/cases/${caseId}/trust-assessment`),
          apiRequest<TrustAssessmentItem[]>(`/api/v1/cases/${caseId}/trust-assessment/history`),
        ]);
        if (!active) return;
        setAssessment(latest);
        setHistory(Array.isArray(hist) ? hist : []);
      } catch (err: unknown) {
        if (!active) return;
        if (err instanceof ApiError && err.status === 404) {
          setAssessment(null);
          setHistory([]);
        } else {
          setErrorMsg(getErrorMessage(err, "Unable to load evidence-based trust assessment."));
        }
      } finally {
        if (active) setLoading(false);
      }
    }

    void load();
    return () => {
      active = false;
    };
  }, [caseId, caseStatus]);

  const graphNodes = useMemo(() => {
    if (!assessment) return [];
    return TRUST_CATEGORY_ORDER.map((catKey) => assessment.category_scores?.[catKey])
      .filter((c): c is TrustCategoryScore => Boolean(c))
      .map((cat) => ({
        key: cat.category,
        label: formatCategoryName(cat.category),
        status: String(cat.status || "NOT_AVAILABLE").toUpperCase(),
        scoreText: `${formatTrustScoreValue(cat.points_earned)} / ${cat.max_points ?? 0}`,
        detail: cat.explanation || `${cat.applicable_count ?? 0} applicable check(s).`,
      }));
  }, [assessment]);

  useEffect(() => {
    if (!assessment || assessment.case_id !== caseId || graphNodes.length === 0) return;
    setRoomSlice("forensics", (prev) => {
      const sameCase = prev?.mode === "case" && prev.caseId === caseId;
      return {
        ...(sameCase ? prev : {}),
        mode: "case",
        caseId,
        trustNodes: graphNodes.map((n) => ({ key: n.key, label: n.label, status: n.status, scoreText: n.scoreText })),
        trustScoreLabel: `SCORE ${formatTrustScoreValue(assessment.trust_score)} / 100`,
      };
    });
  }, [assessment, graphNodes, caseId, setRoomSlice]);

  useEffect(() => {
    registerSelectHandler((k) => {
      if (graphNodes.some((n) => n.key === k)) {
        setSelectedGraphKey(k);
        setExpandedCategory(k);
      }
    });
    return () => registerSelectHandler(null);
  }, [registerSelectHandler, graphNodes]);

  const isCompleted = String(caseStatus || "").toUpperCase() === "COMPLETED";

  if (!isCompleted) {
    return (
      <section
        aria-label="Evidence-Based Trust Assessment"
        className="rounded-xl bg-[#0C1828] border border-[#1B2D45] p-5"
      >
        <div className="flex items-center gap-2 text-sm font-semibold text-[#F5F7FA]">
          <Gauge className="w-4 h-4 text-[#55D6C2]" />
          <span>Evidence-Based Trust Assessment</span>
        </div>
        <p className="mt-2 text-xs text-[#9AA9BA]">
          Trust assessment is generated after screening completes. No assessment has been recorded yet.
        </p>
      </section>
    );
  }

  if (loading) {
    return (
      <section
        aria-label="Evidence-Based Trust Assessment"
        className="rounded-xl bg-[#0C1828] border border-[#1B2D45] p-5"
      >
        <div className="flex items-center gap-2 text-sm font-semibold text-[#F5F7FA]">
          <Gauge className="w-4 h-4 text-[#55D6C2] animate-pulse" />
          <span>Evidence-Based Trust Assessment</span>
        </div>
        <p className="mt-2 text-xs text-[#9AA9BA]">Loading evidence-based trust intelligence...</p>
      </section>
    );
  }

  if (errorMsg) {
    return (
      <section
        aria-label="Evidence-Based Trust Assessment"
        className="rounded-xl bg-[#0C1828] border border-[#F87171]/40 p-5"
      >
        <div className="flex items-center gap-2 text-sm font-semibold text-[#F87171]">
          <AlertCircle className="w-4 h-4" />
          <span>Evidence-Based Trust Assessment Unavailable</span>
        </div>
        <p className="mt-2 text-xs text-[#CBD5E1]">{errorMsg}</p>
      </section>
    );
  }

  if (!assessment) {
    return (
      <section
        aria-label="Evidence-Based Trust Assessment"
        className="rounded-xl bg-[#0C1828] border border-[#1B2D45] p-5"
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2 text-sm font-semibold text-[#F5F7FA]">
            <Gauge className="w-4 h-4 text-[#55D6C2]" />
            <span>Evidence-Based Trust Assessment</span>
          </div>
          <span className="px-2 py-0.5 rounded border border-[#334155] bg-[#07111F] font-mono text-[10px] text-[#9AA9BA]">
            LEGACY CASE
          </span>
        </div>
        <p className="mt-2 text-xs text-[#9AA9BA]">
          No Phase C evidence-based trust assessment exists for this case. Historical cases completed before Phase C do
          not receive fabricated scores. Reprocess the case to generate an append-only trust assessment.
        </p>
      </section>
    );
  }

  const band = getTrustBandMeta(assessment.score_interpretation, assessment.authenticity_verified);
  const cov = assessment.coverage_summary || {};
  const conf = formatConfidenceBadge(
    assessment.confidence_indicator,
    Boolean(cov.authoritative_failure_detected)
  );
  const missingCats = Array.isArray(cov.missing_categories) ? cov.missing_categories : [];
  const finalSummary = (cov as Record<string, unknown>).final_assessment_summary as
    | {
        outcome?: string;
        detected_document_type?: string;
        completed_checks?: number;
        passed_checks?: number;
        failed_checks?: number;
        unavailable_checks?: number;
        forensic_findings?: string;
        external_verification_status?: string;
        recommended_next_action?: string;
      }
    | undefined;
  const finalOutcomeMeta = finalSummary ? formatFinalOutcomeMeta(finalSummary.outcome) : null;
  const itemsByCategory = new Map<string, TrustEvidenceItem[]>();
  for (const ev of assessment.evidence_items || []) {
    const key = ev.category || "OTHER";
    const list = itemsByCategory.get(key) || [];
    list.push(ev);
    itemsByCategory.set(key, list);
  }

  const orderedCategories: TrustCategoryScore[] = TRUST_CATEGORY_ORDER.map(
    (catKey) => assessment.category_scores?.[catKey]
  ).filter((c): c is TrustCategoryScore => Boolean(c));

  return (
    <section
      aria-label="Evidence-Based Trust Assessment"
      data-testid="trust-assessment-panel"
      className="rounded-xl bg-[#0C1828] border border-[#1B2D45] p-5 space-y-5"
    >
      {/* Header & Summary */}
      <div className="flex flex-col lg:flex-row lg:items-start lg:justify-between gap-4 border-b border-[#1B2D45] pb-4">
        <div className="space-y-1.5">
          <div className="flex flex-wrap items-center gap-2">
            <Gauge className="w-5 h-5 text-[#55D6C2]" />
            <h2 className="text-base font-semibold text-[#F5F7FA]">
              Evidence-Based Trust Assessment
            </h2>
            <span className={`px-2 py-0.5 rounded border font-mono text-[10px] font-semibold ${band.className}`}>
              {band.shortLabel}
            </span>
            <span className={`px-2 py-0.5 rounded border font-mono text-[10px] font-semibold ${conf.className}`}>
              {conf.label}
            </span>
            <span
              className={`inline-flex items-center gap-1 px-2 py-0.5 rounded border font-mono text-[10px] font-semibold ${
                assessment.authenticity_verified
                  ? "bg-[#22C55E]/15 text-[#34D399] border-[#22C55E]/40"
                  : "bg-[#64748B]/15 text-[#CBD5E1] border-[#64748B]/40"
              }`}
            >
              {assessment.authenticity_verified ? (
                <>
                  <ShieldCheck className="w-3 h-3" />
                  ISSUER AUTH VERIFIED
                </>
              ) : (
                <>
                  <ShieldOff className="w-3 h-3" />
                  AUTHENTICITY NOT VERIFIED
                </>
              )}
            </span>
          </div>
          <p className="text-xs text-[#9AA9BA] max-w-3xl">{band.description}</p>
          <div className="flex flex-wrap items-center gap-x-4 gap-y-1 pt-1 font-mono text-[11px] text-[#9AA9BA]">
            <span>
              VERSION: <strong className="text-[#F5F7FA]">v{assessment.version_number}</strong>
            </span>
            <span>
              POLICY: <strong className="text-[#F5F7FA]">{assessment.policy_version}</strong>
            </span>
            <span>
              ENGINE: <strong className="text-[#F5F7FA]">{assessment.engine_version}</strong>
            </span>
            <span>
              ASSESSED: <strong className="text-[#F5F7FA]">{formatLocalDateTime(assessment.assessment_timestamp)}</strong>
            </span>
          </div>
        </div>

        <div className="shrink-0 rounded-xl bg-[#07111F] border border-[#1B2D45] px-5 py-3 min-w-[160px] text-center">
          <div className="font-mono text-[10px] uppercase tracking-wider text-[#9AA9BA]">
            Evidence Score
          </div>
          <div className="mt-1 font-mono text-3xl font-bold text-[#F5F7FA]">
            {formatTrustScoreValue(assessment.trust_score)}
            {assessment.trust_score !== null && (
              <span className="text-sm font-normal text-[#9AA9BA]"> / 100</span>
            )}
          </div>
          <div className="mt-1 text-[10px] text-[#9AA9BA]">{band.label}</div>
        </div>
      </div>

      {/* Explicit Phase B Authority Notice */}
      {conf.explanation && (
        <div className="flex items-start gap-2 rounded-lg bg-[#F87171]/10 border border-[#F87171]/40 px-3 py-2 text-xs text-[#FCA5A5]">
          <AlertCircle className="w-4 h-4 text-[#F87171] shrink-0 mt-0.5" />
          <span>{conf.explanation}</span>
        </div>
      )}
      <div className="flex items-start gap-2 rounded-lg bg-[#07111F] border border-[#D6B36A]/30 px-3 py-2 text-xs text-[#CBD5E1]">
        <Info className="w-4 h-4 text-[#3B82F6] shrink-0 mt-0.5" />
        <span>
          This score measures available evidence support under <strong>provisional weights</strong> — it is{" "}
          <strong>not</strong> a probability of authenticity and never overrides the Phase B{" "}
          <span className="font-mono">PASS / REVIEW / FAIL</span> decision framework. Separate from the V9 risk index.
        </span>
      </div>

      {/* Live Category Selector synced to the full-viewport 3D Evidence Intelligence Chamber */}
      {graphNodes.length > 0 && (() => {
        const selNode = graphNodes.find((n) => n.key === selectedGraphKey) || graphNodes[0];
        return (
          <div className="rounded-xl bg-[#060E1C]/85 border border-[#22D3EE]/25 p-3 space-y-2">
            <div className="flex flex-wrap items-center justify-between gap-2 text-[10px] font-mono">
              <span className="text-[#22D3EE] uppercase tracking-wider font-semibold">
                3D Evidence Chamber Active
              </span>
              <span className="text-[#F0D9A3] font-bold">{selNode.scoreText}</span>
            </div>
            <div className="text-xs font-mono">
              <span className="text-[#F5F7FA] font-semibold">{selNode.label}</span>
              <span className="text-[#9AA9BA] ml-2">({selNode.status})</span>
              <span className="block text-[11px] text-[#9AA9BA] font-sans mt-0.5">{selNode.detail}</span>
            </div>
            <div className="flex flex-wrap gap-1.5 pt-1">
              {graphNodes.map((n) => (
                <button
                  key={n.key}
                  type="button"
                  onClick={() => {
                    setSelectedGraphKey(n.key);
                    setExpandedCategory(n.key);
                  }}
                  className={`px-2 py-1 rounded text-[10px] font-mono border transition-colors ${
                    n.key === selNode.key
                      ? "bg-[#0C1D33] border-[#22D3EE]/60 text-[#F5F7FA]"
                      : "bg-[#040812]/70 border-[#1B2D45] text-[#9AA9BA] hover:text-white"
                  }`}
                >
                  {n.label}
                </button>
              ))}
            </div>
          </div>
        );
      })()}

      {/* Coverage vs Completeness */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <div className="rounded-lg bg-[#07111F] border border-[#1B2D45] p-4 space-y-2">
          <div className="flex items-center justify-between text-xs">
            <span className="font-medium text-[#F5F7FA]">Verification Coverage</span>
            <span className="font-mono font-semibold text-[#55D6C2]">
              {formatPercentage(assessment.verification_coverage)}
            </span>
          </div>
          <div className="h-2 w-full rounded-full bg-[#040812] overflow-hidden">
            <div
              className="h-full rounded-full bg-[#55D6C2] transition-all"
              style={{ width: clampBarWidth(assessment.verification_coverage) }}
            />
          </div>
          <p className="text-[11px] text-[#9AA9BA]">
            Verified applicable checks only ({cov.verified_count ?? 0} of {cov.applicable_count ?? 0}). Missing and
            inconclusive items never count as verified coverage.
          </p>
        </div>

        <div className="rounded-lg bg-[#07111F] border border-[#1B2D45] p-4 space-y-2">
          <div className="flex items-center justify-between text-xs">
            <span className="font-medium text-[#F5F7FA]">Evidence Completeness</span>
            <span className="font-mono font-semibold text-[#3B82F6]">
              {formatPercentage(assessment.evidence_completeness)}
            </span>
          </div>
          <div className="h-2 w-full rounded-full bg-[#040812] overflow-hidden">
            <div
              className="h-full rounded-full bg-[#3B82F6] transition-all"
              style={{ width: clampBarWidth(assessment.evidence_completeness) }}
            />
          </div>
          <p className="text-[11px] text-[#9AA9BA]">
            Conclusive determinations (VERIFIED + FAILED = {(cov.verified_count ?? 0) + (cov.failed_count ?? 0)} of{" "}
            {cov.applicable_count ?? 0}).
          </p>
        </div>
      </div>

      {/* Final Assessment Summary (Internal Screening vs Official Verification) */}
      {finalSummary && finalOutcomeMeta && (
        <div
          data-testid="final-assessment-summary"
          className="rounded-lg bg-[#07111F] border border-[#D6B36A]/35 p-4 space-y-3"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-[#F0D9A3]">
              Final Assessment Summary
            </h3>
            <span className={`px-2 py-0.5 rounded border font-mono text-[10px] font-semibold ${finalOutcomeMeta.className}`}>
              {finalOutcomeMeta.label}
            </span>
          </div>
          <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2 font-mono text-[11px]">
            <div className="rounded bg-[#040812] border border-[#1B2D45] px-2.5 py-1.5">
              <div className="text-[10px] text-[#9AA9BA]">DOCUMENT TYPE</div>
              <div className="text-[#F5F7FA] truncate">{finalSummary.detected_document_type || "UNKNOWN"}</div>
            </div>
            <div className="rounded bg-[#040812] border border-[#1B2D45] px-2.5 py-1.5">
              <div className="text-[10px] text-[#9AA9BA]">COMPLETED</div>
              <div className="text-[#F5F7FA]">{finalSummary.completed_checks ?? 0}</div>
            </div>
            <div className="rounded bg-[#040812] border border-[#1B2D45] px-2.5 py-1.5">
              <div className="text-[10px] text-[#9AA9BA]">CHECKS PASSED</div>
              <div className="text-[#34D399]">{finalSummary.passed_checks ?? 0}</div>
            </div>
            <div className="rounded bg-[#040812] border border-[#1B2D45] px-2.5 py-1.5">
              <div className="text-[10px] text-[#9AA9BA]">FAILED</div>
              <div className="text-[#F87171]">{finalSummary.failed_checks ?? 0}</div>
            </div>
            <div className="rounded bg-[#040812] border border-[#1B2D45] px-2.5 py-1.5">
              <div className="text-[10px] text-[#9AA9BA]">UNAVAILABLE</div>
              <div className="text-[#CBD5E1]">{finalSummary.unavailable_checks ?? 0}</div>
            </div>
            <div className="rounded bg-[#040812] border border-[#1B2D45] px-2.5 py-1.5">
              <div className="text-[10px] text-[#9AA9BA]">OFFICIAL ISSUER</div>
              <div className={finalSummary.external_verification_status === "VERIFIED" ? "text-[#34D399]" : "text-[#FBBF24]"}>
                {finalSummary.external_verification_status || "UNVERIFIED"}
              </div>
            </div>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-2 text-[11px]">
            <p className="text-[#CBD5E1]">
              <span className="font-semibold text-[#F5F7FA]">Forensic findings:</span>{" "}
              {finalSummary.forensic_findings || "Insufficient evidence for a conclusion."}
            </p>
            <p className="text-[#CBD5E1]">
              <span className="font-semibold text-[#F5F7FA]">Recommended next action:</span>{" "}
              {finalSummary.recommended_next_action}
            </p>
          </div>
        </div>
      )}

      {/* Status Counts & Missing Categories */}
      <div className="flex flex-wrap items-center gap-2 text-[11px] font-mono">
        <span className="px-2 py-1 rounded border bg-[#22C55E]/10 border-[#22C55E]/30 text-[#34D399]">
          CHECKS PASSED: {cov.verified_count ?? 0}
        </span>
        <span className="px-2 py-1 rounded border bg-[#F87171]/10 border-[#F87171]/30 text-[#F87171]">
          FAILED: {cov.failed_count ?? 0}
        </span>
        <span className="px-2 py-1 rounded border bg-[#FBBF24]/10 border-[#FBBF24]/30 text-[#FBBF24]">
          INCONCLUSIVE: {cov.inconclusive_count ?? 0}
        </span>
        <span className="px-2 py-1 rounded border bg-[#64748B]/10 border-[#64748B]/30 text-[#CBD5E1]">
          NOT AVAILABLE: {cov.not_available_count ?? 0}
        </span>
        <span className="px-2 py-1 rounded border bg-[#07111F] border-[#334155] text-[#9AA9BA]">
          NOT APPLICABLE: {cov.not_applicable_count ?? 0}
        </span>
        {missingCats.length > 0 && (
          <span className="text-[#9AA9BA] ml-1">
            Missing categories: {missingCats.map(formatCategoryName).join(", ")}
          </span>
        )}
      </div>

      {/* 7-Category Breakdown */}
      <div className="space-y-2.5">
        <div className="flex items-center justify-between">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-[#9AA9BA]">
            Category Breakdown (7 Categories, Provisional Weights)
          </h3>
          <span className="font-mono text-[10px] text-[#9AA9BA]">
            Click a category to inspect evidence items
          </span>
        </div>

        <div className="grid grid-cols-1 xl:grid-cols-2 gap-3">
          {orderedCategories.map((cat) => {
            const catExtra = cat as TrustCategoryScore & {
              display_status?: string;
              display_note?: string;
              integrity_breakdown?: Array<{ check: string; status: string; detail: string }>;
              marksheet_consistency?: {
                outcome: string;
                core_fields_present_count: number;
                core_fields_total: number;
                total_arithmetic_check: string;
                trusted_comparison_status: string;
                explanation: string;
              };
              forensic_interpretation?: string;
              method_summaries?: Record<string, { status?: string; raw_matches?: number | null; limitation?: string }>;
            };
            const stBadge = getTrustEvidenceStatusBadge(cat.status, catExtra.display_status);
            const catItems = itemsByCategory.get(cat.category) || [];
            const isOpen = expandedCategory === cat.category;
            const pct = cat.max_points > 0 ? (cat.points_earned / cat.max_points) * 100 : 0;

            return (
              <div
                key={cat.category}
                className="rounded-lg bg-[#07111F] border border-[#1B2D45] overflow-hidden"
              >
                <button
                  type="button"
                  onClick={() => setExpandedCategory(isOpen ? null : cat.category)}
                  aria-expanded={isOpen}
                  className="w-full text-left p-3.5 hover:bg-[#1E2F49]/50 transition-colors space-y-2"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2 min-w-0">
                      <span className="text-xs font-semibold text-[#F5F7FA] truncate">{cat.label}</span>
                      {cat.provisional_weight && (
                        <span className="px-1.5 py-0.5 rounded bg-[#0C1828] border border-[#334155] font-mono text-[11px] text-[#9AA9BA]">
                          PROVISIONAL {Math.round(cat.weight * 100)}%
                        </span>
                      )}
                    </div>
                    <div className="flex items-center gap-2 shrink-0">
                      <span className={`px-2 py-0.5 rounded border font-mono text-[10px] font-semibold ${stBadge.className}`}>
                        {stBadge.label}
                      </span>
                      <span className="font-mono text-xs text-[#F5F7FA]">
                        {cat.points_earned.toFixed(1)}/{cat.max_points.toFixed(0)}
                      </span>
                      {isOpen ? (
                        <ChevronUp className="w-3.5 h-3.5 text-[#9AA9BA]" />
                      ) : (
                        <ChevronDown className="w-3.5 h-3.5 text-[#9AA9BA]" />
                      )}
                    </div>
                  </div>

                  <div className="h-1.5 w-full rounded-full bg-[#040812] overflow-hidden">
                    <div
                      className={`h-full rounded-full ${
                        cat.status === "FAILED"
                          ? "bg-[#F87171]"
                          : cat.status === "VERIFIED"
                          ? "bg-[#22C55E]"
                          : cat.status === "INCONCLUSIVE"
                          ? "bg-[#FBBF24]"
                          : "bg-[#475569]"
                      }`}
                      style={{ width: clampBarWidth(pct) }}
                    />
                  </div>

                  <p className="text-[11px] text-[#CBD5E1]">{cat.explanation}</p>
                  <p className="text-[11px] text-[#9AA9BA]">
                    <span className="text-[#CBD5E1] font-medium">Unverified:</span> {cat.what_remains_unverified}
                  </p>
                </button>

                {isOpen && (
                  <div className="border-t border-[#1B2D45] bg-[#040812]/60 p-3 space-y-2">
                    <div className="text-[10px] text-[#9AA9BA]">{cat.weight_justification}</div>
                    {catExtra.display_note && (
                      <div className="rounded border border-[#22C55E]/30 bg-[#22C55E]/5 px-2.5 py-1.5 text-[11px] text-[#CBD5E1]">
                        {catExtra.display_note}
                      </div>
                    )}
                    {Array.isArray(catExtra.integrity_breakdown) && catExtra.integrity_breakdown.length > 0 && (
                      <ul className="space-y-1.5">
                        {catExtra.integrity_breakdown.map((chk) => {
                          const cb = getTrustEvidenceStatusBadge(chk.status);
                          return (
                            <li
                              key={chk.check}
                              className="rounded border border-[#1B2D45] bg-[#07111F] p-2 text-[11px] space-y-0.5"
                            >
                              <div className="flex flex-wrap items-center justify-between gap-2">
                                <span className="font-medium text-[#F5F7FA]">{chk.check}</span>
                                <span className={`px-1.5 py-0.5 rounded border font-mono text-[10px] font-semibold ${cb.className}`}>
                                  {cb.label}
                                </span>
                              </div>
                              <p className="text-[#9AA9BA]">{chk.detail}</p>
                            </li>
                          );
                        })}
                      </ul>
                    )}
                    {catExtra.marksheet_consistency && (() => {
                      const msBadge = getTrustEvidenceStatusBadge(catExtra.marksheet_consistency.outcome);
                      return (
                      <div className="rounded border border-[#55D6C2]/30 bg-[#07111F] p-2.5 text-[11px] space-y-1">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <span className="font-semibold text-[#F5F7FA]">Educational Marksheet Internal Consistency</span>
                          <span className={`px-1.5 py-0.5 rounded border font-mono text-[10px] font-semibold ${msBadge.className}`}>
                            {msBadge.label}
                          </span>
                        </div>
                        <p className="text-[#CBD5E1]">{catExtra.marksheet_consistency.explanation}</p>
                        <div className="font-mono text-[10px] text-[#9AA9BA]">
                          Core fields: {catExtra.marksheet_consistency.core_fields_present_count}/{catExtra.marksheet_consistency.core_fields_total}
                          {" · "}Arithmetic: {catExtra.marksheet_consistency.total_arithmetic_check}
                          {" · "}Trusted ref check: {catExtra.marksheet_consistency.trusted_comparison_status}
                        </div>
                      </div>
                      );
                    })()}
                    {catExtra.forensic_interpretation && (
                      <div className="rounded border border-[#D6B36A]/30 bg-[#07111F] p-2.5 text-[11px] space-y-1.5">
                        <div className="font-semibold text-[#F0D9A3]">{catExtra.forensic_interpretation}</div>
                        {catExtra.method_summaries && (
                          <div className="grid grid-cols-1 gap-1.5">
                            {Object.entries(catExtra.method_summaries).map(([mk, mv]) => (
                              <div key={mk} className="text-[10px] text-[#CBD5E1]">
                                <span className="font-mono uppercase text-[#F5F7FA]">{mk}</span>: {mv.status || "N/A"} —{" "}
                                <span className="text-[#9AA9BA]">{mv.limitation}</span>
                              </div>
                            ))}
                          </div>
                        )}
                      </div>
                    )}
                    {catItems.length === 0 ? (
                      <div className="text-[11px] text-[#9AA9BA]">No individual evidence items recorded.</div>
                    ) : (
                      <ul className="space-y-2">
                        {catItems.map((ev) => {
                          const evBadge = getTrustEvidenceStatusBadge(ev.verification_status);
                          return (
                            <li
                              key={ev.evidence_id}
                              className="rounded border border-[#1B2D45] bg-[#07111F] p-2.5 text-[11px] space-y-1"
                            >
                              <div className="flex flex-wrap items-center justify-between gap-2">
                                <span className="font-mono font-semibold text-[#F5F7FA]">
                                  {ev.verification_method}
                                </span>
                                <span
                                  className={`px-1.5 py-0.5 rounded border font-mono text-[11px] font-semibold ${evBadge.className}`}
                                >
                                  {evBadge.label}
                                </span>
                              </div>
                              <p className="text-[#CBD5E1]">{ev.reason}</p>
                              <div className="flex flex-wrap gap-x-3 gap-y-0.5 font-mono text-[10px] text-[#9AA9BA]">
                                <span>ID: {ev.evidence_id}</span>
                                <span>RELIABILITY: {ev.reliability_classification}</span>
                                <span>CRYPTO: {ev.cryptographic_verification ? "YES" : "NO"}</span>
                                <span>INDEPENDENT: {ev.independent_verification ? "YES" : "NO"}</span>
                              </div>
                              {ev.limitations && ev.limitations.length > 0 && (
                                <p className="text-[10px] text-[#9AA9BA]">
                                  Limitation: {ev.limitations.join(" ")}
                                </p>
                              )}
                            </li>
                          );
                        })}
                      </ul>
                    )}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      </div>

      {/* Limitations */}
      {assessment.limitations && assessment.limitations.length > 0 && (
        <div className="rounded-lg bg-[#07111F] border border-[#1B2D45] p-3.5 space-y-1.5">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-[#9AA9BA]">
            Methodological Limitations & Disclosures
          </h3>
          <ul className="list-disc pl-4 space-y-1 text-[11px] text-[#CBD5E1]">
            {assessment.limitations.map((lim, idx) => (
              <li key={idx}>{lim}</li>
            ))}
          </ul>
        </div>
      )}

      {/* Assessment History */}
      <div className="rounded-lg bg-[#07111F] border border-[#1B2D45] p-3.5 space-y-2.5">
        <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-[#9AA9BA]">
          <History className="w-3.5 h-3.5 text-[#55D6C2]" />
          <span>Immutable Assessment History ({history.length})</span>
        </div>
        {history.length === 0 ? (
          <p className="text-[11px] text-[#9AA9BA]">Only the current assessment version is recorded.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left font-mono text-[11px]">
              <thead className="text-[10px] text-[#9AA9BA] border-b border-[#1B2D45]">
                <tr>
                  <th className="py-1.5 pr-3">VER</th>
                  <th className="py-1.5 pr-3">SCORE</th>
                  <th className="py-1.5 pr-3">DELTA</th>
                  <th className="py-1.5 pr-3">BAND</th>
                  <th className="py-1.5 pr-3">COVERAGE</th>
                  <th className="py-1.5 pr-3">POLICY</th>
                  <th className="py-1.5">TIMESTAMP</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#1B2D45]/60">
                {history.map((item, idx) => {
                  const prevItem = history[idx + 1];
                  const itemBand = getTrustBandMeta(item.score_interpretation, item.authenticity_verified);
                  return (
                    <tr key={item.id} className={idx === 0 ? "text-[#F5F7FA]" : "text-[#9AA9BA]"}>
                      <td className="py-1.5 pr-3 font-semibold">v{item.version_number}</td>
                      <td className="py-1.5 pr-3">{formatTrustScoreValue(item.trust_score)}</td>
                      <td className="py-1.5 pr-3">{formatScoreDelta(item.trust_score, prevItem?.trust_score)}</td>
                      <td className="py-1.5 pr-3">{itemBand.shortLabel}</td>
                      <td className="py-1.5 pr-3">{formatPercentage(item.verification_coverage)}</td>
                      <td className="py-1.5 pr-3">{item.policy_version}</td>
                      <td className="py-1.5">{formatLocalDateTime(item.assessment_timestamp)}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </section>
  );
}

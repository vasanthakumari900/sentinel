"use client";

import React, { useEffect, useState } from "react";
import { apiRequest, ApiError, getErrorMessage } from "@/lib/api";
import { formatLocalDateTime } from "@/lib/clientHelpers";
import {
  TRUST_CATEGORY_ORDER,
  clampBarWidth,
  formatCategoryName,
  formatConfidenceBadge,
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

  const isCompleted = String(caseStatus || "").toUpperCase() === "COMPLETED";

  if (!isCompleted) {
    return (
      <section
        aria-label="Evidence-Based Trust Assessment"
        className="rounded-xl bg-[#172438] border border-[#24354F] p-5"
      >
        <div className="flex items-center gap-2 text-sm font-semibold text-[#F8FAFC]">
          <Gauge className="w-4 h-4 text-[#06B6D4]" />
          <span>Evidence-Based Trust Assessment</span>
        </div>
        <p className="mt-2 text-xs text-[#94A3B8]">
          Trust assessment is generated after screening completes. No assessment has been recorded yet.
        </p>
      </section>
    );
  }

  if (loading) {
    return (
      <section
        aria-label="Evidence-Based Trust Assessment"
        className="rounded-xl bg-[#172438] border border-[#24354F] p-5"
      >
        <div className="flex items-center gap-2 text-sm font-semibold text-[#F8FAFC]">
          <Gauge className="w-4 h-4 text-[#06B6D4] animate-pulse" />
          <span>Evidence-Based Trust Assessment</span>
        </div>
        <p className="mt-2 text-xs text-[#94A3B8]">Loading evidence-based trust intelligence...</p>
      </section>
    );
  }

  if (errorMsg) {
    return (
      <section
        aria-label="Evidence-Based Trust Assessment"
        className="rounded-xl bg-[#172438] border border-[#EF4444]/40 p-5"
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
        className="rounded-xl bg-[#172438] border border-[#24354F] p-5"
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2 text-sm font-semibold text-[#F8FAFC]">
            <Gauge className="w-4 h-4 text-[#06B6D4]" />
            <span>Evidence-Based Trust Assessment</span>
          </div>
          <span className="px-2 py-0.5 rounded border border-[#334155] bg-[#111C2E] font-mono text-[10px] text-[#94A3B8]">
            LEGACY CASE
          </span>
        </div>
        <p className="mt-2 text-xs text-[#94A3B8]">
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
      className="rounded-xl bg-[#172438] border border-[#24354F] p-5 space-y-5"
    >
      {/* Header & Summary */}
      <div className="flex flex-col lg:flex-row lg:items-start lg:justify-between gap-4 border-b border-[#24354F] pb-4">
        <div className="space-y-1.5">
          <div className="flex flex-wrap items-center gap-2">
            <Gauge className="w-5 h-5 text-[#06B6D4]" />
            <h2 className="text-base font-semibold text-[#F8FAFC]">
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
                  ? "bg-[#10B981]/15 text-[#34D399] border-[#10B981]/40"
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
          <p className="text-xs text-[#94A3B8] max-w-3xl">{band.description}</p>
          <div className="flex flex-wrap items-center gap-x-4 gap-y-1 pt-1 font-mono text-[11px] text-[#94A3B8]">
            <span>
              VERSION: <strong className="text-[#F8FAFC]">v{assessment.version_number}</strong>
            </span>
            <span>
              POLICY: <strong className="text-[#F8FAFC]">{assessment.policy_version}</strong>
            </span>
            <span>
              ENGINE: <strong className="text-[#F8FAFC]">{assessment.engine_version}</strong>
            </span>
            <span>
              ASSESSED: <strong className="text-[#F8FAFC]">{formatLocalDateTime(assessment.assessment_timestamp)}</strong>
            </span>
          </div>
        </div>

        <div className="shrink-0 rounded-xl bg-[#111C2E] border border-[#24354F] px-5 py-3 min-w-[160px] text-center">
          <div className="font-mono text-[10px] uppercase tracking-wider text-[#94A3B8]">
            Evidence Score
          </div>
          <div className="mt-1 font-mono text-3xl font-bold text-[#F8FAFC]">
            {formatTrustScoreValue(assessment.trust_score)}
            {assessment.trust_score !== null && (
              <span className="text-sm font-normal text-[#94A3B8]"> / 100</span>
            )}
          </div>
          <div className="mt-1 text-[10px] text-[#94A3B8]">{band.label}</div>
        </div>
      </div>

      {/* Explicit Phase B Authority Notice */}
      {conf.explanation && (
        <div className="flex items-start gap-2 rounded-lg bg-[#EF4444]/10 border border-[#EF4444]/40 px-3 py-2 text-xs text-[#FCA5A5]">
          <AlertCircle className="w-4 h-4 text-[#F87171] shrink-0 mt-0.5" />
          <span>{conf.explanation}</span>
        </div>
      )}
      <div className="flex items-start gap-2 rounded-lg bg-[#111C2E] border border-[#3B82F6]/30 px-3 py-2 text-xs text-[#CBD5E1]">
        <Info className="w-4 h-4 text-[#3B82F6] shrink-0 mt-0.5" />
        <span>
          This score measures available evidence support under <strong>provisional weights</strong> — it is{" "}
          <strong>not</strong> a probability of authenticity and never overrides the Phase B{" "}
          <span className="font-mono">PASS / REVIEW / FAIL</span> decision framework. Separate from the V9 risk index.
        </span>
      </div>

      {/* Coverage vs Completeness */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <div className="rounded-lg bg-[#111C2E] border border-[#24354F] p-4 space-y-2">
          <div className="flex items-center justify-between text-xs">
            <span className="font-medium text-[#F8FAFC]">Verification Coverage</span>
            <span className="font-mono font-semibold text-[#06B6D4]">
              {formatPercentage(assessment.verification_coverage)}
            </span>
          </div>
          <div className="h-2 w-full rounded-full bg-[#0B1220] overflow-hidden">
            <div
              className="h-full rounded-full bg-[#06B6D4] transition-all"
              style={{ width: clampBarWidth(assessment.verification_coverage) }}
            />
          </div>
          <p className="text-[11px] text-[#94A3B8]">
            Verified applicable checks only ({cov.verified_count ?? 0} of {cov.applicable_count ?? 0}). Missing and
            inconclusive items never count as verified coverage.
          </p>
        </div>

        <div className="rounded-lg bg-[#111C2E] border border-[#24354F] p-4 space-y-2">
          <div className="flex items-center justify-between text-xs">
            <span className="font-medium text-[#F8FAFC]">Evidence Completeness</span>
            <span className="font-mono font-semibold text-[#3B82F6]">
              {formatPercentage(assessment.evidence_completeness)}
            </span>
          </div>
          <div className="h-2 w-full rounded-full bg-[#0B1220] overflow-hidden">
            <div
              className="h-full rounded-full bg-[#3B82F6] transition-all"
              style={{ width: clampBarWidth(assessment.evidence_completeness) }}
            />
          </div>
          <p className="text-[11px] text-[#94A3B8]">
            Conclusive determinations (VERIFIED + FAILED = {(cov.verified_count ?? 0) + (cov.failed_count ?? 0)} of{" "}
            {cov.applicable_count ?? 0}).
          </p>
        </div>
      </div>

      {/* Status Counts & Missing Categories */}
      <div className="flex flex-wrap items-center gap-2 text-[11px] font-mono">
        <span className="px-2 py-1 rounded border bg-[#10B981]/10 border-[#10B981]/30 text-[#34D399]">
          VERIFIED: {cov.verified_count ?? 0}
        </span>
        <span className="px-2 py-1 rounded border bg-[#EF4444]/10 border-[#EF4444]/30 text-[#F87171]">
          FAILED: {cov.failed_count ?? 0}
        </span>
        <span className="px-2 py-1 rounded border bg-[#F59E0B]/10 border-[#F59E0B]/30 text-[#FBBF24]">
          INCONCLUSIVE: {cov.inconclusive_count ?? 0}
        </span>
        <span className="px-2 py-1 rounded border bg-[#64748B]/10 border-[#64748B]/30 text-[#CBD5E1]">
          NOT AVAILABLE: {cov.not_available_count ?? 0}
        </span>
        <span className="px-2 py-1 rounded border bg-[#111C2E] border-[#334155] text-[#94A3B8]">
          NOT APPLICABLE: {cov.not_applicable_count ?? 0}
        </span>
        {missingCats.length > 0 && (
          <span className="text-[#94A3B8] ml-1">
            Missing categories: {missingCats.map(formatCategoryName).join(", ")}
          </span>
        )}
      </div>

      {/* 7-Category Breakdown */}
      <div className="space-y-2.5">
        <div className="flex items-center justify-between">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-[#94A3B8]">
            Category Breakdown (7 Categories, Provisional Weights)
          </h3>
          <span className="font-mono text-[10px] text-[#94A3B8]">
            Click a category to inspect evidence items
          </span>
        </div>

        <div className="grid grid-cols-1 xl:grid-cols-2 gap-3">
          {orderedCategories.map((cat) => {
            const stBadge = getTrustEvidenceStatusBadge(cat.status);
            const catItems = itemsByCategory.get(cat.category) || [];
            const isOpen = expandedCategory === cat.category;
            const pct = cat.max_points > 0 ? (cat.points_earned / cat.max_points) * 100 : 0;

            return (
              <div
                key={cat.category}
                className="rounded-lg bg-[#111C2E] border border-[#24354F] overflow-hidden"
              >
                <button
                  type="button"
                  onClick={() => setExpandedCategory(isOpen ? null : cat.category)}
                  aria-expanded={isOpen}
                  className="w-full text-left p-3.5 hover:bg-[#1E2F49]/50 transition-colors space-y-2"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2 min-w-0">
                      <span className="text-xs font-semibold text-[#F8FAFC] truncate">{cat.label}</span>
                      {cat.provisional_weight && (
                        <span className="px-1.5 py-0.5 rounded bg-[#172438] border border-[#334155] font-mono text-[11px] text-[#94A3B8]">
                          PROVISIONAL {Math.round(cat.weight * 100)}%
                        </span>
                      )}
                    </div>
                    <div className="flex items-center gap-2 shrink-0">
                      <span className={`px-2 py-0.5 rounded border font-mono text-[10px] font-semibold ${stBadge.className}`}>
                        {stBadge.label}
                      </span>
                      <span className="font-mono text-xs text-[#F8FAFC]">
                        {cat.points_earned.toFixed(1)}/{cat.max_points.toFixed(0)}
                      </span>
                      {isOpen ? (
                        <ChevronUp className="w-3.5 h-3.5 text-[#94A3B8]" />
                      ) : (
                        <ChevronDown className="w-3.5 h-3.5 text-[#94A3B8]" />
                      )}
                    </div>
                  </div>

                  <div className="h-1.5 w-full rounded-full bg-[#0B1220] overflow-hidden">
                    <div
                      className={`h-full rounded-full ${
                        cat.status === "FAILED"
                          ? "bg-[#EF4444]"
                          : cat.status === "VERIFIED"
                          ? "bg-[#10B981]"
                          : cat.status === "INCONCLUSIVE"
                          ? "bg-[#F59E0B]"
                          : "bg-[#475569]"
                      }`}
                      style={{ width: clampBarWidth(pct) }}
                    />
                  </div>

                  <p className="text-[11px] text-[#CBD5E1]">{cat.explanation}</p>
                  <p className="text-[11px] text-[#94A3B8]">
                    <span className="text-[#CBD5E1] font-medium">Unverified:</span> {cat.what_remains_unverified}
                  </p>
                </button>

                {isOpen && (
                  <div className="border-t border-[#24354F] bg-[#0B1220]/60 p-3 space-y-2">
                    <div className="text-[10px] text-[#94A3B8]">{cat.weight_justification}</div>
                    {catItems.length === 0 ? (
                      <div className="text-[11px] text-[#94A3B8]">No individual evidence items recorded.</div>
                    ) : (
                      <ul className="space-y-2">
                        {catItems.map((ev) => {
                          const evBadge = getTrustEvidenceStatusBadge(ev.verification_status);
                          return (
                            <li
                              key={ev.evidence_id}
                              className="rounded border border-[#24354F] bg-[#111C2E] p-2.5 text-[11px] space-y-1"
                            >
                              <div className="flex flex-wrap items-center justify-between gap-2">
                                <span className="font-mono font-semibold text-[#F8FAFC]">
                                  {ev.verification_method}
                                </span>
                                <span
                                  className={`px-1.5 py-0.5 rounded border font-mono text-[11px] font-semibold ${evBadge.className}`}
                                >
                                  {evBadge.label}
                                </span>
                              </div>
                              <p className="text-[#CBD5E1]">{ev.reason}</p>
                              <div className="flex flex-wrap gap-x-3 gap-y-0.5 font-mono text-[10px] text-[#94A3B8]">
                                <span>ID: {ev.evidence_id}</span>
                                <span>RELIABILITY: {ev.reliability_classification}</span>
                                <span>CRYPTO: {ev.cryptographic_verification ? "YES" : "NO"}</span>
                                <span>INDEPENDENT: {ev.independent_verification ? "YES" : "NO"}</span>
                              </div>
                              {ev.limitations && ev.limitations.length > 0 && (
                                <p className="text-[10px] text-[#94A3B8]">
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
        <div className="rounded-lg bg-[#111C2E] border border-[#24354F] p-3.5 space-y-1.5">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-[#94A3B8]">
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
      <div className="rounded-lg bg-[#111C2E] border border-[#24354F] p-3.5 space-y-2.5">
        <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-[#94A3B8]">
          <History className="w-3.5 h-3.5 text-[#06B6D4]" />
          <span>Immutable Assessment History ({history.length})</span>
        </div>
        {history.length === 0 ? (
          <p className="text-[11px] text-[#94A3B8]">Only the current assessment version is recorded.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left font-mono text-[11px]">
              <thead className="text-[10px] text-[#94A3B8] border-b border-[#24354F]">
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
              <tbody className="divide-y divide-[#24354F]/60">
                {history.map((item, idx) => {
                  const prevItem = history[idx + 1];
                  const itemBand = getTrustBandMeta(item.score_interpretation, item.authenticity_verified);
                  return (
                    <tr key={item.id} className={idx === 0 ? "text-[#F8FAFC]" : "text-[#94A3B8]"}>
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

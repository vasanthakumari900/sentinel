"use client";

import React, { useCallback, useEffect, useState } from "react";
import { AlertTriangle, History, Lock, RefreshCw, ShieldAlert, ShieldCheck, X } from "lucide-react";
import { apiRequest, getErrorMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import {
  canWithdrawConsent,
  formatConsentTimestamp,
  getConsentStatusMeta,
  getDisposalSummaryRows,
  getErasureStatusMeta,
  getFailedArtifactLines,
  getLegalHoldScopeLabel,
  getWithdrawalOutcomeMeta,
} from "@/lib/consentDisplay";
import type {
  BiometricConsentEventItem,
  BiometricConsentStatusResponse,
  BiometricConsentWithdrawResponse,
} from "@/lib/types";

interface ConsentBundle {
  status: BiometricConsentStatusResponse;
  events: BiometricConsentEventItem[];
}

async function fetchConsentBundle(caseId: string): Promise<ConsentBundle> {
  const [statusData, eventData] = await Promise.all([
    apiRequest<BiometricConsentStatusResponse>(`/api/v1/cases/${caseId}/biometric-consent`),
    apiRequest<BiometricConsentEventItem[]>(`/api/v1/cases/${caseId}/biometric-consent/events`),
  ]);
  return { status: statusData, events: Array.isArray(eventData) ? eventData : [] };
}

interface BiometricConsentPanelProps {
  caseId: string;
  createdBy?: string | null;
  assignedTo?: string | null;
  onConsentChanged?: () => void;
}

export default function BiometricConsentPanel({
  caseId,
  createdBy,
  assignedTo,
  onConsentChanged,
}: BiometricConsentPanelProps) {
  const { user } = useAuth();
  const [consent, setConsent] = useState<BiometricConsentStatusResponse | null>(null);
  const [events, setEvents] = useState<BiometricConsentEventItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [refreshing, setRefreshing] = useState(false);

  const [confirmOpen, setConfirmOpen] = useState(false);
  const [reason, setReason] = useState("");
  const [withdrawing, setWithdrawing] = useState(false);
  const [withdrawError, setWithdrawError] = useState("");
  const [outcome, setOutcome] = useState<BiometricConsentWithdrawResponse | null>(null);

  const loadConsent = useCallback(
    async (background = false) => {
      if (!caseId) return;
      if (background) {
        setRefreshing(true);
      }
      try {
        const bundle = await fetchConsentBundle(caseId);
        setConsent(bundle.status);
        setEvents(bundle.events);
        setLoadError("");
      } catch (err: unknown) {
        setLoadError(getErrorMessage(err, "Failed to load biometric consent state."));
      } finally {
        setLoading(false);
        setRefreshing(false);
      }
    },
    [caseId]
  );

  useEffect(() => {
    let active = true;
    if (!caseId) {
      return;
    }
    fetchConsentBundle(caseId)
      .then((bundle) => {
        if (!active) return;
        setConsent(bundle.status);
        setEvents(bundle.events);
        setLoadError("");
      })
      .catch((err: unknown) => {
        if (!active) return;
        setLoadError(getErrorMessage(err, "Failed to load biometric consent state."));
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [caseId]);

  const state = consent?.consent_state;
  const consentMeta = getConsentStatusMeta(state?.biometric_consent_status);
  const erasureMeta = getErasureStatusMeta(state?.biometric_erasure_status);
  const legalHoldLabel = getLegalHoldScopeLabel(consent?.legal_hold_scope, consent?.legal_hold_active);

  const permission = canWithdrawConsent({
    role: user?.role,
    userId: user?.id,
    createdBy,
    assignedTo,
  });

  const isWithdrawn = consentMeta.isWithdrawn;
  const canRetryErasure = isWithdrawn && Boolean(state?.biometric_erasure_status === "PARTIAL_FAILURE");
  const canOpenDialog = permission.allowed && !loading && Boolean(consent) && (!isWithdrawn || canRetryErasure);

  const withdrawLabel = canRetryErasure ? "RETRY ERASURE DISPOSAL" : "WITHDRAW CONSENT";
  const withdrawDisabledReason = !permission.allowed
    ? permission.reason
    : !consent
    ? "Consent state is unavailable."
    : isWithdrawn && !canRetryErasure
    ? "Consent is already withdrawn for this case."
    : "";

  const handleWithdraw = async () => {
    setWithdrawing(true);
    setWithdrawError("");
    try {
      const trimmedReason = reason.trim();
      const result = await apiRequest<BiometricConsentWithdrawResponse>(
        `/api/v1/cases/${caseId}/biometric-consent/withdraw`,
        {
          method: "POST",
          body: JSON.stringify({ reason: trimmedReason ? trimmedReason : null }),
        }
      );
      setOutcome(result);
      setConfirmOpen(false);
      setReason("");
      await loadConsent(true);
      onConsentChanged?.();
    } catch (err: unknown) {
      setWithdrawError(getErrorMessage(err, "Biometric consent withdrawal failed."));
    } finally {
      setWithdrawing(false);
    }
  };

  const outcomeMeta = outcome ? getWithdrawalOutcomeMeta(outcome) : null;
  const failedArtifactLines = outcome ? getFailedArtifactLines(outcome.disposal_summary) : [];

  return (
    <div className="p-6 rounded-xl bg-[#172438] border border-[#24354F] space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#24354F] pb-3">
        <div className="flex items-start space-x-2">
          {consentMeta.isGranted ? (
            <ShieldCheck className="w-4 h-4 text-[#10B981] mt-0.5" />
          ) : (
            <ShieldAlert className="w-4 h-4 text-[#F59E0B] mt-0.5" />
          )}
          <div>
            <h2 className="text-xs font-mono font-bold text-white uppercase tracking-wider">
              BIOMETRIC CONSENT STATUS
            </h2>
            <p className="text-[11px] font-mono text-[#94A3B8] mt-0.5">
              Case-scoped consent lifecycle, immutable event history, and erasure state.
            </p>
          </div>
        </div>
        <button
          onClick={() => loadConsent(true)}
          disabled={refreshing}
          className="flex items-center space-x-1.5 px-3 py-1.5 rounded border border-[#24354F] bg-[#0F1A2C] font-mono text-[11px] text-[#CBD5E1] hover:text-[#F8FAFC] hover:border-[#334B6E] transition disabled:opacity-50"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${refreshing ? "animate-spin" : ""}`} />
          <span>REFRESH</span>
        </button>
      </div>

      {loading && (
        <div className="p-4 rounded-lg bg-[#0F1A2C] border border-[#24354F] font-mono text-xs text-[#94A3B8]">
          LOADING CONSENT STATE...
        </div>
      )}

      {!loading && loadError && (
        <div className="p-4 rounded-lg bg-[#EF4444]/15 border border-[#EF4444]/40 font-mono text-xs text-red-200">
          {loadError}
        </div>
      )}

      {!loading && !loadError && consent && state && (
        <div className="space-y-4">
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3 font-mono text-xs">
            <div className="p-3 rounded-lg bg-[#0F1A2C] border border-[#24354F]">
              <div className="text-[10px] text-[#94A3B8] uppercase">CONSENT STATUS</div>
              <div className="mt-1">
                <span className={`px-2 py-0.5 rounded border text-[10px] font-bold ${consentMeta.badgeStyle}`}>
                  {consentMeta.label}
                </span>
              </div>
              <div className="text-[10px] text-[#94A3B8] mt-1.5 leading-relaxed">{consentMeta.description}</div>
            </div>

            <div className="p-3 rounded-lg bg-[#0F1A2C] border border-[#24354F]">
              <div className="text-[10px] text-[#94A3B8] uppercase">CONSENT VERSION</div>
              <div className="text-base font-bold text-white mt-0.5">
                {Number.isFinite(state.biometric_consent_version)
                  ? `V${state.biometric_consent_version}`
                  : "UNKNOWN"}
              </div>
              <div className="text-[10px] text-[#94A3B8]">Monotonic lifecycle version for this case</div>
            </div>

            <div className="p-3 rounded-lg bg-[#0F1A2C] border border-[#24354F]">
              <div className="text-[10px] text-[#94A3B8] uppercase">CONSENT GRANTED AT</div>
              <div className="text-[#E2E8F0] font-semibold mt-0.5 text-[11px]">
                {formatConsentTimestamp(state.biometric_consent_at)}
              </div>
              <div className="text-[10px] text-[#94A3B8] break-all">
                GRANTED BY: {state.biometric_consent_granted_by || "NOT RECORDED"}
              </div>
            </div>

            <div className="p-3 rounded-lg bg-[#0F1A2C] border border-[#24354F]">
              <div className="text-[10px] text-[#94A3B8] uppercase">ERASURE STATUS</div>
              <div className="mt-1">
                <span className={`px-2 py-0.5 rounded border text-[10px] font-bold ${erasureMeta.badgeStyle}`}>
                  {erasureMeta.label}
                </span>
              </div>
              <div className="text-[10px] text-[#94A3B8] mt-1.5 leading-relaxed">{erasureMeta.description}</div>
            </div>

            <div className="p-3 rounded-lg bg-[#0F1A2C] border border-[#24354F]">
              <div className="text-[10px] text-[#94A3B8] uppercase">LEGAL HOLD</div>
              <div
                className={`font-bold mt-0.5 text-[11px] ${
                  consent.legal_hold_active ? "text-[#FCD34D]" : "text-[#E2E8F0]"
                }`}
              >
                {legalHoldLabel}
              </div>
              <div className="text-[10px] text-[#94A3B8] leading-relaxed">
                Held biometric artifacts stay preserved with restricted access.
              </div>
            </div>

            <div className="p-3 rounded-lg bg-[#0F1A2C] border border-[#24354F]">
              <div className="text-[10px] text-[#94A3B8] uppercase">BIOMETRIC PROCESSING</div>
              <div
                className={`font-bold mt-0.5 text-[11px] ${
                  consent.biometric_processing_allowed ? "text-[#10B981]" : "text-[#FCD34D]"
                }`}
              >
                {consent.biometric_processing_allowed ? "ALLOWED" : "BLOCKED"}
              </div>
              <div className="text-[10px] text-[#94A3B8]">
                ACTIVE SELFIES: {consent.active_selfie_count} • ERASED/DELETED: {consent.deleted_selfie_count}
              </div>
            </div>

            {isWithdrawn && (
              <div className="p-3 rounded-lg bg-[#0F1A2C] border border-[#24354F]">
                <div className="text-[10px] text-[#94A3B8] uppercase">WITHDRAWN AT</div>
                <div className="text-[#E2E8F0] font-semibold mt-0.5 text-[11px]">
                  {formatConsentTimestamp(state.biometric_consent_withdrawn_at)}
                </div>
                <div className="text-[10px] text-[#94A3B8] break-all">
                  WITHDRAWN BY: {state.biometric_consent_withdrawn_by || "NOT RECORDED"}
                </div>
              </div>
            )}

            {isWithdrawn && state.biometric_consent_withdrawal_reason && (
              <div className="p-3 rounded-lg bg-[#0F1A2C] border border-[#24354F] sm:col-span-2">
                <div className="text-[10px] text-[#94A3B8] uppercase">WITHDRAWAL REASON</div>
                <div className="text-[#CBD5E1] mt-0.5 text-[11px] leading-relaxed break-words">
                  {state.biometric_consent_withdrawal_reason}
                </div>
              </div>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <button
              onClick={() => {
                setWithdrawError("");
                setConfirmOpen(true);
              }}
              disabled={!canOpenDialog}
              title={withdrawDisabledReason || undefined}
              className={`flex items-center space-x-2 px-4 py-2 rounded-lg font-mono text-xs font-bold transition border ${
                canRetryErasure
                  ? "bg-amber-500 text-black border-amber-500 hover:bg-amber-400"
                  : "bg-red-600 text-white border-red-600 hover:bg-red-500"
              } disabled:opacity-40 disabled:cursor-not-allowed`}
            >
              <Lock className="w-3.5 h-3.5" />
              <span>{withdrawLabel}</span>
            </button>
            {withdrawDisabledReason && (
              <span className="font-mono text-[11px] text-[#94A3B8]">{withdrawDisabledReason}</span>
            )}
          </div>

          {outcome && outcomeMeta && (
            <div className={`p-4 rounded-lg border font-mono text-xs space-y-2 ${outcomeMeta.panelStyle}`}>
              <div className="flex items-start space-x-2">
                {outcomeMeta.severity === "SUCCESS" ? (
                  <ShieldCheck className="w-4 h-4 mt-0.5 shrink-0" />
                ) : (
                  <AlertTriangle className="w-4 h-4 mt-0.5 shrink-0" />
                )}
                <div className="space-y-1">
                  <div className="font-bold">{outcomeMeta.headline}</div>
                  <div className="text-[11px] leading-relaxed">{outcome.erasure_note}</div>
                  <div className="text-[11px] opacity-90">
                    VERSION V{outcome.biometric_consent_version} • ERASURE:{" "}
                    {getErasureStatusMeta(outcome.biometric_erasure_status).label} •{" "}
                    {outcomeMeta.isIdempotentReplay ? "IDEMPOTENT REPLAY" : "NEW TRANSITION"}
                  </div>
                  <div className="text-[11px] opacity-90">
                    LEGAL HOLD: {getLegalHoldScopeLabel(outcome.legal_hold_scope, outcome.legal_hold_active)}
                  </div>
                </div>
              </div>

              <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 pt-1">
                {getDisposalSummaryRows(outcome.disposal_summary).map((row) => (
                  <div key={row.label} className="p-2 rounded bg-[#0B1220]/50 border border-[#24354F]">
                    <div className="text-[11px] opacity-70 uppercase">{row.label}</div>
                    <div
                      className={`text-sm font-bold ${
                        row.tone === "failed" && row.value > 0
                          ? "text-[#FCA5A5]"
                          : row.tone === "held" && row.value > 0
                          ? "text-[#FCD34D]"
                          : "text-white"
                      }`}
                    >
                      {row.value}
                    </div>
                  </div>
                ))}
              </div>

              {failedArtifactLines.length > 0 && (
                <div className="pt-1 space-y-1">
                  <div className="text-[10px] uppercase opacity-80">FAILED ARTIFACTS</div>
                  {failedArtifactLines.map((line, idx) => (
                    <div key={idx} className="text-[11px] break-words">
                      • {line}
                    </div>
                  ))}
                </div>
              )}

              <div className="text-[10px] opacity-70">
                UPDATED CASE RISK: {outcome.updated_case_risk.final_risk_level}
                {outcome.updated_case_risk.trust_score !== null &&
                outcome.updated_case_risk.trust_score !== undefined
                  ? ` • TRUST SCORE ${outcome.updated_case_risk.trust_score}`
                  : " • TRUST SCORE NOT SCORED"}
              </div>
            </div>
          )}

          {withdrawError && (
            <div className="p-4 rounded-lg bg-[#EF4444]/15 border border-[#EF4444]/40 font-mono text-xs text-red-200">
              {withdrawError}
            </div>
          )}

          <div className="space-y-2">
            <div className="flex items-center space-x-2 text-[11px] font-mono font-bold text-[#CBD5E1] uppercase">
              <History className="w-3.5 h-3.5" />
              <span>CONSENT EVENT HISTORY ({events.length})</span>
            </div>
            {events.length === 0 ? (
              <div className="p-4 rounded-lg bg-[#0F1A2C] border border-[#24354F] font-mono text-xs text-[#94A3B8]">
                No consent events recorded for this case.
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left font-mono text-xs border-collapse">
                  <thead>
                    <tr className="border-b border-[#24354F] text-[10px] text-[#94A3B8] uppercase">
                      <th className="py-2 pr-3">VERSION</th>
                      <th className="py-2 pr-3">ACTION</th>
                      <th className="py-2 pr-3">TRANSITION</th>
                      <th className="py-2 pr-3">ACTOR</th>
                      <th className="py-2 pr-3">REASON</th>
                      <th className="py-2 pr-3">RETENTION</th>
                      <th className="py-2 pr-3">LEGAL HOLD</th>
                      <th className="py-2">TIMESTAMP</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#24354F]/80 text-[11px]">
                    {events.map((evt) => (
                      <tr key={evt.id} className="align-top hover:bg-[#1E2F4A]/40">
                        <td className="py-2.5 pr-3 text-white font-semibold whitespace-nowrap">V{evt.consent_version}</td>
                        <td className="py-2.5 pr-3 whitespace-nowrap">
                          <span
                            className={`px-2 py-0.5 rounded border text-[10px] font-bold ${
                              evt.action === "GRANTED"
                                ? "bg-[#10B981]/15 text-[#10B981] border-[#10B981]/40"
                                : "bg-[#EF4444]/15 text-[#FCA5A5] border-[#EF4444]/40"
                            }`}
                          >
                            {evt.action}
                          </span>
                        </td>
                        <td className="py-2.5 pr-3 text-[#CBD5E1] whitespace-nowrap">
                          {evt.status_before} → {evt.status_after}
                        </td>
                        <td className="py-2.5 pr-3 text-[#94A3B8] break-all">{evt.actor_user_id || "NOT RECORDED"}</td>
                        <td className="py-2.5 pr-3 text-[#CBD5E1] min-w-[160px] break-words">
                          {evt.reason || "—"}
                        </td>
                        <td className="py-2.5 pr-3 text-[#94A3B8] whitespace-nowrap">
                          {evt.retention_action || "NONE"}
                        </td>
                        <td className="py-2.5 pr-3 whitespace-nowrap text-[#CBD5E1]">
                          {evt.legal_hold_active ? "ACTIVE" : "NO"}
                        </td>
                        <td className="py-2.5 text-[#94A3B8] whitespace-nowrap">
                          {formatConsentTimestamp(evt.created_at)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      )}

      {confirmOpen && consent && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-[#0B1220]/80"
          role="presentation"
          onClick={(e) => {
            if (e.target === e.currentTarget && !withdrawing) setConfirmOpen(false);
          }}
        >
          <div
            role="dialog"
            aria-modal="true"
            aria-labelledby="withdraw-consent-title"
            className="w-full max-w-lg p-6 rounded-xl bg-[#172438] border border-[#EF4444]/40 space-y-4 font-mono"
          >
            <div className="flex items-start justify-between gap-3">
              <div className="flex items-start space-x-2">
                <AlertTriangle className="w-5 h-5 text-[#F87171] mt-0.5 shrink-0" />
                <h3 id="withdraw-consent-title" className="text-sm font-bold text-white">
                  {canRetryErasure ? "RETRY ERASURE DISPOSAL?" : "WITHDRAW BIOMETRIC CONSENT?"}
                </h3>
              </div>
              <button
                onClick={() => setConfirmOpen(false)}
                disabled={withdrawing}
                className="p-1 rounded text-[#94A3B8] hover:text-[#F8FAFC] hover:bg-[#1E2F4A] disabled:opacity-50"
                aria-label="Close confirmation dialog"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <div className="text-xs text-[#CBD5E1] leading-relaxed space-y-2">
              <p>
                This action records a permanent consent withdrawal for case{" "}
                <span className="text-white font-bold">{caseId}</span> and blocks biometric processing.
              </p>
              <ul className="list-disc list-inside space-y-1 text-[#94A3B8]">
                <li>Biometric artifacts are deleted or scrubbed where no legal hold applies.</li>
                <li>Legally held artifacts are preserved with restricted access.</li>
                <li>The consent version increments and the event history keeps this record.</li>
                <li>Consent cannot be re-granted by this screen.</li>
              </ul>
            </div>

            <div className="space-y-1">
              <label htmlFor="withdraw-reason" className="text-[10px] text-[#94A3B8] uppercase block">
                REASON (OPTIONAL, MAX 255 CHARACTERS)
              </label>
              <textarea
                id="withdraw-reason"
                value={reason}
                onChange={(e) => setReason(e.target.value)}
                maxLength={255}
                rows={3}
                disabled={withdrawing}
                className="w-full px-3 py-2 rounded bg-[#0F1A2C] border border-[#24354F] text-xs text-white focus:border-[#475569] outline-none disabled:opacity-50"
                placeholder="Record why consent is withdrawn"
              />
              <div className="text-[10px] text-[#94A3B8] text-right">{reason.length}/255</div>
            </div>

            {withdrawError && (
              <div className="p-3 rounded bg-[#EF4444]/15 border border-[#EF4444]/40 text-[11px] text-red-200">
                {withdrawError}
              </div>
            )}

            <div className="flex flex-wrap justify-end gap-2 text-xs">
              <button
                onClick={() => setConfirmOpen(false)}
                disabled={withdrawing}
                className="px-4 py-2 rounded bg-[#0F1A2C] border border-[#334B6E] text-[#E2E8F0] hover:bg-[#24354F] disabled:opacity-50"
              >
                CANCEL
              </button>
              <button
                onClick={handleWithdraw}
                disabled={withdrawing}
                className="px-4 py-2 rounded bg-red-600 text-white font-bold hover:bg-red-500 disabled:opacity-50"
              >
                {withdrawing ? "PROCESSING..." : canRetryErasure ? "RETRY ERASURE" : "CONFIRM WITHDRAWAL"}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

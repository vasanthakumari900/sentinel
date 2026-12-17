"use client";

import React, { useCallback, useEffect, useState } from "react";
import { useParams, useRouter } from "next/navigation";
import AppShell from "@/components/AppShell";
import BiometricConsentPanel from "@/components/BiometricConsentPanel";
import CaseGovernancePanel from "@/components/CaseGovernancePanel";
import TrustScoreGauge from "@/components/TrustScoreGauge";
import ForensicViewer from "@/components/ForensicViewer";
import { apiRequest, downloadProtectedFile, fetchProtectedBlobUrl, getErrorMessage } from "@/lib/api";
import {
  formatElaStatusDisplay,
  formatNullableNumber,
  formatVerificationStatus,
  getAssuranceDisplayMeta,
  getGaugeDisplayMeta,
  getMrzCheckDigitDisplayText,
  getPillarBadgeStyle,
  getQrCryptoDisplayText,
  getSufficiencyStateLabel,
  getSyntheticRiskDisplayText,
} from "@/lib/statusDisplay";
import {
  CaseAnalysis,
  DocumentItem,
  EvidenceCheckItem,
  ExcludedDiagnosticSignal,
  LedgerRecordItem,
  PerDocumentMRZ,
  PerDocumentQR,
  ScreeningCaseItem,
} from "@/lib/types";
import {
  Download,
  Fingerprint,
  Scan,
  ArrowLeft,
  Blocks,
  Copy,
  Check,
  FileText,
  ShieldAlert,
} from "lucide-react";

type DossierTab = "FORENSICS" | "OCR" | "FACE" | "CONSISTENCY" | "BLOCKCHAIN";

const DIAGNOSTIC_ZERO_BADGE = "DIAGNOSTIC ONLY – WEIGHT 0.0 – NOT INCLUDED IN TRUST SCORE";

function formatCheckPoints(check: EvidenceCheckItem): string {
  const isMissingOrExcluded =
    !check.scoring_eligible ||
    check.outcome === "MISSING" ||
    check.availability !== "EXECUTED" ||
    check.normalized_score === null ||
    check.normalized_score === undefined ||
    check.points_earned === null ||
    check.points_earned === undefined;
  if (isMissingOrExcluded) {
    return "N/A";
  }
  return String(check.points_earned);
}

function formatTriStateFlag(value: boolean | null | undefined, yesText = "YES", noText = "NO"): string {
  if (value === true) return yesText;
  if (value === false) return noText;
  return "NOT RECORDED (LEGACY)";
}

function renderQrCard(
  qr: PerDocumentQR,
  title: string,
  assuranceLevel: string | null | undefined,
  keyProp: string
) {
  return (
    <div key={keyProp} className="p-4 rounded-xl bg-black border border-zinc-800 space-y-2 font-mono text-xs">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-zinc-800/80 pb-2">
        <span className="text-white font-bold">{title}</span>
        <span
          className={`px-2 py-0.5 rounded border text-[10px] font-bold ${getPillarBadgeStyle(
            qr.consistency_status || "NOT_PRESENT"
          )}`}
        >
          {formatVerificationStatus(qr.consistency_status || "NOT_PRESENT")}
        </span>
      </div>
      <div className="flex justify-between">
        <span className="text-zinc-400">DOCUMENT TYPE / POLICY:</span>
        <span className="text-zinc-200">
          {qr.doc_type || "UNSPECIFIED"} •{" "}
          {qr.qr_required === true ? "REQUIRED" : qr.applicable_for_doc_type ? "APPLICABLE" : "CONDITIONAL / SKIPPED"}
        </span>
      </div>
      <div className="flex justify-between">
        <span className="text-zinc-400">QR / BARCODE PRESENT:</span>
        <span className="text-white">{qr.detected ? "YES" : "NOT PRESENT"}</span>
      </div>
      <div className="flex justify-between">
        <span className="text-zinc-400">PAYLOAD DECODED:</span>
        <span className="text-white">
          {qr.payload_decoded === true ? "YES" : qr.detected ? "NO" : "NOT PRESENT"}
        </span>
      </div>
      <div className="flex justify-between">
        <span className="text-zinc-400">STRUCTURAL VALIDITY:</span>
        <span className="text-white">
          {qr.structure_valid === true ? "VALID" : qr.payload_decoded ? "INVALID / UNSTRUCTURED" : "NOT PRESENT"}
        </span>
      </div>
      <div className="flex justify-between">
        <span className="text-zinc-400">CRYPTOGRAPHIC SIGNATURE:</span>
        <span className="text-zinc-200 font-bold">
          {getQrCryptoDisplayText(qr.cryptographic_verification, assuranceLevel)}
        </span>
      </div>
      {qr.notes && <div className="text-[11px] text-zinc-400 pt-1">{qr.notes}</div>}
    </div>
  );
}

function renderMrzCard(
  mrz: PerDocumentMRZ,
  title: string,
  isCryptographicallyVerified: boolean,
  keyProp: string
) {
  const mrzAuthVerified = isCryptographicallyVerified && mrz.document_authenticity_verified === true;
  return (
    <div key={keyProp} className="p-4 rounded-xl bg-black border border-zinc-800 space-y-2 font-mono text-xs">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-zinc-800/80 pb-2">
        <span className="text-white font-bold">{title}</span>
        <span
          className={`px-2 py-0.5 rounded border text-[10px] font-bold ${getPillarBadgeStyle(
            mrz.ocr_consistency_status || (mrz.mrz_detected ? "INCONCLUSIVE" : "NOT_PRESENT")
          )}`}
        >
          {formatVerificationStatus(
            mrz.ocr_consistency_status || (mrz.mrz_detected ? "INCONCLUSIVE" : "NOT_PRESENT")
          )}
        </span>
      </div>
      <div className="flex justify-between">
        <span className="text-zinc-400">DOCUMENT TYPE / POLICY:</span>
        <span className="text-zinc-200">
          {mrz.doc_type || "UNSPECIFIED"} •{" "}
          {mrz.mrz_required === true ? "REQUIRED" : mrz.applicable_for_doc_type ? "APPLICABLE" : "NOT REQUIRED"}
        </span>
      </div>
      <div className="flex justify-between">
        <span className="text-zinc-400">MRZ ZONE DETECTED:</span>
        <span className="text-white">{mrz.mrz_detected ? "YES" : "NOT PRESENT"}</span>
      </div>
      <div className="flex justify-between">
        <span className="text-zinc-400">FORMAT:</span>
        <span className="text-zinc-300">{mrz.mrz_format || "NOT PRESENT"}</span>
      </div>
      <div className="flex justify-between">
        <span className="text-zinc-400">STRUCTURE VALID:</span>
        <span className="text-white">
          {mrz.mrz_detected ? (mrz.structure_valid === false ? "INVALID" : "VALID") : "NOT PRESENT"}
        </span>
      </div>
      <div className="flex justify-between">
        <span className="text-zinc-400">CHECK-DIGIT VALIDATION:</span>
        <span className="text-white font-bold">
          {getMrzCheckDigitDisplayText(mrz.checksum_valid, mrz.mrz_detected)}
        </span>
      </div>
      <div className="flex justify-between">
        <span className="text-zinc-400">DOCUMENT AUTHENTICITY:</span>
        <span className="text-zinc-300 font-bold">
          {mrzAuthVerified
            ? "CRYPTOGRAPHICALLY VERIFIED (PASSIVE AUTH)"
            : mrz.mrz_detected
            ? "NOT ESTABLISHED (NON-CRYPTOGRAPHIC SYNTAX ONLY)"
            : "NOT PRESENT"}
        </span>
      </div>
      {mrz.notes && <div className="text-[11px] text-zinc-400 pt-1">{mrz.notes}</div>}
    </div>
  );
}

export default function ScreeningResultPage() {
  const params = useParams();
  const router = useRouter();
  const caseId = params?.caseId as string;

  const [caseData, setCaseData] = useState<ScreeningCaseItem | null>(null);
  const [selectedDocIndex, setSelectedDocIndex] = useState(0);
  const [selectedLedgerDoc, setSelectedLedgerDoc] = useState<string>("ALL");
  const [originalBlobUrl, setOriginalBlobUrl] = useState("");
  const [heatmapBlobUrl, setHeatmapBlobUrl] = useState<string | undefined>(undefined);
  const [loading, setLoading] = useState(true);
  const [downloadingPdf, setDownloadingPdf] = useState(false);
  const [error, setError] = useState("");
  const [copiedHash, setCopiedHash] = useState(false);
  const [activeTab, setActiveTab] = useState<DossierTab>("FORENSICS");
  const [ledgerRecords, setLedgerRecords] = useState<LedgerRecordItem[]>([]);
  const [ledgerLoadError, setLedgerLoadError] = useState("");

  const reloadCase = useCallback(async () => {
    if (!caseId) return;
    try {
      const data = await apiRequest<ScreeningCaseItem>(`/api/v1/cases/${caseId}`);
      setCaseData(data);
      setError("");
    } catch (err: unknown) {
      setError(getErrorMessage(err, "Failed to load case."));
    }
  }, [caseId]);

  useEffect(() => {
    async function loadCase() {
      if (!caseId) return;
      try {
        const data = await apiRequest<ScreeningCaseItem>(`/api/v1/cases/${caseId}`);
        setCaseData(data);
      } catch (err: unknown) {
        setError(getErrorMessage(err, "Failed to load case."));
      } finally {
        setLoading(false);
      }
    }
    loadCase();
  }, [caseId]);

  useEffect(() => {
    if (!caseId) return;
    apiRequest<LedgerRecordItem[]>("/api/v1/blockchain/records?limit=100")
      .then((items) => {
        setLedgerRecords(items.filter((r) => r.case_reference === caseId));
        setLedgerLoadError("");
      })
      .catch((err: unknown) => {
        setLedgerLoadError(getErrorMessage(err, "Failed to verify ledger records."));
      });
  }, [caseId]);

  const docs: DocumentItem[] = caseData?.documents || [];
  const activeDoc: DocumentItem | undefined = docs[selectedDocIndex] || docs[0];
  const activeDocId = activeDoc?.document_id;
  const activeDerivedPath = activeDoc?.derived_path;
  const activeMimeType = activeDoc?.mime_type;

  useEffect(() => {
    let active = true;
    let origUrl = "";
    let heatUrl = "";

    async function loadArtifacts() {
      if (!activeDocId) {
        setOriginalBlobUrl("");
        setHeatmapBlobUrl(undefined);
        return;
      }
      try {
        if (activeMimeType !== "application/pdf") {
          origUrl = await fetchProtectedBlobUrl(`/api/v1/documents/${activeDocId}/file`);
          if (active) setOriginalBlobUrl(origUrl);
        } else if (active) {
          setOriginalBlobUrl("");
        }

        if (activeDerivedPath) {
          heatUrl = await fetchProtectedBlobUrl(`/api/v1/documents/${activeDocId}/file?derived=true`);
          if (active) setHeatmapBlobUrl(heatUrl);
        } else if (active) {
          setHeatmapBlobUrl(undefined);
        }
      } catch {
        if (active) {
          setOriginalBlobUrl("");
          setHeatmapBlobUrl(undefined);
        }
      }
    }

    loadArtifacts();
    return () => {
      active = false;
      if (origUrl) URL.revokeObjectURL(origUrl);
      if (heatUrl) URL.revokeObjectURL(heatUrl);
    };
  }, [activeDocId, activeDerivedPath, activeMimeType]);

  const handleDownloadPdf = async () => {
    if (!caseData) return;
    setDownloadingPdf(true);
    try {
      await downloadProtectedFile(
        `/api/v1/reports/${caseData.case_id}/download`,
        `SENTINEL_DOSSIER_${caseData.case_id}.pdf`
      );
    } catch (err: unknown) {
      setError(getErrorMessage(err, "Failed to export PDF report."));
    } finally {
      setDownloadingPdf(false);
    }
  };

  if (loading) {
    return (
      <AppShell>
        <div className="flex items-center justify-center min-h-[60vh] font-mono text-zinc-400 text-xs">
          <div className="flex flex-col items-center space-y-3">
            <div className="w-8 h-8 border-2 border-white border-t-transparent rounded-full animate-spin" />
            <span>DECRYPTING SCREENING DOSSIER {caseId}...</span>
          </div>
        </div>
      </AppShell>
    );
  }

  if (error || !caseData) {
    return (
      <AppShell>
        <div className="p-8 max-w-lg mx-auto text-center space-y-4 font-mono bg-zinc-950 border border-zinc-800 rounded-xl mt-12">
          <div className="text-white text-sm">{error || "Case record not found."}</div>
          <button
            onClick={() => router.push("/dashboard")}
            className="px-4 py-2 bg-white text-black font-bold text-xs rounded hover:bg-zinc-200 transition"
          >
            RETURN TO DASHBOARD
          </button>
        </div>
      </AppShell>
    );
  }

  const analysis: Partial<CaseAnalysis> = caseData.analysis || {};
  const breakdown = analysis.risk_breakdown || {};
  const policy = breakdown.verification_policy || {};
  const workflowStatus = (caseData.status || "").trim().toUpperCase();
  const isFailedWorkflow = workflowStatus === "FAILED";
  const isProcessingWorkflow = workflowStatus === "PROCESSING";
  const isPendingWorkflow = workflowStatus === "PENDING";
  const isNonCompletedWorkflow = isFailedWorkflow || isProcessingWorkflow || isPendingWorkflow;
  const rawTrustScore = isNonCompletedWorkflow
    ? null
    : breakdown.identity_trust_score !== undefined
    ? breakdown.identity_trust_score
    : analysis.trust_score !== undefined
    ? analysis.trust_score
    : caseData.trust_score;
  const riskLevel = isNonCompletedWorkflow
    ? workflowStatus
    : caseData.final_risk_level || breakdown.risk_level || "INCONCLUSIVE";
  const assuranceLevel = isNonCompletedWorkflow ? null : breakdown.authenticity_assurance_level ?? null;
  const assuranceMeta = getAssuranceDisplayMeta(assuranceLevel);
  const sufficiencyState = isNonCompletedWorkflow
    ? null
    : breakdown.evidence_sufficiency_state ?? policy.evidence_sufficiency_state ?? null;
  const evidenceStateReason = isNonCompletedWorkflow
    ? isFailedWorkflow
      ? "The screening pipeline exited with an execution failure; any prior analysis outcome is superseded."
      : isProcessingWorkflow
      ? "The screening pipeline is currently executing; analysis results are not yet finalized."
      : "The case is pending screening execution."
    : breakdown.evidence_state_reason ?? policy.evidence_state_reason ?? breakdown.summary ?? null;
  const insufficientUsable = isNonCompletedWorkflow
    ? true
    : breakdown.insufficient_usable_evidence ??
      policy.insufficient_usable_evidence ??
      breakdown.insufficient_evidence ??
      null;
  const insufficientForAssurance = isNonCompletedWorkflow
    ? true
    : breakdown.insufficient_for_assurance ?? policy.insufficient_for_assurance ?? null;
  const calibratedProb = isNonCompletedWorkflow ? null : breakdown.calibrated_probability ?? null;
  const gaugeMeta = getGaugeDisplayMeta(rawTrustScore, riskLevel, {
    authenticityAssuranceLevel: assuranceLevel,
    insufficientUsableEvidence: insufficientUsable,
    insufficientForAssurance,
    evidenceSufficiencyState: sufficiencyState,
  });
  const workflowBadgeStyle = isFailedWorkflow
    ? "bg-red-950/60 text-red-300 border-red-700/60"
    : isProcessingWorkflow
    ? "bg-zinc-900 text-sky-300 border-sky-700/60"
    : isPendingWorkflow
    ? "bg-zinc-900 text-zinc-400 border-zinc-800"
    : "bg-zinc-900 text-zinc-300 border-zinc-700";

  const scoreDims = isNonCompletedWorkflow ? {} : breakdown.score_dimensions || {};
  const evidenceChecks: EvidenceCheckItem[] = Array.isArray(breakdown.evidence_checks)
    ? breakdown.evidence_checks
    : [];
  const ledgerDocIds = Array.from(new Set(evidenceChecks.map((c) => c.document_id).filter(Boolean)));
  const activeLedgerFilter =
    selectedLedgerDoc !== "ALL" && ledgerDocIds.includes(selectedLedgerDoc) ? selectedLedgerDoc : "ALL";
  const filteredChecks =
    activeLedgerFilter === "ALL"
      ? evidenceChecks
      : evidenceChecks.filter((c) => c.document_id === activeLedgerFilter);

  const rawExcluded: ExcludedDiagnosticSignal[] = Array.isArray(breakdown.excluded_diagnostic_signals)
    ? breakdown.excluded_diagnostic_signals
    : [];
  const hasNoiseExcluded = rawExcluded.some((s) => s.check_id === "noise_inconsistency");
  const hasOrbExcluded = rawExcluded.some((s) => s.check_id === "orb_copy_move");
  const excludedDiagnostics: ExcludedDiagnosticSignal[] = [
    ...rawExcluded,
    ...(hasNoiseExcluded
      ? []
      : [
          {
            check_id: "noise_inconsistency",
            document_id: "ALL",
            weight: 0.0,
            reason: "Noise Inconsistency heuristic excluded as diagnostic telemetry only.",
          },
        ]),
    ...(hasOrbExcluded
      ? []
      : [
          {
            check_id: "orb_copy_move",
            document_id: "ALL",
            weight: 0.0,
            reason: "ORB Copy-Move matching excluded as diagnostic telemetry only.",
          },
        ]),
  ];

  const suspiciousRegions = activeDoc?.forensic_result?.suspicious_regions || [];
  const ocrMeta = activeDoc?.ocr_result?.processing_metadata;
  const ocrStateLabel = formatVerificationStatus(
    ocrMeta?.analysis_state ||
      (activeDoc?.doc_type === "LIVE_SELFIE"
        ? "NOT_APPLICABLE"
        : activeDoc?.ocr_result
        ? "EXECUTED"
        : "NOT_RECORDED")
  );
  const perDocQr = analysis.qr_mrz_analysis?.per_document_qr || [];
  const perDocMrz = analysis.qr_mrz_analysis?.per_document_mrz || [];

  const copyHash = (hash: string) => {
    navigator.clipboard.writeText(hash);
    setCopiedHash(true);
    setTimeout(() => setCopiedHash(false), 2000);
  };

  const tabs: { id: DossierTab; label: string }[] = [
    { id: "FORENSICS", label: "IMAGE FORENSICS & ELA" },
    { id: "OCR", label: "OCR & EXTRACTION METADATA" },
    { id: "FACE", label: "FACE & SYNTHETIC SIGNALS" },
    { id: "CONSISTENCY", label: "QR, MRZ & CROSS-CHECK" },
    { id: "BLOCKCHAIN", label: "INTERNAL INTEGRITY LEDGER" },
  ];

  return (
    <AppShell>
      <div className="max-w-7xl mx-auto space-y-6">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-zinc-800 pb-4">
          <div className="flex items-center space-x-3">
            <button
              onClick={() => router.push("/history")}
              className="p-2 rounded bg-zinc-900 hover:bg-zinc-800 border border-zinc-800 text-zinc-400 hover:text-white transition"
            >
              <ArrowLeft className="w-4 h-4" />
            </button>
            <div>
              <div className="flex flex-wrap items-center space-x-2">
                <span className="text-[11px] font-mono text-zinc-400 tracking-widest uppercase">
                  FORENSIC SCREENING DOSSIER
                </span>
                <span className="text-zinc-600">•</span>
                <span className="text-xs font-mono text-white font-bold">{caseData.case_id}</span>
                {workflowStatus && (
                  <span className={`px-2 py-0.5 rounded border text-[10px] font-mono font-bold ${workflowBadgeStyle}`}>
                    {workflowStatus}
                  </span>
                )}
              </div>
              <h1 className="text-xl font-black text-white tracking-wide mt-0.5">
                {caseData.title || "Screening Investigation"}
              </h1>
            </div>
          </div>

          <div className="flex items-center space-x-3 font-mono text-xs">
            <button
              onClick={handleDownloadPdf}
              disabled={downloadingPdf || !caseData.analysis || isNonCompletedWorkflow}
              className="flex items-center space-x-2 px-4 py-2 rounded-lg bg-white text-black font-bold hover:bg-zinc-200 transition disabled:opacity-50"
            >
              <Download className="w-3.5 h-3.5" />
              <span>{downloadingPdf ? "DECRYPTING PDF..." : "EXPORT OFFICIAL PDF"}</span>
            </button>
          </div>
        </div>

        {isNonCompletedWorkflow && (
          <div
            className={`p-4 rounded-xl border font-mono text-xs flex items-start space-x-3 ${
              isFailedWorkflow
                ? "bg-red-950/30 border-red-800/60 text-red-200"
                : isProcessingWorkflow
                ? "bg-zinc-950 border-sky-700/60 text-sky-200"
                : "bg-zinc-950 border-zinc-700 text-zinc-300"
            }`}
          >
            <ShieldAlert className="w-4 h-4 shrink-0 mt-0.5" />
            <div>
              <div className="font-bold">WORKFLOW STATUS: {workflowStatus}</div>
              <div className="text-[11px] opacity-90 mt-0.5">
                {isFailedWorkflow
                  ? "The screening pipeline failed to complete. Previously recorded risk classifications or scores do not represent a completed outcome."
                  : isProcessingWorkflow
                  ? "Analysis is currently running in the screening pipeline. Scores and risk classifications are not yet finalized."
                  : "This case is awaiting pipeline execution and has not produced a completed risk assessment."}
              </div>
            </div>
          </div>
        )}

        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
          <TrustScoreGauge
            score={rawTrustScore}
            riskLevel={riskLevel}
            authenticityAssuranceLevel={assuranceLevel}
            evidenceSufficiencyState={sufficiencyState}
            insufficientUsableEvidence={insufficientUsable}
            insufficientForAssurance={insufficientForAssurance}
            calibratedProbability={calibratedProb}
          />

          <div className="lg:col-span-2 p-6 bg-zinc-950 border border-zinc-800 rounded-xl flex flex-col justify-between space-y-5">
            <div className="space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs font-mono border-b border-zinc-800 pb-3">
                <span className="text-white font-bold">EVIDENCE-BASED ASSESSMENT SUMMARY</span>
                <span className="text-zinc-500">{new Date(caseData.created_at).toUTCString()}</span>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3 font-mono text-xs">
                <div className="p-3 rounded-lg bg-black border border-zinc-800">
                  <div className="text-[10px] text-zinc-500 uppercase">IDENTITY TRUST SCORE</div>
                  <div className="text-base font-bold text-white mt-0.5">
                    {formatNullableNumber(rawTrustScore, " / 100", "NOT SCORED")}
                  </div>
                  <div className="text-[10px] text-zinc-400">Non-probabilistic assessment index</div>
                </div>

                <div className="p-3 rounded-lg bg-black border border-zinc-800">
                  <div className="text-[10px] text-zinc-500 uppercase">
                    {isNonCompletedWorkflow ? "WORKFLOW STATUS" : "RISK CLASSIFICATION"}
                  </div>
                  <div className="mt-1">
                    <span
                      className={`px-2 py-0.5 rounded border text-[10px] font-bold ${
                        isNonCompletedWorkflow ? workflowBadgeStyle : gaugeMeta.tableBadgeStyle
                      }`}
                    >
                      {isNonCompletedWorkflow ? workflowStatus : gaugeMeta.label}
                    </span>
                  </div>
                </div>

                <div className="p-3 rounded-lg bg-black border border-zinc-800">
                  <div className="text-[10px] text-zinc-500 uppercase">AUTHENTICITY ASSURANCE</div>
                  <div className="mt-1">
                    {isNonCompletedWorkflow ? (
                      <span className="inline-block px-2 py-0.5 rounded border text-[10px] font-bold bg-zinc-900 text-zinc-400 border-zinc-700">
                        UNAVAILABLE ({workflowStatus})
                      </span>
                    ) : (
                      <span className={`inline-block px-2 py-0.5 rounded border text-[10px] font-bold ${assuranceMeta.badgeStyle}`}>
                        {assuranceMeta.label}
                      </span>
                    )}
                  </div>
                </div>

                <div className="p-3 rounded-lg bg-black border border-zinc-800">
                  <div className="text-[10px] text-zinc-500 uppercase">EVIDENCE SUFFICIENCY STATE</div>
                  <div className="text-zinc-200 font-semibold mt-1 text-[11px]">
                    {isNonCompletedWorkflow
                      ? `UNAVAILABLE (${workflowStatus})`
                      : getSufficiencyStateLabel(sufficiencyState)}
                  </div>
                </div>

                <div className="p-3 rounded-lg bg-black border border-zinc-800">
                  <div className="text-[10px] text-zinc-500 uppercase">INSUFFICIENT USABLE EVIDENCE</div>
                  <div
                    className={`font-bold mt-1 text-[11px] ${
                      isNonCompletedWorkflow
                        ? "text-zinc-400"
                        : insufficientUsable === true
                        ? "text-amber-300"
                        : "text-zinc-200"
                    }`}
                  >
                    {isNonCompletedWorkflow
                      ? `UNAVAILABLE (${workflowStatus})`
                      : formatTriStateFlag(insufficientUsable, "YES (MISSING BASELINE)", "NO (BASELINE PRESENT)")}
                  </div>
                </div>

                <div className="p-3 rounded-lg bg-black border border-zinc-800">
                  <div className="text-[10px] text-zinc-500 uppercase">INSUFFICIENT FOR ASSURANCE</div>
                  <div
                    className={`font-bold mt-1 text-[11px] ${
                      isNonCompletedWorkflow
                        ? "text-zinc-400"
                        : insufficientForAssurance === true
                        ? "text-amber-300"
                        : "text-zinc-200"
                    }`}
                  >
                    {isNonCompletedWorkflow
                      ? `UNAVAILABLE (${workflowStatus})`
                      : formatTriStateFlag(
                          insufficientForAssurance,
                          "YES (NOT PROVENANCE-CLEARED)",
                          "NO (ASSURED)"
                        )}
                  </div>
                </div>
              </div>

              <div className="p-3.5 rounded-lg bg-black border border-zinc-800 font-mono text-xs space-y-1.5">
                <div className="text-[10px] text-zinc-500 uppercase">EVIDENCE STATE REASON & INTERPRETATION</div>
                <div className="text-zinc-200 leading-relaxed">
                  {evidenceStateReason ||
                    "AI-assisted screening completed across available checks. Review individual evidence items below."}
                </div>
                <div className="text-[11px] text-zinc-400">
                  {isNonCompletedWorkflow
                    ? `Workflow state is ${workflowStatus}; authenticity assurance classification is only issued for completed screenings.`
                    : assuranceMeta.description}
                </div>
              </div>

              <div>
                <div className="text-[11px] font-mono text-zinc-400 uppercase tracking-wider mb-2">
                  SCORE DIMENSIONS (TECHNICAL ASSESSMENT BREAKDOWN)
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 font-mono text-xs">
                  <div className="p-3 rounded-lg bg-black border border-zinc-800">
                    <div className="text-[10px] text-zinc-500 uppercase">EVIDENCE COVERAGE</div>
                    <div className="text-lg font-bold text-white mt-0.5">
                      {formatNullableNumber(scoreDims.evidence_coverage_score, " / 100", "N/A")}
                    </div>
                    <div className="text-[10px] text-zinc-500 mt-0.5">Required applicable checks executed</div>
                  </div>
                  <div className="p-3 rounded-lg bg-black border border-zinc-800">
                    <div className="text-[10px] text-zinc-500 uppercase">TECHNICAL VALIDITY</div>
                    <div className="text-lg font-bold text-white mt-0.5">
                      {formatNullableNumber(scoreDims.technical_validity_score, " / 100", "N/A")}
                    </div>
                    <div className="text-[10px] text-zinc-500 mt-0.5">Format & eligible technical checks</div>
                  </div>
                  <div className="p-3 rounded-lg bg-black border border-zinc-800">
                    <div className="text-[10px] text-zinc-500 uppercase">CONSISTENCY SCORE</div>
                    <div className="text-lg font-bold text-white mt-0.5">
                      {formatNullableNumber(scoreDims.consistency_score, " / 100", "N/A")}
                    </div>
                    <div className="text-[10px] text-zinc-500 mt-0.5">Local QR/MRZ/OCR attribute agreement</div>
                  </div>
                </div>
              </div>

              <div>
                <div className="text-[11px] font-mono text-zinc-400 uppercase tracking-wider mb-1.5">
                  CONTRIBUTING FACTORS & ANOMALIES
                </div>
                <div className="space-y-1.5">
                  {!isNonCompletedWorkflow && breakdown.contributing_factors && breakdown.contributing_factors.length > 0 ? (
                    breakdown.contributing_factors.map((factor: string, idx: number) => (
                      <div key={idx} className="flex items-start space-x-2 text-xs font-mono text-zinc-300">
                        <span className="text-white font-bold">•</span>
                        <span>{factor}</span>
                      </div>
                    ))
                  ) : (
                    <div className="text-xs font-mono text-zinc-400">
                      •{" "}
                      {isNonCompletedWorkflow
                        ? `Workflow state is ${workflowStatus}; finalized contributing factors are unavailable until screening succeeds.`
                        : `No explicit risk factor strings recorded for state: ${getSufficiencyStateLabel(
                            sufficiencyState
                          )}.`}
                    </div>
                  )}
                </div>
              </div>
            </div>

            {activeDoc && (
              <div className="p-3 bg-black border border-zinc-800 rounded-lg text-xs font-mono flex items-center justify-between gap-2">
                <div className="overflow-hidden">
                  <span className="text-[10px] text-zinc-500 uppercase block">
                    ACTIVE DOCUMENT SHA-256 FINGERPRINT ({activeDoc.original_filename})
                  </span>
                  <span className="text-zinc-200 truncate block font-bold">{activeDoc.sha256_hash}</span>
                </div>
                <button
                  onClick={() => copyHash(activeDoc.sha256_hash)}
                  className="p-1.5 rounded hover:bg-zinc-900 text-zinc-400 hover:text-white shrink-0"
                  title="Copy SHA-256"
                >
                  {copiedHash ? <Check className="w-4 h-4 text-white" /> : <Copy className="w-4 h-4" />}
                </button>
              </div>
            )}
          </div>
        </div>

        <BiometricConsentPanel
          key={caseData.case_id}
          caseId={caseData.case_id}
          createdBy={caseData.created_by}
          assignedTo={caseData.assigned_to}
          onConsentChanged={reloadCase}
        />

        <CaseGovernancePanel caseData={caseData} onUpdated={reloadCase} />

        {/* Stage 3 Evidence Checks Ledger */}
        <div className="p-6 rounded-xl bg-zinc-950 border border-zinc-800 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-zinc-800 pb-3">
            <div>
              <h2 className="text-xs font-mono font-bold text-white uppercase tracking-wider">
                STAGE 3 EVIDENCE CHECKS LEDGER
              </h2>
              <p className="text-[11px] font-mono text-zinc-400 mt-0.5">
                Per-check availability, calibration status, scoring eligibility, weight, and rationale. Missing checks never receive phantom points.
              </p>
            </div>
            {ledgerDocIds.length > 1 && (
              <div className="flex flex-wrap items-center gap-1.5 font-mono text-[11px]">
                <button
                  onClick={() => setSelectedLedgerDoc("ALL")}
                  className={`px-2.5 py-1 rounded border transition ${
                    activeLedgerFilter === "ALL"
                      ? "bg-white text-black border-white font-bold"
                      : "bg-black text-zinc-400 border-zinc-800 hover:text-white"
                  }`}
                >
                  ALL ({evidenceChecks.length})
                </button>
                {ledgerDocIds.map((docId) => (
                  <button
                    key={docId}
                    onClick={() => setSelectedLedgerDoc(docId)}
                    className={`px-2.5 py-1 rounded border transition ${
                      activeLedgerFilter === docId
                        ? "bg-white text-black border-white font-bold"
                        : "bg-black text-zinc-400 border-zinc-800 hover:text-white"
                    }`}
                  >
                    {docId}
                  </button>
                ))}
              </div>
            )}
          </div>

          {filteredChecks.length > 0 ? (
            <div className="overflow-x-auto">
              <table className="w-full text-left font-mono text-xs border-collapse">
                <thead>
                  <tr className="border-b border-zinc-800 text-[10px] text-zinc-400 uppercase">
                    <th className="py-2 pr-3">DOCUMENT / TYPE</th>
                    <th className="py-2 pr-3">CHECK / DIMENSION</th>
                    <th className="py-2 pr-3">AVAILABILITY</th>
                    <th className="py-2 pr-3">OUTCOME</th>
                    <th className="py-2 pr-3">CALIBRATION STATUS</th>
                    <th className="py-2 pr-3">ELIGIBILITY</th>
                    <th className="py-2 pr-3">WEIGHT</th>
                    <th className="py-2 pr-3">POINTS</th>
                    <th className="py-2">EXPLANATION</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-zinc-800/80 text-[11px]">
                  {filteredChecks.map((chk, idx) => (
                    <tr key={`${chk.document_id}-${chk.check_id}-${idx}`} className="align-top hover:bg-zinc-900/40">
                      <td className="py-2.5 pr-3 whitespace-nowrap">
                        <div className="text-white font-semibold">{chk.document_id}</div>
                        <div className="text-[10px] text-zinc-500">{chk.document_type}</div>
                      </td>
                      <td className="py-2.5 pr-3 whitespace-nowrap">
                        <div className="text-zinc-200">{chk.check_id}</div>
                        <div className="text-[10px] text-zinc-500">{chk.dimension}</div>
                      </td>
                      <td className="py-2.5 pr-3 whitespace-nowrap text-zinc-300">
                        {formatVerificationStatus(chk.availability)}
                      </td>
                      <td className="py-2.5 pr-3 whitespace-nowrap">
                        <span className={`px-2 py-0.5 rounded border text-[10px] font-bold ${getPillarBadgeStyle(chk.outcome)}`}>
                          {formatVerificationStatus(chk.outcome)}
                        </span>
                      </td>
                      <td className="py-2.5 pr-3 text-zinc-300">
                        {formatVerificationStatus(chk.calibration_status)}
                      </td>
                      <td className="py-2.5 pr-3 whitespace-nowrap">
                        <span
                          className={`px-2 py-0.5 rounded border text-[10px] font-bold ${
                            chk.scoring_eligible
                              ? "bg-zinc-900 text-zinc-200 border-zinc-700"
                              : "bg-black text-zinc-500 border-zinc-800"
                          }`}
                        >
                          {chk.scoring_eligible ? "ELIGIBLE" : "EXCLUDED"}
                        </span>
                      </td>
                      <td className="py-2.5 pr-3 whitespace-nowrap text-zinc-300">
                        {formatNullableNumber(chk.weight, "", "N/A")}
                      </td>
                      <td className="py-2.5 pr-3 whitespace-nowrap text-white font-semibold">
                        {formatCheckPoints(chk)}
                      </td>
                      <td className="py-2.5 text-zinc-300 min-w-[240px] leading-relaxed">
                        {chk.explanation || "No explanation recorded."}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <div className="p-4 rounded-lg bg-black border border-zinc-800 text-xs font-mono text-zinc-400">
              No Stage 3 structured evidence checks recorded for this case (historical record prior to evidence-ledger tracking).
            </div>
          )}

          {/* Part 4: Excluded Diagnostic Signals */}
          <div className="pt-3 border-t border-zinc-800 space-y-2.5">
            <div className="flex items-center space-x-2 text-xs font-mono font-bold text-white uppercase">
              <ShieldAlert className="w-4 h-4 text-zinc-400" />
              <span>EXCLUDED DIAGNOSTIC SIGNALS</span>
            </div>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3 font-mono text-xs">
              {excludedDiagnostics.map((sig, idx) => {
                const displayName =
                  sig.check_id === "noise_inconsistency"
                    ? "Noise Inconsistency"
                    : sig.check_id === "orb_copy_move"
                    ? "ORB Copy-Move"
                    : sig.check_id;
                return (
                  <div key={`${sig.check_id}-${sig.document_id}-${idx}`} className="p-3 rounded-lg bg-black border border-zinc-800 space-y-1.5">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="text-white font-bold">
                        {displayName} ({sig.document_id})
                      </span>
                      <span className="px-2 py-0.5 rounded bg-zinc-900 border border-zinc-700 text-[10px] text-zinc-300 font-bold">
                        {DIAGNOSTIC_ZERO_BADGE}
                      </span>
                    </div>
                    <div className="text-[11px] text-zinc-400">{sig.reason}</div>
                  </div>
                );
              })}
            </div>
          </div>
        </div>

        {docs.length > 1 && (
          <div className="flex flex-wrap items-center gap-2 font-mono text-xs">
            <span className="text-zinc-500 uppercase mr-1">EVIDENCE FILE:</span>
            {docs.map((d, idx) => (
              <button
                key={d.document_id}
                onClick={() => setSelectedDocIndex(idx)}
                className={`px-3 py-1.5 rounded border flex items-center space-x-2 transition ${
                  idx === selectedDocIndex
                    ? "bg-white text-black border-white font-bold"
                    : "bg-zinc-950 text-zinc-300 border-zinc-800 hover:border-zinc-600"
                }`}
              >
                <FileText className="w-3.5 h-3.5" />
                <span>
                  #{idx + 1} {d.doc_type}
                </span>
              </button>
            ))}
          </div>
        )}

        <div className="flex flex-wrap border-b border-zinc-800 gap-2 font-mono text-xs">
          {tabs.map((tab) => (
            <button
              key={tab.id}
              onClick={() => setActiveTab(tab.id)}
              className={`px-4 py-2.5 rounded-t-lg transition-all ${
                activeTab === tab.id
                  ? "bg-zinc-900 text-white border-t-2 border-white border-x border-zinc-800 font-bold"
                  : "text-zinc-400 hover:text-zinc-200"
              }`}
            >
              {tab.label}
            </button>
          ))}
        </div>

        {activeTab === "FORENSICS" && (
          <div className="space-y-6">
            {(originalBlobUrl || heatmapBlobUrl) && (
              <ForensicViewer
                originalSrc={originalBlobUrl || heatmapBlobUrl || ""}
                derivedHeatmapSrc={originalBlobUrl ? heatmapBlobUrl : undefined}
                suspiciousRegions={suspiciousRegions}
                title={`FORENSIC VIEWER — ${activeDoc?.original_filename}`}
              />
            )}

            <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
              <div className="p-4 rounded-xl bg-zinc-950 border border-zinc-800 space-y-1.5">
                <div className="text-[11px] font-mono text-zinc-400 uppercase">ERROR LEVEL ANALYSIS (ELA)</div>
                <div className="text-xl font-bold font-mono text-white">
                  {formatNullableNumber(activeDoc?.forensic_result?.ela_score, "", "N/A")}
                </div>
                <div className="text-xs font-mono text-zinc-300">
                  Status: {formatElaStatusDisplay(activeDoc?.forensic_result?.ela_anomaly_detected)}
                </div>
                <div className="text-[10px] font-mono text-zinc-500 pt-1">
                  Uncalibrated recompression heuristic only — does not establish document authenticity.
                </div>
              </div>

              <div className="p-4 rounded-xl bg-zinc-950 border border-zinc-800 space-y-1.5">
                <div className="flex flex-wrap items-center justify-between gap-1">
                  <span className="text-[11px] font-mono text-zinc-400 uppercase">NOISE FLOOR VARIANCE</span>
                </div>
                <div className="text-xl font-bold font-mono text-white">
                  {formatNullableNumber(activeDoc?.forensic_result?.noise_variance, "", "N/A")}
                </div>
                <div className="text-xs font-mono text-zinc-300">
                  Status: {formatVerificationStatus(activeDoc?.forensic_result?.noise_status || null)}
                </div>
                <div className="inline-block px-2 py-0.5 rounded bg-black border border-zinc-800 text-[10px] font-mono text-amber-200 font-bold">
                  {DIAGNOSTIC_ZERO_BADGE}
                </div>
              </div>

              <div className="p-4 rounded-xl bg-zinc-950 border border-zinc-800 space-y-1.5">
                <div className="text-[11px] font-mono text-zinc-400 uppercase">COPY-MOVE / CLONED FEATURES</div>
                <div className="text-xl font-bold font-mono text-white">
                  {formatNullableNumber(activeDoc?.forensic_result?.copy_move_clones_found, " detected", "N/A")}
                </div>
                <div className="text-xs font-mono text-zinc-400">ORB Feature Keypoint Matching</div>
                <div className="inline-block px-2 py-0.5 rounded bg-black border border-zinc-800 text-[10px] font-mono text-amber-200 font-bold">
                  {DIAGNOSTIC_ZERO_BADGE}
                </div>
              </div>
            </div>
          </div>
        )}

        {activeTab === "OCR" && (
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            <div className="p-6 rounded-xl bg-zinc-950 border border-zinc-800 space-y-4">
              <h3 className="text-xs font-mono font-bold text-white uppercase">STRUCTURED IDENTITY FIELDS & EXTRACTION METADATA</h3>
              <div className="space-y-3">
                {Object.entries(activeDoc?.ocr_result?.structured_fields || {}).map(([key, val]) => {
                  if (key === "raw_matches") return null;
                  return (
                    <div key={key} className="flex justify-between items-center py-2 border-b border-zinc-800 text-xs font-mono">
                      <span className="text-zinc-400 uppercase">{key.replace(/_/g, " ")}:</span>
                      <span className="text-white font-bold">{String(val || "Not Detected")}</span>
                    </div>
                  );
                })}
              </div>

              <div className="p-3.5 rounded-lg bg-black border border-zinc-800 space-y-1.5 font-mono text-xs">
                <div className="flex justify-between">
                  <span className="text-zinc-400">ANALYSIS STATE:</span>
                  <span className="text-white font-bold">{ocrStateLabel}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-zinc-400">READABILITY CONFIDENCE:</span>
                  <span className="text-white font-bold">
                    {formatNullableNumber(activeDoc?.ocr_result?.ocr_confidence, "%", "N/A")}
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-zinc-400">CONFIDENCE TYPE:</span>
                  <span className="text-zinc-200">
                    {formatVerificationStatus(
                      ocrMeta?.confidence_type ||
                        (ocrMeta?.pdf_stream_extracted ? "NATIVE_PDF_STREAM_READABILITY" : "LEGACY_UNSPECIFIED")
                    )}
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-zinc-400">EXTRACTION SOURCE:</span>
                  <span className="text-zinc-200">
                    {ocrMeta?.pdf_stream_extracted === true
                      ? "NATIVE PDF TEXT STREAM (NON-OCR)"
                      : ocrMeta?.pdf_stream_extracted === false
                      ? "OPTICAL IMAGE / SKIPPED"
                      : "LEGACY / UNSPECIFIED"}{" "}
                    ({ocrMeta?.engine || "N/A"})
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-zinc-400">EXTRACTION SCOPE:</span>
                  <span className="text-zinc-300">
                    {formatVerificationStatus(ocrMeta?.extraction_scope || "TEXT_EXTRACTION_ONLY_NOT_AUTHENTICITY_PROOF")}
                  </span>
                </div>
                <div className="pt-1.5 border-t border-zinc-800 text-[11px] text-zinc-400 leading-relaxed">
                  {ocrMeta?.status_note ||
                    "Extraction confidence reflects stream or OCR readability only — not a calibrated probability and not proof of identity or issuer authenticity."}
                </div>
              </div>
            </div>

            <div className="p-6 rounded-xl bg-zinc-950 border border-zinc-800 space-y-3">
              <h3 className="text-xs font-mono font-bold text-white uppercase">RAW EXTRACTED TEXT STREAM</h3>
              <div className="p-4 rounded bg-black border border-zinc-800 max-h-80 overflow-y-auto font-mono text-xs text-zinc-300 whitespace-pre-wrap leading-relaxed">
                {activeDoc?.ocr_result?.extracted_text || "No OCR text extracted."}
              </div>
            </div>
          </div>
        )}

        {activeTab === "FACE" &&
          (() => {
            const faceData = analysis.face_analysis;
            const faceMatchRaw = (faceData?.match_status || "").trim().toUpperCase();
            const faceStateRaw = (faceData?.analysis_state || "").trim().toUpperCase();
            const isFaceConsentBlocked =
              faceMatchRaw === "CONSENT_REQUIRED" ||
              faceStateRaw === "CONSENT_REQUIRED" ||
              faceData?.biometric_processing_blocked === true;
            const isFaceNotApplicable =
              !isFaceConsentBlocked &&
              (faceStateRaw === "NOT_APPLICABLE" ||
                faceMatchRaw === "SINGLE_FACE_ISOLATED" ||
                faceMatchRaw === "INCONCLUSIVE");
            const isFaceFailed = !isFaceConsentBlocked && faceMatchRaw === "NO_MATCH";
            const explicitConsent: boolean | null =
              typeof faceData?.biometric_consent_granted === "boolean"
                ? faceData.biometric_consent_granted
                : typeof caseData.biometric_consent_granted === "boolean"
                ? caseData.biometric_consent_granted
                : null;

            const synthData = analysis.synthetic_media_analysis;
            const synthStateRaw = (synthData?.analysis_state || "").trim().toUpperCase();
            const synthStatusRaw = (synthData?.status || "").trim().toUpperCase();
            const synthRiskRaw = (synthData?.synthetic_risk || "").trim().toUpperCase();
            const isSynthConsentBlocked =
              synthStateRaw === "CONSENT_REQUIRED" ||
              synthStatusRaw === "CONSENT_REQUIRED" ||
              synthRiskRaw === "CONSENT_REQUIRED" ||
              synthData?.biometric_processing_blocked === true;
            const synthHeaderMeta = (() => {
              if (isSynthConsentBlocked) {
                return {
                  label: "CONSENT REQUIRED — NOT EXECUTED",
                  cls: "border-amber-700/60 text-amber-200",
                };
              }
              if (!synthData || synthStateRaw === "NOT_PRESENT" || synthStatusRaw === "MISSING_REQUIRED_SELFIE") {
                return {
                  label: "NOT PRESENT",
                  cls:
                    synthStatusRaw === "MISSING_REQUIRED_SELFIE"
                      ? "border-amber-700/60 text-amber-200"
                      : "border-zinc-700 text-zinc-400",
                };
              }
              if (
                synthStateRaw === "NOT_APPLICABLE" ||
                synthStatusRaw === "NOT_APPLICABLE_NO_SELFIE" ||
                synthData.applicable === false
              ) {
                return {
                  label: "NOT EXECUTED / NOT APPLICABLE",
                  cls: "border-zinc-700 text-zinc-400",
                };
              }
              if (
                synthStateRaw === "NOT_CONFIGURED" ||
                (!synthStateRaw &&
                  (!synthRiskRaw || synthRiskRaw === "UNCONFIGURED") &&
                  (synthData.azimuthal_variance === null || synthData.azimuthal_variance === undefined))
              ) {
                return {
                  label: "NOT CONFIGURED",
                  cls: "border-zinc-700 text-zinc-400",
                };
              }
              if (synthStateRaw === "EXECUTED" || !synthStateRaw) {
                return synthData.calibrated
                  ? { label: "CALIBRATED", cls: "border-emerald-700/60 text-emerald-300" }
                  : { label: "UNCALIBRATED FFT HEURISTIC", cls: "border-zinc-700 text-amber-200" };
              }
              return {
                label: formatVerificationStatus(synthStateRaw),
                cls: "border-zinc-700 text-zinc-300",
              };
            })();

            const matchBadgeStyle = isFaceConsentBlocked
              ? "bg-amber-950/50 text-amber-200 border-amber-700/60"
              : isFaceFailed
              ? "bg-red-950/60 text-red-300 border-red-700/60"
              : isFaceNotApplicable || !faceData?.match_status
              ? "bg-zinc-900 text-zinc-300 border-zinc-700"
              : "bg-zinc-900 text-white border-zinc-600";

            return (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
                <div className="p-6 rounded-xl bg-zinc-950 border border-zinc-800 space-y-4">
                  <div className="flex flex-wrap items-center justify-between gap-2 text-xs font-mono font-bold text-white uppercase">
                    <div className="flex items-center space-x-2">
                      <Fingerprint className="w-4 h-4 text-zinc-300" />
                      <span>FACIAL SIMILARITY CHECK</span>
                    </div>
                    <span
                      className={`px-2 py-0.5 rounded bg-black border text-[10px] ${
                        isFaceConsentBlocked
                          ? "border-amber-700/60 text-amber-200"
                          : faceData?.calibrated
                          ? "border-emerald-700/60 text-emerald-300"
                          : isFaceNotApplicable
                          ? "border-zinc-700 text-zinc-400"
                          : "border-zinc-700 text-amber-200"
                      }`}
                    >
                      {isFaceConsentBlocked
                        ? "CONSENT REQUIRED — NOT EXECUTED"
                        : faceData?.calibrated
                        ? "CALIBRATED BIOMETRIC"
                        : isFaceNotApplicable
                        ? "NOT EXECUTED / NOT APPLICABLE"
                        : "UNCALIBRATED HOG HEURISTIC"}
                    </span>
                  </div>

                  {isFaceConsentBlocked && (
                    <div className="p-3 rounded-lg bg-amber-950/30 border border-amber-700/50 text-[11px] font-mono text-amber-200">
                      CONSENT REQUIRED: Biometric facial analysis did not run because case biometric consent was not granted. Missing consent is not a failed face match and no verification occurred.
                    </div>
                  )}

                  <div className="p-4 rounded-xl bg-black border border-zinc-800 space-y-2.5 font-mono text-xs">
                    <div className="flex justify-between">
                      <span className="text-zinc-400">BIOMETRIC CONSENT:</span>
                      <span
                        className={`font-bold ${
                          explicitConsent === true
                            ? "text-emerald-300"
                            : explicitConsent === false
                            ? "text-amber-200"
                            : "text-zinc-400"
                        }`}
                      >
                        {explicitConsent === true
                          ? "GRANTED"
                          : explicitConsent === false
                          ? "NOT GRANTED (CONSENT REQUIRED)"
                          : "NOT RECORDED"}
                      </span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-zinc-400">ANALYSIS STATE:</span>
                      <span className={isFaceConsentBlocked ? "text-amber-200 font-bold" : "text-white"}>
                        {isFaceConsentBlocked
                          ? "CONSENT REQUIRED"
                          : formatVerificationStatus(
                              faceData?.analysis_state || (faceData ? "EXECUTED" : "NOT_RECORDED")
                            )}
                      </span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-zinc-400">SCREENING MODE:</span>
                      <span className="text-zinc-200">
                        {formatVerificationStatus(
                          faceData?.screening_mode ||
                            (faceData?.selfie_required
                              ? "SELFIE_REQUIRED"
                              : faceData?.selfie_uploaded
                              ? "SELFIE_VERIFICATION"
                              : "DOCUMENT_ONLY")
                        )}
                      </span>
                    </div>
                    <div className="flex justify-between items-center">
                      <span className="text-zinc-400">MATCH STATUS:</span>
                      <span className={`px-2 py-0.5 rounded border text-[10px] font-bold ${matchBadgeStyle}`}>
                        {isFaceConsentBlocked
                          ? "CONSENT REQUIRED"
                          : formatVerificationStatus(faceData?.match_status || "INCONCLUSIVE")}
                      </span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-zinc-400">VERIFICATION STATUS:</span>
                      <span className="text-zinc-200 font-bold">
                        {isFaceConsentBlocked
                          ? "BLOCKED — NOT VERIFIED"
                          : faceData?.biometric_identity_verified === true && faceData?.calibrated === true
                          ? "CALIBRATED BIOMETRIC MATCH"
                          : "NOT BIOMETRICALLY VERIFIED"}
                      </span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-zinc-400">HOG COSINE SIMILARITY:</span>
                      <span className="text-white font-bold">
                        {isFaceConsentBlocked ? "N/A" : formatNullableNumber(faceData?.similarity_score, "%", "N/A")}
                      </span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-zinc-400">BIOMETRIC CONFIDENCE:</span>
                      <span className="text-white font-bold">
                        {isFaceConsentBlocked ? "N/A" : formatNullableNumber(faceData?.confidence, "%", "N/A")}
                      </span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-zinc-400">DOCUMENT FACE DETECTED:</span>
                      <span className="text-white font-bold">
                        {isFaceConsentBlocked
                          ? "N/A (BLOCKED)"
                          : faceData?.face_detected_document === undefined
                          ? "N/A"
                          : faceData.face_detected_document
                          ? "YES"
                          : "NO"}
                      </span>
                    </div>
                    <div className="pt-2 border-t border-zinc-800 text-zinc-400 text-[11px] leading-relaxed">
                      {faceData?.details ||
                        (isFaceConsentBlocked
                          ? "Biometric facial comparison was blocked pending case biometric consent."
                          : "HOG + grayscale facial comparison is an uncalibrated similarity heuristic and does not constitute calibrated biometric identification.")}
                    </div>
                  </div>
                </div>

                <div className="p-6 rounded-xl bg-zinc-950 border border-zinc-800 space-y-4">
                  <div className="flex flex-wrap items-center justify-between gap-2 text-xs font-mono font-bold text-white uppercase">
                    <div className="flex items-center space-x-2">
                      <Scan className="w-4 h-4 text-zinc-300" />
                      <span>SYNTHETIC MEDIA & SPECTRAL ANALYSIS</span>
                    </div>
                    <span className={`px-2 py-0.5 rounded bg-black border text-[10px] ${synthHeaderMeta.cls}`}>
                      {synthHeaderMeta.label}
                    </span>
                  </div>

                  <div className="p-4 rounded-xl bg-black border border-zinc-800 space-y-2.5 font-mono text-xs">
                    <div className="flex justify-between">
                      <span className="text-zinc-400">ANALYSIS STATE:</span>
                      <span className={isSynthConsentBlocked ? "text-amber-200 font-bold" : "text-white font-bold"}>
                        {isSynthConsentBlocked
                          ? "CONSENT REQUIRED"
                          : formatVerificationStatus(
                              synthData?.analysis_state ||
                                synthData?.status ||
                                (synthData ? "NOT_CONFIGURED" : "NOT_RECORDED")
                            )}
                      </span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-zinc-400">SYNTHETIC RISK:</span>
                      <span className={isSynthConsentBlocked ? "text-amber-200 font-bold" : "text-white font-bold"}>
                        {isSynthConsentBlocked ? "CONSENT REQUIRED" : getSyntheticRiskDisplayText(synthData)}
                      </span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-zinc-400">SPECTRAL CONFIDENCE:</span>
                      <span className="text-white font-bold">
                        {isSynthConsentBlocked ? "N/A" : formatNullableNumber(synthData?.confidence, "%", "N/A")}
                      </span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-zinc-400">ONNX INFERENCE EXECUTED:</span>
                      <span className="text-zinc-200 font-bold">
                        {synthData?.onnx_inference_executed === true
                          ? "YES (EXECUTED)"
                          : synthData?.onnx_model_status
                          ? `NO (${formatVerificationStatus(synthData.onnx_model_status)})`
                          : "NO (NOT EXECUTED)"}
                      </span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-zinc-400">METHOD:</span>
                      <span className="text-zinc-200">
                        {isSynthConsentBlocked
                          ? "BLOCKED NO BIOMETRIC CONSENT"
                          : formatVerificationStatus(synthData?.method || "2D FFT SPECTRAL HEURISTIC (UNCALIBRATED)")}
                      </span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-zinc-400">AZIMUTHAL VARIANCE:</span>
                      <span className="text-white font-bold">
                        {isSynthConsentBlocked ? "N/A" : formatNullableNumber(synthData?.azimuthal_variance, "", "N/A")}
                      </span>
                    </div>
                    <div className="pt-2 border-t border-zinc-800 text-zinc-300 text-[11px] leading-relaxed">
                      {synthData?.explanation ||
                        synthData?.status_explanation ||
                        (isSynthConsentBlocked
                          ? "Portrait synthetic-media analysis was blocked because biometric consent has not been granted."
                          : "2D FFT spectral check is an uncalibrated heuristic indicator only.")}
                    </div>
                    {synthData?.model_info && (
                      <div className="text-[10px] text-zinc-500">{synthData.model_info}</div>
                    )}
                  </div>
                </div>
              </div>
            );
          })()}

        {activeTab === "CONSISTENCY" && (
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            <div className="p-6 rounded-xl bg-zinc-950 border border-zinc-800 space-y-4">
              <div className="space-y-1">
                <h3 className="text-xs font-mono font-bold text-white uppercase">
                  QR CODE & BARCODE CONSISTENCY ({perDocQr.length > 0 ? "PER-DOCUMENT" : "AGGREGATE"})
                </h3>
                <p className="text-[11px] font-mono text-zinc-400">
                  Unsigned QR consistency checks agreement with extracted OCR text only and is NOT cryptographic issuer authentication.
                </p>
              </div>
              {perDocQr.length > 0
                ? perDocQr.map((qrItem, idx) =>
                    renderQrCard(
                      qrItem,
                      `DOCUMENT ${qrItem.document_id || `#${idx + 1}`}`,
                      assuranceLevel,
                      `qr-${qrItem.document_id || idx}`
                    )
                  )
                : renderQrCard(
                    analysis.qr_mrz_analysis?.qr_analysis || {},
                    "AGGREGATE QR SUMMARY (HISTORICAL FALLBACK)",
                    assuranceLevel,
                    "qr-agg"
                  )}

              <div className="space-y-1 pt-2">
                <h3 className="text-xs font-mono font-bold text-white uppercase">
                  ICAO DOC 9303 MRZ SYNTAX & CHECK-DIGIT VALIDATION ({perDocMrz.length > 0 ? "PER-DOCUMENT" : "AGGREGATE"})
                </h3>
                <p className="text-[11px] font-mono text-zinc-400">
                  MRZ check digits are non-cryptographic modulus-10 syntax checks only and do not authenticate document origin.
                </p>
              </div>
              {perDocMrz.length > 0
                ? perDocMrz.map((mrzItem, idx) =>
                    renderMrzCard(
                      mrzItem,
                      `DOCUMENT ${mrzItem.document_id || `#${idx + 1}`}`,
                      assuranceMeta.isCryptographicallyVerified,
                      `mrz-${mrzItem.document_id || idx}`
                    )
                  )
                : renderMrzCard(
                    analysis.qr_mrz_analysis?.mrz_analysis || {},
                    "AGGREGATE MRZ SUMMARY (HISTORICAL FALLBACK)",
                    assuranceMeta.isCryptographicallyVerified,
                    "mrz-agg"
                  )}
            </div>

            <div className="p-6 rounded-xl bg-zinc-950 border border-zinc-800 space-y-4">
              <h3 className="text-xs font-mono font-bold text-white uppercase">
                CROSS-DOCUMENT IDENTITY RECONCILIATION
              </h3>
              <div className="p-4 rounded-xl bg-black border border-zinc-800 space-y-3 font-mono text-xs">
                <div className="flex justify-between">
                  <span className="text-zinc-400">RECONCILIATION STATUS:</span>
                  <span className="text-white font-bold">
                    {formatVerificationStatus(
                      analysis.cross_document_analysis?.cross_check_status || "SINGLE_DOCUMENT_ONLY"
                    )}
                  </span>
                </div>
                <div className="text-zinc-300 text-xs leading-relaxed">
                  {analysis.cross_document_analysis?.summary ||
                    "Cross-document reconciliation summary not recorded."}
                </div>
                {analysis.cross_document_analysis?.discrepancies &&
                  analysis.cross_document_analysis.discrepancies.length > 0 && (
                    <div className="p-3 bg-zinc-900 border border-zinc-700 rounded text-zinc-200 text-xs">
                      {analysis.cross_document_analysis.discrepancies.map((d: string, i: number) => (
                        <div key={i}>• {d}</div>
                      ))}
                    </div>
                  )}
              </div>
            </div>
          </div>
        )}

        {activeTab === "BLOCKCHAIN" && (
          <div className="p-6 rounded-xl bg-zinc-950 border border-zinc-800 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center space-x-2 text-xs font-mono font-bold text-white uppercase">
                <Blocks className="w-4 h-4 text-zinc-300" />
                <span>INTERNAL INTEGRITY LEDGER (HASH-CHAINED EVIDENCE)</span>
              </div>
              <span className="text-[11px] font-mono text-zinc-300 border border-zinc-700 bg-zinc-900 px-2 py-0.5 rounded">
                INTERNAL DB ONLY • NOT EXTERNALLY ANCHORED
              </span>
            </div>

            {ledgerLoadError && (
              <div className="p-2.5 rounded bg-red-950/30 border border-red-800/60 text-[11px] font-mono text-red-200">
                Ledger lookup error: {ledgerLoadError}
              </div>
            )}

            <div className="divide-y divide-zinc-800/80 font-mono text-xs">
              {docs.map((doc, i) => {
                const matchedRecord = ledgerRecords.find(
                  (rec) => rec.document_id === doc.document_id || rec.document_hash === doc.sha256_hash
                );
                return (
                  <div key={i} className="py-3 space-y-2">
                    <div className="text-white font-semibold flex items-center space-x-2">
                      <span>Document: {doc.original_filename}</span>
                      <span className="text-zinc-500">•</span>
                      <span className="text-zinc-400">{doc.doc_type}</span>
                    </div>
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-[11px] text-zinc-400">
                      <div>
                        <span className="text-zinc-500 block">SHA-256 HASH:</span>
                        <span className="text-zinc-200 break-all">{doc.sha256_hash}</span>
                      </div>
                      <div>
                        <span className="text-zinc-500 block">LEDGER STATUS:</span>
                        <span className="text-white font-bold">
                          {ledgerLoadError
                            ? "UNAVAILABLE (LOOKUP FAILED)"
                            : matchedRecord
                            ? `RECORDED (#${matchedRecord.block_index ?? matchedRecord.block_number ?? "N/A"} • ${matchedRecord.integrity_status})`
                            : "NOT YET RECORDED"}
                        </span>
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        )}

        {/* Part 9: Legacy Pillar Compatibility View (Historical Only) */}
        {breakdown.pillars && breakdown.pillars.length > 0 && (
          <div className="p-6 rounded-xl bg-zinc-950/70 border border-zinc-800/80 space-y-3">
            <div className="border-b border-zinc-800/80 pb-2">
              <h2 className="text-xs font-mono font-bold text-zinc-300 uppercase tracking-wider">
                LEGACY PILLAR COMPATIBILITY VIEW
              </h2>
              <p className="text-[11px] font-mono text-zinc-500 mt-0.5">
                Historical projection only — legacy pillar weights below do NOT represent the active Stage 3 evidence-based scoring formula (Noise and ORB carry 0.0 weight).
              </p>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2.5">
              {breakdown.pillars.map((pillar) => (
                <div
                  key={pillar.name}
                  className="p-3 rounded-lg bg-black border border-zinc-800/90 font-mono text-xs flex flex-col gap-1"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-zinc-300 truncate">{pillar.display_name || pillar.name}</span>
                    <span
                      className={`px-2 py-0.5 rounded border text-[10px] font-bold shrink-0 ${getPillarBadgeStyle(
                        pillar.status
                      )}`}
                    >
                      {formatVerificationStatus(pillar.status)}
                    </span>
                  </div>
                  <div className="text-[11px] text-zinc-500 flex justify-between">
                    <span>Legacy Score: {formatNullableNumber(pillar.score, "/100", "N/A")}</span>
                    <span>Legacy Wt: {Math.round((pillar.weight || 0) * 100)}%</span>
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>
    </AppShell>
  );
}

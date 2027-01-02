"use client";

import React, { useCallback, useEffect, useState } from "react";
import { useParams, useRouter } from "next/navigation";
import AppShell from "@/components/AppShell";
import { useFacilityWorld } from "@/components/world/FacilityWorldContext";
import { SpatialWorkspaceLayout } from "@/components/world/SpatialWorkspaceLayout";
import BiometricConsentPanel from "@/components/BiometricConsentPanel";
import CaseGovernancePanel from "@/components/CaseGovernancePanel";
import DecisionPanel from "@/components/DecisionPanel";
import TrustAssessmentPanel from "@/components/TrustAssessmentPanel";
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
    <div key={keyProp} className="p-4 rounded-xl bg-[#07111F] border border-[#1B2D45] space-y-2 font-mono text-xs">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#1B2D45]/80 pb-2">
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
        <span className="text-[#9AA9BA]">DOCUMENT TYPE / POLICY:</span>
        <span className="text-[#E2E8F0]">
          {qr.doc_type || "UNSPECIFIED"} •{" "}
          {qr.qr_required === true ? "REQUIRED" : qr.applicable_for_doc_type ? "APPLICABLE" : "CONDITIONAL / SKIPPED"}
        </span>
      </div>
      <div className="flex justify-between">
        <span className="text-[#9AA9BA]">QR / BARCODE PRESENT:</span>
        <span className="text-white">{qr.detected ? "YES" : "NOT PRESENT"}</span>
      </div>
      <div className="flex justify-between">
        <span className="text-[#9AA9BA]">PAYLOAD DECODED:</span>
        <span className="text-white">
          {qr.payload_decoded === true ? "YES" : qr.detected ? "NO" : "NOT PRESENT"}
        </span>
      </div>
      <div className="flex justify-between">
        <span className="text-[#9AA9BA]">STRUCTURAL VALIDITY:</span>
        <span className="text-white">
          {qr.structure_valid === true ? "VALID" : qr.payload_decoded ? "INVALID / UNSTRUCTURED" : "NOT PRESENT"}
        </span>
      </div>
      <div className="flex justify-between">
        <span className="text-[#9AA9BA]">CRYPTOGRAPHIC SIGNATURE:</span>
        <span className="text-[#E2E8F0] font-bold">
          {getQrCryptoDisplayText(qr.cryptographic_verification, assuranceLevel)}
        </span>
      </div>
      {qr.notes && <div className="text-[11px] text-[#9AA9BA] pt-1">{qr.notes}</div>}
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
    <div key={keyProp} className="p-4 rounded-xl bg-[#07111F] border border-[#1B2D45] space-y-2 font-mono text-xs">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#1B2D45]/80 pb-2">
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
        <span className="text-[#9AA9BA]">DOCUMENT TYPE / POLICY:</span>
        <span className="text-[#E2E8F0]">
          {mrz.doc_type || "UNSPECIFIED"} •{" "}
          {mrz.mrz_required === true ? "REQUIRED" : mrz.applicable_for_doc_type ? "APPLICABLE" : "NOT REQUIRED"}
        </span>
      </div>
      <div className="flex justify-between">
        <span className="text-[#9AA9BA]">MRZ ZONE DETECTED:</span>
        <span className="text-white">{mrz.mrz_detected ? "YES" : "NOT PRESENT"}</span>
      </div>
      <div className="flex justify-between">
        <span className="text-[#9AA9BA]">FORMAT:</span>
        <span className="text-[#CBD5E1]">{mrz.mrz_format || "NOT PRESENT"}</span>
      </div>
      <div className="flex justify-between">
        <span className="text-[#9AA9BA]">STRUCTURE VALID:</span>
        <span className="text-white">
          {mrz.mrz_detected ? (mrz.structure_valid === false ? "INVALID" : "VALID") : "NOT PRESENT"}
        </span>
      </div>
      <div className="flex justify-between">
        <span className="text-[#9AA9BA]">CHECK-DIGIT VALIDATION:</span>
        <span className="text-white font-bold">
          {getMrzCheckDigitDisplayText(mrz.checksum_valid, mrz.mrz_detected)}
        </span>
      </div>
      <div className="flex justify-between">
        <span className="text-[#9AA9BA]">DOCUMENT AUTHENTICITY:</span>
        <span className="text-[#CBD5E1] font-bold">
          {mrzAuthVerified
            ? "CRYPTOGRAPHICALLY VERIFIED (PASSIVE AUTH)"
            : mrz.mrz_detected
            ? "NOT ESTABLISHED (NON-CRYPTOGRAPHIC SYNTAX ONLY)"
            : "NOT PRESENT"}
        </span>
      </div>
      {mrz.notes && <div className="text-[11px] text-[#9AA9BA] pt-1">{mrz.notes}</div>}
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
  const [processedBlobUrl, setProcessedBlobUrl] = useState<string | undefined>(undefined);
  const [heatmapBlobUrl, setHeatmapBlobUrl] = useState<string | undefined>(undefined);
  const [artifactError, setArtifactError] = useState("");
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
    apiRequest<LedgerRecordItem[]>(
      `/api/v1/blockchain/records?case_id=${encodeURIComponent(caseId)}&limit=100`
    )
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
  const activePreprocAvailable = Boolean(
    activeDoc?.forensic_result?.compression_artifacts?.preprocessing?.preprocessed_preview_available
  );

  useEffect(() => {
    let active = true;
    let origUrl = "";
    let procUrl = "";
    let heatUrl = "";

    async function loadArtifacts() {
      if (!activeDocId) {
        setOriginalBlobUrl("");
        setProcessedBlobUrl(undefined);
        setHeatmapBlobUrl(undefined);
        setArtifactError("");
        return;
      }
      if (active) setArtifactError("");
      try {
        if (activeMimeType !== "application/pdf") {
          origUrl = await fetchProtectedBlobUrl(`/api/v1/documents/${activeDocId}/file`);
          if (active) setOriginalBlobUrl(origUrl);
        } else if (active) {
          setOriginalBlobUrl("");
        }

        if (activePreprocAvailable) {
          try {
            procUrl = await fetchProtectedBlobUrl(
              `/api/v1/documents/${activeDocId}/file?derived=true&artifact=preprocessed`
            );
            if (active) setProcessedBlobUrl(procUrl);
          } catch (procErr: unknown) {
            if (active) {
              setProcessedBlobUrl(undefined);
              setArtifactError(getErrorMessage(procErr, "Preprocessed document preview could not be loaded."));
            }
          }
        } else if (active) {
          setProcessedBlobUrl(undefined);
        }

        if (activeDerivedPath) {
          heatUrl = await fetchProtectedBlobUrl(`/api/v1/documents/${activeDocId}/file?derived=true`);
          if (active) setHeatmapBlobUrl(heatUrl);
        } else if (active) {
          setHeatmapBlobUrl(undefined);
        }
      } catch (err: unknown) {
        if (active) {
          setOriginalBlobUrl("");
          setProcessedBlobUrl(undefined);
          setHeatmapBlobUrl(undefined);
          setArtifactError(getErrorMessage(err, "Unable to load protected forensic evidence image."));
        }
      }
    }

    loadArtifacts();
    return () => {
      active = false;
      if (origUrl) URL.revokeObjectURL(origUrl);
      if (procUrl) URL.revokeObjectURL(procUrl);
      if (heatUrl) URL.revokeObjectURL(heatUrl);
    };
  }, [activeDocId, activeDerivedPath, activeMimeType, activePreprocAvailable]);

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

  const { setRoomSlice } = useFacilityWorld();
  const [explodeFactor, setExplodeFactor] = useState(1.0);
  const [labViewTab, setLabViewTab] = useState<"layers" | "trust">("layers");

  const activeElaStatus = formatElaStatusDisplay(activeDoc?.forensic_result?.ela_anomaly_detected);
  const activeRegionsRaw = activeDoc?.forensic_result?.suspicious_regions;
  const activeRegionCount = activeRegionsRaw?.length ?? 0;
  const activeOrigRes = activeDoc?.forensic_result?.compression_artifacts?.preprocessing?.original_resolution;
  const activeProcRes = activeDoc?.forensic_result?.compression_artifacts?.preprocessing?.processed_resolution;

  useEffect(() => {
    if (!caseData) return;
    const mappedRegions = (activeRegionsRaw || []).map((rg, idx) => ({
      id: `roi-${idx}`,
      x: rg.x,
      y: rg.y,
      w: rg.w,
      h: rg.h,
      reason: rg.reason,
    }));
    setRoomSlice("forensics", (prev) => {
      const sameCase = prev?.mode === "case" && prev.caseId === caseData.case_id;
      return {
        ...(sameCase ? prev : {}),
        mode: "case",
        caseId: caseData.case_id,
        explodeFactor,
        viewTab: labViewTab,
        layers: [
          {
            id: "layer-original",
            label: "01 ORIGINAL EVIDENCE",
            sub: activeDoc?.original_filename || "SHA-256 Preserved Source",
            status: originalBlobUrl
              ? "ORIGINAL IMAGE"
              : activeDoc?.mime_type === "application/pdf"
              ? "PDF / NO RASTER"
              : artifactError
              ? "LOAD ERROR"
              : activeDoc
              ? "LOADING IMAGE"
              : "NONE",
            imageUrl: originalBlobUrl || null,
            naturalWidth: activeOrigRes?.width ?? null,
            naturalHeight: activeOrigRes?.height ?? null,
            regions: originalBlobUrl ? mappedRegions : undefined,
            colorHex: "#D6B36A",
            colorNum: 0xd6b36a,
          },
          {
            id: "layer-preprocess",
            label: "02 ALIGNED / PREPROCESSED",
            sub: activeDoc?.doc_type || "Geometric Normalization",
            status: processedBlobUrl ? "PREPROCESSED" : "NOT GENERATED",
            imageUrl: processedBlobUrl || null,
            naturalWidth: activeProcRes?.width ?? null,
            naturalHeight: activeProcRes?.height ?? null,
            colorHex: "#22D3EE",
            colorNum: 0x22d3ee,
          },
          {
            id: "layer-ela",
            label: "03 ELA HEATMAP",
            sub: activeElaStatus,
            status: heatmapBlobUrl ? "HEATMAP IMAGE" : "UNAVAILABLE",
            imageUrl: heatmapBlobUrl || null,
            regions: heatmapBlobUrl ? mappedRegions : undefined,
            naturalWidth: activeOrigRes?.width ?? null,
            naturalHeight: activeOrigRes?.height ?? null,
            colorHex: "#60A5FA",
            colorNum: 0x60a5fa,
          },
          {
            id: "layer-roi",
            label: "04 DIAGNOSTIC SIGNALS",
            sub: `${activeRegionCount} region(s) flagged (wt 0.0)`,
            status: "DIAGNOSTIC",
            colorHex: "#FBBF24",
            colorNum: 0xfbbf24,
          },
        ],
      };
    });
  }, [
    setRoomSlice,
    caseData,
    explodeFactor,
    labViewTab,
    activeDoc,
    artifactError,
    originalBlobUrl,
    processedBlobUrl,
    heatmapBlobUrl,
    activeElaStatus,
    activeRegionsRaw,
    activeRegionCount,
    activeOrigRes,
    activeProcRes,
  ]);

  if (loading) {
    return (
      <AppShell>
        <div className="flex items-center justify-center min-h-[60vh] font-mono text-[#9AA9BA] text-xs">
          <div className="flex flex-col items-center space-y-3">
            <div className="w-8 h-8 border-2 border-[#D6B36A] border-t-transparent rounded-full animate-spin" />
            <span>DECRYPTING SCREENING DOSSIER {caseId}...</span>
          </div>
        </div>
      </AppShell>
    );
  }

  if (error || !caseData) {
    return (
      <AppShell>
        <div className="p-8 max-w-lg mx-auto text-center space-y-4 font-mono bg-[#0C1828] border border-[#1B2D45] rounded-xl mt-12">
          <div className="text-white text-sm">{error || "Case record not found."}</div>
          <button
            onClick={() => router.push("/dashboard")}
            className="px-4 py-2 bg-[#D6B36A] hover:bg-[#F0D9A3] text-[#040812] font-bold text-xs rounded transition"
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
    ? "bg-[#F87171]/15 text-[#FCA5A5] border-[#F87171]/40"
    : isProcessingWorkflow
    ? "bg-[#07111F] text-[#55D6C2] border-[#55D6C2]/60"
    : isPendingWorkflow
    ? "bg-[#07111F] text-[#9AA9BA] border-[#1B2D45]"
    : "bg-[#07111F] text-[#CBD5E1] border-[#263B56]";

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

  const copyHash = async (hash: string) => {
    try {
      if (typeof navigator !== "undefined" && navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(hash);
        setCopiedHash(true);
        setTimeout(() => setCopiedHash(false), 2000);
      }
    } catch {
      setCopiedHash(false);
    }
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
      <SpatialWorkspaceLayout
        room="forensics"
        title={`Case ${caseData.case_id}`}
        hint="Switch Layers / Evidence Chamber • Adjust Layer Separation • Drag to orbit"
      >
        <div className="space-y-4">
        <div className="rounded-xl bg-[#07111F]/80 border border-[#60A5FA]/30 p-3 flex flex-wrap items-center justify-between gap-2 text-[10px] font-mono">
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={() => setLabViewTab("layers")}
              className={`px-2.5 py-1 rounded border transition-colors ${
                labViewTab === "layers" ? "bg-[#0C1D33] border-[#60A5FA]/60 text-white" : "bg-[#040812]/70 border-[#1B2D45] text-[#9AA9BA]"
              }`}
            >
              3D Evidence Layers
            </button>
            <button
              type="button"
              onClick={() => setLabViewTab("trust")}
              className={`px-2.5 py-1 rounded border transition-colors ${
                labViewTab === "trust" ? "bg-[#0C1D33] border-[#D6B36A]/60 text-[#F0D9A3]" : "bg-[#040812]/70 border-[#1B2D45] text-[#9AA9BA]"
              }`}
            >
              Evidence Chamber
            </button>
          </div>
          {labViewTab === "layers" && (
            <label className="inline-flex items-center gap-2 text-[#CBD5E1]">
              <span>Spread</span>
              <input
                type="range"
                min={0}
                max={1.8}
                step={0.1}
                value={explodeFactor}
                onChange={(e) => setExplodeFactor(parseFloat(e.target.value))}
                className="w-20 accent-[#60A5FA]"
                aria-label="3D layer separation"
              />
            </label>
          )}
        </div>
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-[#1B2D45] pb-4">
          <div className="flex items-center space-x-3">
            <button
              type="button"
              aria-label="Back to screening history"
              title="Back to screening history"
              onClick={() => router.push("/history")}
              className="p-2 rounded bg-[#07111F] hover:bg-[#1B2D45] border border-[#1B2D45] text-[#9AA9BA] hover:text-[#F5F7FA] transition"
            >
              <ArrowLeft className="w-4 h-4" />
            </button>
            <div>
              <div className="flex flex-wrap items-center space-x-2">
                <span className="text-[11px] font-mono text-[#9AA9BA] tracking-widest uppercase">
                  FORENSIC SCREENING DOSSIER
                </span>
                <span className="text-[#9AA9BA]">•</span>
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
              className="flex items-center space-x-2 px-4 py-2 rounded-lg bg-[#D6B36A] hover:bg-[#F0D9A3] text-[#040812] font-bold transition disabled:opacity-50"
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
                ? "bg-[#F87171]/15 border-[#F87171]/40 text-red-200"
                : isProcessingWorkflow
                ? "bg-[#0C1828] border-[#55D6C2]/60 text-sky-200"
                : "bg-[#0C1828] border-[#263B56] text-[#CBD5E1]"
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

        <div className="grid grid-cols-1 gap-4">
          <TrustScoreGauge
            score={rawTrustScore}
            riskLevel={riskLevel}
            authenticityAssuranceLevel={assuranceLevel}
            evidenceSufficiencyState={sufficiencyState}
            insufficientUsableEvidence={insufficientUsable}
            insufficientForAssurance={insufficientForAssurance}
            calibratedProbability={calibratedProb}
          />

          <div className="p-4 bg-[#0C1828] border border-[#1B2D45] rounded-xl flex flex-col justify-between space-y-4">
            <div className="space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs font-mono border-b border-[#1B2D45] pb-3">
                <span className="text-white font-bold">EVIDENCE-BASED ASSESSMENT SUMMARY</span>
                <span className="text-[#9AA9BA]">{new Date(caseData.created_at).toUTCString()}</span>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5 font-mono text-xs">
                <div className="p-3 rounded-lg bg-[#07111F] border border-[#1B2D45]">
                  <div className="text-[10px] text-[#9AA9BA] uppercase">IDENTITY TRUST SCORE (V9)</div>
                  <div className="text-base font-bold text-white mt-0.5">
                    {formatNullableNumber(rawTrustScore, " / 100", "NOT SCORED")}
                  </div>
                  <div className="text-[10px] text-[#9AA9BA]">
                    Non-probabilistic additive index • see Phase C breakdown below
                  </div>
                </div>

                <div className="p-3 rounded-lg bg-[#07111F] border border-[#1B2D45]">
                  <div className="text-[10px] text-[#9AA9BA] uppercase">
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

                <div className="p-3 rounded-lg bg-[#07111F] border border-[#1B2D45]">
                  <div className="text-[10px] text-[#9AA9BA] uppercase">AUTHENTICITY ASSURANCE</div>
                  <div className="mt-1">
                    {isNonCompletedWorkflow ? (
                      <span className="inline-block px-2 py-0.5 rounded border text-[10px] font-bold bg-[#07111F] text-[#9AA9BA] border-[#263B56]">
                        UNAVAILABLE ({workflowStatus})
                      </span>
                    ) : (
                      <span className={`inline-block px-2 py-0.5 rounded border text-[10px] font-bold ${assuranceMeta.badgeStyle}`}>
                        {assuranceMeta.label}
                      </span>
                    )}
                  </div>
                </div>

                <div className="p-3 rounded-lg bg-[#07111F] border border-[#1B2D45]">
                  <div className="text-[10px] text-[#9AA9BA] uppercase">EVIDENCE SUFFICIENCY STATE</div>
                  <div className="text-[#E2E8F0] font-semibold mt-1 text-[11px]">
                    {isNonCompletedWorkflow
                      ? `UNAVAILABLE (${workflowStatus})`
                      : getSufficiencyStateLabel(sufficiencyState)}
                  </div>
                </div>

                <div className="p-3 rounded-lg bg-[#07111F] border border-[#1B2D45]">
                  <div className="text-[10px] text-[#9AA9BA] uppercase">INSUFFICIENT USABLE EVIDENCE</div>
                  <div
                    className={`font-bold mt-1 text-[11px] ${
                      isNonCompletedWorkflow
                        ? "text-[#9AA9BA]"
                        : insufficientUsable === true
                        ? "text-[#FBBF24]"
                        : "text-[#E2E8F0]"
                    }`}
                  >
                    {isNonCompletedWorkflow
                      ? `UNAVAILABLE (${workflowStatus})`
                      : formatTriStateFlag(insufficientUsable, "YES (MISSING BASELINE)", "NO (BASELINE PRESENT)")}
                  </div>
                </div>

                <div className="p-3 rounded-lg bg-[#07111F] border border-[#1B2D45]">
                  <div className="text-[10px] text-[#9AA9BA] uppercase">INSUFFICIENT FOR ASSURANCE</div>
                  <div
                    className={`font-bold mt-1 text-[11px] ${
                      isNonCompletedWorkflow
                        ? "text-[#9AA9BA]"
                        : insufficientForAssurance === true
                        ? "text-[#FBBF24]"
                        : "text-[#E2E8F0]"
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

              <div className="p-3.5 rounded-lg bg-[#07111F] border border-[#1B2D45] font-mono text-xs space-y-1.5">
                <div className="text-[10px] text-[#9AA9BA] uppercase">EVIDENCE STATE REASON & INTERPRETATION</div>
                <div className="text-[#E2E8F0] leading-relaxed">
                  {evidenceStateReason ||
                    "AI-assisted screening completed across available checks. Review individual evidence items below."}
                </div>
                <div className="text-[11px] text-[#9AA9BA]">
                  {isNonCompletedWorkflow
                    ? `Workflow state is ${workflowStatus}; authenticity assurance classification is only issued for completed screenings.`
                    : assuranceMeta.description}
                </div>
              </div>

              <div>
                <div className="text-[11px] font-mono text-[#9AA9BA] uppercase tracking-wider mb-2">
                  SCORE DIMENSIONS (TECHNICAL ASSESSMENT BREAKDOWN)
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 font-mono text-xs">
                  <div className="p-3 rounded-lg bg-[#07111F] border border-[#1B2D45]">
                    <div className="text-[10px] text-[#9AA9BA] uppercase">EVIDENCE COVERAGE</div>
                    <div className="text-lg font-bold text-white mt-0.5">
                      {formatNullableNumber(scoreDims.evidence_coverage_score, " / 100", "N/A")}
                    </div>
                    <div className="text-[10px] text-[#9AA9BA] mt-0.5">Required applicable checks executed</div>
                  </div>
                  <div className="p-3 rounded-lg bg-[#07111F] border border-[#1B2D45]">
                    <div className="text-[10px] text-[#9AA9BA] uppercase">TECHNICAL VALIDITY</div>
                    <div className="text-lg font-bold text-white mt-0.5">
                      {formatNullableNumber(scoreDims.technical_validity_score, " / 100", "N/A")}
                    </div>
                    <div className="text-[10px] text-[#9AA9BA] mt-0.5">Format & eligible technical checks</div>
                  </div>
                  <div className="p-3 rounded-lg bg-[#07111F] border border-[#1B2D45]">
                    <div className="text-[10px] text-[#9AA9BA] uppercase">CONSISTENCY SCORE</div>
                    <div className="text-lg font-bold text-white mt-0.5">
                      {formatNullableNumber(scoreDims.consistency_score, " / 100", "N/A")}
                    </div>
                    <div className="text-[10px] text-[#9AA9BA] mt-0.5">Local QR/MRZ/OCR attribute agreement</div>
                  </div>
                </div>
              </div>

              <div>
                <div className="text-[11px] font-mono text-[#9AA9BA] uppercase tracking-wider mb-1.5">
                  CONTRIBUTING FACTORS & ANOMALIES
                </div>
                <div className="space-y-1.5">
                  {!isNonCompletedWorkflow && breakdown.contributing_factors && breakdown.contributing_factors.length > 0 ? (
                    breakdown.contributing_factors.map((factor: string, idx: number) => (
                      <div key={idx} className="flex items-start space-x-2 text-xs font-mono text-[#CBD5E1]">
                        <span className="text-white font-bold">•</span>
                        <span>{factor}</span>
                      </div>
                    ))
                  ) : (
                    <div className="text-xs font-mono text-[#9AA9BA]">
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
              <div className="p-3 bg-[#07111F] border border-[#1B2D45] rounded-lg text-xs font-mono space-y-2">
                <div className="flex items-center justify-between gap-2">
                  <div className="overflow-hidden min-w-0">
                    <span className="text-[10px] text-[#9AA9BA] uppercase block truncate" title={activeDoc.original_filename}>
                      ACTIVE DOCUMENT SHA-256 FINGERPRINT ({activeDoc.original_filename})
                    </span>
                    <span className="text-[#E2E8F0] truncate block font-bold">{activeDoc.sha256_hash}</span>
                  </div>
                  <button
                    type="button"
                    aria-label="Copy SHA-256 fingerprint"
                    onClick={() => copyHash(activeDoc.sha256_hash)}
                    className="p-1.5 rounded hover:bg-[#1B2D45] text-[#9AA9BA] hover:text-[#F5F7FA] shrink-0"
                    title="Copy SHA-256"
                  >
                    {copiedHash ? <Check className="w-4 h-4 text-white" /> : <Copy className="w-4 h-4" />}
                  </button>
                </div>
                <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[10px] text-[#9AA9BA] border-t border-[#1B2D45]/70 pt-2">
                  <span>MIME: <strong className="text-[#CBD5E1]">{activeDoc.mime_type}</strong></span>
                  <span>SIZE: <strong className="text-[#CBD5E1]">{Math.max(1, Math.round((activeDoc.file_size || 0) / 1024))} KB</strong></span>
                  <span>STATUS: <strong className="text-[#67E8F9]">{activeDoc.processing_status}</strong></span>
                  <span>UPLOADED: <strong className="text-[#CBD5E1]">{new Date(activeDoc.upload_timestamp).toLocaleString()}</strong></span>
                </div>
              </div>
            )}
          </div>
        </div>

        <DecisionPanel
          caseId={caseData.case_id}
          caseStatus={caseData.status}
          assignedTo={caseData.assigned_to}
          createdBy={caseData.created_by}
        />

        <TrustAssessmentPanel
          caseId={caseData.case_id}
          caseStatus={caseData.status}
        />

        <BiometricConsentPanel
          key={caseData.case_id}
          caseId={caseData.case_id}
          createdBy={caseData.created_by}
          assignedTo={caseData.assigned_to}
          onConsentChanged={reloadCase}
        />

        <CaseGovernancePanel caseData={caseData} onUpdated={reloadCase} />

        {/* Stage 3 Evidence Checks Ledger */}
        <div className="p-6 rounded-xl bg-[#0C1828] border border-[#1B2D45] space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#1B2D45] pb-3">
            <div>
              <h2 className="text-xs font-mono font-bold text-white uppercase tracking-wider">
                STAGE 3 EVIDENCE CHECKS LEDGER
              </h2>
              <p className="text-[11px] font-mono text-[#9AA9BA] mt-0.5">
                Per-check availability, calibration status, scoring eligibility, weight, and rationale. Missing checks never receive phantom points.
              </p>
            </div>
            {ledgerDocIds.length > 1 && (
              <div className="flex flex-wrap items-center gap-1.5 font-mono text-[11px]">
                <button
                  onClick={() => setSelectedLedgerDoc("ALL")}
                  className={`px-2.5 py-1 rounded border transition ${
                    activeLedgerFilter === "ALL"
                      ? "bg-[#D6B36A] text-[#040812] border-[#F0D9A3]/60 font-bold"
                      : "bg-[#07111F] text-[#9AA9BA] border-[#1B2D45] hover:text-[#F5F7FA]"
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
                        ? "bg-[#D6B36A] text-[#040812] border-[#F0D9A3]/60 font-bold"
                        : "bg-[#07111F] text-[#9AA9BA] border-[#1B2D45] hover:text-[#F5F7FA]"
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
                  <tr className="border-b border-[#1B2D45] text-[10px] text-[#9AA9BA] uppercase">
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
                <tbody className="divide-y divide-[#1B2D45]/80 text-[11px]">
                  {filteredChecks.map((chk, idx) => (
                    <tr key={`${chk.document_id}-${chk.check_id}-${idx}`} className="align-top hover:bg-[#1B2D45]/40">
                      <td className="py-2.5 pr-3 whitespace-nowrap">
                        <div className="text-white font-semibold">{chk.document_id}</div>
                        <div className="text-[10px] text-[#9AA9BA]">{chk.document_type}</div>
                      </td>
                      <td className="py-2.5 pr-3 whitespace-nowrap">
                        <div className="text-[#E2E8F0]">{chk.check_id}</div>
                        <div className="text-[10px] text-[#9AA9BA]">{chk.dimension}</div>
                      </td>
                      <td className="py-2.5 pr-3 whitespace-nowrap text-[#CBD5E1]">
                        {formatVerificationStatus(chk.availability)}
                      </td>
                      <td className="py-2.5 pr-3 whitespace-nowrap">
                        <span className={`px-2 py-0.5 rounded border text-[10px] font-bold ${getPillarBadgeStyle(chk.outcome)}`}>
                          {formatVerificationStatus(chk.outcome)}
                        </span>
                      </td>
                      <td className="py-2.5 pr-3 text-[#CBD5E1]">
                        {formatVerificationStatus(chk.calibration_status)}
                      </td>
                      <td className="py-2.5 pr-3 whitespace-nowrap">
                        <span
                          className={`px-2 py-0.5 rounded border text-[10px] font-bold ${
                            chk.scoring_eligible
                              ? "bg-[#07111F] text-[#E2E8F0] border-[#263B56]"
                              : "bg-[#07111F] text-[#9AA9BA] border-[#1B2D45]"
                          }`}
                        >
                          {chk.scoring_eligible ? "ELIGIBLE" : "EXCLUDED"}
                        </span>
                      </td>
                      <td className="py-2.5 pr-3 whitespace-nowrap text-[#CBD5E1]">
                        {formatNullableNumber(chk.weight, "", "N/A")}
                      </td>
                      <td className="py-2.5 pr-3 whitespace-nowrap text-white font-semibold">
                        {formatCheckPoints(chk)}
                      </td>
                      <td className="py-2.5 text-[#CBD5E1] min-w-[240px] leading-relaxed">
                        {chk.explanation || "No explanation recorded."}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <div className="p-4 rounded-lg bg-[#07111F] border border-[#1B2D45] text-xs font-mono text-[#9AA9BA]">
              No Stage 3 structured evidence checks recorded for this case (historical record prior to evidence-ledger tracking).
            </div>
          )}

          {/* Part 4: Excluded Diagnostic Signals */}
          <div className="pt-3 border-t border-[#1B2D45] space-y-2.5">
            <div className="flex items-center space-x-2 text-xs font-mono font-bold text-white uppercase">
              <ShieldAlert className="w-4 h-4 text-[#9AA9BA]" />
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
                  <div key={`${sig.check_id}-${sig.document_id}-${idx}`} className="p-3 rounded-lg bg-[#07111F] border border-[#1B2D45] space-y-1.5">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="text-white font-bold">
                        {displayName} ({sig.document_id})
                      </span>
                      <span className="px-2 py-0.5 rounded bg-[#07111F] border border-[#263B56] text-[10px] text-[#CBD5E1] font-bold">
                        {DIAGNOSTIC_ZERO_BADGE}
                      </span>
                    </div>
                    <div className="text-[11px] text-[#9AA9BA]">{sig.reason}</div>
                  </div>
                );
              })}
            </div>
          </div>
        </div>

        {docs.length > 1 && (
          <div className="flex flex-wrap items-center gap-2 font-mono text-xs">
            <span className="text-[#9AA9BA] uppercase mr-1">EVIDENCE FILE:</span>
            {docs.map((d, idx) => (
              <button
                key={d.document_id}
                onClick={() => setSelectedDocIndex(idx)}
                className={`px-3 py-1.5 rounded border flex items-center space-x-2 transition ${
                  idx === selectedDocIndex
                    ? "bg-[#D6B36A] text-[#040812] border-[#F0D9A3]/60 font-bold"
                    : "bg-[#0C1828] text-[#CBD5E1] border-[#1B2D45] hover:border-[#263B56]"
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

        <div className="flex flex-wrap border-b border-[#1B2D45] gap-2 font-mono text-xs">
          {tabs.map((tab) => (
            <button
              key={tab.id}
              onClick={() => setActiveTab(tab.id)}
              className={`px-4 py-2.5 rounded-t-lg transition-all ${
                activeTab === tab.id
                  ? "bg-[#07111F] text-white border-t-2 border-white border-x border-[#1B2D45] font-bold"
                  : "text-[#9AA9BA] hover:text-[#E2E8F0]"
              }`}
            >
              {tab.label}
            </button>
          ))}
        </div>

        {activeTab === "FORENSICS" && (
          <div className="space-y-6">
            {artifactError && (
              <div className="p-3 rounded-lg bg-[#FBBF24]/15 border border-[#FBBF24]/40 text-[#FDE68A] font-mono text-xs">
                {artifactError}
              </div>
            )}
            {(originalBlobUrl || processedBlobUrl || heatmapBlobUrl) && (
              <ForensicViewer
                originalSrc={originalBlobUrl || processedBlobUrl || heatmapBlobUrl || ""}
                originalLabel={
                  originalBlobUrl
                    ? undefined
                    : processedBlobUrl
                    ? "01 Preprocessed (PDF Base)"
                    : "01 ELA Heatmap (PDF Base)"
                }
                processedSrc={originalBlobUrl ? processedBlobUrl : undefined}
                derivedHeatmapSrc={originalBlobUrl ? heatmapBlobUrl : undefined}
                suspiciousRegions={suspiciousRegions}
                title={`FORENSIC VIEWER — ${activeDoc?.original_filename}`}
              />
            )}

            {(() => {
              const preproc = activeDoc?.forensic_result?.compression_artifacts?.preprocessing;
              const clsInfo = activeDoc?.forensic_result?.compression_artifacts?.classification;
              if (!preproc && !clsInfo) return null;
              const clsState = String(clsInfo?.classification_state || "UNKNOWN").toUpperCase();
              const clsBadgeStyle =
                clsState === "NON_ID_UNSUPPORTED"
                  ? "bg-[#F87171]/15 text-[#F87171] border-[#F87171]/40"
                  : clsState === "UNKNOWN"
                  ? "bg-[#FBBF24]/15 text-[#FBBF24] border-[#FBBF24]/40"
                  : "bg-[#3B82F6]/15 text-[#3B82F6] border-[#D6B36A]/40";
              const perspStatus = String(preproc?.perspective_correction_status || "NOT_AVAILABLE");
              const perspStyle =
                perspStatus === "APPLIED"
                  ? "text-[#22C55E]"
                  : perspStatus === "FAILED"
                  ? "text-[#F87171]"
                  : "text-[#CBD5E1]";
              const warnings = Array.isArray(preproc?.warnings) ? preproc.warnings : [];
              const origRes = preproc?.original_resolution;
              const procRes = preproc?.processed_resolution;
              const origQual = preproc?.quality_original;

              return (
                <div className="p-5 rounded-xl bg-[#0C1828] border border-[#1B2D45] space-y-4">
                  <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#1B2D45] pb-3">
                    <div>
                      <h3 className="text-xs font-mono font-bold text-[#F5F7FA] uppercase tracking-wider">
                        DOCUMENT PREPROCESSING &amp; CLASSIFICATION
                      </h3>
                      <p className="text-[11px] font-mono text-[#9AA9BA] mt-0.5">
                        Original uploaded bytes preserved intact; derived aligned preview is encrypted separately.
                      </p>
                    </div>
                    <span className={`px-2.5 py-1 rounded border text-[11px] font-mono font-bold ${clsBadgeStyle}`}>
                      {clsState.replace(/_/g, " ")}
                    </span>
                  </div>

                  <div className="grid grid-cols-1 md:grid-cols-3 gap-4 text-xs font-mono">
                    <div className="p-3.5 rounded-lg bg-[#07111F] border border-[#1B2D45] space-y-1">
                      <div className="text-[10px] text-[#9AA9BA] uppercase">CLASSIFICATION</div>
                      <div className="text-[#F5F7FA] font-bold">
                        {clsInfo?.document_type || activeDoc?.doc_type || "UNKNOWN / REQUIRES REVIEW"}
                      </div>
                      <div className="text-[11px] text-[#9AA9BA]">
                        Confidence: {formatNullableNumber(clsInfo?.confidence ?? null, "%", "N/A")} • Signals:{" "}
                        {clsInfo?.signals_count ?? "N/A"}
                      </div>
                      <div className="text-[10px] text-[#9AA9BA] pt-0.5">
                        {clsInfo?.reason || "Heuristic classification only; does not verify authenticity."}
                      </div>
                    </div>

                    <div className="p-3.5 rounded-lg bg-[#07111F] border border-[#1B2D45] space-y-1">
                      <div className="text-[10px] text-[#9AA9BA] uppercase">ALIGNMENT &amp; PERSPECTIVE</div>
                      <div className={`font-bold ${perspStyle}`}>
                        {perspStatus.replace(/_/g, " ")}
                      </div>
                      <div className="text-[11px] text-[#CBD5E1]">
                        Boundary Conf:{" "}
                        {typeof preproc?.boundary_confidence === "number"
                          ? `${Math.round(preproc.boundary_confidence * 100)}%`
                          : "N/A"}{" "}
                        • Deskew:{" "}
                        {preproc?.deskew_applied
                          ? `${preproc.deskew_angle_deg ?? 0}°`
                          : "Not needed"}
                      </div>
                      <div className="text-[10px] text-[#9AA9BA] pt-0.5">
                        Original: {origRes ? `${origRes.width}×${origRes.height}px` : "N/A"} → Processed:{" "}
                        {procRes ? `${procRes.width}×${procRes.height}px` : "N/A"}
                      </div>
                    </div>

                    <div className="p-3.5 rounded-lg bg-[#07111F] border border-[#1B2D45] space-y-1">
                      <div className="text-[10px] text-[#9AA9BA] uppercase">IMAGE QUALITY</div>
                      <div className="text-[#F5F7FA] font-bold">
                        {formatVerificationStatus(
                          origQual?.quality_status || activeDoc?.forensic_result?.image_quality || "N/A"
                        )}
                      </div>
                      <div className="text-[11px] text-[#CBD5E1]">
                        Blur Var:{" "}
                        {formatNullableNumber(
                          origQual?.laplacian_blur_score ?? activeDoc?.forensic_result?.blur_score ?? null,
                          "",
                          "N/A"
                        )}
                        {origQual?.low_resolution ? " • LOW RES" : ""}
                      </div>
                      <div className="text-[10px] text-[#9AA9BA] pt-0.5">
                        OCR Source: {preproc?.ocr_source_image || "N/A"} • Original modified:{" "}
                        {preproc?.original_bytes_modified ? "YES" : "NO"}
                      </div>
                    </div>
                  </div>

                  {warnings.length > 0 && (
                    <div className="p-3 rounded-lg bg-[#FBBF24]/10 border border-[#FBBF24]/40 space-y-1">
                      <div className="text-[10px] font-mono font-bold text-[#FBBF24] uppercase tracking-wider">
                        PREPROCESSING WARNINGS ({warnings.length})
                      </div>
                      {warnings.map((w, idx) => (
                        <div key={idx} className="text-[11px] font-mono text-[#F5F7FA]">
                          • {w}
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              );
            })()}

            <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
              <div className="p-4 rounded-xl bg-[#0C1828] border border-[#1B2D45] space-y-1.5">
                <div className="text-[11px] font-mono text-[#9AA9BA] uppercase">ERROR LEVEL ANALYSIS (ELA)</div>
                <div className="text-xl font-bold font-mono text-white">
                  {formatNullableNumber(activeDoc?.forensic_result?.ela_score, "", "N/A")}
                </div>
                <div className="text-xs font-mono text-[#CBD5E1]">
                  Status: {formatElaStatusDisplay(activeDoc?.forensic_result?.ela_anomaly_detected)}
                </div>
                <div className="text-[10px] font-mono text-[#9AA9BA] pt-1">
                  Uncalibrated recompression heuristic only — does not establish document authenticity.
                </div>
              </div>

              <div className="p-4 rounded-xl bg-[#0C1828] border border-[#1B2D45] space-y-1.5">
                <div className="flex flex-wrap items-center justify-between gap-1">
                  <span className="text-[11px] font-mono text-[#9AA9BA] uppercase">NOISE FLOOR VARIANCE</span>
                </div>
                <div className="text-xl font-bold font-mono text-white">
                  {formatNullableNumber(activeDoc?.forensic_result?.noise_variance, "", "N/A")}
                </div>
                <div className="text-xs font-mono text-[#CBD5E1]">
                  Status: {formatVerificationStatus(activeDoc?.forensic_result?.noise_status || null)}
                </div>
                <div className="inline-block px-2 py-0.5 rounded bg-[#07111F] border border-[#1B2D45] text-[10px] font-mono text-[#FCD34D] font-bold">
                  {DIAGNOSTIC_ZERO_BADGE}
                </div>
              </div>

              <div className="p-4 rounded-xl bg-[#0C1828] border border-[#1B2D45] space-y-1.5">
                <div className="text-[11px] font-mono text-[#9AA9BA] uppercase">COPY-MOVE / CLONED FEATURES</div>
                <div className="text-xl font-bold font-mono text-white">
                  {formatNullableNumber(activeDoc?.forensic_result?.copy_move_clones_found, " detected", "N/A")}
                </div>
                <div className="text-xs font-mono text-[#9AA9BA]">ORB Feature Keypoint Matching</div>
                <div className="inline-block px-2 py-0.5 rounded bg-[#07111F] border border-[#1B2D45] text-[10px] font-mono text-[#FCD34D] font-bold">
                  {DIAGNOSTIC_ZERO_BADGE}
                </div>
              </div>
            </div>
          </div>
        )}

        {activeTab === "OCR" && (
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            <div className="p-6 rounded-xl bg-[#0C1828] border border-[#1B2D45] space-y-4">
              <h3 className="text-xs font-mono font-bold text-white uppercase">STRUCTURED IDENTITY FIELDS & EXTRACTION METADATA</h3>
              <div className="space-y-3">
                {Object.entries(activeDoc?.ocr_result?.structured_fields || {}).map(([key, val]) => {
                  if (key === "raw_matches") return null;
                  return (
                    <div key={key} className="flex justify-between items-center py-2 border-b border-[#1B2D45] text-xs font-mono">
                      <span className="text-[#9AA9BA] uppercase">{key.replace(/_/g, " ")}:</span>
                      <span className="text-white font-bold">{String(val || "Not Detected")}</span>
                    </div>
                  );
                })}
              </div>

              <div className="p-3.5 rounded-lg bg-[#07111F] border border-[#1B2D45] space-y-1.5 font-mono text-xs">
                <div className="flex justify-between">
                  <span className="text-[#9AA9BA]">ANALYSIS STATE:</span>
                  <span className="text-white font-bold">{ocrStateLabel}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-[#9AA9BA]">READABILITY CONFIDENCE:</span>
                  <span className="text-white font-bold">
                    {formatNullableNumber(activeDoc?.ocr_result?.ocr_confidence, "%", "N/A")}
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-[#9AA9BA]">CONFIDENCE TYPE:</span>
                  <span className="text-[#E2E8F0]">
                    {formatVerificationStatus(
                      ocrMeta?.confidence_type ||
                        (ocrMeta?.pdf_stream_extracted ? "NATIVE_PDF_STREAM_READABILITY" : "LEGACY_UNSPECIFIED")
                    )}
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-[#9AA9BA]">EXTRACTION SOURCE:</span>
                  <span className="text-[#E2E8F0]">
                    {ocrMeta?.pdf_stream_extracted === true
                      ? "NATIVE PDF TEXT STREAM (NON-OCR)"
                      : ocrMeta?.pdf_stream_extracted === false
                      ? "OPTICAL IMAGE / SKIPPED"
                      : "LEGACY / UNSPECIFIED"}{" "}
                    ({ocrMeta?.engine || "N/A"})
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-[#9AA9BA]">EXTRACTION SCOPE:</span>
                  <span className="text-[#CBD5E1]">
                    {formatVerificationStatus(ocrMeta?.extraction_scope || "TEXT_EXTRACTION_ONLY_NOT_AUTHENTICITY_PROOF")}
                  </span>
                </div>
                <div className="pt-1.5 border-t border-[#1B2D45] text-[11px] text-[#9AA9BA] leading-relaxed">
                  {ocrMeta?.status_note ||
                    "Extraction confidence reflects stream or OCR readability only — not a calibrated probability and not proof of identity or issuer authenticity."}
                </div>
              </div>
            </div>

            <div className="p-6 rounded-xl bg-[#0C1828] border border-[#1B2D45] space-y-3">
              <h3 className="text-xs font-mono font-bold text-white uppercase">RAW EXTRACTED TEXT STREAM</h3>
              <div className="p-4 rounded bg-[#07111F] border border-[#1B2D45] max-h-80 overflow-y-auto font-mono text-xs text-[#CBD5E1] whitespace-pre-wrap leading-relaxed">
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
                  cls: "border-[#FBBF24]/40 text-[#FCD34D]",
                };
              }
              if (!synthData || synthStateRaw === "NOT_PRESENT" || synthStatusRaw === "MISSING_REQUIRED_SELFIE") {
                return {
                  label: "NOT PRESENT",
                  cls:
                    synthStatusRaw === "MISSING_REQUIRED_SELFIE"
                      ? "border-[#FBBF24]/40 text-[#FCD34D]"
                      : "border-[#263B56] text-[#9AA9BA]",
                };
              }
              if (
                synthStateRaw === "NOT_APPLICABLE" ||
                synthStatusRaw === "NOT_APPLICABLE_NO_SELFIE" ||
                synthData.applicable === false
              ) {
                return {
                  label: "NOT EXECUTED / NOT APPLICABLE",
                  cls: "border-[#263B56] text-[#9AA9BA]",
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
                  cls: "border-[#263B56] text-[#9AA9BA]",
                };
              }
              if (synthStateRaw === "EXECUTED" || !synthStateRaw) {
                return synthData.calibrated
                  ? { label: "CALIBRATED", cls: "border-[#22C55E]/40 text-[#22C55E]" }
                  : { label: "UNCALIBRATED FFT HEURISTIC", cls: "border-[#263B56] text-[#FCD34D]" };
              }
              return {
                label: formatVerificationStatus(synthStateRaw),
                cls: "border-[#263B56] text-[#CBD5E1]",
              };
            })();

            const matchBadgeStyle = isFaceConsentBlocked
              ? "bg-[#FBBF24]/15 text-[#FCD34D] border-[#FBBF24]/40"
              : isFaceFailed
              ? "bg-[#F87171]/15 text-[#FCA5A5] border-[#F87171]/40"
              : isFaceNotApplicable || !faceData?.match_status
              ? "bg-[#07111F] text-[#CBD5E1] border-[#263B56]"
              : "bg-[#07111F] text-white border-[#263B56]";

            return (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
                <div className="p-6 rounded-xl bg-[#0C1828] border border-[#1B2D45] space-y-4">
                  <div className="flex flex-wrap items-center justify-between gap-2 text-xs font-mono font-bold text-white uppercase">
                    <div className="flex items-center space-x-2">
                      <Fingerprint className="w-4 h-4 text-[#CBD5E1]" />
                      <span>FACIAL SIMILARITY CHECK</span>
                    </div>
                    <span
                      className={`px-2 py-0.5 rounded bg-[#07111F] border text-[10px] ${
                        isFaceConsentBlocked
                          ? "border-[#FBBF24]/40 text-[#FCD34D]"
                          : faceData?.calibrated
                          ? "border-[#22C55E]/40 text-[#22C55E]"
                          : isFaceNotApplicable
                          ? "border-[#263B56] text-[#9AA9BA]"
                          : "border-[#263B56] text-[#FCD34D]"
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
                    <div className="p-3 rounded-lg bg-[#FBBF24]/15 border border-[#FBBF24]/40 text-[11px] font-mono text-[#FCD34D]">
                      CONSENT REQUIRED: Biometric facial analysis did not run because case biometric consent was not granted. Missing consent is not a failed face match and no verification occurred.
                    </div>
                  )}

                  <div className="p-4 rounded-xl bg-[#07111F] border border-[#1B2D45] space-y-2.5 font-mono text-xs">
                    <div className="flex justify-between">
                      <span className="text-[#9AA9BA]">BIOMETRIC CONSENT:</span>
                      <span
                        className={`font-bold ${
                          explicitConsent === true
                            ? "text-[#22C55E]"
                            : explicitConsent === false
                            ? "text-[#FCD34D]"
                            : "text-[#9AA9BA]"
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
                      <span className="text-[#9AA9BA]">ANALYSIS STATE:</span>
                      <span className={isFaceConsentBlocked ? "text-[#FCD34D] font-bold" : "text-white"}>
                        {isFaceConsentBlocked
                          ? "CONSENT REQUIRED"
                          : formatVerificationStatus(
                              faceData?.analysis_state || (faceData ? "EXECUTED" : "NOT_RECORDED")
                            )}
                      </span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-[#9AA9BA]">SCREENING MODE:</span>
                      <span className="text-[#E2E8F0]">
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
                      <span className="text-[#9AA9BA]">MATCH STATUS:</span>
                      <span className={`px-2 py-0.5 rounded border text-[10px] font-bold ${matchBadgeStyle}`}>
                        {isFaceConsentBlocked
                          ? "CONSENT REQUIRED"
                          : formatVerificationStatus(faceData?.match_status || "INCONCLUSIVE")}
                      </span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-[#9AA9BA]">VERIFICATION STATUS:</span>
                      <span className="text-[#E2E8F0] font-bold">
                        {isFaceConsentBlocked
                          ? "BLOCKED — NOT VERIFIED"
                          : faceData?.biometric_identity_verified === true && faceData?.calibrated === true
                          ? "CALIBRATED BIOMETRIC MATCH"
                          : "NOT BIOMETRICALLY VERIFIED"}
                      </span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-[#9AA9BA]">HOG COSINE SIMILARITY:</span>
                      <span className="text-white font-bold">
                        {isFaceConsentBlocked ? "N/A" : formatNullableNumber(faceData?.similarity_score, "%", "N/A")}
                      </span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-[#9AA9BA]">BIOMETRIC CONFIDENCE:</span>
                      <span className="text-white font-bold">
                        {isFaceConsentBlocked ? "N/A" : formatNullableNumber(faceData?.confidence, "%", "N/A")}
                      </span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-[#9AA9BA]">DOCUMENT FACE DETECTED:</span>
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
                    <div className="pt-2 border-t border-[#1B2D45] text-[#9AA9BA] text-[11px] leading-relaxed">
                      {faceData?.details ||
                        (isFaceConsentBlocked
                          ? "Biometric facial comparison was blocked pending case biometric consent."
                          : "HOG + grayscale facial comparison is an uncalibrated similarity heuristic and does not constitute calibrated biometric identification.")}
                    </div>
                  </div>
                </div>

                <div className="p-6 rounded-xl bg-[#0C1828] border border-[#1B2D45] space-y-4">
                  <div className="flex flex-wrap items-center justify-between gap-2 text-xs font-mono font-bold text-white uppercase">
                    <div className="flex items-center space-x-2">
                      <Scan className="w-4 h-4 text-[#CBD5E1]" />
                      <span>SYNTHETIC MEDIA & SPECTRAL ANALYSIS</span>
                    </div>
                    <span className={`px-2 py-0.5 rounded bg-[#07111F] border text-[10px] ${synthHeaderMeta.cls}`}>
                      {synthHeaderMeta.label}
                    </span>
                  </div>

                  <div className="p-4 rounded-xl bg-[#07111F] border border-[#1B2D45] space-y-2.5 font-mono text-xs">
                    <div className="flex justify-between">
                      <span className="text-[#9AA9BA]">ANALYSIS STATE:</span>
                      <span className={isSynthConsentBlocked ? "text-[#FCD34D] font-bold" : "text-white font-bold"}>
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
                      <span className="text-[#9AA9BA]">SYNTHETIC RISK:</span>
                      <span className={isSynthConsentBlocked ? "text-[#FCD34D] font-bold" : "text-white font-bold"}>
                        {isSynthConsentBlocked ? "CONSENT REQUIRED" : getSyntheticRiskDisplayText(synthData)}
                      </span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-[#9AA9BA]">SPECTRAL CONFIDENCE:</span>
                      <span className="text-white font-bold">
                        {isSynthConsentBlocked ? "N/A" : formatNullableNumber(synthData?.confidence, "%", "N/A")}
                      </span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-[#9AA9BA]">ONNX INFERENCE EXECUTED:</span>
                      <span className="text-[#E2E8F0] font-bold">
                        {synthData?.onnx_inference_executed === true
                          ? "YES (EXECUTED)"
                          : synthData?.onnx_model_status
                          ? `NO (${formatVerificationStatus(synthData.onnx_model_status)})`
                          : "NO (NOT EXECUTED)"}
                      </span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-[#9AA9BA]">METHOD:</span>
                      <span className="text-[#E2E8F0]">
                        {isSynthConsentBlocked
                          ? "BLOCKED NO BIOMETRIC CONSENT"
                          : formatVerificationStatus(synthData?.method || "2D FFT SPECTRAL HEURISTIC (UNCALIBRATED)")}
                      </span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-[#9AA9BA]">AZIMUTHAL VARIANCE:</span>
                      <span className="text-white font-bold">
                        {isSynthConsentBlocked ? "N/A" : formatNullableNumber(synthData?.azimuthal_variance, "", "N/A")}
                      </span>
                    </div>
                    <div className="pt-2 border-t border-[#1B2D45] text-[#CBD5E1] text-[11px] leading-relaxed">
                      {synthData?.explanation ||
                        synthData?.status_explanation ||
                        (isSynthConsentBlocked
                          ? "Portrait synthetic-media analysis was blocked because biometric consent has not been granted."
                          : "2D FFT spectral check is an uncalibrated heuristic indicator only.")}
                    </div>
                    {synthData?.model_info && (
                      <div className="text-[10px] text-[#9AA9BA]">{synthData.model_info}</div>
                    )}
                  </div>
                </div>
              </div>
            );
          })()}

        {activeTab === "CONSISTENCY" && (
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            <div className="p-6 rounded-xl bg-[#0C1828] border border-[#1B2D45] space-y-4">
              <div className="space-y-1">
                <h3 className="text-xs font-mono font-bold text-white uppercase">
                  QR CODE & BARCODE CONSISTENCY ({perDocQr.length > 0 ? "PER-DOCUMENT" : "AGGREGATE"})
                </h3>
                <p className="text-[11px] font-mono text-[#9AA9BA]">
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
                <p className="text-[11px] font-mono text-[#9AA9BA]">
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

            <div className="p-6 rounded-xl bg-[#0C1828] border border-[#1B2D45] space-y-4">
              <h3 className="text-xs font-mono font-bold text-white uppercase">
                CROSS-DOCUMENT IDENTITY RECONCILIATION
              </h3>
              <div className="p-4 rounded-xl bg-[#07111F] border border-[#1B2D45] space-y-3 font-mono text-xs">
                <div className="flex justify-between">
                  <span className="text-[#9AA9BA]">RECONCILIATION STATUS:</span>
                  <span className="text-white font-bold">
                    {formatVerificationStatus(
                      analysis.cross_document_analysis?.cross_check_status || "SINGLE_DOCUMENT_ONLY"
                    )}
                  </span>
                </div>
                <div className="text-[#CBD5E1] text-xs leading-relaxed">
                  {analysis.cross_document_analysis?.summary ||
                    "Cross-document reconciliation summary not recorded."}
                </div>
                {analysis.cross_document_analysis?.discrepancies &&
                  analysis.cross_document_analysis.discrepancies.length > 0 && (
                    <div className="p-3 bg-[#07111F] border border-[#263B56] rounded text-[#E2E8F0] text-xs">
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
          <div className="p-6 rounded-xl bg-[#0C1828] border border-[#1B2D45] space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center space-x-2 text-xs font-mono font-bold text-white uppercase">
                <Blocks className="w-4 h-4 text-[#CBD5E1]" />
                <span>INTERNAL INTEGRITY LEDGER (HASH-CHAINED EVIDENCE)</span>
              </div>
              <span className="text-[11px] font-mono text-[#CBD5E1] border border-[#263B56] bg-[#07111F] px-2 py-0.5 rounded">
                INTERNAL DB ONLY • NOT EXTERNALLY ANCHORED
              </span>
            </div>

            {ledgerLoadError && (
              <div className="p-2.5 rounded bg-[#F87171]/15 border border-[#F87171]/40 text-[11px] font-mono text-red-200">
                Ledger lookup error: {ledgerLoadError}
              </div>
            )}

            <div className="divide-y divide-[#1B2D45]/80 font-mono text-xs">
              {docs.map((doc, i) => {
                const matchedRecord = ledgerRecords.find(
                  (rec) => rec.document_id === doc.document_id || rec.document_hash === doc.sha256_hash
                );
                return (
                  <div key={i} className="py-3 space-y-2">
                    <div className="text-white font-semibold flex items-center space-x-2">
                      <span>Document: {doc.original_filename}</span>
                      <span className="text-[#9AA9BA]">•</span>
                      <span className="text-[#9AA9BA]">{doc.doc_type}</span>
                    </div>
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-[11px] text-[#9AA9BA]">
                      <div>
                        <span className="text-[#9AA9BA] block">SHA-256 HASH:</span>
                        <span className="text-[#E2E8F0] break-all">{doc.sha256_hash}</span>
                      </div>
                      <div>
                        <span className="text-[#9AA9BA] block">LEDGER STATUS:</span>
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
          <div className="p-6 rounded-xl bg-[#0C1828]/70 border border-[#1B2D45]/80 space-y-3">
            <div className="border-b border-[#1B2D45]/80 pb-2">
              <h2 className="text-xs font-mono font-bold text-[#CBD5E1] uppercase tracking-wider">
                LEGACY PILLAR COMPATIBILITY VIEW
              </h2>
              <p className="text-[11px] font-mono text-[#9AA9BA] mt-0.5">
                Historical projection only — legacy pillar weights below do NOT represent the active Stage 3 evidence-based scoring formula (Noise and ORB carry 0.0 weight).
              </p>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2.5">
              {breakdown.pillars.map((pillar) => (
                <div
                  key={pillar.name}
                  className="p-3 rounded-lg bg-[#07111F] border border-[#1B2D45]/90 font-mono text-xs flex flex-col gap-1"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-[#CBD5E1] truncate">{pillar.display_name || pillar.name}</span>
                    <span
                      className={`px-2 py-0.5 rounded border text-[10px] font-bold shrink-0 ${getPillarBadgeStyle(
                        pillar.status
                      )}`}
                    >
                      {formatVerificationStatus(pillar.status)}
                    </span>
                  </div>
                  <div className="text-[11px] text-[#9AA9BA] flex justify-between">
                    <span>Legacy Score: {formatNullableNumber(pillar.score, "/100", "N/A")}</span>
                    <span>Legacy Wt: {Math.round((pillar.weight || 0) * 100)}%</span>
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}
        </div>
      </SpatialWorkspaceLayout>
    </AppShell>
  );
}

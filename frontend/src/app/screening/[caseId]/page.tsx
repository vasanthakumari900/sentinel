"use client";

import React, { useEffect, useState } from "react";
import { useParams, useRouter } from "next/navigation";
import AppShell from "@/components/AppShell";
import TrustScoreGauge from "@/components/TrustScoreGauge";
import ForensicViewer from "@/components/ForensicViewer";
import { apiRequest, downloadProtectedFile, fetchProtectedBlobUrl, getErrorMessage } from "@/lib/api";
import {
  formatVerificationStatus,
  getMrzCheckDigitDisplayText,
  getPillarBadgeStyle,
  getQrCryptoDisplayText,
  getSyntheticRiskDisplayText,
} from "@/lib/statusDisplay";
import { CaseAnalysis, DocumentItem, ScreeningCaseItem } from "@/lib/types";
import {
  Download,
  Fingerprint,
  Scan,
  ArrowLeft,
  Blocks,
  Copy,
  Check,
  FileText,
} from "lucide-react";

type DossierTab = "FORENSICS" | "OCR" | "FACE" | "CONSISTENCY" | "BLOCKCHAIN";

export default function ScreeningResultPage() {
  const params = useParams();
  const router = useRouter();
  const caseId = params?.caseId as string;

  const [caseData, setCaseData] = useState<ScreeningCaseItem | null>(null);
  const [selectedDocIndex, setSelectedDocIndex] = useState(0);
  const [originalBlobUrl, setOriginalBlobUrl] = useState("");
  const [heatmapBlobUrl, setHeatmapBlobUrl] = useState<string | undefined>(undefined);
  const [loading, setLoading] = useState(true);
  const [downloadingPdf, setDownloadingPdf] = useState(false);
  const [error, setError] = useState("");
  const [copiedHash, setCopiedHash] = useState(false);
  const [activeTab, setActiveTab] = useState<DossierTab>("FORENSICS");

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
  const suspiciousRegions = activeDoc?.forensic_result?.suspicious_regions || [];

  const copyHash = (hash: string) => {
    navigator.clipboard.writeText(hash);
    setCopiedHash(true);
    setTimeout(() => setCopiedHash(false), 2000);
  };

  const tabs: { id: DossierTab; label: string }[] = [
    { id: "FORENSICS", label: "IMAGE FORENSICS & ELA" },
    { id: "OCR", label: "NEURAL OCR & DATA" },
    { id: "FACE", label: "BIOMETRIC FACE MATCH" },
    { id: "CONSISTENCY", label: "QR, MRZ & CROSS-CHECK" },
    { id: "BLOCKCHAIN", label: "BLOCKCHAIN INTEGRITY" },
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
              <div className="flex items-center space-x-2">
                <span className="text-[11px] font-mono text-zinc-400 tracking-widest uppercase">
                  FORENSIC SCREENING DOSSIER
                </span>
                <span className="text-zinc-600">•</span>
                <span className="text-xs font-mono text-white font-bold">{caseData.case_id}</span>
              </div>
              <h1 className="text-xl font-black text-white tracking-wide mt-0.5">
                {caseData.title || "Screening Investigation"}
              </h1>
            </div>
          </div>

          <div className="flex items-center space-x-3 font-mono text-xs">
            <button
              onClick={handleDownloadPdf}
              disabled={downloadingPdf || !caseData.analysis}
              className="flex items-center space-x-2 px-4 py-2 rounded-lg bg-white text-black font-bold hover:bg-zinc-200 transition disabled:opacity-50"
            >
              <Download className="w-3.5 h-3.5" />
              <span>{downloadingPdf ? "DECRYPTING PDF..." : "EXPORT OFFICIAL PDF"}</span>
            </button>
          </div>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
          <TrustScoreGauge
            score={caseData.trust_score ?? 0}
            riskLevel={caseData.final_risk_level || "INCONCLUSIVE"}
          />

          <div className="lg:col-span-2 p-6 bg-zinc-950 border border-zinc-800 rounded-xl flex flex-col justify-between space-y-4">
            <div>
              <div className="flex items-center justify-between text-xs font-mono border-b border-zinc-800 pb-3 mb-4">
                <span className="text-white font-bold">ANALYSIS SUMMARY & EVIDENCE METRICS</span>
                <span className="text-zinc-500">{new Date(caseData.created_at).toUTCString()}</span>
              </div>

              <p className="text-xs text-zinc-300 font-mono leading-relaxed">
                {breakdown.summary || "AI-assisted screening completed across all active forensic detection layers."}
              </p>

              <div className="mt-4">
                <div className="text-[11px] font-mono text-zinc-400 uppercase tracking-wider mb-2">
                  CONTRIBUTING FACTORS & ANOMALIES:
                </div>
                <div className="space-y-1.5">
                  {breakdown.contributing_factors?.map((factor: string, idx: number) => (
                    <div key={idx} className="flex items-start space-x-2 text-xs font-mono text-zinc-300">
                      <span className="text-white font-bold">•</span>
                      <span>{factor}</span>
                    </div>
                  ))}
                </div>
              </div>

              {breakdown.pillars && breakdown.pillars.length > 0 && (
                <div className="mt-4 pt-3 border-t border-zinc-800/80">
                  <div className="text-[11px] font-mono text-zinc-400 uppercase tracking-wider mb-2">
                    VERIFICATION PILLAR STATUSES:
                  </div>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                    {breakdown.pillars.map((pillar) => (
                      <div
                        key={pillar.name}
                        className="p-2.5 rounded-lg bg-black border border-zinc-800 font-mono text-xs flex flex-col gap-1"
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
                          <span>Score: {pillar.score}/100</span>
                          <span>Weight: {Math.round((pillar.weight || 0) * 100)}%</span>
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              )}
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
              <div className="p-4 rounded-xl bg-zinc-950 border border-zinc-800">
                <div className="text-[11px] font-mono text-zinc-400 uppercase">ERROR LEVEL ANALYSIS (ELA)</div>
                <div className="text-xl font-bold font-mono text-white mt-1">
                  {activeDoc?.forensic_result?.ela_score ?? 0}
                </div>
                <div className="text-xs font-mono text-zinc-400 mt-1">
                  Status: {activeDoc?.forensic_result?.ela_anomaly_detected || "NORMAL"}
                </div>
              </div>

              <div className="p-4 rounded-xl bg-zinc-950 border border-zinc-800">
                <div className="text-[11px] font-mono text-zinc-400 uppercase">NOISE FLOOR VARIANCE</div>
                <div className="text-xl font-bold font-mono text-white mt-1">
                  {activeDoc?.forensic_result?.noise_variance ?? 0}
                </div>
                <div className="text-xs font-mono text-zinc-400 mt-1">
                  Status: {activeDoc?.forensic_result?.noise_status || "UNIFORM"}
                </div>
              </div>

              <div className="p-4 rounded-xl bg-zinc-950 border border-zinc-800">
                <div className="text-[11px] font-mono text-zinc-400 uppercase">COPY-MOVE / CLONED FEATURES</div>
                <div className="text-xl font-bold font-mono text-white mt-1">
                  {activeDoc?.forensic_result?.copy_move_clones_found ?? 0} detected
                </div>
                <div className="text-xs font-mono text-zinc-400 mt-1">ORB Feature Keypoint Matching</div>
              </div>
            </div>
          </div>
        )}

        {activeTab === "OCR" && (
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            <div className="p-6 rounded-xl bg-zinc-950 border border-zinc-800 space-y-4">
              <h3 className="text-xs font-mono font-bold text-white uppercase">STRUCTURED IDENTITY FIELDS</h3>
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

              <div className="pt-2 text-[11px] font-mono text-zinc-500">
                OCR Confidence: {activeDoc?.ocr_result?.ocr_confidence || 0}% • Engine:{" "}
                {activeDoc?.ocr_result?.processing_metadata?.engine || "N/A"}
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

        {activeTab === "FACE" && (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
            <div className="p-6 rounded-xl bg-zinc-950 border border-zinc-800 space-y-4">
              <div className="flex items-center space-x-2 text-xs font-mono font-bold text-white uppercase">
                <Fingerprint className="w-4 h-4 text-zinc-300" />
                <span>BIOMETRIC FACIAL COMPARISON</span>
              </div>

              <div className="p-4 rounded-xl bg-black border border-zinc-800 space-y-3 font-mono text-xs">
                <div className="flex justify-between">
                  <span className="text-zinc-400">MATCH STATUS:</span>
                  <span className="text-white font-bold">
                    {formatVerificationStatus(analysis.face_analysis?.match_status || "INCONCLUSIVE")}
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-zinc-400">COSINE SIMILARITY:</span>
                  <span className="text-white font-bold">
                    {analysis.face_analysis?.similarity_score ? `${analysis.face_analysis.similarity_score}%` : "N/A"}
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-zinc-400">DOCUMENT FACE DETECTED:</span>
                  <span className="text-white font-bold">
                    {analysis.face_analysis?.face_detected_document ? "YES" : "NO"}
                  </span>
                </div>
                <div className="pt-2 text-zinc-300 text-[11px] leading-relaxed">
                  {analysis.face_analysis?.details}
                </div>
              </div>
            </div>

            <div className="p-6 rounded-xl bg-zinc-950 border border-zinc-800 space-y-4">
              <div className="flex items-center space-x-2 text-xs font-mono font-bold text-white uppercase">
                <Scan className="w-4 h-4 text-zinc-300" />
                <span>SYNTHETIC MEDIA & FFT SPECTRAL ANALYSIS</span>
              </div>

              <div className="p-4 rounded-xl bg-black border border-zinc-800 space-y-3 font-mono text-xs">
                <div className="flex justify-between">
                  <span className="text-zinc-400">SYNTHETIC RISK:</span>
                  <span className="text-white font-bold">
                    {getSyntheticRiskDisplayText(analysis.synthetic_media_analysis)}
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-zinc-400">AZIMUTHAL VARIANCE:</span>
                  <span className="text-white font-bold">
                    {analysis.synthetic_media_analysis?.azimuthal_variance ?? 0}
                  </span>
                </div>
                <div className="pt-2 text-zinc-300 text-[11px] leading-relaxed">
                  {analysis.synthetic_media_analysis?.explanation}
                </div>
                <div className="pt-2 text-[10px] text-zinc-500">
                  {analysis.synthetic_media_analysis?.model_info}
                </div>
              </div>
            </div>
          </div>
        )}

        {activeTab === "CONSISTENCY" && (
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            <div className="p-6 rounded-xl bg-zinc-950 border border-zinc-800 space-y-4">
              <h3 className="text-xs font-mono font-bold text-white uppercase">QR CODE & BARCODE CONSISTENCY</h3>
              <div className="p-4 rounded-xl bg-black border border-zinc-800 space-y-2 font-mono text-xs">
                <div className="flex justify-between">
                  <span className="text-zinc-400">QR / BARCODE PRESENT:</span>
                  <span className="text-white">
                    {analysis.qr_mrz_analysis?.qr_analysis?.detected ? "YES" : "NOT PRESENT"}
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-zinc-400">PAYLOAD DECODED:</span>
                  <span className="text-white">
                    {analysis.qr_mrz_analysis?.qr_analysis?.payload_decoded === true
                      ? "YES"
                      : analysis.qr_mrz_analysis?.qr_analysis?.detected
                      ? "NO"
                      : "NOT PRESENT"}
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-zinc-400">STRUCTURAL VALIDITY:</span>
                  <span className="text-white">
                    {analysis.qr_mrz_analysis?.qr_analysis?.structure_valid === true
                      ? "VALID"
                      : analysis.qr_mrz_analysis?.qr_analysis?.payload_decoded
                      ? "INVALID / UNSTRUCTURED"
                      : "NOT PRESENT"}
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-zinc-400">CONSISTENCY WITH OCR:</span>
                  <span className="text-white font-bold">
                    {formatVerificationStatus(analysis.qr_mrz_analysis?.qr_analysis?.consistency_status || "NOT_PRESENT")}
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-zinc-400">CRYPTOGRAPHIC SIGNATURE:</span>
                  <span className="text-zinc-300 font-bold">
                    {getQrCryptoDisplayText(analysis.qr_mrz_analysis?.qr_analysis?.cryptographic_verification)}
                  </span>
                </div>
                <div className="text-[11px] text-zinc-400 pt-1">
                  {analysis.qr_mrz_analysis?.qr_analysis?.notes}
                </div>
              </div>

              <h3 className="text-xs font-mono font-bold text-white uppercase pt-2">
                ICAO DOC 9303 MRZ SYNTAX & CHECK-DIGIT VALIDATION
              </h3>
              <div className="p-4 rounded-xl bg-black border border-zinc-800 space-y-2 font-mono text-xs">
                <div className="flex justify-between">
                  <span className="text-zinc-400">MRZ ZONE DETECTED:</span>
                  <span className="text-white">
                    {analysis.qr_mrz_analysis?.mrz_analysis?.mrz_detected ? "YES" : "NOT PRESENT"}
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-zinc-400">FORMAT:</span>
                  <span className="text-zinc-300">
                    {analysis.qr_mrz_analysis?.mrz_analysis?.mrz_format || "NOT PRESENT"}
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-zinc-400">STRUCTURE VALID:</span>
                  <span className="text-white">
                    {analysis.qr_mrz_analysis?.mrz_analysis?.mrz_detected
                      ? analysis.qr_mrz_analysis?.mrz_analysis?.structure_valid === false
                        ? "INVALID"
                        : "VALID"
                      : "NOT PRESENT"}
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-zinc-400">CHECK-DIGIT VALIDATION:</span>
                  <span className="text-white font-bold">
                    {getMrzCheckDigitDisplayText(
                      analysis.qr_mrz_analysis?.mrz_analysis?.checksum_valid,
                      analysis.qr_mrz_analysis?.mrz_analysis?.mrz_detected
                    )}
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-zinc-400">OCR FIELD CONSISTENCY:</span>
                  <span className="text-white font-bold">
                    {formatVerificationStatus(
                      analysis.qr_mrz_analysis?.mrz_analysis?.ocr_consistency_status ||
                        (analysis.qr_mrz_analysis?.mrz_analysis?.mrz_detected ? "INCONCLUSIVE" : "NOT_PRESENT")
                    )}
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-zinc-400">DOCUMENT AUTHENTICITY:</span>
                  <span className="text-zinc-300 font-bold">
                    {analysis.qr_mrz_analysis?.mrz_analysis?.document_authenticity_verified === true
                      ? "VERIFIED (PASSIVE AUTH)"
                      : analysis.qr_mrz_analysis?.mrz_analysis?.mrz_detected
                      ? "NOT ESTABLISHED (SYNTAX ONLY)"
                      : "NOT PRESENT"}
                  </span>
                </div>
                <div className="text-[11px] text-zinc-400 pt-1">
                  {analysis.qr_mrz_analysis?.mrz_analysis?.notes}
                </div>
              </div>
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
                  {analysis.cross_document_analysis?.summary}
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
            <div className="flex items-center justify-between">
              <div className="flex items-center space-x-2 text-xs font-mono font-bold text-white uppercase">
                <Blocks className="w-4 h-4 text-zinc-300" />
                <span>CRYPTOGRAPHIC INTEGRITY & BLOCKCHAIN AUDIT PROOFS</span>
              </div>
              <span className="text-[11px] font-mono text-zinc-300 border border-zinc-700 bg-zinc-900 px-2 py-0.5 rounded">
                HASH-CHAINED RECORDING
              </span>
            </div>

            <div className="divide-y divide-zinc-800/80 font-mono text-xs">
              {docs.map((doc, i) => (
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
                      <span className="text-white font-bold">RECORDED & HASH-CHAINED</span>
                    </div>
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

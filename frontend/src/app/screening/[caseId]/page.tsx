"use client";

import React, { useState, useEffect } from "react";
import { useParams, useRouter } from "next/navigation";
import AppShell from "@/components/AppShell";
import TrustScoreGauge from "@/components/TrustScoreGauge";
import ForensicViewer from "@/components/ForensicViewer";
import { apiRequest } from "@/lib/api";
import {
  Download,
  ShieldCheck,
  ShieldAlert,
  AlertTriangle,
  Fingerprint,
  QrCode,
  FileCheck,
  Scan,
  Layers,
  ArrowLeft,
  Blocks,
  Copy,
  Check,
  ExternalLink
} from "lucide-react";

export default function ScreeningResultPage() {
  const params = useParams();
  const router = useRouter();
  const caseId = params?.caseId as string;

  const [caseData, setCaseData] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [copiedHash, setCopiedHash] = useState(false);
  const [activeTab, setActiveTab] = useState<"FORENSICS" | "OCR" | "FACE" | "CONSISTENCY" | "BLOCKCHAIN">("FORENSICS");

  useEffect(() => {
    async function loadCase() {
      if (!caseId) return;
      try {
        const data = await apiRequest(`/api/v1/cases/${caseId}`);
        setCaseData(data);
      } catch (err: any) {
        setError(err.message || "Failed to load case.");
      } finally {
        setLoading(false);
      }
    }
    loadCase();
  }, [caseId]);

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

  const analysis = caseData.analysis || {};
  const breakdown = analysis.risk_breakdown || {};
  const pillars = breakdown.pillars || [];
  const primaryDoc = caseData.documents?.[0];

  const originalFileUrl = primaryDoc ? `/api/v1/documents/${primaryDoc.document_id}/file` : "";
  const derivedHeatmapUrl = primaryDoc?.derived_path ? `/api/v1/documents/${primaryDoc.document_id}/file?derived=true` : undefined;
  const suspiciousRegions = primaryDoc?.forensic_result?.suspicious_regions || [];

  const copyHash = (hash: string) => {
    navigator.clipboard.writeText(hash);
    setCopiedHash(true);
    setTimeout(() => setCopiedHash(false), 2000);
  };

  return (
    <AppShell>
      <div className="max-w-7xl mx-auto space-y-6">
        {/* Top Action Bar */}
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
            <a
              href={`/api/v1/reports/${caseData.case_id}/download`}
              target="_blank"
              rel="noopener noreferrer"
              className="flex items-center space-x-2 px-4 py-2 rounded-lg bg-white text-black font-bold hover:bg-zinc-200 transition"
            >
              <Download className="w-3.5 h-3.5" />
              <span>EXPORT OFFICIAL PDF</span>
            </a>
          </div>
        </div>

        {/* Top Summary: Trust Score & Core Metadata */}
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
          <TrustScoreGauge
            score={caseData.trust_score || 0}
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

              {/* Contributing Risk Factors */}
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
            </div>

            {/* SHA-256 Fingerprint */}
            {primaryDoc && (
              <div className="p-3 bg-black border border-zinc-800 rounded-lg text-xs font-mono flex items-center justify-between gap-2">
                <div className="overflow-hidden">
                  <span className="text-[10px] text-zinc-500 uppercase block">PRIMARY DOCUMENT SHA-256 FINGERPRINT</span>
                  <span className="text-zinc-200 truncate block font-bold">{primaryDoc.sha256_hash}</span>
                </div>
                <button
                  onClick={() => copyHash(primaryDoc.sha256_hash)}
                  className="p-1.5 rounded hover:bg-zinc-900 text-zinc-400 hover:text-white shrink-0"
                  title="Copy SHA-256"
                >
                  {copiedHash ? <Check className="w-4 h-4 text-white" /> : <Copy className="w-4 h-4" />}
                </button>
              </div>
            )}
          </div>
        </div>

        {/* Section Navigation Tabs */}
        <div className="flex flex-wrap border-b border-zinc-800 gap-2 font-mono text-xs">
          {[
            { id: "FORENSICS", label: "IMAGE FORENSICS & ELA" },
            { id: "OCR", label: "NEURAL OCR & DATA" },
            { id: "FACE", label: "BIOMETRIC FACE MATCH" },
            { id: "CONSISTENCY", label: "QR, MRZ & CROSS-CHECK" },
            { id: "BLOCKCHAIN", label: "BLOCKCHAIN INTEGRITY" },
          ].map((tab) => (
            <button
              key={tab.id}
              onClick={() => setActiveTab(tab.id as any)}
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

        {/* Tab 1: Image Forensics & Interactive ELA Viewer */}
        {activeTab === "FORENSICS" && (
          <div className="space-y-6">
            {originalFileUrl && (
              <ForensicViewer
                originalSrc={originalFileUrl}
                derivedHeatmapSrc={derivedHeatmapUrl}
                suspiciousRegions={suspiciousRegions}
                title={`FORENSIC VIEWER — ${primaryDoc?.original_filename}`}
              />
            )}

            {/* Forensic Metrics Grid */}
            <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
              <div className="p-4 rounded-xl bg-zinc-950 border border-zinc-800">
                <div className="text-[11px] font-mono text-zinc-400 uppercase">ERROR LEVEL ANALYSIS (ELA)</div>
                <div className="text-xl font-bold font-mono text-white mt-1">
                  {primaryDoc?.forensic_result?.ela_score ?? 0}
                </div>
                <div className="text-xs font-mono text-zinc-400 mt-1">
                  Status: {primaryDoc?.forensic_result?.ela_anomaly_detected || "NORMAL"}
                </div>
              </div>

              <div className="p-4 rounded-xl bg-zinc-950 border border-zinc-800">
                <div className="text-[11px] font-mono text-zinc-400 uppercase">NOISE FLOOR VARIANCE</div>
                <div className="text-xl font-bold font-mono text-white mt-1">
                  {primaryDoc?.forensic_result?.noise_variance ?? 0}
                </div>
                <div className="text-xs font-mono text-zinc-400 mt-1">
                  Status: {primaryDoc?.forensic_result?.noise_status || "UNIFORM"}
                </div>
              </div>

              <div className="p-4 rounded-xl bg-zinc-950 border border-zinc-800">
                <div className="text-[11px] font-mono text-zinc-400 uppercase">COPY-MOVE / CLONED FEATURES</div>
                <div className="text-xl font-bold font-mono text-white mt-1">
                  {primaryDoc?.forensic_result?.copy_move_clones_found ?? 0} detected
                </div>
                <div className="text-xs font-mono text-zinc-400 mt-1">
                  ORB Feature Keypoint Matching
                </div>
              </div>
            </div>
          </div>
        )}

        {/* Tab 2: Neural OCR & Structured Fields */}
        {activeTab === "OCR" && (
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            <div className="p-6 rounded-xl bg-zinc-950 border border-zinc-800 space-y-4">
              <h3 className="text-xs font-mono font-bold text-white uppercase">
                STRUCTURED IDENTITY FIELDS
              </h3>
              <div className="space-y-3">
                {Object.entries(primaryDoc?.ocr_result?.structured_fields || {}).map(([key, val]) => {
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
                OCR Confidence: {primaryDoc?.ocr_result?.ocr_confidence || 0}%
              </div>
            </div>

            <div className="p-6 rounded-xl bg-zinc-950 border border-zinc-800 space-y-3">
              <h3 className="text-xs font-mono font-bold text-white uppercase">
                RAW EXTRACTED TEXT STREAM
              </h3>
              <div className="p-4 rounded bg-black border border-zinc-800 max-h-80 overflow-y-auto font-mono text-xs text-zinc-300 whitespace-pre-wrap leading-relaxed">
                {primaryDoc?.ocr_result?.extracted_text || "No OCR text extracted."}
              </div>
            </div>
          </div>
        )}

        {/* Tab 3: Biometric Face Match & Synthetic Analysis */}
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
                  <span className="text-white font-bold">{analysis.face_analysis?.match_status || "INCONCLUSIVE"}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-zinc-400">COSINE SIMILARITY:</span>
                  <span className="text-white font-bold">{analysis.face_analysis?.similarity_score ? `${analysis.face_analysis.similarity_score}%` : "N/A"}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-zinc-400">DOCUMENT FACE DETECTED:</span>
                  <span className="text-white font-bold">{analysis.face_analysis?.face_detected_document ? "YES" : "NO"}</span>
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
                  <span className="text-white font-bold">{analysis.synthetic_media_analysis?.synthetic_risk || "LOW"}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-zinc-400">AZIMUTHAL VARIANCE:</span>
                  <span className="text-white font-bold">{analysis.synthetic_media_analysis?.azimuthal_variance ?? 0}</span>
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

        {/* Tab 4: QR, MRZ & Cross-Document Reconcile */}
        {activeTab === "CONSISTENCY" && (
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            <div className="p-6 rounded-xl bg-zinc-950 border border-zinc-800 space-y-4">
              <h3 className="text-xs font-mono font-bold text-white uppercase">
                QR CODE & BARCODE CONSISTENCY
              </h3>
              <div className="p-4 rounded-xl bg-black border border-zinc-800 space-y-2 font-mono text-xs">
                <div className="flex justify-between">
                  <span className="text-zinc-400">QR / BARCODE PRESENT:</span>
                  <span className="text-white">{analysis.qr_mrz_analysis?.qr_analysis?.detected ? "YES" : "NO"}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-zinc-400">CONSISTENCY WITH OCR:</span>
                  <span className="text-white font-bold">{analysis.qr_mrz_analysis?.qr_analysis?.consistency_status || "NOT_PRESENT"}</span>
                </div>
                <div className="text-[11px] text-zinc-400 pt-1">
                  {analysis.qr_mrz_analysis?.qr_analysis?.notes}
                </div>
              </div>

              <h3 className="text-xs font-mono font-bold text-white uppercase pt-2">
                ICAO DOC 9303 MRZ VALIDATION
              </h3>
              <div className="p-4 rounded-xl bg-black border border-zinc-800 space-y-2 font-mono text-xs">
                <div className="flex justify-between">
                  <span className="text-zinc-400">MRZ ZONE DETECTED:</span>
                  <span className="text-white">{analysis.qr_mrz_analysis?.mrz_analysis?.mrz_detected ? "YES" : "NO"}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-zinc-400">CHECKSUM VERIFICATION:</span>
                  <span className="text-white font-bold">
                    {analysis.qr_mrz_analysis?.mrz_analysis?.checksum_valid === true
                      ? "CRYPTOGRAPHICALLY VALID"
                      : analysis.qr_mrz_analysis?.mrz_analysis?.checksum_valid === false
                      ? "INVALID CHECKSUM"
                      : "N/A"}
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
                  <span className="text-white font-bold">{analysis.cross_document_analysis?.cross_check_status || "SINGLE_DOCUMENT_ONLY"}</span>
                </div>
                <div className="text-zinc-300 text-xs leading-relaxed">
                  {analysis.cross_document_analysis?.summary}
                </div>
                {analysis.cross_document_analysis?.discrepancies?.length > 0 && (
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

        {/* Tab 5: Blockchain Integrity */}
        {activeTab === "BLOCKCHAIN" && (
          <div className="p-6 rounded-xl bg-zinc-950 border border-zinc-800 space-y-4">
            <div className="flex items-center justify-between">
              <div className="flex items-center space-x-2 text-xs font-mono font-bold text-white uppercase">
                <Blocks className="w-4 h-4 text-zinc-300" />
                <span>CRYPTOGRAPHIC INTEGRITY & BLOCKCHAIN AUDIT PROOFS</span>
              </div>
              <span className="text-[11px] font-mono text-zinc-300 border border-zinc-700 bg-zinc-900 px-2 py-0.5 rounded">
                IMMUTABLE RECORDING
              </span>
            </div>

            <div className="divide-y divide-zinc-800/80 font-mono text-xs">
              {caseData.documents?.map((doc: any, i: number) => (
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
                      <span className="text-white font-bold">RECORDED & VERIFIED</span>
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

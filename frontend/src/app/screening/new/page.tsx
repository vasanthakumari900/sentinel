"use client";

import React, { useRef, useState } from "react";
import { useRouter } from "next/navigation";
import AppShell from "@/components/AppShell";
import { apiRequest, getErrorMessage } from "@/lib/api";
import { ScreeningCaseItem } from "@/lib/types";
import { Upload, Camera, Trash2, Play, Fingerprint, FileText, AlertCircle } from "lucide-react";

interface UploadItem {
  file: File;
  preview: string;
  sha256: string;
  docType: string;
}

export default function NewScreeningPage() {
  const [title, setTitle] = useState("");
  const [notes, setNotes] = useState("");
  const [uploads, setUploads] = useState<UploadItem[]>([]);
  const [isProcessing, setIsProcessing] = useState(false);
  const [currentStep, setCurrentStep] = useState("");
  const [pipelineProgress, setPipelineProgress] = useState(0);
  const [showBiometricConsent, setShowBiometricConsent] = useState(false);
  const [consentGranted, setConsentGranted] = useState(false);
  const [cameraActive, setCameraActive] = useState(false);
  const [errorMsg, setErrorMsg] = useState("");

  const fileInputRef = useRef<HTMLInputElement>(null);
  const videoRef = useRef<HTMLVideoElement>(null);
  const router = useRouter();

  const computeSHA256 = async (file: File): Promise<string> => {
    const buffer = await file.arrayBuffer();
    const hashBuffer = await crypto.subtle.digest("SHA-256", buffer);
    const hashArray = Array.from(new Uint8Array(hashBuffer));
    return hashArray.map((b) => b.toString(16).padStart(2, "0")).join("");
  };

  const handleFilesSelected = async (files: FileList | null) => {
    if (!files) return;
    setErrorMsg("");

    const newItems: UploadItem[] = [];
    for (let i = 0; i < files.length; i++) {
      const file = files[i];
      const preview = file.type.startsWith("image/") ? URL.createObjectURL(file) : "";
      const sha256 = await computeSHA256(file);
      newItems.push({
        file,
        preview,
        sha256,
        docType: uploads.length === 0 && i === 0 ? "PRIMARY_IDENTITY" : "SUPPORTING_DOCUMENT",
      });
    }

    setUploads((prev) => [...prev, ...newItems]);
  };

  const removeUpload = (index: number) => {
    setUploads((prev) => {
      const target = prev[index];
      if (target?.preview) URL.revokeObjectURL(target.preview);
      return prev.filter((_, i) => i !== index);
    });
  };

  const stopCameraStream = () => {
    if (videoRef.current?.srcObject) {
      const stream = videoRef.current.srcObject as MediaStream;
      stream.getTracks().forEach((t) => t.stop());
      videoRef.current.srcObject = null;
    }
    setCameraActive(false);
  };

  const startCamera = async (bypassConsentCheck = false) => {
    setErrorMsg("");
    if (!consentGranted && !bypassConsentCheck) {
      setShowBiometricConsent(true);
      return;
    }
    setCameraActive(true);
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ video: true });
      if (videoRef.current) {
        videoRef.current.srcObject = stream;
      }
    } catch {
      setErrorMsg("Unable to access camera. Please check browser permissions.");
      setCameraActive(false);
    }
  };

  const capturePhoto = async () => {
    if (!videoRef.current) return;
    const canvas = document.createElement("canvas");
    canvas.width = videoRef.current.videoWidth || 640;
    canvas.height = videoRef.current.videoHeight || 480;
    const ctx = canvas.getContext("2d");
    if (ctx) {
      ctx.drawImage(videoRef.current, 0, 0);
      canvas.toBlob(async (blob) => {
        if (blob) {
          const file = new File([blob], `live_capture_${Date.now()}.png`, { type: "image/png" });
          const preview = URL.createObjectURL(file);
          const sha256 = await computeSHA256(file);
          setUploads((prev) => [...prev, { file, preview, sha256, docType: "LIVE_SELFIE" }]);
        }
      }, "image/png");
    }
    stopCameraStream();
  };

  const executePipeline = async () => {
    setErrorMsg("");
    if (uploads.length === 0) {
      setErrorMsg("Please upload at least one identity document.");
      return;
    }
    const hasSelfie = uploads.some((u) => u.docType === "LIVE_SELFIE");
    if (hasSelfie && !consentGranted) {
      setShowBiometricConsent(true);
      return;
    }

    setIsProcessing(true);

    try {
      setCurrentStep("Initializing Screening Case in Encrypted Database...");
      setPipelineProgress(15);
      const caseData = await apiRequest<ScreeningCaseItem>("/api/v1/cases", {
        method: "POST",
        body: JSON.stringify({
          title: title || `Screening Case ${new Date().toISOString().slice(0, 10)}`,
          notes,
          biometric_consent_granted: consentGranted,
        }),
      });

      const caseId = caseData.case_id;

      for (let i = 0; i < uploads.length; i++) {
        setCurrentStep(`Validating, Encrypting & Securing Evidence File ${i + 1} of ${uploads.length}...`);
        setPipelineProgress(25 + i * 15);

        const formData = new FormData();
        formData.append("case_id", caseId);
        formData.append("doc_type", uploads[i].docType);
        formData.append("file", uploads[i].file);

        await apiRequest("/api/v1/documents/upload", {
          method: "POST",
          body: formData,
        });
      }

      setCurrentStep("Running Neural OCR, ELA Forensics, Face Matching & Hash-Chained Ledger...");
      setPipelineProgress(75);

      await apiRequest(`/api/v1/screening/process/${caseId}`, {
        method: "POST",
      });

      setCurrentStep("Screening Complete. Opening Dossier...");
      setPipelineProgress(100);

      setTimeout(() => {
        router.push(`/screening/${caseId}`);
      }, 400);
    } catch (err: unknown) {
      setErrorMsg(getErrorMessage(err, "Failed to process screening case."));
      setIsProcessing(false);
    }
  };

  return (
    <AppShell>
      <div className="max-w-5xl mx-auto space-y-6">
        <div className="border-b border-zinc-800 pb-4">
          <div className="text-[11px] font-mono text-zinc-400 tracking-widest uppercase font-semibold">
            FORENSIC ADMISSION INTAKE
          </div>
          <h1 className="text-2xl font-black text-white tracking-wide">Initiate New Screening Case</h1>
          <p className="text-xs text-zinc-400 mt-1">
            Upload identity documents (Aadhaar, PAN, Passport, Driving Licence) and optional live facial photo for multi-layer forensic analysis.
          </p>
        </div>

        {errorMsg && (
          <div className="p-3 rounded-lg bg-zinc-900 border border-zinc-700 text-xs font-mono text-white flex items-center space-x-2">
            <AlertCircle className="w-4 h-4 shrink-0" />
            <span>{errorMsg}</span>
          </div>
        )}

        <div className="p-5 rounded-xl bg-zinc-950 border border-zinc-800 space-y-4">
          <h3 className="text-xs font-mono font-bold text-white uppercase tracking-wider">CASE METADATA</h3>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div>
              <label className="block text-xs font-mono text-zinc-400 uppercase mb-1">
                CASE TITLE / REFERENCE
              </label>
              <input
                type="text"
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder="e.g., Border Checkpoint Intake - Terminal 3"
                className="w-full bg-black border border-zinc-800 focus:border-white rounded-lg px-3 py-2 text-xs text-white placeholder-zinc-600 outline-none font-mono"
              />
            </div>
            <div>
              <label className="block text-xs font-mono text-zinc-400 uppercase mb-1">
                INVESTIGATOR NOTES (OPTIONAL)
              </label>
              <input
                type="text"
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                placeholder="e.g., Primary identity validation protocol"
                className="w-full bg-black border border-zinc-800 focus:border-white rounded-lg px-3 py-2 text-xs text-white placeholder-zinc-600 outline-none font-mono"
              />
            </div>
          </div>
        </div>

        <div className="p-6 rounded-xl bg-zinc-950 border border-zinc-800 space-y-4">
          <div className="flex items-center justify-between">
            <h3 className="text-xs font-mono font-bold text-white uppercase tracking-wider">
              EVIDENCE INGESTION (JPG, PNG, WEBP, PDF)
            </h3>
            <span className="text-[11px] font-mono text-zinc-500">
              Max 15MB per file • AES-256-GCM Encrypted Storage
            </span>
          </div>

          <div
            onClick={() => fileInputRef.current?.click()}
            className="border-2 border-dashed border-zinc-800 hover:border-zinc-500 rounded-xl p-8 text-center cursor-pointer transition bg-black group"
          >
            <input
              type="file"
              ref={fileInputRef}
              multiple
              accept=".jpg,.jpeg,.png,.webp,.pdf"
              onChange={(e) => handleFilesSelected(e.target.files)}
              className="hidden"
            />
            <div className="w-12 h-12 rounded-full bg-zinc-900 border border-zinc-700 group-hover:border-white flex items-center justify-center mx-auto text-white mb-3 transition">
              <Upload className="w-5 h-5" />
            </div>
            <p className="text-xs font-mono text-white font-bold">
              CLICK OR DRAG EVIDENCE FILES HERE TO ATTACH
            </p>
            <p className="text-[11px] text-zinc-500 font-mono mt-1">
              Supports multiple documents for automated cross-document reconciliation
            </p>
          </div>

          <div className="flex justify-end">
            <button
              onClick={() => startCamera()}
              className="flex items-center space-x-2 px-3 py-1.5 rounded bg-zinc-900 hover:bg-zinc-800 border border-zinc-700 text-xs font-mono text-zinc-200 transition"
            >
              <Camera className="w-3.5 h-3.5 text-zinc-400" />
              <span>LIVE CAMERA SELFIE CAPTURE</span>
            </button>
          </div>

          {cameraActive && (
            <div className="p-4 rounded-xl bg-black border border-zinc-700 flex flex-col items-center space-y-3">
              <video ref={videoRef} autoPlay playsInline className="w-80 h-60 rounded border border-zinc-700 object-cover" />
              <div className="flex space-x-3">
                <button
                  onClick={capturePhoto}
                  className="px-4 py-1.5 rounded bg-white text-black font-mono text-xs font-bold"
                >
                  CAPTURE FRAME
                </button>
                <button
                  onClick={stopCameraStream}
                  className="px-4 py-1.5 rounded bg-zinc-900 text-zinc-300 font-mono text-xs"
                >
                  CANCEL
                </button>
              </div>
            </div>
          )}
        </div>

        {uploads.length > 0 && (
          <div className="p-5 rounded-xl bg-zinc-950 border border-zinc-800 space-y-3">
            <div className="flex items-center justify-between text-xs font-mono text-white font-bold">
              <span>ATTACHED EVIDENCE QUEUE ({uploads.length})</span>
              <span className="text-zinc-500 font-normal">REAL SHA-256 CALCULATED</span>
            </div>

            <div className="divide-y divide-zinc-900">
              {uploads.map((item, idx) => (
                <div key={idx} className="py-3 flex items-center justify-between gap-4">
                  <div className="flex items-center space-x-3 overflow-hidden">
                    {item.preview ? (
                      // eslint-disable-next-line @next/next/no-img-element
                      <img src={item.preview} alt="thumb" className="w-10 h-10 rounded object-cover border border-zinc-800 shrink-0" />
                    ) : (
                      <div className="w-10 h-10 rounded bg-zinc-900 border border-zinc-800 flex items-center justify-center shrink-0">
                        <FileText className="w-5 h-5 text-zinc-400" />
                      </div>
                    )}
                    <div className="overflow-hidden font-mono text-xs">
                      <div className="text-white font-semibold truncate">{item.file.name}</div>
                      <div className="text-[10px] text-zinc-400 flex items-center space-x-2">
                        <span>{Math.round(item.file.size / 1024)} KB</span>
                        <span>•</span>
                        <span className="text-zinc-400 truncate max-w-[240px]">SHA: {item.sha256}</span>
                      </div>
                    </div>
                  </div>

                  <div className="flex items-center space-x-3 shrink-0">
                    <select
                      value={item.docType}
                      onChange={(e) => {
                        const newDocType = e.target.value;
                        setUploads((prev) =>
                          prev.map((u, i) => (i === idx ? { ...u, docType: newDocType } : u))
                        );
                      }}
                      className="bg-zinc-900 border border-zinc-700 text-zinc-300 text-[11px] font-mono rounded px-2 py-1 outline-none"
                    >
                      <option value="PRIMARY_IDENTITY">PRIMARY IDENTITY</option>
                      <option value="SUPPORTING_DOCUMENT">SUPPORTING DOC</option>
                      <option value="LIVE_SELFIE">LIVE SELFIE</option>
                    </select>

                    <button
                      onClick={() => removeUpload(idx)}
                      className="text-zinc-500 hover:text-white p-1"
                    >
                      <Trash2 className="w-4 h-4" />
                    </button>
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}

        {isProcessing && (
          <div className="p-6 rounded-xl bg-zinc-950 border border-zinc-700 shadow-2xl space-y-4">
            <div className="flex items-center justify-between text-xs font-mono text-white">
              <span className="font-bold flex items-center space-x-2">
                <div className="w-3.5 h-3.5 border-2 border-white border-t-transparent rounded-full animate-spin" />
                <span>EXECUTING REAL MULTI-LAYER PIPELINE</span>
              </span>
              <span>{pipelineProgress}%</span>
            </div>

            <div className="w-full h-1.5 bg-zinc-900 rounded-full overflow-hidden">
              <div
                className="h-full bg-white transition-all duration-300"
                style={{ width: `${pipelineProgress}%` }}
              />
            </div>

            <div className="text-xs font-mono text-zinc-300">{currentStep}</div>
          </div>
        )}

        {!isProcessing && (
          <button
            onClick={executePipeline}
            disabled={uploads.length === 0}
            className="w-full py-4 rounded-xl bg-white hover:bg-zinc-200 text-black font-mono font-black text-xs tracking-wider uppercase shadow-xl transition disabled:opacity-50 flex items-center justify-center space-x-2"
          >
            <Play className="w-4 h-4 fill-black" />
            <span>EXECUTE AI FORENSIC SCREENING PIPELINE</span>
          </button>
        )}

        {showBiometricConsent && (
          <div className="fixed inset-0 bg-black/90 backdrop-blur-sm flex items-center justify-center p-4 z-50">
            <div className="max-w-md w-full bg-zinc-950 border border-zinc-700 rounded-xl p-6 space-y-4 shadow-2xl">
              <div className="flex items-center space-x-3 text-white">
                <Fingerprint className="w-6 h-6 text-white" />
                <h3 className="font-mono font-bold text-base text-white">BIOMETRIC CONSENT PROTOCOL</h3>
              </div>
              <p className="text-xs text-zinc-300 leading-relaxed font-sans">
                Biometric facial captures are processed strictly for 1:1 identity consistency verification and spectral artifact detection, stored encrypted at rest, and never shared or used for external model training.
              </p>
              <div className="pt-2 flex justify-end space-x-3 text-xs font-mono">
                <button
                  onClick={() => setShowBiometricConsent(false)}
                  className="px-3 py-1.5 rounded bg-zinc-900 text-zinc-400 hover:text-white"
                >
                  DECLINE
                </button>
                <button
                  onClick={() => {
                    setConsentGranted(true);
                    setShowBiometricConsent(false);
                    startCamera(true);
                  }}
                  className="px-4 py-1.5 rounded bg-white text-black font-bold"
                >
                  I CONSENT & PROCEED
                </button>
              </div>
            </div>
          </div>
        )}
      </div>
    </AppShell>
  );
}

"use client";

import React, { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import AppShell from "@/components/AppShell";
import { apiRequest, getErrorMessage } from "@/lib/api";
import { ScreeningCaseItem } from "@/lib/types";
import { Upload, Camera, Trash2, Play, Fingerprint, FileText, AlertCircle, Info, ShieldCheck } from "lucide-react";

const ALLOWED_EXTENSIONS = [".jpg", ".jpeg", ".png", ".webp", ".pdf", ".sod", ".der", ".bin"];
const MAX_UPLOAD_BYTES = 15 * 1024 * 1024;

interface UploadItem {
  file: File;
  preview: string;
  sha256: string;
  docType: string;
}

export default function NewScreeningPage() {
  const [title, setTitle] = useState("");
  const [notes, setNotes] = useState("");
  const [requireSelfie, setRequireSelfie] = useState(false);
  const [uploads, setUploads] = useState<UploadItem[]>([]);
  const [isProcessing, setIsProcessing] = useState(false);
  const [currentStep, setCurrentStep] = useState("");
  const [currentStageCode, setCurrentStageCode] = useState("IDLE");
  const [elapsedSec, setElapsedSec] = useState(0);
  const [showBiometricConsent, setShowBiometricConsent] = useState(false);
  const [consentTrigger, setConsentTrigger] = useState<"camera" | "pipeline">("camera");
  const [consentGranted, setConsentGranted] = useState(false);
  const [cameraActive, setCameraActive] = useState(false);
  const [errorMsg, setErrorMsg] = useState("");

  const pollTimerRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const elapsedTimerRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const videoRef = useRef<HTMLVideoElement>(null);
  const mediaStreamRef = useRef<MediaStream | null>(null);
  const uploadsRef = useRef<UploadItem[]>([]);
  const router = useRouter();

  useEffect(() => {
    uploadsRef.current = uploads;
  }, [uploads]);

  useEffect(() => {
    return () => {
      if (mediaStreamRef.current) {
        mediaStreamRef.current.getTracks().forEach((t) => t.stop());
        mediaStreamRef.current = null;
      }
      if (pollTimerRef.current) {
        clearInterval(pollTimerRef.current);
        pollTimerRef.current = null;
      }
      if (elapsedTimerRef.current) {
        clearInterval(elapsedTimerRef.current);
        elapsedTimerRef.current = null;
      }
      uploadsRef.current.forEach((item) => {
        if (item.preview) URL.revokeObjectURL(item.preview);
      });
    };
  }, []);

  const computeSHA256 = async (file: File): Promise<string> => {
    if (typeof crypto === "undefined" || !crypto.subtle?.digest) {
      throw new Error(
        "Browser SHA-256 hashing (Web Crypto API) requires HTTPS or localhost."
      );
    }
    const buffer = await file.arrayBuffer();
    const hashBuffer = await crypto.subtle.digest("SHA-256", buffer);
    const hashArray = Array.from(new Uint8Array(hashBuffer));
    return hashArray.map((b) => b.toString(16).padStart(2, "0")).join("");
  };

  const validateCandidateFile = (file: File): string | null => {
    const lowerName = file.name.toLowerCase();
    const dotIdx = lowerName.lastIndexOf(".");
    const ext = dotIdx >= 0 ? lowerName.slice(dotIdx) : "";
    if (!ALLOWED_EXTENSIONS.includes(ext)) {
      return `Unsupported file format for "${file.name}". Allowed: JPG, JPEG, PNG, WEBP, PDF.`;
    }
    if (file.size <= 0) {
      return `File "${file.name}" is empty (0 bytes).`;
    }
    if (file.size > MAX_UPLOAD_BYTES) {
      return `File "${file.name}" exceeds the 15MB per-file upload limit.`;
    }
    return null;
  };

  const handleFilesSelected = async (files: FileList | null) => {
    if (!files) return;
    setErrorMsg("");

    const newItems: UploadItem[] = [];
    const validationErrors: string[] = [];
    let acceptedOffset = 0;

    for (let i = 0; i < files.length; i++) {
      const file = files[i];
      const fileError = validateCandidateFile(file);
      if (fileError) {
        validationErrors.push(fileError);
        continue;
      }

      let sha256: string;
      try {
        sha256 = await computeSHA256(file);
      } catch (err: unknown) {
        validationErrors.push(getErrorMessage(err, `Failed to hash "${file.name}".`));
        continue;
      }
      const preview = file.type.startsWith("image/") ? URL.createObjectURL(file) : "";
      const isFirstDocument = uploads.length === 0 && acceptedOffset === 0;
      acceptedOffset += 1;

      newItems.push({
        file,
        preview,
        sha256,
        docType: isFirstDocument ? "PRIMARY_IDENTITY" : "SUPPORTING_DOCUMENT",
      });
    }

    if (newItems.length > 0) {
      setUploads((prev) => [...prev, ...newItems]);
    }
    if (validationErrors.length > 0) {
      setErrorMsg(validationErrors.join(" "));
    }
    if (fileInputRef.current) {
      fileInputRef.current.value = "";
    }
  };

  const removeUpload = (index: number) => {
    setUploads((prev) => {
      const target = prev[index];
      if (target?.preview) URL.revokeObjectURL(target.preview);
      return prev.filter((_, i) => i !== index);
    });
  };

  const stopCameraStream = () => {
    if (mediaStreamRef.current) {
      mediaStreamRef.current.getTracks().forEach((t) => t.stop());
      mediaStreamRef.current = null;
    }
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
      setConsentTrigger("camera");
      setShowBiometricConsent(true);
      return;
    }
    setCameraActive(true);
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ video: true });
      mediaStreamRef.current = stream;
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
          try {
            const sha256 = await computeSHA256(file);
            const preview = URL.createObjectURL(file);
            setUploads((prev) => [...prev, { file, preview, sha256, docType: "LIVE_SELFIE" }]);
          } catch (err: unknown) {
            setErrorMsg(getErrorMessage(err, "Failed to hash captured selfie."));
          }
        }
      }, "image/png");
    }
    stopCameraStream();
  };

  const hasSelfieUpload = uploads.some((u) => u.docType === "LIVE_SELFIE");
  const hasDocumentUpload = uploads.some((u) => u.docType !== "LIVE_SELFIE");

  const runScreeningSubmission = async (biometricConsentConfirmed: boolean) => {
    setErrorMsg("");
    if (uploads.length === 0) {
      setErrorMsg("Please upload at least one identity document.");
      return;
    }
    if (!hasDocumentUpload) {
      setErrorMsg(
        "Please upload at least one identity document (Primary Identity, Aadhaar, PAN, Passport, or Driving Licence) before executing the screening pipeline."
      );
      return;
    }

    const stopTimers = () => {
      if (pollTimerRef.current) {
        clearInterval(pollTimerRef.current);
        pollTimerRef.current = null;
      }
      if (elapsedTimerRef.current) {
        clearInterval(elapsedTimerRef.current);
        elapsedTimerRef.current = null;
      }
    };

    const STAGE_LABELS: Record<string, string> = {
      UPLOAD_VALIDATION: "Upload validation",
      STORAGE_AND_FINGERPRINTING: "Encrypted storage & SHA-256 fingerprinting",
      PREPROCESSING: "PDF / image preprocessing",
      CLASSIFICATION: "Document classification",
      OCR_EXTRACTION: "OCR and text extraction (CPU OCR may take 30–60s+)",
      QR_MRZ_ANALYSIS: "QR and MRZ syntax analysis",
      FORENSIC_CHECKS: "Image forensic checks",
      CROSS_DOCUMENT_RECONCILIATION: "Cross-document reconciliation",
      ICAO_PASSIVE_AUTH: "Optional ICAO EF.SOD Passive Authentication",
      DECISION_GENERATION: "Phase B decision generation",
      TRUST_ASSESSMENT: "Phase C evidence-based trust assessment",
      COMPLETED: "Screening completed",
      FAILED: "Screening failed",
    };

    setIsProcessing(true);
    setElapsedSec(0);
    setCurrentStageCode("UPLOAD_VALIDATION");
    const startedAt = Date.now();
    elapsedTimerRef.current = setInterval(() => {
      setElapsedSec(Math.floor((Date.now() - startedAt) / 1000));
    }, 1000);

    try {
      setCurrentStep("Initializing screening case in encrypted database...");
      setCurrentStageCode("UPLOAD_VALIDATION");
      const caseData = await apiRequest<ScreeningCaseItem>("/api/v1/cases", {
        method: "POST",
        body: JSON.stringify({
          title: title || `Screening Case ${new Date().toISOString().slice(0, 10)}`,
          notes,
          biometric_consent_granted: biometricConsentConfirmed,
        }),
      });

      const caseId = caseData.case_id;

      for (let i = 0; i < uploads.length; i++) {
        setCurrentStageCode("STORAGE_AND_FINGERPRINTING");
        setCurrentStep(`Validating, encrypting & fingerprinting file ${i + 1} of ${uploads.length}...`);

        const formData = new FormData();
        formData.append("case_id", caseId);
        formData.append("doc_type", uploads[i].docType);
        formData.append("file", uploads[i].file);

        await apiRequest("/api/v1/documents/upload", {
          method: "POST",
          body: formData,
        });
      }

      setCurrentStageCode("PREPROCESSING");
      setCurrentStep("Starting backend screening pipeline (polling live stage status)...");

      let pollCount = 0;
      const MAX_POLLS = 120;
      pollTimerRef.current = setInterval(async () => {
        pollCount += 1;
        if (pollCount > MAX_POLLS) {
          if (pollTimerRef.current) {
            clearInterval(pollTimerRef.current);
            pollTimerRef.current = null;
          }
          return;
        }
        try {
          const st = await apiRequest<{
            status: string;
            screening_stage?: string | null;
            screening_stage_detail?: string | null;
          }>(`/api/v1/screening/status/${caseId}`);
          if (st.screening_stage) {
            setCurrentStageCode(st.screening_stage);
            setCurrentStep(
              st.screening_stage_detail ||
                STAGE_LABELS[st.screening_stage] ||
                `Executing stage: ${st.screening_stage}`
            );
          }
          if (st.status === "COMPLETED" || st.status === "FAILED") {
            if (pollTimerRef.current) {
              clearInterval(pollTimerRef.current);
              pollTimerRef.current = null;
            }
          }
        } catch {
          // Non-fatal transient poll miss while backend processes.
        }
      }, 1500);

      const processEndpoint = requireSelfie
        ? `/api/v1/screening/process/${caseId}?require_selfie=true`
        : `/api/v1/screening/process/${caseId}`;

      try {
        await apiRequest(processEndpoint, {
          method: "POST",
        });
      } catch (procErr: unknown) {
        let recovered = false;
        for (let attempt = 0; attempt < 10; attempt++) {
          await new Promise((resolve) => setTimeout(resolve, 2500));
          try {
            const check = await apiRequest<{ status: string }>(`/api/v1/screening/status/${caseId}`);
            if (check.status === "COMPLETED") {
              recovered = true;
              break;
            }
            if (check.status === "FAILED") {
              break;
            }
          } catch {
            // Keep retrying briefly while backend commits.
          }
        }
        if (!recovered) {
          throw new Error(
            `${getErrorMessage(procErr, "Screening request did not return in time.")} Case ${caseId} was created — open Screening History to check its final status.`
          );
        }
      }

      stopTimers();
      setCurrentStageCode("COMPLETED");
      setCurrentStep("Backend confirmed screening completion. Opening dossier...");

      setTimeout(() => {
        router.push(`/screening/${caseId}`);
      }, 300);
    } catch (err: unknown) {
      stopTimers();
      setCurrentStageCode("FAILED");
      setErrorMsg(getErrorMessage(err, "Failed to process screening case."));
      setIsProcessing(false);
    }
  };

  const executePipeline = async () => {
    setErrorMsg("");
    if (uploads.length === 0) {
      setErrorMsg("Please upload at least one identity document.");
      return;
    }
    if (!hasDocumentUpload) {
      setErrorMsg(
        "Please attach at least one identity document (Primary Identity, Aadhaar, PAN, Passport, or Driving Licence) before executing the screening pipeline."
      );
      return;
    }
    if (hasSelfieUpload && !consentGranted) {
      setConsentTrigger("pipeline");
      setShowBiometricConsent(true);
      return;
    }
    await runScreeningSubmission(consentGranted);
  };

  return (
    <AppShell>
      <div className="max-w-5xl mx-auto space-y-6">
        <div className="border-b border-[#24354F] pb-4">
          <div className="text-[11px] font-mono text-[#94A3B8] tracking-widest uppercase font-semibold">
            FORENSIC ADMISSION INTAKE
          </div>
          <h1 className="text-2xl font-black text-white tracking-wide">Initiate New Screening Case</h1>
          <p className="text-xs text-[#94A3B8] mt-1">
            Upload identity documents (Aadhaar, PAN, Passport, Driving Licence) and an optional live facial photo for multi-layer evidence screening.
          </p>
        </div>

        <div className="p-4 rounded-xl bg-[#172438] border border-[#24354F] space-y-2 text-xs font-mono">
          <div className="flex items-center space-x-2 text-[#E2E8F0] font-bold">
            <Info className="w-4 h-4 text-[#94A3B8] shrink-0" />
            <span>VERIFICATION SCOPE &amp; TECHNICAL LIMITATIONS</span>
          </div>
          <p className="text-[11px] text-[#94A3B8] leading-relaxed">
            QR payload checks and ICAO MRZ check digits evaluate syntactic structure and local OCR consistency only; they do not establish cryptographic issuer authenticity. Image forensics (ELA/Noise/ORB), OCR extraction confidence, HOG facial similarity, and FFT spectral checks are uncalibrated diagnostic signals, and the resulting numeric score is a non-probabilistic technical assessment index rather than a guarantee of identity authenticity.
          </p>
        </div>

        {errorMsg && (
          <div className="p-3 rounded-lg bg-[#EF4444]/15 border border-[#EF4444]/40 text-xs font-mono text-red-200 flex items-center space-x-2">
            <AlertCircle className="w-4 h-4 text-[#F87171] shrink-0" />
            <span>{errorMsg}</span>
          </div>
        )}

        <div className="p-5 rounded-xl bg-[#172438] border border-[#24354F] space-y-4">
          <h3 className="text-xs font-mono font-bold text-white uppercase tracking-wider">CASE METADATA &amp; WORKFLOW MODE</h3>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div>
              <label htmlFor="screening-case-title" className="block text-xs font-mono text-[#94A3B8] uppercase mb-1">
                CASE TITLE / REFERENCE
              </label>
              <input
                id="screening-case-title"
                type="text"
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder="e.g., Intake Review - Applicant Reference"
                className="w-full bg-[#0F1A2C] border border-[#24354F] focus:border-[#3B82F6] rounded-lg px-3 py-2 text-xs text-white placeholder-[#94A3B8] outline-none font-mono"
              />
            </div>
            <div>
              <label htmlFor="screening-investigator-notes" className="block text-xs font-mono text-[#94A3B8] uppercase mb-1">
                INVESTIGATOR NOTES (OPTIONAL)
              </label>
              <input
                id="screening-investigator-notes"
                type="text"
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                placeholder="e.g., Document-only intake or selfie-corroborated workflow"
                className="w-full bg-[#0F1A2C] border border-[#24354F] focus:border-[#3B82F6] rounded-lg px-3 py-2 text-xs text-white placeholder-[#94A3B8] outline-none font-mono"
              />
            </div>
          </div>

          <div className="pt-2 border-t border-[#24354F] flex flex-col sm:flex-row sm:items-center justify-between gap-3">
            <label className="inline-flex items-start space-x-2.5 cursor-pointer select-none">
              <input
                type="checkbox"
                checked={requireSelfie}
                onChange={(e) => setRequireSelfie(e.target.checked)}
                className="mt-0.5 rounded border-[#334B6E] bg-[#0F1A2C] text-white focus:ring-0"
              />
              <span className="text-xs font-mono text-[#CBD5E1]">
                Require Live Selfie Check for this screening workflow
                <span className="block text-[11px] text-[#94A3B8] font-normal mt-0.5">
                  Optional by default: document-only screenings remain valid without a selfie and are not penalized for omitting biometric upload.
                </span>
              </span>
            </label>
            <span className="text-[10px] font-mono px-2 py-1 rounded border border-[#24354F] bg-[#0F1A2C] text-[#CBD5E1] shrink-0">
              MODE: {requireSelfie ? "SELFIE REQUIRED" : "DOCUMENT-ONLY (SELFIE OPTIONAL)"}
            </span>
          </div>

          {requireSelfie && !hasSelfieUpload && (
            <div className="p-3 rounded-lg bg-[#F59E0B]/15 border border-[#F59E0B]/40 text-[11px] font-mono text-[#FCD34D]">
              Live selfie is marked required by this workflow option. Attach or capture a LIVE SELFIE image below, or uncheck to run a document-only screening. Submitting without one will mark facial evidence as missing required signal.
            </div>
          )}
        </div>

        <div className="p-6 rounded-xl bg-[#172438] border border-[#24354F] space-y-4">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
            <h3 className="text-xs font-mono font-bold text-white uppercase tracking-wider">
              EVIDENCE INGESTION (.JPG, .JPEG, .PNG, .WEBP, .PDF)
            </h3>
            <span className="text-[11px] font-mono text-[#94A3B8]">
              Max 15MB per file • Up to 8000px / 25MP • AES-256-GCM Encrypted Storage
            </span>
          </div>

          <div
            onClick={() => fileInputRef.current?.click()}
            onDragOver={(e) => e.preventDefault()}
            onDrop={(e) => {
              e.preventDefault();
              void handleFilesSelected(e.dataTransfer.files);
            }}
            className="border-2 border-dashed border-[#24354F] hover:border-[#475569] rounded-xl p-8 text-center cursor-pointer transition bg-[#0F1A2C] group"
          >
            <input
              type="file"
              ref={fileInputRef}
              multiple
              accept=".jpg,.jpeg,.png,.webp,.pdf"
              onChange={(e) => void handleFilesSelected(e.target.files)}
              className="hidden"
            />
            <div className="w-12 h-12 rounded-full bg-[#0F1A2C] border border-[#334B6E] group-hover:border-white flex items-center justify-center mx-auto text-white mb-3 transition">
              <Upload className="w-5 h-5" />
            </div>
            <p className="text-xs font-mono text-white font-bold">
              CLICK OR DRAG EVIDENCE FILES HERE TO ATTACH
            </p>
            <p className="text-[11px] text-[#94A3B8] font-mono mt-1">
              Supported document types: Aadhaar, PAN, Passport, Driving Licence (plus optional Live Selfie)
            </p>
            <p className="text-[10px] text-[#94A3B8] font-mono mt-1">
              Document-specific rules apply automatically; multiple documents enable local cross-document field reconciliation.
            </p>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center space-x-2 text-[11px] font-mono text-[#94A3B8]">
              <ShieldCheck className="w-3.5 h-3.5 text-[#94A3B8]" />
              <span>All files are sanitized and stored encrypted with SHA-256 integrity hashing.</span>
            </div>
            <button
              onClick={() => startCamera()}
              className="flex items-center space-x-2 px-3 py-1.5 rounded bg-[#0F1A2C] hover:bg-[#24354F] border border-[#334B6E] text-xs font-mono text-[#E2E8F0] transition"
            >
              <Camera className="w-3.5 h-3.5 text-[#94A3B8]" />
              <span>LIVE CAMERA SELFIE CAPTURE (OPTIONAL)</span>
            </button>
          </div>

          {cameraActive && (
            <div className="p-4 rounded-xl bg-[#0F1A2C] border border-[#334B6E] flex flex-col items-center space-y-3">
              <video ref={videoRef} autoPlay playsInline className="w-80 h-60 rounded border border-[#334B6E] object-cover" />
              <div className="flex space-x-3">
                <button
                  onClick={capturePhoto}
                  className="px-4 py-1.5 rounded bg-[#2563EB] hover:bg-[#1D4ED8] text-white font-mono text-xs font-bold"
                >
                  CAPTURE FRAME
                </button>
                <button
                  onClick={stopCameraStream}
                  className="px-4 py-1.5 rounded bg-[#0F1A2C] text-[#CBD5E1] font-mono text-xs"
                >
                  CANCEL
                </button>
              </div>
            </div>
          )}
        </div>

        {uploads.length > 0 && (
          <div className="p-5 rounded-xl bg-[#172438] border border-[#24354F] space-y-3">
            <div className="flex items-center justify-between text-xs font-mono text-white font-bold">
              <span>ATTACHED EVIDENCE QUEUE ({uploads.length})</span>
              <span className="text-[#94A3B8] font-normal">CLIENT SHA-256 COMPUTED</span>
            </div>

            <div className="divide-y divide-[#24354F]">
              {uploads.map((item, idx) => (
                <div key={idx} className="py-3 flex items-center justify-between gap-4">
                  <div className="flex items-center space-x-3 overflow-hidden">
                    {item.preview ? (
                      // eslint-disable-next-line @next/next/no-img-element
                      <img src={item.preview} alt="thumb" className="w-10 h-10 rounded object-cover border border-[#24354F] shrink-0" />
                    ) : (
                      <div className="w-10 h-10 rounded bg-[#0F1A2C] border border-[#24354F] flex items-center justify-center shrink-0">
                        <FileText className="w-5 h-5 text-[#94A3B8]" />
                      </div>
                    )}
                    <div className="overflow-hidden font-mono text-xs">
                      <div className="text-white font-semibold truncate">{item.file.name}</div>
                      <div className="text-[10px] text-[#94A3B8] flex items-center space-x-2">
                        <span>{Math.max(1, Math.round(item.file.size / 1024))} KB</span>
                        <span>•</span>
                        <span className="text-[#94A3B8] truncate max-w-[240px]">SHA: {item.sha256}</span>
                      </div>
                    </div>
                  </div>

                  <div className="flex items-center space-x-3 shrink-0">
                    <select
                      aria-label={`Document type for ${item.file.name}`}
                      value={item.docType}
                      onChange={(e) => {
                        const newDocType = e.target.value;
                        setUploads((prev) =>
                          prev.map((u, i) => (i === idx ? { ...u, docType: newDocType } : u))
                        );
                      }}
                      className="bg-[#0F1A2C] border border-[#334B6E] text-[#CBD5E1] text-[11px] font-mono rounded px-2 py-1 outline-none"
                    >
                      <option value="PRIMARY_IDENTITY">PRIMARY IDENTITY (AUTO-CLASSIFY)</option>
                      <option value="SUPPORTING_DOCUMENT">SUPPORTING DOC (AUTO-CLASSIFY)</option>
                      <option value="AADHAAR">AADHAAR</option>
                      <option value="PAN">PAN CARD</option>
                      <option value="PASSPORT">PASSPORT</option>
                      <option value="DRIVING_LICENCE">DRIVING LICENCE</option>
                      <option value="ICAO_EF_SOD">ICAO EF.SOD (OPTIONAL CHIP OBJECT)</option>
                      <option value="LIVE_SELFIE">LIVE SELFIE</option>
                    </select>

                    <button
                      type="button"
                      aria-label={`Remove ${item.file.name}`}
                      title={`Remove ${item.file.name}`}
                      onClick={() => removeUpload(idx)}
                      className="text-[#94A3B8] hover:text-[#F8FAFC] p-1"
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
          <div
            data-testid="screening-stage-telemetry"
            className="p-6 rounded-xl bg-[#172438] border border-[#334B6E] shadow-lg space-y-3"
          >
            <div className="flex flex-wrap items-center justify-between gap-2 text-xs font-mono text-white">
              <span className="font-bold flex items-center space-x-2">
                <div className="w-3.5 h-3.5 border-2 border-[#3B82F6] border-t-transparent rounded-full animate-spin" />
                <span>EXECUTING EVIDENCE SCREENING PIPELINE</span>
              </span>
              <span className="text-[#06B6D4]">
                STAGE: {currentStageCode} • ELAPSED: {elapsedSec}s
              </span>
            </div>

            <div className="text-xs font-mono text-[#CBD5E1]">{currentStep}</div>
            <div className="text-[10px] font-mono text-[#94A3B8]">
              Live backend stage status (no estimated percentages shown; completion displays only after backend confirms).
            </div>
          </div>
        )}

        {!isProcessing && (
          <button
            onClick={executePipeline}
            disabled={uploads.length === 0}
            className="w-full py-4 rounded-xl bg-[#2563EB] hover:bg-[#1D4ED8] text-white font-mono font-black text-xs tracking-wider uppercase shadow-md transition disabled:opacity-50 flex items-center justify-center space-x-2"
          >
            <Play className="w-4 h-4 fill-black" />
            <span>EXECUTE EVIDENCE SCREENING PIPELINE</span>
          </button>
        )}

        {showBiometricConsent && (
          <div className="fixed inset-0 bg-[#0B1220]/90 backdrop-blur-sm flex items-center justify-center p-4 z-50">
            <div className="max-w-md w-full bg-[#172438] border border-[#334B6E] rounded-xl p-6 space-y-4 shadow-lg">
              <div className="flex items-center space-x-3 text-white">
                <Fingerprint className="w-6 h-6 text-white" />
                <h3 className="font-mono font-bold text-base text-white">BIOMETRIC CONSENT PROTOCOL</h3>
              </div>
              <p className="text-xs text-[#CBD5E1] leading-relaxed font-sans">
                Biometric facial captures are processed strictly for local 1:1 visual similarity heuristic comparison and uncalibrated spectral artifact checks, stored encrypted at rest, and never shared or used for external model training.
              </p>
              <div className="pt-2 flex justify-end space-x-3 text-xs font-mono">
                <button
                  onClick={() => setShowBiometricConsent(false)}
                  className="px-3 py-1.5 rounded bg-[#0F1A2C] text-[#94A3B8] hover:text-[#F8FAFC]"
                >
                  DECLINE
                </button>
                <button
                  onClick={() => {
                    setConsentGranted(true);
                    setShowBiometricConsent(false);
                    if (consentTrigger === "camera") {
                      void startCamera(true);
                    } else {
                      void runScreeningSubmission(true);
                    }
                  }}
                  className="px-4 py-1.5 rounded bg-[#2563EB] hover:bg-[#1D4ED8] text-white font-bold"
                >
                  I CONSENT &amp; PROCEED
                </button>
              </div>
            </div>
          </div>
        )}
      </div>
    </AppShell>
  );
}

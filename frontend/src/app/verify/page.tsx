"use client";

import React, { useEffect, useRef, useState } from "react";
import AppShell from "@/components/AppShell";
import { useFacilityWorld } from "@/components/world/FacilityWorldContext";
import { SpatialWorkspaceLayout } from "@/components/world/SpatialWorkspaceLayout";
import { apiRequest, getErrorMessage } from "@/lib/api";
import { VerifyHashResult } from "@/lib/types";
import { Upload, Search, CheckCircle2, HelpCircle, Info, Copy, Check, RefreshCw, X, AlertCircle } from "lucide-react";

const MAX_VERIFY_BYTES = 15 * 1024 * 1024;
const SHA256_HEX_RE = /^[0-9a-fA-F]{64}$/;

function formatFileSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export default function DocumentVerificationPage() {
  const [hashInput, setHashInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState<VerifyHashResult | null>(null);
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [errorMsg, setErrorMsg] = useState("");
  const [copiedField, setCopiedField] = useState<string | null>(null);
  const [dragging, setDragging] = useState(false);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const { setRoomSlice } = useFacilityWorld();

  useEffect(() => {
    setRoomSlice("verify", {
      status: loading
        ? "CHECKING"
        : errorMsg
        ? "ERROR"
        : result?.status === "EXACT_MATCH"
        ? "EXACT_MATCH"
        : result
        ? "NO_MATCH"
        : "IDLE",
      sha256: hashInput,
    });
  }, [setRoomSlice, loading, errorMsg, result, hashInput]);

  const copyValue = async (field: string, value: string) => {
    try {
      if (!navigator.clipboard?.writeText) throw new Error("Clipboard unavailable");
      await navigator.clipboard.writeText(value);
      setCopiedField(field);
      setTimeout(() => setCopiedField(null), 2000);
    } catch {
      setErrorMsg("Clipboard copy is unavailable in this browser context. Please select and copy manually.");
    }
  };

  const clearSelection = () => {
    setSelectedFile(null);
    setHashInput("");
    setResult(null);
    setErrorMsg("");
    if (fileInputRef.current) fileInputRef.current.value = "";
  };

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

  const handleFileChange = async (files: FileList | null) => {
    if (!files || files.length === 0) return;
    setErrorMsg("");
    const file = files[0];
    if (file.size <= 0) {
      setErrorMsg("Selected file is empty (0 bytes).");
      return;
    }
    if (file.size > MAX_VERIFY_BYTES) {
      setErrorMsg("Selected file exceeds the 15 MB client hashing limit.");
      return;
    }
    try {
      const hash = await computeSHA256(file);
      setSelectedFile(file);
      setHashInput(hash);
    } catch (err: unknown) {
      setSelectedFile(null);
      setErrorMsg(getErrorMessage(err, "Unable to compute SHA-256 fingerprint in this browser."));
    } finally {
      if (fileInputRef.current) fileInputRef.current.value = "";
    }
  };

  const executeVerification = async () => {
    const targetHash = hashInput.trim();
    if (!targetHash) {
      setErrorMsg("Please upload a file or enter a 64-character SHA-256 hash.");
      return;
    }

    setErrorMsg("");
    setLoading(true);
    setResult(null);

    try {
      const res = await apiRequest<VerifyHashResult>("/api/v1/blockchain/verify-hash", {
        method: "POST",
        body: JSON.stringify({ sha256_hash: targetHash }),
      });
      setResult(res);
    } catch (err: unknown) {
      setErrorMsg(getErrorMessage(err, "Verification failed."));
    } finally {
      setLoading(false);
    }
  };

  return (
    <AppShell>
      <SpatialWorkspaceLayout
        room="verify"
        hint="16 vertical SHA-256 nibble columns mirror your digest • Drag to orbit"
      >
        <div className="space-y-4">
        <div className="space-y-1">
          <div className="text-[10px] font-mono text-[#55D6C2] tracking-[0.16em] uppercase">
            Internal File-Hash Lookup
          </div>
          <h1 className="font-display text-lg font-bold text-[#F5F7FA] tracking-tight">
            Check File Fingerprint
          </h1>
          <p className="text-[11px] text-[#9AA9BA]">
            Match exact SHA-256 bytes against SENTINEL&apos;s internal integrity ledger.
          </p>
        </div>

        <div className="p-3.5 rounded-lg bg-[#0C1828] border border-[#1B2D45] flex items-start space-x-3 text-xs font-mono text-[#9AA9BA]">
          <Info className="w-4 h-4 text-[#9AA9BA] shrink-0 mt-0.5" />
          <span>
            A matching hash confirms prior ingestion of the same file bytes only. It does not establish document authenticity, issuer authenticity, or identity validity.
          </span>
        </div>

        <div className="rounded-lg bg-[#07111F]/85 border border-[#1B2D45] px-3 py-2 flex items-center justify-between text-[10px] font-mono">
          <span className="text-[#9AA9BA]">CHAMBER STATE</span>
          <span className="text-[#55D6C2] font-bold">
            {loading
              ? "SCANNING LEDGER"
              : errorMsg
              ? "ERROR"
              : result?.status === "EXACT_MATCH"
              ? "EXACT MATCH"
              : result
              ? "NO MATCH"
              : "STANDBY"}
          </span>
        </div>

        {errorMsg && (
          <div className="p-3.5 rounded-lg bg-[#F87171]/15 border border-[#F87171]/40 text-xs font-mono text-[#FCA5A5] flex items-center gap-2">
            <AlertCircle className="w-4 h-4 text-[#F87171] shrink-0" />
            <span>{errorMsg}</span>
          </div>
        )}

        <div className="grid grid-cols-1 gap-4">
          <div
            onClick={() => fileInputRef.current?.click()}
            onDragOver={(e) => {
              e.preventDefault();
              setDragging(true);
            }}
            onDragLeave={() => setDragging(false)}
            onDrop={(e) => {
              e.preventDefault();
              setDragging(false);
              void handleFileChange(e.dataTransfer.files);
            }}
            className={`p-8 border-2 border-dashed rounded-xl text-center cursor-pointer transition bg-card flex flex-col items-center justify-center space-y-3 ${
              dragging ? "border-[#D6B36A] bg-[#D6B36A]/10" : "border-border-subtle hover:border-[#D6B36A]/50"
            }`}
          >
            <input
              type="file"
              ref={fileInputRef}
              onChange={(e) => handleFileChange(e.target.files)}
              className="hidden"
            />
            <div className="w-12 h-12 rounded-full bg-[#07111F] border border-[#263B56] flex items-center justify-center text-[#D6B36A]">
              <Upload className="w-5 h-5" />
            </div>
            <div className="text-xs font-mono text-white font-bold">
              {selectedFile ? "FILE READY FOR LOOKUP" : "UPLOAD DOCUMENT TO CALCULATE HASH"}
            </div>
            {selectedFile ? (
              <div className="space-y-2.5 max-w-full">
                <p className="text-xs text-[#F5F7FA] font-mono truncate px-2" title={selectedFile.name}>
                  {selectedFile.name}
                </p>
                <p className="text-[11px] text-[#9AA9BA] font-mono">
                  {formatFileSize(selectedFile.size)} • Client-side Web Crypto SHA-256
                </p>
                <div className="flex items-center justify-center gap-2 pt-1">
                  <button
                    type="button"
                    onClick={(e) => {
                      e.stopPropagation();
                      fileInputRef.current?.click();
                    }}
                    className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-[#07111F] hover:bg-[#1B2D45] border border-[#263B56] text-[11px] font-mono text-[#F5F7FA] transition"
                  >
                    <RefreshCw className="w-3 h-3" />
                    <span>Replace</span>
                  </button>
                  <button
                    type="button"
                    onClick={(e) => {
                      e.stopPropagation();
                      clearSelection();
                    }}
                    className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-[#07111F] hover:bg-[#F87171]/15 border border-[#263B56] hover:border-[#F87171]/40 text-[11px] font-mono text-[#CBD5E1] hover:text-[#F87171] transition"
                  >
                    <X className="w-3 h-3" />
                    <span>Clear</span>
                  </button>
                </div>
              </div>
            ) : (
              <p className="text-[11px] text-[#9AA9BA] font-mono">
                Drop JPG, PNG, WEBP, or PDF (max 15 MB)
              </p>
            )}
          </div>

          <div className="p-6 bg-[#0C1828] border border-[#1B2D45] rounded-xl flex flex-col justify-between space-y-4">
            <div className="space-y-2">
              <div className="flex items-center justify-between gap-2">
                <label htmlFor="verify-sha256-input" className="block text-xs font-mono text-white font-bold uppercase">
                  OR INPUT 64-CHAR SHA-256 FINGERPRINT
                </label>
                {hashInput.trim().length > 0 && (
                  <button
                    type="button"
                    onClick={() => void copyValue("input", hashInput.trim())}
                    className="inline-flex items-center gap-1 text-[11px] font-mono text-[#CBD5E1] hover:text-[#D6B36A] transition"
                  >
                    {copiedField === "input" ? (
                      <>
                        <Check className="w-3.5 h-3.5 text-[#34D399]" />
                        <span className="text-[#34D399]">Copied</span>
                      </>
                    ) : (
                      <>
                        <Copy className="w-3.5 h-3.5" />
                        <span>Copy</span>
                      </>
                    )}
                  </button>
                )}
              </div>
              <textarea
                id="verify-sha256-input"
                rows={3}
                value={hashInput}
                onChange={(e) => setHashInput(e.target.value)}
                placeholder="e.g., e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
                className="w-full bg-inset border border-border-subtle focus:border-[#D6B36A] rounded-lg p-3 text-xs sm:text-[13px] text-text-primary placeholder:text-text-muted outline-none font-mono break-all"
              />
              {hashInput.trim().length > 0 && !SHA256_HEX_RE.test(hashInput.trim()) && (
                <p className="text-[11px] font-mono text-[#FBBF24]">
                  Expected 64 hexadecimal characters (currently {hashInput.trim().length}).
                </p>
              )}
            </div>

            <button
              onClick={executeVerification}
              disabled={loading}
              className="w-full py-3 rounded-lg bg-primary hover:bg-primary-hover text-[#040812] font-semibold text-sm transition flex items-center justify-center space-x-2 disabled:opacity-50"
            >
              {loading ? (
                <div className="w-4 h-4 border-2 border-[#040812] border-t-transparent rounded-full animate-spin" />
              ) : (
                <>
                  <Search className="w-4 h-4" />
                  <span>CHECK INTERNAL INTEGRITY LEDGER</span>
                </>
              )}
            </button>
          </div>
        </div>

        {result && (
          <div className="p-6 rounded-xl bg-[#0C1828] border border-[#1B2D45] space-y-4">
            <div className="text-xs font-mono text-[#9AA9BA] uppercase tracking-wider">INTERNAL LEDGER LOOKUP RESULT</div>

            {result.status === "EXACT_MATCH" && (
              <div className="p-4 rounded-lg bg-[#22C55E]/15 border border-[#22C55E]/40 text-white flex items-start space-x-3">
                <CheckCircle2 className="w-5 h-5 shrink-0 mt-0.5 text-[#34D399]" />
                <div className="font-mono text-xs space-y-1.5">
                  <div className="font-bold text-sm text-[#34D399]">
                    EXACT FILE HASH MATCH (PRIOR INGESTION FOUND)
                  </div>
                  <div className="text-[#E2E8F0] leading-relaxed">
                    This exact SHA-256 byte fingerprint was previously recorded in the internal integrity ledger.
                  </div>
                  <div className="text-[#FCD34D] leading-relaxed">
                    A matching hash confirms prior ingestion of the same file bytes only. It does not establish document authenticity, issuer authenticity, or identity validity.
                  </div>
                </div>
              </div>
            )}

            {result.status === "NO_PREVIOUS_RECORD" && (
              <div className="p-4 rounded-lg bg-[#FBBF24]/15 border border-[#FBBF24]/40 text-[#CBD5E1] flex items-start space-x-3">
                <HelpCircle className="w-5 h-5 shrink-0 mt-0.5 text-[#FBBF24]" />
                <div className="font-mono text-xs space-y-1">
                  <div className="font-bold text-sm text-[#FBBF24]">NO PRIOR INGESTION RECORD LOCATED</div>
                  <div className="text-[#E2E8F0] leading-relaxed">
                    No matching SHA-256 file fingerprint exists in the internal integrity ledger for these exact bytes.
                  </div>
                </div>
              </div>
            )}

            {result.record && (
              <div className="p-4 rounded-lg bg-[#07111F] border border-[#1B2D45] space-y-2 font-mono text-xs">
                <div className="text-white font-bold mb-2">INTERNAL INTEGRITY LEDGER RECORD:</div>
                <div className="flex flex-wrap justify-between gap-2">
                  <span className="text-[#9AA9BA]">CASE REFERENCE:</span>
                  <span className="text-white">{result.record.case_reference}</span>
                </div>
                <div className="flex flex-wrap justify-between gap-2">
                  <span className="text-[#9AA9BA]">LEDGER ENTRY INDEX:</span>
                  <span className="text-white">#{result.record.block_index ?? result.record.block_number ?? "N/A"}</span>
                </div>
                <div className="flex flex-wrap justify-between gap-2">
                  <span className="text-[#9AA9BA]">LEDGER STORE:</span>
                  <span className="text-[#CBD5E1]">{result.record.network}</span>
                </div>
                <div className="flex flex-wrap justify-between gap-2">
                  <span className="text-[#9AA9BA]">TIMESTAMP:</span>
                  <span className="text-white">{new Date(result.record.timestamp).toUTCString()}</span>
                </div>
                <div className="flex flex-wrap justify-between items-center gap-2 pt-1.5 border-t border-[#1B2D45]">
                  <span className="text-[#9AA9BA]">CHAIN ENTRY REFERENCE:</span>
                  <div className="flex items-center gap-2 min-w-0">
                    <span className="text-[#CBD5E1] truncate max-w-xs">{result.record.tx_hash || "N/A"}</span>
                    {result.record.tx_hash && (
                      <button
                        type="button"
                        aria-label="Copy chain entry reference"
                        onClick={() => void copyValue("tx", result.record?.tx_hash || "")}
                        className="text-[#9AA9BA] hover:text-[#D6B36A] transition shrink-0"
                      >
                        {copiedField === "tx" ? <Check className="w-3.5 h-3.5 text-[#34D399]" /> : <Copy className="w-3.5 h-3.5" />}
                      </button>
                    )}
                  </div>
                </div>
              </div>
            )}
          </div>
        )}
        </div>
      </SpatialWorkspaceLayout>
    </AppShell>
  );
}

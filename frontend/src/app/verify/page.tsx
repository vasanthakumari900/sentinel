"use client";

import React, { useRef, useState } from "react";
import AppShell from "@/components/AppShell";
import { apiRequest, getErrorMessage } from "@/lib/api";
import { VerifyHashResult } from "@/lib/types";
import { Upload, Search, CheckCircle2, HelpCircle, Info } from "lucide-react";

const MAX_VERIFY_BYTES = 15 * 1024 * 1024;

export default function DocumentVerificationPage() {
  const [hashInput, setHashInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState<VerifyHashResult | null>(null);
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [errorMsg, setErrorMsg] = useState("");
  const [dragging, setDragging] = useState(false);
  const fileInputRef = useRef<HTMLInputElement>(null);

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
      <div className="max-w-4xl mx-auto space-y-6">
        <div className="border-b border-[#24354F] pb-4">
          <div className="text-[11px] font-mono text-[#94A3B8] tracking-widest uppercase">
            INTERNAL FILE-HASH LOOKUP &amp; INGESTION CHECK
          </div>
          <h1 className="text-2xl font-black text-white tracking-wide">
            Check File Fingerprint in Internal Ledger
          </h1>
          <p className="text-xs text-[#94A3B8] mt-1">
            Check whether an exact file SHA-256 fingerprint exists in the system&apos;s internal integrity ledger from a previous screening intake.
          </p>
        </div>

        <div className="p-3.5 rounded-lg bg-[#172438] border border-[#24354F] flex items-start space-x-3 text-xs font-mono text-[#94A3B8]">
          <Info className="w-4 h-4 text-[#94A3B8] shrink-0 mt-0.5" />
          <span>
            A matching hash confirms prior ingestion of the same file bytes only. It does not establish document authenticity, issuer authenticity, or identity validity.
          </span>
        </div>

        {errorMsg && (
          <div className="p-3 rounded-lg bg-[#0F1A2C] border border-[#334B6E] text-xs font-mono text-white">
            {errorMsg}
          </div>
        )}

        <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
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
              dragging ? "border-[#3B82F6] bg-[#2563EB]/10" : "border-border-subtle hover:border-border-strong"
            }`}
          >
            <input
              type="file"
              ref={fileInputRef}
              onChange={(e) => handleFileChange(e.target.files)}
              className="hidden"
            />
            <div className="w-12 h-12 rounded-full bg-[#0F1A2C] border border-[#334B6E] flex items-center justify-center text-white">
              <Upload className="w-5 h-5" />
            </div>
            <div className="text-xs font-mono text-white font-bold">UPLOAD DOCUMENT TO CALCULATE HASH</div>
            <p className="text-[11px] text-[#94A3B8] font-mono">
              {selectedFile ? selectedFile.name : "JPG, PNG, WEBP, or PDF"}
            </p>
          </div>

          <div className="p-6 bg-[#172438] border border-[#24354F] rounded-xl flex flex-col justify-between space-y-4">
            <div>
              <label htmlFor="verify-sha256-input" className="block text-xs font-mono text-white font-bold uppercase mb-2">
                OR INPUT 64-CHAR SHA-256 FINGERPRINT
              </label>
              <textarea
                id="verify-sha256-input"
                rows={3}
                value={hashInput}
                onChange={(e) => setHashInput(e.target.value)}
                placeholder="e.g., e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
                className="w-full bg-inset border border-border-subtle focus:border-[#3B82F6] rounded-lg p-3 text-xs sm:text-[13px] text-text-primary placeholder:text-text-muted outline-none font-mono"
              />
            </div>

            <button
              onClick={executeVerification}
              disabled={loading}
              className="w-full py-3 rounded-lg bg-primary hover:bg-primary-hover text-white font-semibold text-sm transition flex items-center justify-center space-x-2 disabled:opacity-50"
            >
              {loading ? (
                <div className="w-4 h-4 border-2 border-white border-t-transparent rounded-full animate-spin" />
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
          <div className="p-6 rounded-xl bg-[#172438] border border-[#24354F] space-y-4">
            <div className="text-xs font-mono text-[#94A3B8] uppercase tracking-wider">INTERNAL LEDGER LOOKUP RESULT</div>

            {result.status === "EXACT_MATCH" && (
              <div className="p-4 rounded-lg bg-[#0F1A2C] border border-[#334B6E] text-white flex items-start space-x-3">
                <CheckCircle2 className="w-5 h-5 shrink-0 mt-0.5 text-white" />
                <div className="font-mono text-xs space-y-1.5">
                  <div className="font-bold text-sm text-white">
                    EXACT FILE HASH MATCH (PRIOR INGESTION FOUND)
                  </div>
                  <div className="text-[#CBD5E1] leading-relaxed">
                    This exact SHA-256 byte fingerprint was previously recorded in the internal integrity ledger.
                  </div>
                  <div className="text-[#FCD34D]/90 leading-relaxed">
                    A matching hash confirms prior ingestion of the same file bytes only. It does not establish document authenticity, issuer authenticity, or identity validity.
                  </div>
                </div>
              </div>
            )}

            {result.status === "NO_PREVIOUS_RECORD" && (
              <div className="p-4 rounded-lg bg-[#0F1A2C]/60 border border-[#24354F] text-[#CBD5E1] flex items-start space-x-3">
                <HelpCircle className="w-5 h-5 shrink-0 mt-0.5 text-[#94A3B8]" />
                <div className="font-mono text-xs space-y-1">
                  <div className="font-bold text-sm text-white">NO PRIOR INGESTION RECORD LOCATED</div>
                  <div className="text-[#94A3B8] leading-relaxed">
                    No matching SHA-256 file fingerprint exists in the internal integrity ledger for these exact bytes.
                  </div>
                </div>
              </div>
            )}

            {result.record && (
              <div className="p-4 rounded-lg bg-[#0F1A2C] border border-[#24354F] space-y-2 font-mono text-xs">
                <div className="text-white font-bold mb-2">INTERNAL INTEGRITY LEDGER RECORD:</div>
                <div className="flex justify-between">
                  <span className="text-[#94A3B8]">CASE REFERENCE:</span>
                  <span className="text-white">{result.record.case_reference}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-[#94A3B8]">LEDGER ENTRY INDEX:</span>
                  <span className="text-white">#{result.record.block_index ?? result.record.block_number ?? "N/A"}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-[#94A3B8]">LEDGER STORE:</span>
                  <span className="text-[#CBD5E1]">{result.record.network}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-[#94A3B8]">TIMESTAMP:</span>
                  <span className="text-white">{new Date(result.record.timestamp).toUTCString()}</span>
                </div>
                <div className="flex justify-between items-center pt-1 border-t border-[#24354F]">
                  <span className="text-[#94A3B8]">CHAIN ENTRY REFERENCE:</span>
                  <span className="text-[#CBD5E1] truncate max-w-xs">{result.record.tx_hash || "N/A"}</span>
                </div>
              </div>
            )}
          </div>
        )}
      </div>
    </AppShell>
  );
}

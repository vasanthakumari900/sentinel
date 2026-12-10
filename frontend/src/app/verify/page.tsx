"use client";

import React, { useRef, useState } from "react";
import AppShell from "@/components/AppShell";
import { apiRequest, getErrorMessage } from "@/lib/api";
import { VerifyHashResult } from "@/lib/types";
import { Upload, Search, CheckCircle2, HelpCircle } from "lucide-react";

export default function DocumentVerificationPage() {
  const [hashInput, setHashInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState<VerifyHashResult | null>(null);
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [errorMsg, setErrorMsg] = useState("");
  const fileInputRef = useRef<HTMLInputElement>(null);

  const computeSHA256 = async (file: File): Promise<string> => {
    const buffer = await file.arrayBuffer();
    const hashBuffer = await crypto.subtle.digest("SHA-256", buffer);
    const hashArray = Array.from(new Uint8Array(hashBuffer));
    return hashArray.map((b) => b.toString(16).padStart(2, "0")).join("");
  };

  const handleFileChange = async (files: FileList | null) => {
    if (!files || files.length === 0) return;
    setErrorMsg("");
    const file = files[0];
    setSelectedFile(file);
    const hash = await computeSHA256(file);
    setHashInput(hash);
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
        <div className="border-b border-zinc-800 pb-4">
          <div className="text-[11px] font-mono text-zinc-400 tracking-widest uppercase">
            CRYPTOGRAPHIC AUDIT & INTEGRITY CHECK
          </div>
          <h1 className="text-2xl font-black text-white tracking-wide">
            Verify Previously Screened Document
          </h1>
          <p className="text-xs text-zinc-400 mt-1">
            Validate whether a document is genuine and unaltered against the cryptographic blockchain ledger.
          </p>
        </div>

        {errorMsg && (
          <div className="p-3 rounded-lg bg-zinc-900 border border-zinc-700 text-xs font-mono text-white">
            {errorMsg}
          </div>
        )}

        <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
          <div
            onClick={() => fileInputRef.current?.click()}
            className="p-8 border-2 border-dashed border-zinc-800 hover:border-zinc-500 rounded-xl text-center cursor-pointer transition bg-zinc-950 flex flex-col items-center justify-center space-y-3"
          >
            <input
              type="file"
              ref={fileInputRef}
              onChange={(e) => handleFileChange(e.target.files)}
              className="hidden"
            />
            <div className="w-12 h-12 rounded-full bg-zinc-900 border border-zinc-700 flex items-center justify-center text-white">
              <Upload className="w-5 h-5" />
            </div>
            <div className="text-xs font-mono text-white font-bold">UPLOAD DOCUMENT TO CALCULATE HASH</div>
            <p className="text-[11px] text-zinc-500 font-mono">
              {selectedFile ? selectedFile.name : "JPG, PNG, WEBP, or PDF"}
            </p>
          </div>

          <div className="p-6 bg-zinc-950 border border-zinc-800 rounded-xl flex flex-col justify-between space-y-4">
            <div>
              <label className="block text-xs font-mono text-white font-bold uppercase mb-2">
                OR INPUT 64-CHAR SHA-256 FINGERPRINT
              </label>
              <textarea
                rows={3}
                value={hashInput}
                onChange={(e) => setHashInput(e.target.value)}
                placeholder="e.g., e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
                className="w-full bg-black border border-zinc-800 focus:border-zinc-500 rounded-lg p-3 text-xs text-white placeholder-zinc-600 outline-none font-mono"
              />
            </div>

            <button
              onClick={executeVerification}
              disabled={loading}
              className="w-full py-3 rounded-lg bg-white hover:bg-zinc-200 text-black font-mono font-bold text-xs tracking-wider uppercase transition flex items-center justify-center space-x-2"
            >
              {loading ? (
                <div className="w-4 h-4 border-2 border-black border-t-transparent rounded-full animate-spin" />
              ) : (
                <>
                  <Search className="w-4 h-4" />
                  <span>QUERY BLOCKCHAIN LEDGER</span>
                </>
              )}
            </button>
          </div>
        </div>

        {result && (
          <div className="p-6 rounded-xl bg-zinc-950 border border-zinc-800 space-y-4">
            <div className="text-xs font-mono text-zinc-400 uppercase tracking-wider">VERIFICATION OUTCOME</div>

            {result.status === "EXACT_MATCH" && (
              <div className="p-4 rounded-lg bg-zinc-900 border border-zinc-700 text-white flex items-start space-x-3">
                <CheckCircle2 className="w-5 h-5 shrink-0 mt-0.5 text-white" />
                <div className="font-mono text-xs space-y-1">
                  <div className="font-bold text-sm text-white">EXACT CRYPTOGRAPHIC MATCH</div>
                  <div className="text-zinc-300">{result.message}</div>
                </div>
              </div>
            )}

            {result.status === "NO_PREVIOUS_RECORD" && (
              <div className="p-4 rounded-lg bg-zinc-900/60 border border-zinc-800 text-zinc-300 flex items-start space-x-3">
                <HelpCircle className="w-5 h-5 shrink-0 mt-0.5 text-zinc-400" />
                <div className="font-mono text-xs space-y-1">
                  <div className="font-bold text-sm text-white">NO PREVIOUS RECORD LOCATED</div>
                  <div className="text-zinc-400 leading-relaxed">{result.message}</div>
                </div>
              </div>
            )}

            {result.record && (
              <div className="p-4 rounded-lg bg-black border border-zinc-800 space-y-2 font-mono text-xs">
                <div className="text-white font-bold mb-2">IMMUTABLE LEDGER RECORD:</div>
                <div className="flex justify-between">
                  <span className="text-zinc-500">CASE REFERENCE:</span>
                  <span className="text-white">{result.record.case_reference}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-zinc-500">BLOCK NUMBER:</span>
                  <span className="text-white">#{result.record.block_index ?? result.record.block_number}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-zinc-500">NETWORK:</span>
                  <span className="text-zinc-300">{result.record.network}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-zinc-500">TIMESTAMP:</span>
                  <span className="text-white">{new Date(result.record.timestamp).toUTCString()}</span>
                </div>
                <div className="flex justify-between items-center pt-1 border-t border-zinc-800">
                  <span className="text-zinc-500">TRANSACTION HASH:</span>
                  <span className="text-zinc-300 truncate max-w-xs">{result.record.tx_hash}</span>
                </div>
              </div>
            )}
          </div>
        )}
      </div>
    </AppShell>
  );
}

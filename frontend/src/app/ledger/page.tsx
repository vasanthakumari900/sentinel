"use client";

import React, { useEffect, useState } from "react";
import AppShell from "@/components/AppShell";
import { apiRequest, getErrorMessage } from "@/lib/api";
import { formatLocalDateTime } from "@/lib/clientHelpers";
import { useAuth } from "@/lib/auth-context";
import { ChainVerifyResult, LedgerRecordItem, LedgerStatusInfo } from "@/lib/types";
import { Search, ShieldCheck, Copy, Check, Info, AlertCircle } from "lucide-react";

export default function IntegrityLedgerPage() {
  const [records, setRecords] = useState<LedgerRecordItem[]>([]);
  const [status, setStatus] = useState<LedgerStatusInfo | null>(null);
  const [chainResult, setChainResult] = useState<ChainVerifyResult | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [copyError, setCopyError] = useState("");
  const [search, setSearch] = useState("");
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const { isInvestigator } = useAuth();

  useEffect(() => {
    async function loadLedger() {
      try {
        const [recordsData, statusData] = await Promise.all([
          apiRequest<LedgerRecordItem[]>("/api/v1/blockchain/records?limit=100"),
          apiRequest<LedgerStatusInfo>("/api/v1/blockchain/status"),
        ]);
        setRecords(recordsData);
        setStatus(statusData);
        setLoadError("");
      } catch (e: unknown) {
        setLoadError(getErrorMessage(e, "Failed to load internal integrity ledger."));
      } finally {
        setLoading(false);
      }
    }
    loadLedger();
  }, []);

  const verifyLedgerChain = async () => {
    try {
      const res = await apiRequest<ChainVerifyResult>("/api/v1/blockchain/verify-chain");
      setChainResult(res);
    } catch (e: unknown) {
      setChainResult({ valid: false, message: getErrorMessage(e, "Chain verification failed.") });
    }
  };

  const copyText = async (id: string, text: string) => {
    setCopyError("");
    try {
      if (!navigator.clipboard?.writeText) {
        throw new Error("Clipboard unavailable");
      }
      await navigator.clipboard.writeText(text);
      setCopiedId(id);
      setTimeout(() => setCopiedId(null), 2000);
    } catch {
      setCopyError("Clipboard copy failed in this browser context. Select and copy the hash manually.");
    }
  };

  const filtered = records.filter(
    (r) =>
      r.document_hash.toLowerCase().includes(search.toLowerCase()) ||
      r.case_reference.toLowerCase().includes(search.toLowerCase())
  );

  return (
    <AppShell>
      <div className="max-w-7xl mx-auto space-y-6">
        <div className="border-b border-[#24354F] pb-4 flex flex-wrap items-center justify-between gap-4">
          <div>
            <div className="text-[11px] font-mono text-[#94A3B8] tracking-widest uppercase">
              INTERNAL HASH-CHAINED INTEGRITY TRAIL
            </div>
            <h1 className="text-2xl font-black text-white tracking-wide">Internal Integrity Ledger</h1>
          </div>
          {isInvestigator && (
            <button
              onClick={verifyLedgerChain}
              className="px-4 py-2 rounded-lg bg-[#3B82F6] text-white font-mono font-bold text-xs uppercase flex items-center space-x-2 hover:bg-[#2563EB] transition"
            >
              <ShieldCheck className="w-4 h-4" />
              <span>AUDIT INTERNAL HASH CHAIN</span>
            </button>
          )}
        </div>

        {loadError && (
          <div className="p-3 rounded-lg bg-[#EF4444]/15 border border-[#EF4444]/40 text-xs font-mono text-red-200 flex items-center space-x-2">
            <AlertCircle className="w-4 h-4 shrink-0" />
            <span>API ERROR: {loadError}</span>
          </div>
        )}

        {copyError && (
          <div className="p-3 rounded-lg bg-[#0F1A2C] border border-[#334B6E] text-xs font-mono text-[#FCD34D]">
            {copyError}
          </div>
        )}

        <div className="p-4 rounded-xl bg-[#172438] border border-[#24354F] flex flex-wrap items-center justify-between gap-4 font-mono text-xs">
          <div className="flex items-center space-x-3">
            <div className="w-2.5 h-2.5 rounded-full bg-[#10B981]" />
            <div>
              <span className="text-[#94A3B8]">LEDGER MODE:</span>{" "}
              <span className="text-white font-bold">{status?.ledger_type || "UNAVAILABLE"}</span>
            </div>
          </div>
          <div className="text-[#94A3B8] text-[11px]">
            MECHANISM:{" "}
            <span className="text-white font-bold">
              {status?.cryptographic_algorithm || "Internal SHA-256 / HMAC-SHA256 hash chain"}
            </span>
          </div>
          <div className="text-[#94A3B8] text-[11px]">
            EXTERNAL ANCHORING:{" "}
            <span className="text-white font-bold">
              {status === null
                ? "UNKNOWN"
                : status.external_anchoring_implemented === false
                ? "NOT IMPLEMENTED (NOT ANCHORED)"
                : status.rpc_configured
                ? `RPC CONFIGURED (${status.external_anchoring_status || "UNVERIFIED"})`
                : "NONE (INTERNAL DB ONLY)"}
            </span>
          </div>
        </div>

        <div className="p-3.5 rounded-lg bg-[#172438] border border-[#24354F] flex items-start space-x-3 text-xs font-mono text-[#94A3B8]">
          <Info className="w-4 h-4 text-[#94A3B8] shrink-0 mt-0.5" />
          <div className="space-y-1 leading-relaxed">
            {status && status.external_anchoring_implemented === false ? (
              <p>
                {status.notes ||
                  "External blockchain anchoring is NOT IMPLEMENTED. Entries are stored only in the internal sequential SHA-256 / HMAC-SHA256 database hash chain and are NOT ANCHORED externally."}
              </p>
            ) : status && !status.rpc_configured ? (
              <p>
                This ledger is an <span className="text-[#E2E8F0] font-semibold">internal sequential SHA-256 / HMAC-SHA256 hash-chain integrity mechanism</span> stored within the application database. Entries are not independently anchored to any external blockchain network and record prior file byte ingestion only rather than document authenticity.
              </p>
            ) : status && status.rpc_configured ? (
              <p>
                Backend reports <span className="text-[#E2E8F0] font-semibold">rpc_configured: true</span>.{status.notes ? ` API note: ${status.notes}` : ""} RPC configuration alone does not confirm independent on-chain anchoring for stored records.
              </p>
            ) : (
              <p>
                Ledger runtime metadata is currently unavailable. Do not assume independent external blockchain anchoring or document authenticity from hash-chain entries.
              </p>
            )}
          </div>
        </div>

        {chainResult && (
          <div className="p-3 rounded-lg bg-[#0F1A2C] border border-[#334B6E] text-xs font-mono text-white">
            {chainResult.valid ? "INTERNAL CHAIN CHECK PASSED: " : "INTERNAL CHAIN INTEGRITY WARNING: "}
            {chainResult.message}
          </div>
        )}

        <div className="flex items-center space-x-2 bg-[#172438] border border-[#24354F] rounded-xl px-4 py-3 text-xs font-mono">
          <Search className="w-4 h-4 text-[#94A3B8]" />
          <input
            type="text"
            aria-label="Search ledger by Document SHA-256 or Case ID"
            placeholder="Search by Document SHA-256 or Case ID..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            className="bg-transparent text-white outline-none w-full placeholder-[#64748B]"
          />
        </div>

        <div className="p-6 rounded-xl bg-[#172438] border border-[#24354F]">
          {loading ? (
            <div className="py-12 text-center text-xs font-mono text-[#94A3B8]">
              LOADING INTERNAL INTEGRITY LEDGER...
            </div>
          ) : loadError ? (
            <div className="py-12 text-center text-xs font-mono text-[#94A3B8]">
              Integrity ledger records unavailable due to API error above.
            </div>
          ) : filtered.length > 0 ? (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs font-mono">
                <thead>
                  <tr className="border-b border-[#24354F] text-[#94A3B8]">
                    <th className="pb-3 pr-3">ENTRY</th>
                    <th className="pb-3 pr-3">CASE ID</th>
                    <th className="pb-3 pr-3">DOCUMENT SHA-256 HASH</th>
                    <th className="pb-3 pr-3">STORE</th>
                    <th className="pb-3 pr-3">CHAIN / TX REFERENCE</th>
                    <th className="pb-3 pr-3">TIMESTAMP</th>
                    <th className="pb-3 text-right">INTEGRITY</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#24354F]/80">
                  {filtered.map((rec) => (
                    <tr key={rec.id} className="hover:bg-[#1E2F4A]/60 transition">
                      <td className="py-3 pr-3 text-white font-bold">
                        #{rec.block_index ?? rec.block_number ?? "N/A"}
                      </td>
                      <td className="py-3 pr-3 text-[#E2E8F0]">{rec.case_reference}</td>
                      <td className="py-3 pr-3">
                        <div className="flex items-center space-x-2">
                          <span className="text-[#CBD5E1] truncate max-w-[180px]" title={rec.document_hash}>
                            {rec.document_hash}
                          </span>
                          <button
                            type="button"
                            aria-label="Copy document SHA-256 hash"
                            title="Copy document SHA-256 hash"
                            onClick={() => copyText(rec.id, rec.document_hash)}
                            className="text-[#94A3B8] hover:text-[#F8FAFC]"
                          >
                            {copiedId === rec.id ? <Check className="w-3.5 h-3.5 text-white" /> : <Copy className="w-3.5 h-3.5" />}
                          </button>
                        </div>
                      </td>
                      <td className="py-3 pr-3 text-[#94A3B8] text-[11px]">{rec.network}</td>
                      <td className="py-3 pr-3 text-[#94A3B8] truncate max-w-[160px]" title={rec.tx_hash || undefined}>
                        {rec.tx_hash || "N/A"}
                      </td>
                      <td className="py-3 pr-3 text-[#94A3B8]">{formatLocalDateTime(rec.timestamp)}</td>
                      <td className="py-3 text-right">
                        <span className="px-2 py-0.5 rounded text-[10px] font-mono font-bold bg-[#0F1A2C] text-white border border-[#334B6E]">
                          {rec.integrity_status}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <div className="py-12 text-center text-xs font-mono text-[#94A3B8]">
              No internal integrity ledger records recorded yet. Complete a screening case to log file SHA-256 fingerprints.
            </div>
          )}
        </div>
      </div>
    </AppShell>
  );
}

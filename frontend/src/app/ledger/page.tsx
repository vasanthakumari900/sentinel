"use client";

import React, { useEffect, useState } from "react";
import AppShell from "@/components/AppShell";
import { apiRequest, getErrorMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import { ChainVerifyResult, LedgerRecordItem, LedgerStatusInfo } from "@/lib/types";
import { Search, ShieldCheck, Copy, Check, Info } from "lucide-react";

export default function IntegrityLedgerPage() {
  const [records, setRecords] = useState<LedgerRecordItem[]>([]);
  const [status, setStatus] = useState<LedgerStatusInfo | null>(null);
  const [chainResult, setChainResult] = useState<ChainVerifyResult | null>(null);
  const [loading, setLoading] = useState(true);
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
      } catch (e) {
        console.error("Failed to load integrity ledger", e);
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

  const copyText = (id: string, text: string) => {
    navigator.clipboard.writeText(text);
    setCopiedId(id);
    setTimeout(() => setCopiedId(null), 2000);
  };

  const filtered = records.filter(
    (r) =>
      r.document_hash.toLowerCase().includes(search.toLowerCase()) ||
      r.case_reference.toLowerCase().includes(search.toLowerCase())
  );

  return (
    <AppShell>
      <div className="max-w-7xl mx-auto space-y-6">
        <div className="border-b border-zinc-800 pb-4 flex flex-wrap items-center justify-between gap-4">
          <div>
            <div className="text-[11px] font-mono text-zinc-400 tracking-widest uppercase">
              INTERNAL HASH-CHAINED INTEGRITY TRAIL
            </div>
            <h1 className="text-2xl font-black text-white tracking-wide">Internal Integrity Ledger</h1>
          </div>
          {isInvestigator && (
            <button
              onClick={verifyLedgerChain}
              className="px-4 py-2 rounded-lg bg-white text-black font-mono font-bold text-xs uppercase flex items-center space-x-2 hover:bg-zinc-200 transition"
            >
              <ShieldCheck className="w-4 h-4" />
              <span>AUDIT INTERNAL HASH CHAIN</span>
            </button>
          )}
        </div>

        <div className="p-4 rounded-xl bg-zinc-950 border border-zinc-800 flex flex-wrap items-center justify-between gap-4 font-mono text-xs">
          <div className="flex items-center space-x-3">
            <div className="w-2.5 h-2.5 rounded-full bg-white animate-pulse" />
            <div>
              <span className="text-zinc-400">LEDGER MODE:</span>{" "}
              <span className="text-white font-bold">{status?.ledger_type || "UNAVAILABLE"}</span>
            </div>
          </div>
          <div className="text-zinc-400 text-[11px]">
            MECHANISM:{" "}
            <span className="text-white font-bold">
              {status?.cryptographic_algorithm || "Internal SHA-256 / HMAC-SHA256 hash chain"}
            </span>
          </div>
          <div className="text-zinc-400 text-[11px]">
            EXTERNAL ANCHORING:{" "}
            <span className="text-white font-bold">
              {status === null
                ? "UNKNOWN"
                : status.rpc_configured
                ? `RPC CONFIGURED (${status.ledger_type})`
                : "NONE (INTERNAL DB ONLY)"}
            </span>
          </div>
        </div>

        <div className="p-3.5 rounded-lg bg-zinc-950 border border-zinc-800 flex items-start space-x-3 text-xs font-mono text-zinc-400">
          <Info className="w-4 h-4 text-zinc-400 shrink-0 mt-0.5" />
          <div className="space-y-1 leading-relaxed">
            {status && !status.rpc_configured ? (
              <p>
                This ledger is an <span className="text-zinc-200 font-semibold">internal sequential SHA-256 / HMAC-SHA256 hash-chain integrity mechanism</span> stored within the application database (`rpc_configured: false`). Entries are not independently anchored to any external blockchain network, do not provide external immutability, and record prior file byte ingestion only rather than document authenticity.
              </p>
            ) : status && status.rpc_configured ? (
              <p>
                Backend reports <span className="text-zinc-200 font-semibold">rpc_configured: true</span> (`{status.ledger_type}`).{status.notes ? ` API note: ${status.notes}` : ""} RPC configuration alone does not confirm independent on-chain anchoring for stored records; verify each entry&apos;s Store field below.
              </p>
            ) : (
              <p>
                Ledger runtime metadata is currently unavailable. Do not assume independent external blockchain anchoring or document authenticity from hash-chain entries.
              </p>
            )}
          </div>
        </div>

        {chainResult && (
          <div className="p-3 rounded-lg bg-zinc-900 border border-zinc-700 text-xs font-mono text-white">
            {chainResult.valid ? "INTERNAL CHAIN CHECK PASSED: " : "INTERNAL CHAIN INTEGRITY WARNING: "}
            {chainResult.message}
          </div>
        )}

        <div className="flex items-center space-x-2 bg-zinc-950 border border-zinc-800 rounded-xl px-4 py-3 text-xs font-mono">
          <Search className="w-4 h-4 text-zinc-500" />
          <input
            type="text"
            placeholder="Search by Document SHA-256 or Case ID..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            className="bg-transparent text-white outline-none w-full placeholder-zinc-600"
          />
        </div>

        <div className="p-6 rounded-xl bg-zinc-950 border border-zinc-800">
          {loading ? (
            <div className="py-12 text-center text-xs font-mono text-zinc-400">
              LOADING INTERNAL INTEGRITY LEDGER...
            </div>
          ) : filtered.length > 0 ? (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs font-mono">
                <thead>
                  <tr className="border-b border-zinc-800 text-zinc-400">
                    <th className="pb-3 pr-3">ENTRY</th>
                    <th className="pb-3 pr-3">CASE ID</th>
                    <th className="pb-3 pr-3">DOCUMENT SHA-256 HASH</th>
                    <th className="pb-3 pr-3">STORE</th>
                    <th className="pb-3 pr-3">CHAIN / TX REFERENCE</th>
                    <th className="pb-3 pr-3">TIMESTAMP</th>
                    <th className="pb-3 text-right">INTEGRITY</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-zinc-800/80">
                  {filtered.map((rec) => (
                    <tr key={rec.id} className="hover:bg-zinc-900/60 transition">
                      <td className="py-3 pr-3 text-white font-bold">
                        #{rec.block_index ?? rec.block_number ?? "N/A"}
                      </td>
                      <td className="py-3 pr-3 text-zinc-200">{rec.case_reference}</td>
                      <td className="py-3 pr-3">
                        <div className="flex items-center space-x-2">
                          <span className="text-zinc-300 truncate max-w-[180px]" title={rec.document_hash}>
                            {rec.document_hash}
                          </span>
                          <button
                            onClick={() => copyText(rec.id, rec.document_hash)}
                            className="text-zinc-500 hover:text-white"
                          >
                            {copiedId === rec.id ? <Check className="w-3.5 h-3.5 text-white" /> : <Copy className="w-3.5 h-3.5" />}
                          </button>
                        </div>
                      </td>
                      <td className="py-3 pr-3 text-zinc-400 text-[11px]">{rec.network}</td>
                      <td className="py-3 pr-3 text-zinc-400 truncate max-w-[160px]" title={rec.tx_hash || undefined}>
                        {rec.tx_hash || "N/A"}
                      </td>
                      <td className="py-3 pr-3 text-zinc-400">{new Date(rec.timestamp).toLocaleString()}</td>
                      <td className="py-3 text-right">
                        <span className="px-2 py-0.5 rounded text-[10px] font-mono font-bold bg-zinc-900 text-white border border-zinc-700">
                          {rec.integrity_status}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <div className="py-12 text-center text-xs font-mono text-zinc-500">
              No internal integrity ledger records recorded yet. Complete a screening case to log file SHA-256 fingerprints.
            </div>
          )}
        </div>
      </div>
    </AppShell>
  );
}

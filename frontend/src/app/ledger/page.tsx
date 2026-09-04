"use client";

import React, { useState, useEffect } from "react";
import AppShell from "@/components/AppShell";
import { apiRequest } from "@/lib/api";
import {
  Blocks,
  Search,
  ShieldCheck,
  CheckCircle2,
  ExternalLink,
  Copy,
  Check
} from "lucide-react";

export default function BlockchainLedgerPage() {
  const [records, setRecords] = useState<any[]>([]);
  const [status, setStatus] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState("");
  const [copiedId, setCopiedId] = useState<string | null>(null);

  useEffect(() => {
    async function loadLedger() {
      try {
        const [recordsData, statusData]: [any, any] = await Promise.all([
          apiRequest("/api/v1/blockchain/records?limit=100"),
          apiRequest("/api/v1/blockchain/status"),
        ]);
        setRecords(recordsData);
        setStatus(statusData);
      } catch (e) {
        console.error("Failed to load blockchain ledger", e);
      } finally {
        setLoading(false);
      }
    }
    loadLedger();
  }, []);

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
        {/* Header */}
        <div className="border-b border-zinc-800 pb-4">
          <div className="text-[11px] font-mono text-zinc-400 tracking-widest uppercase">
            IMMUTABLE CRYPTOGRAPHIC AUDIT TRAIL
          </div>
          <h1 className="text-2xl font-black text-white tracking-wide">
            Blockchain Integrity Ledger
          </h1>
        </div>

        {/* Ledger Network Status Banner */}
        <div className="p-4 rounded-xl bg-zinc-950 border border-zinc-800 flex flex-wrap items-center justify-between gap-4 font-mono text-xs">
          <div className="flex items-center space-x-3">
            <div className="w-2.5 h-2.5 rounded-full bg-white animate-pulse" />
            <div>
              <span className="text-zinc-400">LEDGER ENGINE:</span>{" "}
              <span className="text-white font-bold">{status?.ledger_type || "CRYPTOGRAPHIC LEDGER"}</span>
            </div>
          </div>
          <div className="text-zinc-400 text-[11px]">
            ALGORITHM: <span className="text-white font-bold">{status?.cryptographic_algorithm || "SHA-256 Merkle"}</span>
          </div>
        </div>

        {/* Search */}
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

        {/* Ledger Records Table */}
        <div className="p-6 rounded-xl bg-zinc-950 border border-zinc-800">
          {loading ? (
            <div className="py-12 text-center text-xs font-mono text-zinc-400">
              SYNCHRONIZING WITH CRYPTOGRAPHIC LEDGER...
            </div>
          ) : filtered.length > 0 ? (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs font-mono">
                <thead>
                  <tr className="border-b border-zinc-800 text-zinc-400">
                    <th className="pb-3">BLOCK</th>
                    <th className="pb-3">CASE ID</th>
                    <th className="pb-3">DOCUMENT SHA-256 HASH</th>
                    <th className="pb-3">TRANSACTION HASH</th>
                    <th className="pb-3">TIMESTAMP</th>
                    <th className="pb-3 text-right">INTEGRITY</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-zinc-800/80">
                  {filtered.map((rec) => (
                    <tr key={rec.id} className="hover:bg-zinc-900/60 transition">
                      <td className="py-3 text-white font-bold">#{rec.block_number}</td>
                      <td className="py-3 text-zinc-200">{rec.case_reference}</td>
                      <td className="py-3">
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
                      <td className="py-3 text-zinc-400 truncate max-w-[160px]" title={rec.tx_hash}>
                        {rec.tx_hash}
                      </td>
                      <td className="py-3 text-zinc-400">{new Date(rec.timestamp).toLocaleString()}</td>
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
              No blockchain ledger records recorded yet. Complete a screening case to register fingerprints.
            </div>
          )}
        </div>
      </div>
    </AppShell>
  );
}

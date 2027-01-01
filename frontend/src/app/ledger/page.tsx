"use client";

import React, { useEffect, useMemo, useState } from "react";
import AppShell from "@/components/AppShell";
import { useFacilityWorld } from "@/components/world/FacilityWorldContext";
import { SpatialWorkspaceLayout } from "@/components/world/SpatialWorkspaceLayout";
import { apiRequest, getErrorMessage } from "@/lib/api";
import { formatLocalDateTime } from "@/lib/clientHelpers";
import { useAuth } from "@/lib/auth-context";
import { ChainVerifyResult, LedgerRecordItem, LedgerStatusInfo } from "@/lib/types";
import { Search, ShieldCheck, Copy, Check, Info, AlertCircle, X, ChevronLeft, ChevronRight } from "lucide-react";
import { TableSkeleton } from "@/components/ui/Skeleton";

export default function IntegrityLedgerPage() {
  const [records, setRecords] = useState<LedgerRecordItem[]>([]);
  const [status, setStatus] = useState<LedgerStatusInfo | null>(null);
  const [chainResult, setChainResult] = useState<ChainVerifyResult | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [copyError, setCopyError] = useState("");
  const [search, setSearch] = useState("");
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [selectedChainIndex, setSelectedChainIndex] = useState(0);
  const { isInvestigator } = useAuth();
  const { setRoomSlice, registerSelectHandler } = useFacilityWorld();

  useEffect(() => {
    const controller = new AbortController();
    async function loadLedger() {
      try {
        const [recordsData, statusData] = await Promise.all([
          apiRequest<LedgerRecordItem[]>("/api/v1/blockchain/records?limit=100", {
            signal: controller.signal,
          }),
          apiRequest<LedgerStatusInfo>("/api/v1/blockchain/status", {
            cacheTtlMs: 5000,
            signal: controller.signal,
          }),
        ]);
        if (controller.signal.aborted) return;
        setRecords(recordsData);
        setStatus(statusData);
        setLoadError("");
      } catch (e: unknown) {
        if (e instanceof DOMException && e.name === "AbortError") return;
        setLoadError(getErrorMessage(e, "Failed to load internal integrity ledger."));
      } finally {
        if (!controller.signal.aborted) setLoading(false);
      }
    }
    loadLedger();
    return () => controller.abort();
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

  const filtered = useMemo(
    () =>
      records.filter(
        (r) =>
          r.document_hash.toLowerCase().includes(search.toLowerCase()) ||
          r.case_reference.toLowerCase().includes(search.toLowerCase())
      ),
    [records, search]
  );
  const safeSelectedIdx = filtered.length > 0 ? Math.min(selectedChainIndex, filtered.length - 1) : 0;
  const selectedRecord = filtered[safeSelectedIdx] ?? null;

  useEffect(() => {
    setRoomSlice("ledger", {
      blocks: filtered.slice(0, 20).map((r, idx) => {
        const up = (r.integrity_status || "").toUpperCase();
        const st: "VALID" | "LEGACY" | "INVALID" | "UNKNOWN" =
          up.includes("FAIL") || up.includes("MISMATCH") || up.includes("TAMPER")
            ? "INVALID"
            : up.includes("LEGACY") || up.includes("UNCHAINED")
            ? "LEGACY"
            : up.includes("VALID") || up.includes("MATCH")
            ? "VALID"
            : "UNKNOWN";
        return {
          id: r.id,
          seq: r.block_index ?? r.block_number ?? idx + 1,
          caseId: r.case_reference,
          hashShort: r.document_hash.slice(0, 14) + "…",
          status: st,
        };
      }),
      selectedIndex: safeSelectedIdx,
      auditStatus: chainResult ? (chainResult.valid ? "VALID" : "INVALID") : "IDLE",
    });
  }, [setRoomSlice, filtered, safeSelectedIdx, chainResult]);

  useEffect(() => {
    registerSelectHandler((id) => {
      const idx = Number(id);
      if (!Number.isNaN(idx) && idx >= 0 && idx < filtered.length) {
        setSelectedChainIndex(idx);
      }
    });
    return () => registerSelectHandler(null);
  }, [registerSelectHandler, filtered.length]);

  return (
    <AppShell>
      <SpatialWorkspaceLayout
        room="ledger"
        hint="Click any 3D monolith block to glide the vault camera & inspect digests"
      >
        <div className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="min-w-0">
            <div className="text-[10px] font-mono text-[#22C55E] tracking-[0.16em] uppercase">
              Internal Hash-Chained Trail
            </div>
            <h1 className="font-display text-lg font-bold text-[#F5F7FA] tracking-tight">
              Internal Integrity Ledger
            </h1>
          </div>
          {isInvestigator && (
            <button
              onClick={verifyLedgerChain}
              className="px-3 py-1.5 rounded-lg bg-[#D6B36A] text-[#040812] font-semibold text-xs flex items-center space-x-1.5 hover:bg-[#F0D9A3] transition-colors"
            >
              <ShieldCheck className="w-3.5 h-3.5" />
              <span>AUDIT CHAIN</span>
            </button>
          )}
        </div>

        {loadError && (
          <div className="p-3 rounded-lg bg-[#F87171]/15 border border-[#F87171]/40 text-xs font-mono text-red-200 flex items-center space-x-2">
            <AlertCircle className="w-4 h-4 shrink-0" />
            <span>API ERROR: {loadError}</span>
          </div>
        )}

        {copyError && (
          <div className="p-3 rounded-lg bg-[#07111F] border border-[#263B56] text-xs font-mono text-[#FCD34D]">
            {copyError}
          </div>
        )}

        <div className="grid grid-cols-1 gap-2.5 font-mono text-xs">
          <div className="p-4 rounded-xl bg-[#0C1828] border border-[#1B2D45] space-y-1.5">
            <div className="text-[10px] text-[#9AA9BA] uppercase tracking-wider">LEDGER MODE</div>
            <div className="flex items-center gap-2">
              <span className={`w-2.5 h-2.5 rounded-full shrink-0 ${status ? "bg-[#22C55E]" : "bg-[#64748B]"}`} />
              <span className="text-white font-bold break-words">{status?.ledger_type || "UNAVAILABLE"}</span>
            </div>
          </div>
          <div className="p-4 rounded-xl bg-[#0C1828] border border-[#1B2D45] space-y-1.5">
            <div className="text-[10px] text-[#9AA9BA] uppercase tracking-wider">MECHANISM</div>
            <div className="text-[#E2E8F0] font-bold text-[11px] leading-snug">
              {status?.cryptographic_algorithm || "Internal SHA-256 / HMAC-SHA256 hash chain"}
            </div>
          </div>
          <div className="p-4 rounded-xl bg-[#0C1828] border border-[#1B2D45] space-y-1.5">
            <div className="text-[10px] text-[#9AA9BA] uppercase tracking-wider">EXTERNAL ANCHORING</div>
            <span
              className={`inline-block px-2 py-0.5 rounded border text-[11px] font-bold ${
                status === null
                  ? "bg-[#64748B]/15 text-[#CBD5E1] border-[#64748B]/40"
                  : status.external_anchoring_implemented === false || !status.rpc_configured
                  ? "bg-[#FBBF24]/15 text-[#FBBF24] border-[#FBBF24]/40"
                  : "bg-[#3B82F6]/15 text-[#93C5FD] border-[#3B82F6]/40"
              }`}
            >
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

        <div className="p-3.5 rounded-lg bg-[#0C1828] border border-[#1B2D45] flex items-start space-x-3 text-xs font-mono text-[#9AA9BA]">
          <Info className="w-4 h-4 text-[#9AA9BA] shrink-0 mt-0.5" />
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
          <div className="p-3 rounded-lg bg-[#07111F] border border-[#263B56] text-xs font-mono text-white">
            {chainResult.valid ? "INTERNAL CHAIN CHECK PASSED: " : "INTERNAL CHAIN INTEGRITY WARNING: "}
            {chainResult.message}
          </div>
        )}

        <div className="flex items-center space-x-2 bg-[#0C1828] border border-[#1B2D45] focus-within:border-[#D6B36A]/60 rounded-xl px-4 py-3 text-xs font-mono transition-colors">
          <Search className="w-4 h-4 text-[#9AA9BA] shrink-0" />
          <input
            type="text"
            aria-label="Search ledger by Document SHA-256 or Case ID"
            placeholder="Search by Document SHA-256 or Case ID..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            className="bg-transparent text-text-primary outline-none w-full placeholder:text-text-muted"
          />
          {search && (
            <button
              type="button"
              onClick={() => setSearch("")}
              aria-label="Clear search"
              className="text-[#9AA9BA] hover:text-[#F5F7FA] p-0.5 transition-colors"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          )}
        </div>

        {!loading && !loadError && filtered.length > 0 && (
          <div className="p-5 rounded-xl aurelion-glass border-[#1B2D45] space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <div className="text-[11px] font-mono uppercase tracking-[0.16em] text-[#22D3EE]">
                  3D Cryptographic Hash-Chain Spine
                </div>
                <div className="text-xs text-[#9AA9BA] mt-0.5">
                  Each block maps 1:1 to a real backend ledger entry ({filtered.length} shown). Click any block to inspect its digest.
                </div>
              </div>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  aria-label="Previous ledger block"
                  onClick={() => setSelectedChainIndex((i) => Math.max(0, i - 1))}
                  disabled={safeSelectedIdx <= 0}
                  className="w-8 h-8 rounded-lg bg-[#070D19] border border-[#1B2D45] flex items-center justify-center text-[#E6FBFF] disabled:opacity-40"
                >
                  <ChevronLeft className="w-4 h-4" />
                </button>
                <span className="text-xs font-mono text-[#9AA9BA] tabular-nums min-w-[68px] text-center">
                  {safeSelectedIdx + 1} / {filtered.length}
                </span>
                <button
                  type="button"
                  aria-label="Next ledger block"
                  onClick={() => setSelectedChainIndex((i) => Math.min(filtered.length - 1, i + 1))}
                  disabled={safeSelectedIdx >= filtered.length - 1}
                  className="w-8 h-8 rounded-lg bg-[#070D19] border border-[#1B2D45] flex items-center justify-center text-[#E6FBFF] disabled:opacity-40"
                >
                  <ChevronRight className="w-4 h-4" />
                </button>
              </div>
            </div>

            <div className="text-[10px] font-mono text-[#22C55E] rounded-lg bg-[#040812]/70 border border-[#22C55E]/25 px-3 py-1.5">
              Vault rail tracking Block #{selectedRecord?.block_index ?? selectedRecord?.block_number ?? safeSelectedIdx + 1} in real time.
            </div>

            {selectedRecord && (
              <div className="grid grid-cols-1 md:grid-cols-4 gap-3 p-4 rounded-xl bg-[#070D19]/85 border border-[#1B2D45] font-mono text-xs">
                <div>
                  <div className="text-[10px] text-[#9AA9BA] uppercase">Selected Block</div>
                  <div className="text-white font-bold mt-0.5">
                    #{selectedRecord.block_index ?? selectedRecord.block_number ?? safeSelectedIdx} • {selectedRecord.case_reference}
                  </div>
                </div>
                <div className="md:col-span-2 min-w-0">
                  <div className="text-[10px] text-[#9AA9BA] uppercase">Document SHA-256 Digest</div>
                  <div className="flex items-center gap-2 mt-0.5">
                    <span className="text-[#22D3EE] truncate" title={selectedRecord.document_hash}>
                      {selectedRecord.document_hash}
                    </span>
                    <button
                      type="button"
                      aria-label="Copy selected block SHA-256 hash"
                      onClick={() => copyText(`sel-${selectedRecord.id}`, selectedRecord.document_hash)}
                      className="text-[#9AA9BA] hover:text-white shrink-0"
                    >
                      {copiedId === `sel-${selectedRecord.id}` ? <Check className="w-3.5 h-3.5 text-[#22C55E]" /> : <Copy className="w-3.5 h-3.5" />}
                    </button>
                  </div>
                </div>
                <div>
                  <div className="text-[10px] text-[#9AA9BA] uppercase">Recorded / Status</div>
                  <div className="text-[#E2E8F0] mt-0.5">
                    {formatLocalDateTime(selectedRecord.timestamp)} • {selectedRecord.integrity_status || "UNSPECIFIED"}
                  </div>
                </div>
              </div>
            )}
          </div>
        )}

        <div className="p-6 rounded-xl bg-card border border-border-subtle">
          {loading ? (
            <TableSkeleton rows={6} cols={6} />
          ) : loadError ? (
            <div className="py-12 text-center text-xs font-mono text-[#9AA9BA]">
              Integrity ledger records unavailable due to API error above.
            </div>
          ) : filtered.length > 0 ? (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs font-mono">
                <thead>
                  <tr className="border-b border-[#1B2D45] text-[#9AA9BA]">
                    <th className="pb-3 pr-3">ENTRY</th>
                    <th className="pb-3 pr-3">CASE ID</th>
                    <th className="pb-3 pr-3">DOCUMENT SHA-256 HASH</th>
                    <th className="pb-3 pr-3">STORE</th>
                    <th className="pb-3 pr-3">CHAIN / TX REFERENCE</th>
                    <th className="pb-3 pr-3">TIMESTAMP</th>
                    <th className="pb-3 text-right">INTEGRITY</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#1B2D45]/80">
                  {filtered.map((rec) => (
                    <tr key={rec.id} className="hover:bg-[#1B2D45]/60 transition">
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
                            className="text-[#9AA9BA] hover:text-[#F5F7FA]"
                          >
                            {copiedId === rec.id ? <Check className="w-3.5 h-3.5 text-white" /> : <Copy className="w-3.5 h-3.5" />}
                          </button>
                        </div>
                      </td>
                      <td className="py-3 pr-3 text-[#9AA9BA] text-[11px]">{rec.network}</td>
                      <td className="py-3 pr-3 text-[#9AA9BA] truncate max-w-[160px]" title={rec.tx_hash || undefined}>
                        {rec.tx_hash || "N/A"}
                      </td>
                      <td className="py-3 pr-3 text-[#9AA9BA]">{formatLocalDateTime(rec.timestamp)}</td>
                      <td className="py-3 text-right">
                        <span
                          className={`px-2 py-0.5 rounded text-[10px] font-mono font-bold border ${
                            rec.integrity_status?.toUpperCase().includes("VALID") ||
                            rec.integrity_status?.toUpperCase().includes("MATCH")
                              ? "bg-[#22C55E]/15 text-[#34D399] border-[#22C55E]/40"
                              : rec.integrity_status?.toUpperCase().includes("FAIL") ||
                                rec.integrity_status?.toUpperCase().includes("MISMATCH") ||
                                rec.integrity_status?.toUpperCase().includes("TAMPER")
                              ? "bg-[#F87171]/15 text-[#F87171] border-[#F87171]/40"
                              : "bg-[#07111F] text-[#CBD5E1] border-[#263B56]"
                          }`}
                        >
                          {rec.integrity_status}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <div className="py-12 text-center text-xs font-mono text-[#9AA9BA]">
              No internal integrity ledger records recorded yet. Complete a screening case to log file SHA-256 fingerprints.
            </div>
          )}
        </div>
        </div>
      </SpatialWorkspaceLayout>
    </AppShell>
  );
}

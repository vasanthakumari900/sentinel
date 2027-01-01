"use client";

import React, { useEffect, useState } from "react";
import AppShell from "@/components/AppShell";
import { useFacilityWorld } from "@/components/world/FacilityWorldContext";
import { SpatialWorkspaceLayout } from "@/components/world/SpatialWorkspaceLayout";
import { apiRequest, downloadProtectedFile, getErrorMessage } from "@/lib/api";
import { formatLocalDateTime } from "@/lib/clientHelpers";
import { useAuth } from "@/lib/auth-context";
import { AuditLogItem, ChainVerifyResult } from "@/lib/types";
import { TableSkeleton } from "@/components/ui/Skeleton";
import { ShieldAlert, ShieldCheck, AlertCircle, Search, Download } from "lucide-react";

export default function AuditLogsPage() {
  const [logs, setLogs] = useState<AuditLogItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("ALL");
  const [exportError, setExportError] = useState("");
  const [exporting, setExporting] = useState(false);
  const [chainStatus, setChainStatus] = useState<ChainVerifyResult | null>(null);
  const [timelineIdx, setTimelineIdx] = useState(0);
  const { isAdmin } = useAuth();
  const { setRoomSlice, registerSelectHandler } = useFacilityWorld();

  useEffect(() => {
    if (!isAdmin) return;
    const events = logs.slice(0, 18).map((l) => {
      const st = String(l.status || "").toUpperCase();
      const tone: "success" | "warning" | "error" | "info" =
        st === "FAILURE" || st === "DENIED" || st === "ERROR"
          ? "error"
          : st === "WARNING"
          ? "warning"
          : st === "SUCCESS"
          ? "success"
          : "info";
      return {
        id: String(l.sequence_num ?? l.id),
        label: `#${l.sequence_num ?? "?"}`,
        subLabel: l.action,
        meta: `${l.user_name || "System"} • ${formatLocalDateTime(l.timestamp)}`,
        statusLabel: st || "LOGGED",
        classification: l.user_role || undefined,
        tone,
      };
    });
    setRoomSlice("timeline", {
      variant: "audit",
      events,
      selectedIndex: Math.min(timelineIdx, Math.max(0, events.length - 1)),
      chainValid: chainStatus ? Boolean(chainStatus.valid) : null,
    });
  }, [setRoomSlice, isAdmin, logs, timelineIdx, chainStatus]);

  useEffect(() => {
    registerSelectHandler((id) => {
      const idx = Number(id);
      if (!Number.isNaN(idx) && idx >= 0 && idx < Math.min(logs.length, 18)) {
        setTimelineIdx(idx);
      }
    });
    return () => registerSelectHandler(null);
  }, [registerSelectHandler, logs.length]);

  useEffect(() => {
    if (!isAdmin) {
      return;
    }
    const controller = new AbortController();
    let active = true;
    async function loadAuditLogs() {
      try {
        const data = await apiRequest<AuditLogItem[]>("/api/v1/audit?limit=100", {
          signal: controller.signal,
        });
        if (active) {
          setLogs(data);
          setLoadError("");
        }
      } catch (e: unknown) {
        if (e instanceof DOMException && e.name === "AbortError") return;
        if (active) {
          setLogs([]);
          setLoadError(getErrorMessage(e, "Failed to retrieve system audit logs."));
        }
      } finally {
        if (active) setLoading(false);
      }
    }
    loadAuditLogs();
    return () => {
      active = false;
      controller.abort();
    };
  }, [isAdmin]);

  const verifyAuditChain = async () => {
    try {
      const res = await apiRequest<ChainVerifyResult>("/api/v1/audit/verify-chain");
      setChainStatus(res);
    } catch (e: unknown) {
      setChainStatus({ valid: false, message: getErrorMessage(e, "Verification failed.") });
    }
  };

  const handleExport = async (fmt: "csv" | "json") => {
    setExportError("");
    setExporting(true);
    try {
      const params = new URLSearchParams({ format: fmt, limit: "1000" });
      if (statusFilter !== "ALL") params.set("status", statusFilter);
      await downloadProtectedFile(
        `/api/v1/audit/export?${params.toString()}`,
        `sentinel_audit_export.${fmt}`
      );
    } catch (e: unknown) {
      setExportError(getErrorMessage(e, "Failed to export audit logs."));
    } finally {
      setExporting(false);
    }
  };

  const filteredLogs = logs.filter((log) => {
    if (statusFilter !== "ALL" && log.status !== statusFilter) return false;
    const q = search.trim().toLowerCase();
    if (!q) return true;
    return (
      log.action.toLowerCase().includes(q) ||
      (log.resource || "").toLowerCase().includes(q) ||
      (log.user_name || "").toLowerCase().includes(q) ||
      (log.details || "").toLowerCase().includes(q)
    );
  });

  if (!isAdmin) {
    return (
      <AppShell>
        <div className="p-8 max-w-lg mx-auto text-center space-y-3 font-mono bg-[#0C1828] border border-[#1B2D45] rounded-xl mt-12">
          <ShieldAlert className="w-8 h-8 text-white mx-auto" />
          <h2 className="text-white font-bold text-sm">ACCESS RESTRICTED</h2>
          <p className="text-xs text-[#9AA9BA]">
            System audit event logs are strictly restricted to users with the ADMINISTRATOR clearance role.
          </p>
        </div>
      </AppShell>
    );
  }

  return (
    <AppShell>
      <SpatialWorkspaceLayout
        room="timeline"
        title="HMAC Audit Event Hall"
        hint="Click any 3D audit stanchion along the curved hall • Run HMAC verification"
      >
        <div className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="min-w-0">
            <div className="text-[10px] font-mono text-[#22D3EE] tracking-[0.16em] uppercase">
              Governance &amp; Security Auditing
            </div>
            <h1 className="font-display text-lg font-bold text-[#F5F7FA] tracking-tight">
              System Audit Trail
            </h1>
          </div>
          <div className="flex flex-wrap items-center gap-1.5">
            <button
              type="button"
              disabled={exporting}
              onClick={() => void handleExport("csv")}
              className="px-2.5 py-1.5 rounded-lg bg-[#07111F] border border-[#263B56] text-[#E2E8F0] font-mono font-bold text-[10px] uppercase flex items-center space-x-1 hover:bg-[#1B2D45] disabled:opacity-50 transition"
            >
              <Download className="w-3 h-3" />
              <span>CSV</span>
            </button>
            <button
              type="button"
              disabled={exporting}
              onClick={() => void handleExport("json")}
              className="px-2.5 py-1.5 rounded-lg bg-[#07111F] border border-[#263B56] text-[#E2E8F0] font-mono font-bold text-[10px] uppercase flex items-center space-x-1 hover:bg-[#1B2D45] disabled:opacity-50 transition"
            >
              <Download className="w-3 h-3" />
              <span>JSON</span>
            </button>
            <button
              onClick={verifyAuditChain}
              className="px-3 py-1.5 rounded-lg bg-primary hover:bg-primary-hover text-[#040812] font-semibold text-xs flex items-center space-x-1.5 transition-colors"
            >
              <ShieldCheck className="w-3.5 h-3.5" />
              <span>VERIFY HMAC</span>
            </button>
          </div>
        </div>

        {exportError && (
          <div className="p-3 rounded-lg bg-[#F87171]/15 border border-[#F87171]/40 text-xs font-mono text-red-200 flex items-center space-x-2">
            <AlertCircle className="w-4 h-4 shrink-0" />
            <span>EXPORT ERROR: {exportError}</span>
          </div>
        )}

        {loadError && (
          <div className="p-3 rounded-lg bg-[#F87171]/15 border border-[#F87171]/40 text-xs font-mono text-red-200 flex items-center space-x-2">
            <AlertCircle className="w-4 h-4 shrink-0" />
            <span>API ERROR: {loadError}</span>
          </div>
        )}

        {isAdmin && !loading && logs.length > 0 && (() => {
          const tlCount = Math.min(logs.length, 18);
          const safeIdx = Math.min(timelineIdx, Math.max(0, tlCount - 1));
          const selLog = logs[safeIdx];
          return (
            <div className="p-3 rounded-xl bg-[#07111F]/80 border border-[#22D3EE]/25 space-y-2">
              <div className="flex items-center justify-between gap-2 text-[10px] font-mono">
                <span className="text-[#22D3EE] uppercase tracking-wider font-semibold">
                  Audit Event Focus
                </span>
                <div className="flex items-center gap-1.5">
                  <button
                    type="button"
                    onClick={() => setTimelineIdx((i) => Math.max(0, i - 1))}
                    className="px-2 py-0.5 rounded bg-[#040812] border border-[#1B2D45] text-[#CBD5E1] hover:border-[#22D3EE]/50"
                  >
                    Prev
                  </button>
                  <span className="text-[#9AA9BA]">
                    {safeIdx + 1} / {tlCount}
                  </span>
                  <button
                    type="button"
                    onClick={() => setTimelineIdx((i) => Math.min(tlCount - 1, i + 1))}
                    className="px-2 py-0.5 rounded bg-[#040812] border border-[#1B2D45] text-[#CBD5E1] hover:border-[#22D3EE]/50"
                  >
                    Next
                  </button>
                </div>
              </div>
              {selLog && (
                <div className="text-xs font-mono">
                  <span className="text-[#22D3EE] font-bold">#{selLog.sequence_num}</span>
                  <span className="text-[#F5F7FA] ml-2 font-semibold">{selLog.action}</span>
                  <span className="block text-[10px] text-[#9AA9BA] mt-0.5">
                    {selLog.user_name || "System"} • {formatLocalDateTime(selLog.timestamp)}
                  </span>
                </div>
              )}
            </div>
          );
        })()}

        {chainStatus && (
          <div
            className={`p-4 rounded-lg border text-xs font-mono space-y-2 ${
              chainStatus.valid
                ? "bg-[#07111F] border-[#263B56] text-white"
                : "bg-[#F87171]/15 border-[#F87171]/40 text-red-100"
            }`}
          >
            <div className="font-bold">
              {chainStatus.chain_status || (chainStatus.valid ? "CHAIN_VALID" : "CHAIN_ALERT")}:{" "}
              <span className="font-normal">{chainStatus.message}</span>
            </div>
            {(chainStatus.checked_entries !== undefined || chainStatus.legacy_history) && (
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-2 border-t border-[#1B2D45] text-[11px] text-[#CBD5E1] break-words">
                <div>
                  <span className="text-[#9AA9BA] block">CHECKED / HMAC-VERIFIED:</span>
                  <span>
                    {chainStatus.checked_entries ?? "N/A"} /{" "}
                    {chainStatus.cryptographically_verified_entries ?? "N/A"}
                  </span>
                </div>
                <div>
                  <span className="text-[#9AA9BA] block">PREV-HASH CONTINUITY:</span>
                  <span>{chainStatus.prev_hash_continuity || "NOT REPORTED"}</span>
                </div>
                <div>
                  <span className="text-[#9AA9BA] block">HMAC VERIFICATION:</span>
                  <span>{chainStatus.hmac_verification || "NOT REPORTED"}</span>
                </div>
                <div>
                  <span className="text-[#9AA9BA] block">CLASSIFICATION:</span>
                  <span>{chainStatus.failure_classification || "NONE"}</span>
                </div>
                {chainStatus.unverified_hmac_range && (
                  <div className="sm:col-span-2">
                    <span className="text-[#9AA9BA] block">UNVERIFIED HMAC RANGE:</span>
                    <span>
                      #{chainStatus.unverified_hmac_range.start_seq}–#{chainStatus.unverified_hmac_range.end_seq} (
                      {chainStatus.unverified_hmac_range.count} rows)
                      {chainStatus.missing_historical_key_possible
                        ? " — Missing/rotated historical HMAC key possible (does not prove row mutation)"
                        : ""}
                    </span>
                  </div>
                )}
                {chainStatus.legacy_history && (
                  <>
                    <div>
                      <span className="text-[#9AA9BA] block">LEGACY HISTORY STATUS:</span>
                      <span>
                        {chainStatus.legacy_history.status} ({chainStatus.legacy_history.record_count} rows)
                      </span>
                    </div>
                    <div>
                      <span className="text-[#9AA9BA] block">LEGACY CRYPTO-VERIFIED:</span>
                      <span>
                        {chainStatus.legacy_history.cryptographically_verified
                          ? "YES"
                          : "NO (PINNED HISTORICAL SNAPSHOT ONLY)"}
                      </span>
                    </div>
                  </>
                )}
              </div>
            )}
          </div>
        )}

        <div className="flex flex-wrap items-center gap-3 font-mono text-xs">
          <div className="flex-1 min-w-[220px] flex items-center space-x-2 bg-[#0C1828] border border-[#1B2D45] rounded-xl px-4 py-2.5">
            <Search className="w-4 h-4 text-[#9AA9BA]" />
            <input
              type="text"
              aria-label="Filter audit logs by action, resource, operator, or details"
              placeholder="Filter by action, resource, operator, or details..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              className="bg-transparent text-text-primary outline-none w-full placeholder:text-text-muted"
            />
          </div>
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            aria-label="Filter audit logs by status"
            className="bg-[#0C1828] border border-[#1B2D45] rounded-xl px-3 py-2.5 text-[#E2E8F0] outline-none"
          >
            <option value="ALL">ALL STATUSES</option>
            <option value="SUCCESS">SUCCESS</option>
            <option value="DENIED">DENIED</option>
            <option value="FAILURE">FAILURE</option>
            <option value="PENDING">PENDING</option>
          </select>
        </div>

        <div className="p-6 rounded-xl bg-card border border-border-subtle">
          {loading ? (
            <TableSkeleton rows={6} cols={6} />
          ) : loadError ? (
            <div className="py-12 text-center text-xs font-mono text-[#9AA9BA]">
              Audit records unavailable due to API error above.
            </div>
          ) : filteredLogs.length > 0 ? (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs font-mono">
                <thead>
                  <tr className="border-b border-[#1B2D45] text-[#9AA9BA]">
                    <th className="pb-3 pr-3">SEQ</th>
                    <th className="pb-3 pr-3">TIMESTAMP</th>
                    <th className="pb-3 pr-3">ACTION</th>
                    <th className="pb-3 pr-3">OPERATOR</th>
                    <th className="pb-3 pr-3">ROLE</th>
                    <th className="pb-3 pr-3">RESOURCE</th>
                    <th className="pb-3 pr-3">STATUS</th>
                    <th className="pb-3">DETAILS</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#1B2D45]/80">
                  {filteredLogs.map((log) => (
                    <tr key={log.id} className="hover:bg-[#1B2D45]/60 transition">
                      <td className="py-3 pr-3 text-[#9AA9BA]">#{log.sequence_num ?? "-"}</td>
                      <td className="py-3 pr-3 text-[#9AA9BA] whitespace-nowrap">
                        {formatLocalDateTime(log.timestamp)}
                      </td>
                      <td className="py-3 pr-3 font-semibold text-white">{log.action}</td>
                      <td className="py-3 pr-3 text-[#E2E8F0]">{log.user_name || "System"}</td>
                      <td className="py-3 pr-3 text-[#9AA9BA]">{log.user_role || "AUTOMATED"}</td>
                      <td className="py-3 pr-3 text-[#CBD5E1]">{log.resource || "-"}</td>
                      <td className="py-3 pr-3">
                        <span
                          className={`px-2 py-0.5 rounded text-[10px] font-bold ${
                            log.status === "SUCCESS"
                              ? "bg-[#07111F] text-white border border-[#263B56]"
                              : "bg-[#0C1828] text-[#CBD5E1] border border-[#263B56]"
                          }`}
                        >
                          {log.status}
                        </span>
                      </td>
                      <td className="py-3 text-[#9AA9BA] truncate max-w-[260px]" title={log.details || undefined}>
                        {log.details || "-"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <div className="py-12 text-center text-xs font-mono text-[#9AA9BA]">
              {logs.length === 0 ? "No audit logs recorded yet." : "No audit logs match the current filter."}
            </div>
          )}
        </div>
        </div>
      </SpatialWorkspaceLayout>
    </AppShell>
  );
}

"use client";

import React, { useEffect, useState } from "react";
import AppShell from "@/components/AppShell";
import { apiRequest, getErrorMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import { AuditLogItem, ChainVerifyResult } from "@/lib/types";
import { ShieldAlert, ShieldCheck } from "lucide-react";

export default function AuditLogsPage() {
  const [logs, setLogs] = useState<AuditLogItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [chainStatus, setChainStatus] = useState<ChainVerifyResult | null>(null);
  const { isAdmin } = useAuth();

  useEffect(() => {
    if (!isAdmin) {
      return;
    }
    let active = true;
    async function loadAuditLogs() {
      try {
        const data = await apiRequest<AuditLogItem[]>("/api/v1/audit?limit=100");
        if (active) setLogs(data);
      } catch (e) {
        console.error("Failed to load audit logs", e);
      } finally {
        if (active) setLoading(false);
      }
    }
    loadAuditLogs();
    return () => {
      active = false;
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

  if (!isAdmin) {
    return (
      <AppShell>
        <div className="p-8 max-w-lg mx-auto text-center space-y-3 font-mono bg-zinc-950 border border-zinc-800 rounded-xl mt-12">
          <ShieldAlert className="w-8 h-8 text-white mx-auto" />
          <h2 className="text-white font-bold text-sm">ACCESS RESTRICTED</h2>
          <p className="text-xs text-zinc-400">
            System audit event logs are strictly restricted to users with the ADMINISTRATOR clearance role.
          </p>
        </div>
      </AppShell>
    );
  }

  return (
    <AppShell>
      <div className="max-w-7xl mx-auto space-y-6">
        <div className="border-b border-zinc-800 pb-4 flex flex-wrap items-center justify-between gap-4">
          <div>
            <div className="text-[11px] font-mono text-zinc-400 tracking-widest uppercase">
              GOVERNANCE & SECURITY AUDITING
            </div>
            <h1 className="text-2xl font-black text-white tracking-wide">System Audit Trail</h1>
            <p className="text-xs text-zinc-400 mt-1">
              HMAC-SHA256 hash-chained activity logs recording authentication, access denials, analysis runs, and evidence exports.
            </p>
          </div>
          <button
            onClick={verifyAuditChain}
            className="px-4 py-2 rounded-lg bg-white text-black font-mono font-bold text-xs uppercase flex items-center space-x-2 hover:bg-zinc-200 transition"
          >
            <ShieldCheck className="w-4 h-4" />
            <span>VERIFY HMAC CHAIN</span>
          </button>
        </div>

        {chainStatus && (
          <div className="p-3 rounded-lg bg-zinc-900 border border-zinc-700 text-xs font-mono text-white">
            {chainStatus.valid ? "CHAIN VALID: " : "CHAIN ALERT: "}
            {chainStatus.message}
          </div>
        )}

        <div className="p-6 rounded-xl bg-zinc-950 border border-zinc-800">
          {loading ? (
            <div className="py-12 text-center text-xs font-mono text-zinc-400">RETRIEVING SECURITY LOGS...</div>
          ) : logs.length > 0 ? (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs font-mono">
                <thead>
                  <tr className="border-b border-zinc-800 text-zinc-400">
                    <th className="pb-3">SEQ</th>
                    <th className="pb-3">TIMESTAMP</th>
                    <th className="pb-3">ACTION</th>
                    <th className="pb-3">OPERATOR</th>
                    <th className="pb-3">ROLE</th>
                    <th className="pb-3">RESOURCE</th>
                    <th className="pb-3">STATUS</th>
                    <th className="pb-3">DETAILS</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-zinc-800/80">
                  {logs.map((log) => (
                    <tr key={log.id} className="hover:bg-zinc-900/60 transition">
                      <td className="py-3 text-zinc-500">#{log.sequence_num ?? "-"}</td>
                      <td className="py-3 text-zinc-400 whitespace-nowrap">
                        {new Date(log.timestamp).toLocaleString()}
                      </td>
                      <td className="py-3 font-semibold text-white">{log.action}</td>
                      <td className="py-3 text-zinc-200">{log.user_name || "System"}</td>
                      <td className="py-3 text-zinc-400">{log.user_role || "AUTOMATED"}</td>
                      <td className="py-3 text-zinc-300">{log.resource || "-"}</td>
                      <td className="py-3">
                        <span
                          className={`px-2 py-0.5 rounded text-[10px] font-bold ${
                            log.status === "SUCCESS"
                              ? "bg-zinc-900 text-white border border-zinc-700"
                              : "bg-zinc-950 text-zinc-300 border border-zinc-600"
                          }`}
                        >
                          {log.status}
                        </span>
                      </td>
                      <td className="py-3 text-zinc-400 truncate max-w-[260px]" title={log.details || undefined}>
                        {log.details || "-"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <div className="py-12 text-center text-xs font-mono text-zinc-500">No audit logs recorded yet.</div>
          )}
        </div>
      </div>
    </AppShell>
  );
}

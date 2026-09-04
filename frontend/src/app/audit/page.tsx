"use client";

import React, { useState, useEffect } from "react";
import AppShell from "@/components/AppShell";
import { apiRequest } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import { ScrollText, ShieldAlert, User, Clock, AlertCircle } from "lucide-react";

export default function AuditLogsPage() {
  const [logs, setLogs] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const { isAdmin } = useAuth();

  useEffect(() => {
    async function loadAuditLogs() {
      try {
        const data = await apiRequest("/api/v1/audit?limit=100");
        setLogs(data as any[]);
      } catch (e) {
        console.error("Failed to load audit logs", e);
      } finally {
        setLoading(false);
      }
    }
    if (isAdmin) {
      loadAuditLogs();
    } else {
      setLoading(false);
    }
  }, [isAdmin]);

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
        {/* Header */}
        <div className="border-b border-zinc-800 pb-4">
          <div className="text-[11px] font-mono text-zinc-400 tracking-widest uppercase">
            GOVERNANCE & SECURITY AUDITING
          </div>
          <h1 className="text-2xl font-black text-white tracking-wide">
            System Audit Trail
          </h1>
          <p className="text-xs text-zinc-400 mt-1">
            Tamper-evident activity logs recording user authentication, case creations, analysis runs, and report exports.
          </p>
        </div>

        {/* Audit Log Table */}
        <div className="p-6 rounded-xl bg-zinc-950 border border-zinc-800">
          {loading ? (
            <div className="py-12 text-center text-xs font-mono text-zinc-400">
              RETRIEVING SECURITY LOGS...
            </div>
          ) : logs.length > 0 ? (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs font-mono">
                <thead>
                  <tr className="border-b border-zinc-800 text-zinc-400">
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
                      <td className="py-3 text-zinc-400 whitespace-nowrap">
                        {new Date(log.timestamp).toLocaleString()}
                      </td>
                      <td className="py-3 font-semibold text-white">
                        {log.action}
                      </td>
                      <td className="py-3 text-zinc-200">
                        {log.user_name || "System"}
                      </td>
                      <td className="py-3 text-zinc-400">
                        {log.user_role || "AUTOMATED"}
                      </td>
                      <td className="py-3 text-zinc-300">
                        {log.resource || "-"}
                      </td>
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
                      <td className="py-3 text-zinc-400 truncate max-w-[260px]" title={log.details}>
                        {log.details || "-"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <div className="py-12 text-center text-xs font-mono text-zinc-500">
              No audit logs recorded yet.
            </div>
          )}
        </div>
      </div>
    </AppShell>
  );
}

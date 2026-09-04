"use client";

import React, { useState, useEffect } from "react";
import Link from "next/link";
import AppShell from "@/components/AppShell";
import { apiRequest } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import {
  History,
  Search,
  Filter,
  Trash2,
  Download,
  ExternalLink,
  ShieldCheck,
  ShieldAlert,
  AlertTriangle,
  FolderOpen
} from "lucide-react";

export default function HistoryPage() {
  const [cases, setCases] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState("");
  const [riskFilter, setRiskFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const { isInvestigator, isAdmin } = useAuth();

  const loadCases = async () => {
    setLoading(true);
    try {
      let query = "/api/v1/cases?";
      if (search) query += `search=${encodeURIComponent(search)}&`;
      if (riskFilter) query += `risk_level=${encodeURIComponent(riskFilter)}&`;
      if (statusFilter) query += `status=${encodeURIComponent(statusFilter)}&`;

      const data: any = await apiRequest(query);
      setCases(data);
    } catch (e) {
      console.error("Failed to load history", e);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadCases();
  }, [riskFilter, statusFilter]);

  const handleDelete = async (caseId: string) => {
    if (!confirm(`Are you sure you want to permanently delete case ${caseId}? All original evidence files will be removed.`)) {
      return;
    }
    try {
      await apiRequest(`/api/v1/cases/${caseId}`, { method: "DELETE" });
      setCases((prev) => prev.filter((c) => c.case_id !== caseId));
    } catch (e: any) {
      alert(e.message || "Failed to delete case.");
    }
  };

  const getRiskBadge = (level: string) => {
    switch (level) {
      case "LOW_RISK":
        return <span className="px-2 py-0.5 rounded text-[10px] font-mono font-bold bg-zinc-900 text-white border border-zinc-700">LOW RISK</span>;
      case "REQUIRES_REVIEW":
        return <span className="px-2 py-0.5 rounded text-[10px] font-mono font-bold bg-zinc-900 text-zinc-300 border border-zinc-700">REVIEW</span>;
      case "SUSPICIOUS":
        return <span className="px-2 py-0.5 rounded text-[10px] font-mono font-bold bg-zinc-950 text-zinc-300 border border-zinc-600">SUSPICIOUS</span>;
      case "HIGH_FRAUD_RISK":
        return <span className="px-2 py-0.5 rounded text-[10px] font-mono font-bold bg-white text-black">HIGH FRAUD</span>;
      default:
        return <span className="px-2 py-0.5 rounded text-[10px] font-mono font-bold bg-zinc-900/60 text-zinc-400 border border-zinc-800">PENDING</span>;
    }
  };

  return (
    <AppShell>
      <div className="max-w-7xl mx-auto space-y-6">
        {/* Header */}
        <div className="border-b border-zinc-800 pb-4">
          <div className="text-[11px] font-mono text-zinc-400 tracking-widest uppercase">
            IMMUTABLE ARCHIVE & INVESTIGATION LOGS
          </div>
          <h1 className="text-2xl font-black text-white tracking-wide">
            Screening History
          </h1>
        </div>

        {/* Search & Filter Bar */}
        <div className="p-4 rounded-xl bg-zinc-950 border border-zinc-800 flex flex-wrap items-center justify-between gap-4 font-mono text-xs">
          <div className="flex items-center space-x-2 bg-black border border-zinc-800 rounded-lg px-3 py-1.5 flex-1 max-w-sm">
            <Search className="w-4 h-4 text-zinc-500" />
            <input
              type="text"
              placeholder="Search Case ID or title..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && loadCases()}
              className="bg-transparent text-white outline-none w-full placeholder-zinc-600"
            />
          </div>

          <div className="flex items-center space-x-3">
            <select
              value={riskFilter}
              onChange={(e) => setRiskFilter(e.target.value)}
              className="bg-black border border-zinc-800 text-zinc-300 rounded px-2.5 py-1.5 outline-none"
            >
              <option value="">ALL RISK LEVELS</option>
              <option value="LOW_RISK">LOW RISK</option>
              <option value="REQUIRES_REVIEW">REQUIRES REVIEW</option>
              <option value="SUSPICIOUS">SUSPICIOUS</option>
              <option value="HIGH_FRAUD_RISK">HIGH FRAUD RISK</option>
            </select>

            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="bg-black border border-zinc-800 text-zinc-300 rounded px-2.5 py-1.5 outline-none"
            >
              <option value="">ALL STATUSES</option>
              <option value="COMPLETED">COMPLETED</option>
              <option value="PENDING">PENDING</option>
              <option value="PROCESSING">PROCESSING</option>
            </select>

            <button
              onClick={loadCases}
              className="px-3 py-1.5 rounded bg-white text-black hover:bg-zinc-200 font-bold tracking-wide transition"
            >
              REFRESH
            </button>
          </div>
        </div>

        {/* Cases Table */}
        <div className="p-6 rounded-xl bg-zinc-950 border border-zinc-800">
          {loading ? (
            <div className="py-12 text-center text-xs font-mono text-zinc-400">
              QUERYING ARCHIVES...
            </div>
          ) : cases.length > 0 ? (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs font-mono">
                <thead>
                  <tr className="border-b border-zinc-800 text-zinc-400">
                    <th className="pb-3">CASE ID</th>
                    <th className="pb-3">TITLE</th>
                    <th className="pb-3">TIMESTAMP</th>
                    <th className="pb-3">DOCUMENTS</th>
                    <th className="pb-3">TRUST SCORE</th>
                    <th className="pb-3">RISK LEVEL</th>
                    <th className="pb-3 text-right">ACTIONS</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-zinc-800/80">
                  {cases.map((c) => (
                    <tr key={c.case_id} className="hover:bg-zinc-900/60 transition">
                      <td className="py-3 font-semibold text-white">{c.case_id}</td>
                      <td className="py-3 text-zinc-300 truncate max-w-[160px]">{c.title || "Untitled"}</td>
                      <td className="py-3 text-zinc-400">{new Date(c.created_at).toLocaleString()}</td>
                      <td className="py-3 text-zinc-400">{c.documents?.length || 0} file(s)</td>
                      <td className="py-3">
                        {c.trust_score !== null ? (
                          <span className="font-bold text-white">{c.trust_score}/100</span>
                        ) : (
                          <span className="text-zinc-500">-</span>
                        )}
                      </td>
                      <td className="py-3">{getRiskBadge(c.final_risk_level)}</td>
                      <td className="py-3 text-right space-x-2">
                        <Link
                          href={`/screening/${c.case_id}`}
                          className="px-2 py-1 rounded bg-zinc-900 hover:bg-zinc-800 text-white border border-zinc-700 text-[11px] transition"
                        >
                          DOSSIER
                        </Link>
                        {c.status === "COMPLETED" && (
                          <a
                            href={`/api/v1/reports/${c.case_id}/download`}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="px-2 py-1 rounded bg-zinc-900 hover:bg-zinc-800 text-zinc-300 hover:text-white border border-zinc-700 text-[11px] transition"
                            title="Download PDF"
                          >
                            PDF
                          </a>
                        )}
                        {(isAdmin || isInvestigator) && (
                          <button
                            onClick={() => handleDelete(c.case_id)}
                            className="px-2 py-1 rounded bg-zinc-950 hover:bg-zinc-900 text-zinc-400 hover:text-white border border-zinc-800 text-[11px] transition"
                            title="Delete Case"
                          >
                            <Trash2 className="w-3 h-3 inline" />
                          </button>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <div className="py-12 text-center text-xs font-mono text-zinc-500">
              No matching screening cases located in archive.
            </div>
          )}
        </div>
      </div>
    </AppShell>
  );
}

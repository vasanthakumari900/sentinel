"use client";

import React, { useState, useEffect } from "react";
import Link from "next/link";
import AppShell from "@/components/AppShell";
import { apiRequest } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import {
  ShieldAlert,
  ShieldCheck,
  Clock,
  FileText,
  PlusCircle,
  ArrowRight,
  FolderOpen,
  Activity
} from "lucide-react";

export default function DashboardPage() {
  const [stats, setStats] = useState<any>(null);
  const [recentCases, setRecentCases] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const { isInvestigator } = useAuth();

  useEffect(() => {
    async function loadDashboardData() {
      try {
        const [summaryData, casesData]: [any, any] = await Promise.all([
          apiRequest("/api/v1/analytics/summary"),
          apiRequest("/api/v1/cases?limit=5"),
        ]);
        setStats(summaryData);
        setRecentCases(casesData);
      } catch (err) {
        console.error("Error loading dashboard data", err);
      } finally {
        setLoading(false);
      }
    }
    loadDashboardData();
  }, []);

  const getRiskBadge = (level: string) => {
    switch (level) {
      case "LOW_RISK":
        return <span className="px-2 py-0.5 rounded text-[10px] font-mono font-bold bg-zinc-900 text-white border border-zinc-700">LOW RISK</span>;
      case "REQUIRES_REVIEW":
        return <span className="px-2 py-0.5 rounded text-[10px] font-mono font-bold bg-zinc-900 text-zinc-300 border border-zinc-600">REVIEW</span>;
      case "SUSPICIOUS":
        return <span className="px-2 py-0.5 rounded text-[10px] font-mono font-bold bg-zinc-900 text-zinc-200 border border-zinc-500">SUSPICIOUS</span>;
      case "HIGH_FRAUD_RISK":
        return <span className="px-2 py-0.5 rounded text-[10px] font-mono font-bold bg-zinc-900 text-white border border-red-500/60">HIGH FRAUD</span>;
      default:
        return <span className="px-2 py-0.5 rounded text-[10px] font-mono font-bold bg-zinc-900 text-zinc-400 border border-zinc-800">PENDING</span>;
    }
  };

  return (
    <AppShell>
      <div className="max-w-7xl mx-auto space-y-6">
        {/* Page Title & Action */}
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-zinc-800 pb-5">
          <div>
            <div className="text-[11px] font-mono text-zinc-400 tracking-widest uppercase font-semibold">
              OPERATIONAL INTELLIGENCE COMMAND
            </div>
            <h1 className="text-2xl font-black text-white tracking-wide">
              Document Screening Dashboard
            </h1>
          </div>

          {isInvestigator && (
            <Link
              href="/screening/new"
              className="inline-flex items-center space-x-2 px-4 py-2.5 rounded bg-white hover:bg-zinc-200 text-black font-mono font-bold text-xs tracking-wider transition shrink-0 shadow"
            >
              <PlusCircle className="w-4 h-4" />
              <span>NEW SCREENING CASE</span>
            </Link>
          )}
        </div>

        {/* Stats Grid */}
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          <div className="p-5 rounded-xl bg-zinc-950 border border-zinc-800">
            <div className="flex items-center justify-between">
              <span className="text-xs font-mono text-zinc-400">TOTAL SCREENINGS</span>
              <FileText className="w-4 h-4 text-zinc-500" />
            </div>
            <div className="text-3xl font-black font-mono text-white mt-2">
              {loading ? "..." : stats?.total_cases || 0}
            </div>
            <div className="text-[11px] text-zinc-500 mt-1 font-mono">
              {stats?.total_documents || 0} uploaded document(s)
            </div>
          </div>

          <div className="p-5 rounded-xl bg-zinc-950 border border-zinc-800">
            <div className="flex items-center justify-between">
              <span className="text-xs font-mono text-zinc-400">CASES PROCESSED</span>
              <ShieldCheck className="w-4 h-4 text-zinc-500" />
            </div>
            <div className="text-3xl font-black font-mono text-white mt-2">
              {loading ? "..." : stats?.processed_cases || 0}
            </div>
            <div className="text-[11px] text-zinc-500 mt-1 font-mono">
              Avg Trust Score: {stats?.average_trust_score || 0}/100
            </div>
          </div>

          <div className="p-5 rounded-xl bg-zinc-950 border border-zinc-800">
            <div className="flex items-center justify-between">
              <span className="text-xs font-mono text-zinc-400">HIGH FRAUD RISKS</span>
              <ShieldAlert className="w-4 h-4 text-zinc-500" />
            </div>
            <div className="text-3xl font-black font-mono text-white mt-2">
              {loading ? "..." : stats?.high_risk_cases || 0}
            </div>
            <div className="text-[11px] text-zinc-500 mt-1 font-mono">
              Flagged for forensic investigation
            </div>
          </div>

          <div className="p-5 rounded-xl bg-zinc-950 border border-zinc-800">
            <div className="flex items-center justify-between">
              <span className="text-xs font-mono text-zinc-400">PENDING QUEUE</span>
              <Clock className="w-4 h-4 text-zinc-500" />
            </div>
            <div className="text-3xl font-black font-mono text-zinc-300 mt-2">
              {loading ? "..." : stats?.pending_cases || 0}
            </div>
            <div className="text-[11px] text-zinc-500 mt-1 font-mono">
              Awaiting pipeline execution
            </div>
          </div>
        </div>

        {/* Middle Section: Risk Distribution & Recent Activity */}
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
          {/* Risk Level Distribution */}
          <div className="p-6 rounded-xl bg-zinc-950 border border-zinc-800 space-y-4">
            <div className="flex items-center space-x-2 text-sm font-bold text-white font-mono">
              <Activity className="w-4 h-4 text-zinc-400" />
              <span>LIVE RISK DISTRIBUTION</span>
            </div>

            {stats && stats.total_cases > 0 ? (
              <div className="space-y-3 pt-2">
                {[
                  { label: "LOW RISK (80-100)", count: stats.risk_distribution?.LOW_RISK || 0, color: "bg-white" },
                  { label: "REQUIRES REVIEW (60-79)", count: stats.risk_distribution?.REQUIRES_REVIEW || 0, color: "bg-zinc-400" },
                  { label: "SUSPICIOUS (40-59)", count: stats.risk_distribution?.SUSPICIOUS || 0, color: "bg-zinc-600" },
                  { label: "HIGH FRAUD RISK (0-39)", count: stats.risk_distribution?.HIGH_FRAUD_RISK || 0, color: "bg-red-500" },
                ].map((item, idx) => {
                  const pct = stats.total_cases > 0 ? Math.round((item.count / stats.total_cases) * 100) : 0;
                  return (
                    <div key={idx} className="space-y-1">
                      <div className="flex justify-between text-xs font-mono">
                        <span className="text-zinc-400">{item.label}</span>
                        <span className="text-white font-bold">{item.count} ({pct}%)</span>
                      </div>
                      <div className="w-full h-2 bg-zinc-900 rounded-full overflow-hidden">
                        <div className={`h-full ${item.color}`} style={{ width: `${pct}%` }} />
                      </div>
                    </div>
                  );
                })}
              </div>
            ) : (
              <div className="p-8 text-center text-xs font-mono text-zinc-500">
                No screenings recorded yet. Submit a case to generate real distribution analytics.
              </div>
            )}
          </div>

          {/* Recent Screening Investigations Table */}
          <div className="lg:col-span-2 p-6 rounded-xl bg-zinc-950 border border-zinc-800 flex flex-col justify-between">
            <div>
              <div className="flex items-center justify-between mb-4">
                <div className="flex items-center space-x-2 text-sm font-bold text-white font-mono">
                  <FolderOpen className="w-4 h-4 text-zinc-400" />
                  <span>RECENT SCREENING CASES</span>
                </div>
                <Link href="/history" className="text-xs font-mono text-zinc-300 hover:text-white flex items-center space-x-1">
                  <span>VIEW ALL</span>
                  <ArrowRight className="w-3 h-3" />
                </Link>
              </div>

              {recentCases.length > 0 ? (
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs font-mono">
                    <thead>
                      <tr className="border-b border-zinc-800 text-zinc-500">
                        <th className="pb-2">CASE ID</th>
                        <th className="pb-2">TITLE</th>
                        <th className="pb-2">DOCUMENTS</th>
                        <th className="pb-2">TRUST SCORE</th>
                        <th className="pb-2">STATUS</th>
                        <th className="pb-2 text-right">ACTION</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-zinc-900">
                      {recentCases.map((c) => (
                        <tr key={c.case_id} className="hover:bg-zinc-900/60 transition">
                          <td className="py-3 font-semibold text-white">{c.case_id}</td>
                          <td className="py-3 text-zinc-300 truncate max-w-[150px]">{c.title || "Untitled"}</td>
                          <td className="py-3 text-zinc-500">{c.documents?.length || 0} file(s)</td>
                          <td className="py-3">
                            {c.trust_score !== null ? (
                              <span className="font-bold text-white">{c.trust_score}/100</span>
                            ) : (
                              <span className="text-zinc-600">-</span>
                            )}
                          </td>
                          <td className="py-3">{getRiskBadge(c.final_risk_level)}</td>
                          <td className="py-3 text-right">
                            <Link
                              href={`/screening/${c.case_id}`}
                              className="px-2.5 py-1 rounded bg-zinc-900 hover:bg-zinc-800 text-white text-[11px] font-mono border border-zinc-700 transition"
                            >
                              OPEN
                            </Link>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : (
                <div className="py-12 flex flex-col items-center justify-center text-center">
                  <div className="w-12 h-12 rounded-full bg-zinc-900 border border-zinc-800 flex items-center justify-center text-zinc-500 mb-3">
                    <FolderOpen className="w-6 h-6" />
                  </div>
                  <h4 className="text-sm font-bold text-white font-mono">NO ACTIVE CASES IN DATABASE</h4>
                  <p className="text-xs text-zinc-400 max-w-sm mt-1 mb-4">
                    Create a new screening case and upload identity documents to execute the multi-layer AI forensic pipeline.
                  </p>
                  {isInvestigator && (
                    <Link
                      href="/screening/new"
                      className="px-4 py-2 rounded bg-white text-black text-xs font-mono font-bold tracking-wider hover:bg-zinc-200 transition"
                    >
                      CREATE FIRST CASE
                    </Link>
                  )}
                </div>
              )}
            </div>
          </div>
        </div>
      </div>
    </AppShell>
  );
}

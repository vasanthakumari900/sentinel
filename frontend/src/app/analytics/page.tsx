"use client";

import React, { useEffect, useState } from "react";
import AppShell from "@/components/AppShell";
import { apiRequest } from "@/lib/api";
import { AnalyticsSummary } from "@/lib/types";
import { ShieldAlert, FileText } from "lucide-react";

export default function AnalyticsPage() {
  const [data, setData] = useState<AnalyticsSummary | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    async function loadStats() {
      try {
        const res = await apiRequest<AnalyticsSummary>("/api/v1/analytics/summary");
        setData(res);
      } catch (e) {
        console.error("Failed to load analytics", e);
      } finally {
        setLoading(false);
      }
    }
    loadStats();
  }, []);

  return (
    <AppShell>
      <div className="max-w-6xl mx-auto space-y-6">
        <div className="border-b border-zinc-800 pb-4">
          <div className="text-[11px] font-mono text-zinc-400 tracking-widest uppercase">
            STATISTICAL INTELLIGENCE
          </div>
          <h1 className="text-2xl font-black text-white tracking-wide">
            Fraud Risk & Screening Analytics
          </h1>
          <p className="text-xs text-zinc-400 mt-1">
            Real-time analytics computed strictly from live database records.
          </p>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
          <div className="p-5 rounded-xl bg-zinc-950 border border-zinc-800">
            <div className="text-xs font-mono text-zinc-400">AVERAGE IDENTITY TRUST SCORE</div>
            <div className="text-3xl font-black font-mono text-white mt-2">
              {loading ? "..." : data?.average_trust_score ?? 0}{" "}
              <span className="text-sm font-normal text-zinc-500">/ 100</span>
            </div>
            <div className="text-[11px] text-zinc-500 font-mono mt-1">
              Based on {data?.processed_cases || 0} completed screenings
            </div>
          </div>

          <div className="p-5 rounded-xl bg-zinc-950 border border-zinc-800">
            <div className="text-xs font-mono text-zinc-400">HIGH FRAUD DETECTION RATE</div>
            <div className="text-3xl font-black font-mono text-white mt-2">
              {loading
                ? "..."
                : data && data.total_cases > 0
                ? `${Math.round(((data.high_risk_cases || 0) / data.total_cases) * 100)}%`
                : "0%"}
            </div>
            <div className="text-[11px] text-zinc-500 font-mono mt-1">
              {data?.high_risk_cases || 0} severe risk alerts
            </div>
          </div>

          <div className="p-5 rounded-xl bg-zinc-950 border border-zinc-800">
            <div className="text-xs font-mono text-zinc-400">BLOCKCHAIN PROOFS MINTED</div>
            <div className="text-3xl font-black font-mono text-white mt-2">
              {loading ? "..." : data?.total_ledger_records ?? 0}
            </div>
            <div className="text-[11px] text-zinc-500 font-mono mt-1">Immutable cryptographic records</div>
          </div>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
          <div className="p-6 rounded-xl bg-zinc-950 border border-zinc-800 space-y-4">
            <h3 className="text-sm font-bold font-mono text-white flex items-center space-x-2">
              <ShieldAlert className="w-4 h-4 text-zinc-300" />
              <span>CASES BY RISK CATEGORY</span>
            </h3>

            {data && data.total_cases > 0 ? (
              <div className="space-y-3 pt-2">
                {[
                  { label: "LOW RISK (80-100)", count: data.risk_distribution?.LOW_RISK || 0, barColor: "bg-white" },
                  { label: "REQUIRES REVIEW (60-79)", count: data.risk_distribution?.REQUIRES_REVIEW || 0, barColor: "bg-zinc-400" },
                  { label: "SUSPICIOUS (40-59)", count: data.risk_distribution?.SUSPICIOUS || 0, barColor: "bg-zinc-600" },
                  { label: "HIGH FRAUD RISK (0-39)", count: data.risk_distribution?.HIGH_FRAUD_RISK || 0, barColor: "bg-zinc-700 border border-zinc-500" },
                  {
                    label: "INCONCLUSIVE / PENDING",
                    count: Math.max(
                      data.risk_distribution?.INCONCLUSIVE || 0,
                      data.total_cases -
                        ((data.risk_distribution?.LOW_RISK || 0) +
                          (data.risk_distribution?.REQUIRES_REVIEW || 0) +
                          (data.risk_distribution?.SUSPICIOUS || 0) +
                          (data.risk_distribution?.HIGH_FRAUD_RISK || 0))
                    ),
                    barColor: "bg-amber-400/70",
                  },
                ].map((item, idx) => {
                  const pct = Math.round((item.count / data.total_cases) * 100);
                  return (
                    <div key={idx} className="space-y-1">
                      <div className="flex justify-between text-xs font-mono">
                        <span className="text-zinc-400">{item.label}</span>
                        <span className="text-white font-bold">
                          {item.count} ({pct}%)
                        </span>
                      </div>
                      <div className="w-full h-2.5 bg-zinc-900 border border-zinc-800 rounded-full overflow-hidden">
                        <div className={`h-full ${item.barColor}`} style={{ width: `${pct}%` }} />
                      </div>
                    </div>
                  );
                })}
              </div>
            ) : (
              <div className="py-8 text-center text-xs font-mono text-zinc-500">
                No database records available yet.
              </div>
            )}
          </div>

          <div className="p-6 rounded-xl bg-zinc-950 border border-zinc-800 space-y-4">
            <h3 className="text-sm font-bold font-mono text-white flex items-center space-x-2">
              <FileText className="w-4 h-4 text-zinc-300" />
              <span>DOCUMENT CLASSIFICATION VOLUMES</span>
            </h3>

            {data && data.document_type_distribution && Object.keys(data.document_type_distribution).length > 0 ? (
              <div className="space-y-3 pt-2">
                {Object.entries(data.document_type_distribution).map(([type, count], idx) => {
                  const pct = data.total_documents > 0 ? Math.round((count / data.total_documents) * 100) : 0;
                  return (
                    <div key={idx} className="space-y-1">
                      <div className="flex justify-between text-xs font-mono">
                        <span className="text-zinc-400">{type.replace(/_/g, " ")}</span>
                        <span className="text-white font-bold">
                          {count} ({pct}%)
                        </span>
                      </div>
                      <div className="w-full h-2.5 bg-zinc-900 border border-zinc-800 rounded-full overflow-hidden">
                        <div className="h-full bg-white" style={{ width: `${pct}%` }} />
                      </div>
                    </div>
                  );
                })}
              </div>
            ) : (
              <div className="py-8 text-center text-xs font-mono text-zinc-500">
                No document classification data available yet.
              </div>
            )}
          </div>
        </div>
      </div>
    </AppShell>
  );
}

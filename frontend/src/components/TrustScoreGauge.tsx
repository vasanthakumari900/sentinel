"use client";

import React from "react";

interface Props {
  score: number;
  riskLevel: string;
}

export default function TrustScoreGauge({ score, riskLevel }: Props) {
  const normalizedScore = Math.max(0, Math.min(100, score || 0));
  const radius = 68;
  const circumference = 2 * Math.PI * radius;
  const strokeDashoffset = circumference - (normalizedScore / 100) * circumference;

  let labelText = "VERIFIED / LOW RISK";
  let badgeStyle = "bg-zinc-900 text-white border-zinc-700";

  if (normalizedScore < 40 || riskLevel === "HIGH_FRAUD_RISK") {
    labelText = "HIGH FRAUD RISK";
    badgeStyle = "bg-zinc-900 text-white border-red-500/60";
  } else if (normalizedScore < 60 || riskLevel === "SUSPICIOUS") {
    labelText = "SUSPICIOUS";
    badgeStyle = "bg-zinc-900 text-white border-zinc-500";
  } else if (normalizedScore < 80 || riskLevel === "REQUIRES_REVIEW") {
    labelText = "REQUIRES REVIEW";
    badgeStyle = "bg-zinc-900 text-white border-zinc-600";
  }

  return (
    <div className="flex flex-col items-center justify-center p-6 bg-zinc-950 border border-zinc-800 rounded-xl shadow-lg">
      <div className="text-xs font-mono text-zinc-400 tracking-widest uppercase mb-3 font-semibold">
        IDENTITY TRUST SCORE
      </div>

      <div className="relative w-44 h-44 flex items-center justify-center">
        {/* SVG Radial Gauge */}
        <svg className="w-full h-full transform -rotate-90" viewBox="0 0 160 160">
          {/* Track Circle */}
          <circle
            cx="80"
            cy="80"
            r={radius}
            stroke="#27272a"
            strokeWidth="9"
            fill="transparent"
          />
          {/* Progress Circle in crisp white */}
          <circle
            cx="80"
            cy="80"
            r={radius}
            stroke="#ffffff"
            strokeWidth="9"
            strokeDasharray={circumference}
            strokeDashoffset={strokeDashoffset}
            strokeLinecap="round"
            fill="transparent"
            className="transition-all duration-700 ease-out"
          />
        </svg>

        {/* Center Score Readout */}
        <div className="absolute inset-0 flex flex-col items-center justify-center text-center">
          <span className="text-4xl font-black font-mono tracking-tight text-white">
            {normalizedScore}
          </span>
          <span className="text-[10px] font-mono text-zinc-400 uppercase">
            / 100 PTS
          </span>
        </div>
      </div>

      {/* Categorical Risk Badge */}
      <div className={`mt-4 px-4 py-1.5 rounded-full border text-xs font-mono font-bold tracking-wider ${badgeStyle}`}>
        {labelText}
      </div>

      <div className="mt-2 text-[10px] text-zinc-500 text-center font-mono">
        Multi-Layer Deterministic Aggregation
      </div>
    </div>
  );
}

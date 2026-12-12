"use client";

import React from "react";
import {
  getAssuranceDisplayMeta,
  getGaugeDisplayMeta,
  getSufficiencyStateLabel,
} from "@/lib/statusDisplay";

interface Props {
  score: number | null | undefined;
  riskLevel: string;
  authenticityAssuranceLevel?: string | null;
  evidenceSufficiencyState?: string | null;
  insufficientUsableEvidence?: boolean | null;
  insufficientForAssurance?: boolean | null;
  calibratedProbability?: boolean | null;
}

export default function TrustScoreGauge({
  score,
  riskLevel,
  authenticityAssuranceLevel,
  evidenceSufficiencyState,
  insufficientUsableEvidence,
  insufficientForAssurance,
  calibratedProbability,
}: Props) {
  const hasNumericScore = typeof score === "number" && Number.isFinite(score);
  const clampedScore = hasNumericScore ? Math.max(0, Math.min(100, score)) : 0;
  const isInsufficient = !hasNumericScore || insufficientUsableEvidence === true;

  const radius = 68;
  const circumference = 2 * Math.PI * radius;
  const strokeDashoffset = hasNumericScore
    ? circumference - (clampedScore / 100) * circumference
    : circumference;

  const { label: riskLabel, gaugeBadgeStyle } = getGaugeDisplayMeta(score, riskLevel, {
    authenticityAssuranceLevel,
    insufficientUsableEvidence,
    insufficientForAssurance,
    evidenceSufficiencyState,
  });

  const assuranceMeta = getAssuranceDisplayMeta(authenticityAssuranceLevel);
  const sufficiencyLabel = getSufficiencyStateLabel(evidenceSufficiencyState);
  const ringStroke = isInsufficient
    ? "#f59e0b"
    : assuranceMeta.isCryptographicallyVerified && riskLevel.toUpperCase() === "LOW_RISK"
    ? "#34d399"
    : "#ffffff";

  return (
    <div className="flex flex-col items-center justify-between p-6 bg-zinc-950 border border-zinc-800 rounded-xl shadow-lg space-y-4">
      <div className="text-xs font-mono text-zinc-400 tracking-widest uppercase font-semibold text-center">
        IDENTITY TRUST SCORE
      </div>

      <div className="relative w-44 h-44 flex items-center justify-center shrink-0">
        <svg className="w-full h-full transform -rotate-90" viewBox="0 0 160 160">
          <circle
            cx="80"
            cy="80"
            r={radius}
            stroke="#27272a"
            strokeWidth="9"
            fill="transparent"
          />
          <circle
            cx="80"
            cy="80"
            r={radius}
            stroke={ringStroke}
            strokeWidth="9"
            strokeDasharray={circumference}
            strokeDashoffset={strokeDashoffset}
            strokeLinecap="round"
            fill="transparent"
            className="transition-all duration-700 ease-out"
          />
        </svg>

        <div className="absolute inset-0 flex flex-col items-center justify-center text-center px-3">
          <span className="text-4xl font-black font-mono tracking-tight text-white">
            {hasNumericScore ? clampedScore : "N/A"}
          </span>
          <span className="text-[10px] font-mono text-zinc-400 uppercase mt-0.5">
            {isInsufficient ? "NOT SCORED / INSUFFICIENT" : "/ 100 INDEX"}
          </span>
        </div>
      </div>

      <div className="flex flex-col items-center space-y-2 w-full">
        <div
          className={`px-4 py-1.5 rounded-full border text-xs font-mono font-bold tracking-wider text-center ${gaugeBadgeStyle}`}
        >
          {isInsufficient && !hasNumericScore ? "NOT SCORED / INSUFFICIENT" : riskLabel}
        </div>

        <div
          className={`px-3 py-1 rounded border text-[10px] font-mono font-semibold text-center w-full ${assuranceMeta.badgeStyle}`}
        >
          ASSURANCE: {assuranceMeta.label}
        </div>
      </div>

      <div className="w-full p-3 rounded-lg bg-black border border-zinc-800/90 space-y-1.5 text-[10px] font-mono">
        <div className="flex items-center justify-between gap-2">
          <span className="text-zinc-500">SUFFICIENCY:</span>
          <span className="text-zinc-200 text-right">{sufficiencyLabel}</span>
        </div>
        <div className="flex items-center justify-between gap-2">
          <span className="text-zinc-500">USABLE EVIDENCE:</span>
          <span className={insufficientUsableEvidence === true ? "text-amber-300 font-bold" : "text-zinc-200"}>
            {insufficientUsableEvidence === true
              ? "INSUFFICIENT"
              : insufficientUsableEvidence === false
              ? "AVAILABLE"
              : "LEGACY / UNSPECIFIED"}
          </span>
        </div>
        <div className="flex items-center justify-between gap-2">
          <span className="text-zinc-500">ASSURANCE CLEARED:</span>
          <span className={insufficientForAssurance === true ? "text-amber-300" : "text-zinc-200"}>
            {insufficientForAssurance === true
              ? "INSUFFICIENT"
              : insufficientForAssurance === false
              ? "CLEARED"
              : "LEGACY / UNSPECIFIED"}
          </span>
        </div>
        <div className="flex items-center justify-between gap-2">
          <span className="text-zinc-500">PROBABILITY MODEL:</span>
          <span className="text-zinc-300">
            {calibratedProbability === true ? "CALIBRATED" : "NO (NON-PROBABILISTIC)"}
          </span>
        </div>
      </div>

      <div className="text-[10px] text-zinc-400 text-center font-mono leading-relaxed border-t border-zinc-800/80 pt-3">
        Non-probabilistic technical assessment score — not an authenticity probability or proof of issuer authenticity.
      </div>
    </div>
  );
}

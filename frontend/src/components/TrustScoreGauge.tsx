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
  const normalizedRisk = (riskLevel || "").toUpperCase();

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
    ? "#FBBF24"
    : normalizedRisk === "HIGH_FRAUD_RISK"
    ? "#F87171"
    : normalizedRisk === "SUSPICIOUS"
    ? "#FB923C"
    : normalizedRisk === "REQUIRES_REVIEW"
    ? "#FBBF24"
    : assuranceMeta.isCryptographicallyVerified && normalizedRisk === "LOW_RISK"
    ? "#22C55E"
    : "#D6B36A";

  return (
    <div className="flex flex-col items-center justify-between p-6 aurelion-glass rounded-2xl border-[#1B2D45] space-y-4">
      <div className="text-[11px] font-display font-semibold text-[#22D3EE] tracking-widest uppercase text-center">
        Identity Trust Score
        <span className="block text-[9px] font-mono font-normal tracking-normal text-[#9AA9BA]/85 normal-case mt-0.5">
          V9 additive index (distinct from Phase C Evidence Score)
        </span>
      </div>

      <div className="relative w-48 h-48 flex items-center justify-center shrink-0">
        <div
          aria-hidden="true"
          className="absolute inset-4 rounded-full opacity-25 blur-2xl pointer-events-none"
          style={{ background: ringStroke }}
        />
        <svg className="relative w-full h-full transform -rotate-90" viewBox="0 0 180 180">
          {/* Outer precision tick ring */}
          <circle
            cx="90"
            cy="90"
            r="80"
            stroke="#1B2D45"
            strokeWidth="1.25"
            strokeDasharray="2 6.38"
            fill="transparent"
          />
          <circle
            cx="90"
            cy="90"
            r={radius}
            stroke="#13233A"
            strokeWidth="9"
            fill="transparent"
          />
          <circle
            cx="90"
            cy="90"
            r={radius}
            stroke={ringStroke}
            strokeWidth="9"
            strokeDasharray={circumference}
            strokeDashoffset={strokeDashoffset}
            strokeLinecap="round"
            fill="transparent"
            className="transition-all duration-700 ease-out"
            style={{ filter: `drop-shadow(0 0 6px ${ringStroke}66)` }}
          />
        </svg>

        <div className="absolute inset-0 flex flex-col items-center justify-center text-center px-3">
          <span className="text-4xl font-display font-bold tracking-tight text-[#F5F7FA] tabular-nums">
            {hasNumericScore ? clampedScore : "N/A"}
          </span>
          <span className="text-[10px] font-mono text-[#9AA9BA] uppercase mt-0.5">
            {isInsufficient ? "NOT SCORED / INSUFFICIENT" : "/ 100 INDEX"}
          </span>
        </div>
      </div>

      <div className="flex flex-col items-center space-y-2 w-full">
        <div
          className={`px-4 py-1.5 rounded-full border text-xs font-mono font-semibold tracking-wider text-center ${gaugeBadgeStyle}`}
        >
          {isInsufficient && !hasNumericScore ? "NOT SCORED / INSUFFICIENT" : riskLabel}
        </div>

        <div
          className={`px-3 py-1 rounded-md border text-[10px] font-mono font-semibold text-center w-full ${assuranceMeta.badgeStyle}`}
        >
          ASSURANCE: {assuranceMeta.label}
        </div>
      </div>

      <div className="w-full p-3.5 rounded-xl bg-[#060E1C]/90 border border-[#1B2D45] space-y-1.5 text-[11px] font-mono">
        <div className="flex items-center justify-between gap-2">
          <span className="text-[#9AA9BA]">SUFFICIENCY:</span>
          <span className="text-[#F5F7FA] text-right">{sufficiencyLabel}</span>
        </div>
        <div className="flex items-center justify-between gap-2">
          <span className="text-[#9AA9BA]">USABLE EVIDENCE:</span>
          <span className={insufficientUsableEvidence === true ? "text-[#FBBF24] font-semibold" : "text-[#F5F7FA]"}>
            {insufficientUsableEvidence === true
              ? "INSUFFICIENT"
              : insufficientUsableEvidence === false
              ? "AVAILABLE"
              : "LEGACY / UNSPECIFIED"}
          </span>
        </div>
        <div className="flex items-center justify-between gap-2">
          <span className="text-[#9AA9BA]">ASSURANCE CLEARED:</span>
          <span className={insufficientForAssurance === true ? "text-[#FBBF24]" : "text-[#F5F7FA]"}>
            {insufficientForAssurance === true
              ? "INSUFFICIENT"
              : insufficientForAssurance === false
              ? "CLEARED"
              : "LEGACY / UNSPECIFIED"}
          </span>
        </div>
        <div className="flex items-center justify-between gap-2">
          <span className="text-[#9AA9BA]">PROBABILITY MODEL:</span>
          <span className="text-[#CBD5E1]">
            {calibratedProbability === true ? "CALIBRATED" : "NO (NON-PROBABILISTIC)"}
          </span>
        </div>
      </div>

      <div className="text-[11px] text-[#9AA9BA] text-center leading-relaxed border-t border-[#1B2D45] pt-3">
        Non-probabilistic technical assessment score — not an authenticity probability or proof of issuer authenticity.
      </div>
    </div>
  );
}

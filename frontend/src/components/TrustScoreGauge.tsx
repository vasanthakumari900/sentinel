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
    ? "#F59E0B"
    : normalizedRisk === "HIGH_FRAUD_RISK"
    ? "#EF4444"
    : normalizedRisk === "SUSPICIOUS"
    ? "#F59E0B"
    : normalizedRisk === "REQUIRES_REVIEW"
    ? "#F59E0B"
    : assuranceMeta.isCryptographicallyVerified && normalizedRisk === "LOW_RISK"
    ? "#10B981"
    : "#3B82F6";

  return (
    <div className="flex flex-col items-center justify-between p-6 bg-[#172438] border border-[#24354F] rounded-xl shadow-sm space-y-4">
      <div className="text-[11px] font-semibold text-[#94A3B8] tracking-widest uppercase text-center">
        Identity Trust Score
      </div>

      <div className="relative w-44 h-44 flex items-center justify-center shrink-0">
        <svg className="w-full h-full transform -rotate-90" viewBox="0 0 160 160">
          <circle
            cx="80"
            cy="80"
            r={radius}
            stroke="#24354F"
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
          <span className="text-4xl font-bold font-mono tracking-tight text-[#F8FAFC]">
            {hasNumericScore ? clampedScore : "N/A"}
          </span>
          <span className="text-[10px] font-mono text-[#94A3B8] uppercase mt-0.5">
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

      <div className="w-full p-3.5 rounded-lg bg-[#0F1A2C] border border-[#24354F] space-y-1.5 text-[11px] font-mono">
        <div className="flex items-center justify-between gap-2">
          <span className="text-[#94A3B8]">SUFFICIENCY:</span>
          <span className="text-[#F8FAFC] text-right">{sufficiencyLabel}</span>
        </div>
        <div className="flex items-center justify-between gap-2">
          <span className="text-[#94A3B8]">USABLE EVIDENCE:</span>
          <span className={insufficientUsableEvidence === true ? "text-[#F59E0B] font-semibold" : "text-[#F8FAFC]"}>
            {insufficientUsableEvidence === true
              ? "INSUFFICIENT"
              : insufficientUsableEvidence === false
              ? "AVAILABLE"
              : "LEGACY / UNSPECIFIED"}
          </span>
        </div>
        <div className="flex items-center justify-between gap-2">
          <span className="text-[#94A3B8]">ASSURANCE CLEARED:</span>
          <span className={insufficientForAssurance === true ? "text-[#F59E0B]" : "text-[#F8FAFC]"}>
            {insufficientForAssurance === true
              ? "INSUFFICIENT"
              : insufficientForAssurance === false
              ? "CLEARED"
              : "LEGACY / UNSPECIFIED"}
          </span>
        </div>
        <div className="flex items-center justify-between gap-2">
          <span className="text-[#94A3B8]">PROBABILITY MODEL:</span>
          <span className="text-[#CBD5E1]">
            {calibratedProbability === true ? "CALIBRATED" : "NO (NON-PROBABILISTIC)"}
          </span>
        </div>
      </div>

      <div className="text-[11px] text-[#94A3B8] text-center leading-relaxed border-t border-[#24354F] pt-3">
        Non-probabilistic technical assessment score — not an authenticity probability or proof of issuer authenticity.
      </div>
    </div>
  );
}

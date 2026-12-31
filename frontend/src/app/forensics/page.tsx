"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import AppShell from "@/components/AppShell";
import { useFacilityWorld } from "@/components/world/FacilityWorldContext";
import { SpatialWorkspaceLayout } from "@/components/world/SpatialWorkspaceLayout";
import {
  Info,
  ScanSearch,
  Waves,
  CopyCheck,
  Activity,
  FileCheck2,
  GitCompareArrows,
  ChevronDown,
  ChevronUp,
  ArrowRight,
} from "lucide-react";

export default function ForensicsHubPage() {
  const [expandedIdx, setExpandedIdx] = useState<Record<number, boolean>>({});
  const { setRoomSlice, registerSelectHandler } = useFacilityWorld();

  useEffect(() => {
    setRoomSlice("forensics", { mode: "methodology" });
    registerSelectHandler((id) => {
      const idx = Number(id);
      if (!Number.isNaN(idx) && idx >= 0 && idx < 6) {
        setExpandedIdx({ [idx]: true });
      }
    });
    return () => registerSelectHandler(null);
  }, [setRoomSlice, registerSelectHandler]);

  const toggleFormula = (idx: number) => {
    setExpandedIdx((prev) => ({ ...prev, [idx]: !prev[idx] }));
  };

  const technologies = [
    {
      title: "Error Level Analysis (ELA)",
      badge: "Uncalibrated Recompression Heuristic",
      badgeClass: "bg-[#FBBF24]/15 text-[#FBBF24] border-[#FBBF24]/40",
      icon: ScanSearch,
      desc: "Re-compresses evidence at 90% JPEG quality to measure pixel-difference variance across compression blocks. Used as an uncalibrated visual screening heuristic; neither elevated variance nor an absence of ELA anomalies constitutes proof of manipulation or document authenticity.",
      formula: "Δ = |I_original - I_recompressed| × Scale",
    },
    {
      title: "Noise Inconsistency Analysis",
      badge: "Diagnostic Telemetry (Weight 0.0)",
      badgeClass: "bg-[#64748B]/15 text-[#CBD5E1] border-[#64748B]/40",
      icon: Waves,
      desc: "Diagnostic telemetry only — scoring weight 0.0. Partitions an image into a sliding 32×32 grid to inspect high-frequency residual variance. Retained purely for analyst inspection and excluded from the Identity Trust Score until calibrated.",
      formula: "σ_noise = std(I - MedianBlur(I, 3))",
    },
    {
      title: "Copy-Move & Cloning Detection",
      badge: "Diagnostic Telemetry (Weight 0.0)",
      badgeClass: "bg-[#64748B]/15 text-[#CBD5E1] border-[#64748B]/40",
      icon: CopyCheck,
      desc: "Diagnostic telemetry only — scoring weight 0.0. Extracts ORB feature descriptors and inspects intra-image keypoint distances for candidate visual duplication signals. Results are uncalibrated diagnostic telemetry only and do not contribute points to the Identity Trust Score.",
      formula: "Matches = BFMatcher(ORB_descriptors, k=2)",
    },
    {
      title: "2D Fast Fourier Transform (FFT) Spectrum",
      badge: "Uncalibrated Spectral Heuristic",
      badgeClass: "bg-[#FBBF24]/15 text-[#FBBF24] border-[#FBBF24]/40",
      icon: Activity,
      desc: "Uncalibrated heuristic indicator analyzing 2D spatial frequency power distributions and azimuthal variance on consented selfie portraits. Spectral spikes are heuristic indicators only — not calibrated probabilities, deepfake proof, or active ONNX classification unless configured and executed.",
      formula: "F(u,v) = ∬ f(x,y) e^(-j2π(ux+vy)) dx dy",
    },
    {
      title: "ICAO Doc 9303 MRZ Checksums",
      badge: "Non-Cryptographic Syntax Check",
      badgeClass: "bg-[#3B82F6]/15 text-[#93C5FD] border-[#3B82F6]/40",
      icon: FileCheck2,
      desc: "ICAO Doc 9303 check-digit syntax validation (non-cryptographic). Verifies modulus-10 check digits for travel-document formats (TD1, TD2, TD3) across document numbers, birth dates, and expiration dates. Valid check digits confirm syntactic consistency only and do not establish document authenticity or ICAO Passive Authentication.",
      formula: "CheckDigit = (∑ CharVal(c_i) × Weight(i % 3)) mod 10",
    },
    {
      title: "Cross-Document Token Reconciler",
      badge: "Local OCR Consistency Check",
      badgeClass: "bg-[#22C55E]/15 text-[#34D399] border-[#22C55E]/40",
      icon: GitCompareArrows,
      desc: "Normalizes extracted names, dates of birth, and document identifiers across submitted documents to surface internal contradictions. OCR text agreement reflects local text consistency only and does not prove issuer authenticity or document genuineness.",
      formula: "Agreement = strict_id_match ∧ normalized_date_match ∧ token_reconcile(OCR)",
    },
  ];

  return (
    <AppShell>
      <SpatialWorkspaceLayout
        room="forensics"
        title="AI Document Forensics Lab"
        hint="Click any 3D optical layer console to inspect its formula & weight disclosure"
      >
        <div className="space-y-4">
        <div className="space-y-1">
          <div className="text-[10px] font-mono text-[#60A5FA] tracking-[0.16em] uppercase">
            Forensic Research &amp; Methodology
          </div>
          <h1 className="font-display text-lg font-bold text-[#F5F7FA] tracking-tight">
            AI Document Forensics Lab
          </h1>
          <p className="text-[11px] text-[#9AA9BA]">
            Click any 3D station in the lab to inspect formulas and scoring weights.
          </p>
        </div>

        <div className="p-3.5 rounded-xl bg-[#0C1828] border border-[#1B2D45] flex flex-wrap items-center justify-between gap-3 text-xs font-mono text-[#9AA9BA]">
          <div className="flex items-start space-x-3 flex-1 min-w-[240px]">
            <Info className="w-4 h-4 text-[#D6B36A] shrink-0 mt-0.5" />
            <span>
              Methodology reference only — live per-case diagnostic outputs execute inside individual screening dossiers. Noise Inconsistency and ORB Copy-Move carry scoring weight 0.0 (diagnostic telemetry only), and none of these standalone modules verify cryptographic issuer signatures.
            </span>
          </div>
          <Link
            href="/history"
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-[#07111F] hover:bg-[#1B2D45] border border-[#263B56] text-[#F5F7FA] text-[11px] font-semibold transition-colors shrink-0"
          >
            <span>Open Case Dossiers</span>
            <ArrowRight className="w-3.5 h-3.5" />
          </Link>
        </div>

        <div className="grid grid-cols-1 gap-3.5">
          {technologies.map((tech, idx) => {
            const Icon = tech.icon;
            const isOpen = Boolean(expandedIdx[idx]);
            return (
              <div
                key={idx}
                className="p-6 rounded-xl bg-[#0C1828] border border-[#1B2D45] space-y-4 hover:border-[#D6B36A]/45 transition-colors flex flex-col"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2.5">
                    <div className="w-8 h-8 rounded-lg bg-[#07111F] border border-[#1B2D45] flex items-center justify-center text-[#D6B36A] shrink-0">
                      <Icon className="w-4 h-4" aria-hidden="true" />
                    </div>
                    <span className="text-xs font-mono font-bold text-[#9AA9BA] uppercase tracking-wider">
                      LAYER {idx + 1}
                    </span>
                  </div>
                  <span className={`text-[10px] font-mono px-2 py-0.5 rounded border font-semibold ${tech.badgeClass}`}>
                    {tech.badge}
                  </span>
                </div>

                <h3 className="text-lg font-bold text-white font-mono">{tech.title}</h3>
                <p className="text-xs text-[#9AA9BA] leading-relaxed font-sans flex-1">{tech.desc}</p>

                <div className="rounded-lg bg-[#07111F] border border-[#1B2D45] overflow-hidden">
                  <button
                    type="button"
                    onClick={() => toggleFormula(idx)}
                    aria-expanded={isOpen}
                    className="w-full px-3 py-2 flex items-center justify-between text-[11px] font-mono text-[#CBD5E1] hover:text-[#F5F7FA] transition-colors"
                  >
                    <span className="uppercase tracking-wider">Technical Formula &amp; Model</span>
                    {isOpen ? <ChevronUp className="w-3.5 h-3.5 text-[#D6B36A]" /> : <ChevronDown className="w-3.5 h-3.5 text-[#9AA9BA]" />}
                  </button>
                  {isOpen && (
                    <div className="px-3 pb-3 pt-1 border-t border-[#1B2D45] font-mono text-xs text-[#F0D9A3] break-words">
                      <code>{tech.formula}</code>
                    </div>
                  )}
                </div>
              </div>
            );
          })}
        </div>
        </div>
      </SpatialWorkspaceLayout>
    </AppShell>
  );
}

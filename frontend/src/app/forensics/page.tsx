"use client";

import React from "react";
import AppShell from "@/components/AppShell";
import { Info } from "lucide-react";

export default function ForensicsHubPage() {
  const technologies = [
    {
      title: "Error Level Analysis (ELA)",
      badge: "Uncalibrated Recompression Heuristic",
      desc: "Re-compresses evidence at 90% JPEG quality to measure pixel-difference variance across compression blocks. Used as an uncalibrated visual screening heuristic; neither elevated variance nor an absence of ELA anomalies constitutes proof of manipulation or document authenticity.",
      formula: "Δ = |I_original - I_recompressed| × Scale",
    },
    {
      title: "Noise Inconsistency Analysis",
      badge: "Diagnostic Telemetry (Weight 0.0)",
      desc: "Diagnostic telemetry only — scoring weight 0.0. Partitions an image into a sliding 32×32 grid to inspect high-frequency residual variance. Retained purely for analyst inspection and excluded from the Identity Trust Score until calibrated.",
      formula: "σ_noise = std(I - MedianBlur(I, 3))",
    },
    {
      title: "Copy-Move & Cloning Detection",
      badge: "Diagnostic Telemetry (Weight 0.0)",
      desc: "Diagnostic telemetry only — scoring weight 0.0. Extracts ORB feature descriptors and inspects intra-image keypoint distances for candidate visual duplication signals. Results are uncalibrated diagnostic telemetry only and do not contribute points to the Identity Trust Score.",
      formula: "Matches = BFMatcher(ORB_descriptors, k=2)",
    },
    {
      title: "2D Fast Fourier Transform (FFT) Spectrum",
      badge: "Uncalibrated Spectral Heuristic",
      desc: "Uncalibrated heuristic indicator analyzing 2D spatial frequency power distributions and azimuthal variance on consented selfie portraits. Spectral spikes are heuristic indicators only — not calibrated probabilities, deepfake proof, or active ONNX classification unless configured and executed.",
      formula: "F(u,v) = ∬ f(x,y) e^(-j2π(ux+vy)) dx dy",
    },
    {
      title: "ICAO Doc 9303 MRZ Checksums",
      badge: "Non-Cryptographic Syntax Check",
      desc: "ICAO Doc 9303 check-digit syntax validation (non-cryptographic). Verifies modulus-10 check digits for travel-document formats (TD1, TD2, TD3) across document numbers, birth dates, and expiration dates. Valid check digits confirm syntactic consistency only and do not establish document authenticity or ICAO Passive Authentication.",
      formula: "CheckDigit = (∑ CharVal(c_i) × Weight(i % 3)) mod 10",
    },
    {
      title: "Cross-Document Token Reconciler",
      badge: "Local OCR Consistency Check",
      desc: "Normalizes extracted names, dates of birth, and document identifiers across submitted documents to surface internal contradictions. OCR text agreement reflects local text consistency only and does not prove issuer authenticity or document genuineness.",
      formula: "Agreement = strict_id_match ∧ normalized_date_match ∧ token_reconcile(OCR)",
    },
  ];

  return (
    <AppShell>
      <div className="max-w-6xl mx-auto space-y-6">
        <div className="border-b border-[#24354F] pb-4">
          <div className="text-[11px] font-mono text-[#94A3B8] tracking-widest uppercase">
            FORENSIC RESEARCH &amp; INSPECTION METHODOLOGY
          </div>
          <h1 className="text-2xl font-black text-white tracking-wide">AI Document Forensics Hub</h1>
          <p className="text-xs text-[#94A3B8] mt-1">
            Technical overview of heuristic, syntactic, and diagnostic inspection layers in SENTINEL ID.
          </p>
        </div>

        <div className="p-3.5 rounded-lg bg-[#172438] border border-[#24354F] flex items-start space-x-3 text-xs font-mono text-[#94A3B8]">
          <Info className="w-4 h-4 text-[#94A3B8] shrink-0 mt-0.5" />
          <span>
            Heuristic and syntactic checks support screening review and consistency triage only. Noise Inconsistency and ORB Copy-Move carry scoring weight 0.0 (diagnostic telemetry only), and none of these standalone modules verify cryptographic issuer signatures.
          </span>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
          {technologies.map((tech, idx) => (
            <div
              key={idx}
              className="p-6 rounded-xl bg-[#172438] border border-[#24354F] space-y-4 hover:border-[#334B6E] transition"
            >
              <div className="flex items-center justify-between">
                <span className="text-xs font-mono font-bold text-[#94A3B8] uppercase tracking-wider">
                  LAYER {idx + 1}
                </span>
                <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-[#0F1A2C] text-[#E2E8F0] border border-[#334B6E]">
                  {tech.badge}
                </span>
              </div>

              <h3 className="text-lg font-bold text-white font-mono">{tech.title}</h3>
              <p className="text-xs text-[#94A3B8] leading-relaxed font-sans">{tech.desc}</p>

              <div className="p-3 bg-[#0F1A2C] border border-[#24354F] rounded font-mono text-xs text-[#E2E8F0]">
                <span className="text-[#94A3B8] text-[10px] block uppercase">MATHEMATICAL MODEL:</span>
                <code>{tech.formula}</code>
              </div>
            </div>
          ))}
        </div>
      </div>
    </AppShell>
  );
}

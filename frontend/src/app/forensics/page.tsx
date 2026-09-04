"use client";

import React from "react";
import AppShell from "@/components/AppShell";
import {
  Microscope,
  Layers,
  Cpu,
  Fingerprint,
  Scan,
  ShieldCheck,
  Binary,
  Maximize2
} from "lucide-react";

export default function ForensicsHubPage() {
  const technologies = [
    {
      title: "Error Level Analysis (ELA)",
      badge: "Pixel-Difference Variance",
      desc: "Re-compresses evidence at 90% JPEG quality to compute absolute difference matrices. Digital alterations, text splicing, and inserted seals exhibit starkly elevated error rates due to differing compression histories.",
      formula: "Δ = |I_original - I_recompressed| × Scale",
    },
    {
      title: "Noise Inconsistency Analysis",
      badge: "Spatial Sensor Noise",
      desc: "Partitions document into a sliding 32×32 grid to evaluate high-frequency noise variance. Images spliced from disparate camera sensors or online generators demonstrate discontinuous noise standard deviations across tiles.",
      formula: "σ_noise = std(I - MedianBlur(I, 3))",
    },
    {
      title: "Copy-Move & Cloning Detection",
      badge: "ORB Keypoint Matching",
      desc: "Extracts scale and rotation-invariant feature descriptors. Evaluates intra-image spatial distances to detect cloned stamps, duplicated signatures, and replicated date digits with high precision.",
      formula: "Matches = BFMatcher(ORB_descriptors, k=2)",
    },
    {
      title: "2D Fast Fourier Transform (FFT) Spectrum",
      badge: "Generative Grid Artifacts",
      desc: "Analyzes 2D spatial frequency power distributions. Transposed convolutions in GAN and diffusion face generators leave characteristic periodic spikes in high-frequency azimuthal bands.",
      formula: "F(u,v) = ∬ f(x,y) e^(-j2π(ux+vy)) dx dy",
    },
    {
      title: "ICAO Doc 9303 MRZ Checksums",
      badge: "Modulus 10 Weights [7, 3, 1]",
      desc: "Cryptographic validation of passport and travel document machine-readable zones (TD1, TD2, TD3). Verifies check digits against document numbers, birth dates, and expiration dates.",
      formula: "CheckDigit = (∑ CharVal(c_i) × Weight(i % 3)) mod 10",
    },
    {
      title: "Cross-Document Token Reconciler",
      badge: "Entity Discrepancy Matching",
      desc: "Normalizes Indian name variations, abbreviations, and initials (e.g. 'THARUN B S' vs 'Tharun B.S.') using Jaccard token intersections and SequenceMatcher algorithms.",
      formula: "Similarity = max(Jaccard(tokens), SequenceRatio(s1, s2))",
    },
  ];

  return (
    <AppShell>
      <div className="max-w-6xl mx-auto space-y-6">
        {/* Header */}
        <div className="border-b border-zinc-800 pb-4">
          <div className="text-[11px] font-mono text-zinc-400 tracking-widest uppercase">
            FORENSIC RESEARCH & ALGORITHMIC ARCHITECTURE
          </div>
          <h1 className="text-2xl font-black text-white tracking-wide">
            AI Document Forensics Hub
          </h1>
          <p className="text-xs text-zinc-400 mt-1">
            Technical overview of the algorithmic inspection engines powering SENTINEL ID.
          </p>
        </div>

        {/* Technology Cards Grid */}
        <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
          {technologies.map((tech, idx) => (
            <div
              key={idx}
              className="p-6 rounded-xl bg-zinc-950 border border-zinc-800 space-y-4 hover:border-zinc-600 transition"
            >
              <div className="flex items-center justify-between">
                <span className="text-xs font-mono font-bold text-zinc-400 uppercase tracking-wider">
                  LAYER {idx + 1}
                </span>
                <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-zinc-900 text-zinc-200 border border-zinc-700">
                  {tech.badge}
                </span>
              </div>

              <h3 className="text-lg font-bold text-white font-mono">{tech.title}</h3>
              <p className="text-xs text-zinc-400 leading-relaxed font-sans">{tech.desc}</p>

              <div className="p-3 bg-black border border-zinc-800 rounded font-mono text-xs text-zinc-200">
                <span className="text-zinc-500 text-[10px] block uppercase">MATHEMATICAL MODEL:</span>
                <code>{tech.formula}</code>
              </div>
            </div>
          ))}
        </div>
      </div>
    </AppShell>
  );
}

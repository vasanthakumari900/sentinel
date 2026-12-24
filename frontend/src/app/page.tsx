"use client";

import React, { useState } from "react";
import Link from "next/link";
import {
  ShieldAlert,
  ArrowRight,
  Sparkles,
  Fingerprint,
  FileSearch,
  CheckCircle2,
  AlertTriangle
} from "lucide-react";

export default function LandingPage() {
  const [activeStep, setActiveStep] = useState(0);

  const pipelineSteps = [
    { title: "UPLOAD", desc: "User submits identity document (Aadhaar, PAN, Passport, DL) + optional live selfie capture (explicit consent required)." },
    { title: "VALIDATE", desc: "Binary signature validation confirms JPEG/PNG/WEBP/PDF headers and enforces size and dimension limits." },
    { title: "PREPROCESS", desc: "Image quality checks capture Laplacian blur variance and pixel quality telemetry separately from identity scoring." },
    { title: "OCR EXTRACTION", desc: "Extracts visible text and structured fields (stream or OCR readability confidence is not proof of authenticity)." },
    { title: "FORENSICS", desc: "Runs uncalibrated Error Level Analysis (ELA) plus Noise Inconsistency and ORB Copy-Move diagnostic telemetry (weight 0.0)." },
    { title: "FACE SIMILARITY", desc: "Optional consented 1:1 HOG/grayscale cosine similarity heuristic (uncalibrated; does not independently establish biometric identity)." },
    { title: "QR / MRZ", desc: "Conditionally decodes 2D barcodes and runs non-cryptographic ICAO Doc 9303 modulus-10 MRZ check-digit syntax validation." },
    { title: "CROSS-CHECK", desc: "Strict identifier normalization, date parsing, and multi-document consistency reconciliation." },
    { title: "RISK ENGINE", desc: "Computes an explainable 0–100 non-probabilistic Identity Trust Score, 3 score dimensions, and an explicit Authenticity Assurance Level." },
    { title: "INTEGRITY LEDGER", desc: "Hashes file bytes (SHA-256) into an internal sequential hash-chain ledger (confirms prior byte ingestion only, not external blockchain or issuer proof)." },
    { title: "DOSSIER", desc: "Exports an evidence-based PDF screening dossier detailing individual check outcomes, exclusions, and disclaimers." },
  ];

  return (
    <div className="min-h-screen bg-[#0B1220] text-[#F8FAFC] selection:bg-[#3B82F6] selection:text-white">
      {/* Top Header */}
      <header className="border-b border-[#24354F] bg-[#0B1220]/90 backdrop-blur sticky top-0 z-50">
        <div className="max-w-7xl mx-auto px-6 h-16 flex items-center justify-between">
          <div className="flex items-center space-x-3">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img
              src="/sentinel-logo.png"
              alt="SENTINEL ID Logo"
              className="w-9 h-9 rounded-lg border border-[#24354F] bg-[#0F1A2C] object-contain p-0.5 shrink-0"
            />
            <div>
              <div className="font-bold text-white text-base tracking-widest">SENTINEL ID</div>
              <div className="text-[10px] text-[#06B6D4]/90 font-mono tracking-widest uppercase">
                Enterprise &amp; Campus Identity Screening
              </div>
            </div>
          </div>

          <div className="flex items-center space-x-4">
            <Link
              href="/verify"
              className="text-xs font-mono text-[#94A3B8] hover:text-[#F8FAFC] px-3 py-1.5 transition hidden sm:inline-block"
            >
              CHECK FILE HASH
            </Link>
            <Link
              href="/dashboard"
              className="flex items-center space-x-2 px-3 sm:px-4 py-2 rounded bg-[#3B82F6] hover:bg-[#2563EB] text-white text-xs font-bold font-mono tracking-wider whitespace-nowrap shrink-0 transition"
            >
              <span>ACCESS CONSOLE</span>
              <ArrowRight className="w-3.5 h-3.5" />
            </Link>
          </div>
        </div>
      </header>

      {/* Hero Section */}
      <section className="relative overflow-hidden pt-20 pb-24 border-b border-[#24354F]">
        <div className="absolute inset-0 cyber-grid opacity-20 pointer-events-none" />
        <div className="max-w-5xl mx-auto px-6 text-center relative z-10">
          <div className="inline-flex items-center space-x-2 px-3.5 py-1.5 rounded-full border border-[#334B6E] bg-[#0F1A2C] text-[#CBD5E1] text-xs font-mono mb-6">
            <Sparkles className="w-3.5 h-3.5 text-[#06B6D4]" />
            <span>AI-BASED FAKE IDENTITY & DOCUMENT SCREENING SYSTEM</span>
          </div>

          <h1 className="text-4xl sm:text-6xl font-black tracking-tight text-white leading-tight">
            SENTINEL ID
            <span className="block mt-2 text-[#94A3B8] font-normal">
              Intelligence for a Safer Tomorrow
            </span>
          </h1>

          <p className="mt-6 text-base sm:text-lg text-[#CBD5E1] max-w-3xl mx-auto leading-relaxed font-sans">
            Evidence-based document screening for triage and investigator review.
            Combines OCR field extraction, uncalibrated forensic heuristics, conditional QR consistency and non-cryptographic ICAO MRZ syntax checks,
            and internal SHA-256 hash-chain logging — with <span className="text-white font-semibold">zero fabricated mock data</span>.
          </p>

          <div className="mt-10 flex flex-wrap justify-center gap-4">
            <Link
              href="/screening/new"
              className="px-6 py-3 rounded bg-[#3B82F6] hover:bg-[#2563EB] text-white font-mono font-bold text-xs tracking-wider shadow-lg flex items-center space-x-2 transition"
            >
              <Fingerprint className="w-4 h-4" />
              <span>START LIVE SCREENING</span>
            </Link>
            <Link
              href="/verify"
              className="px-6 py-3 rounded bg-[#0F1A2C] hover:bg-[#24354F] border border-[#334B6E] text-[#E2E8F0] font-mono text-xs tracking-wider flex items-center space-x-2 transition"
            >
              <FileSearch className="w-4 h-4 text-white" />
              <span>CHECK INTERNAL FILE LEDGER</span>
            </Link>
          </div>

          {/* Quick Metrics Banner */}
          <div className="mt-16 grid grid-cols-2 md:grid-cols-4 gap-4 max-w-4xl mx-auto text-left">
            {[
              { label: "SCORING DIMENSIONS", val: "3 Dimensions", sub: "Coverage, Technical, Consistency" },
              { label: "TRUST SCORE", val: "0 — 100", sub: "Non-Probabilistic Assessment Index" },
              { label: "INTEGRITY LEDGER", val: "SHA-256", sub: "Internal Hash-Chain Logging" },
              { label: "EVIDENCE POLICY", val: "No Mock Data", sub: "Diagnostic & Heuristic Scope" },
            ].map((stat, i) => (
              <div key={i} className="p-4 rounded-xl bg-[#172438] border border-[#24354F]">
                <div className="text-[10px] font-mono text-[#94A3B8] tracking-wider uppercase">{stat.label}</div>
                <div className="text-2xl font-black text-white mt-1 font-mono">{stat.val}</div>
                <div className="text-[11px] text-[#94A3B8] mt-0.5">{stat.sub}</div>
              </div>
            ))}
          </div>

          <div className="mt-6 max-w-4xl mx-auto p-4 rounded-xl bg-[#172438]/90 border border-[#24354F] text-left text-xs font-mono text-[#94A3B8] leading-relaxed">
            <span className="text-[#E2E8F0] font-bold">ASSESSMENT SCOPE &amp; LIMITATIONS: </span>
            The Identity Trust Score is a non-probabilistic technical assessment index, not a calibrated authenticity probability. ELA, HOG face similarity, and 2D FFT are uncalibrated heuristics; Noise Inconsistency and ORB Copy-Move carry scoring weight 0.0 (diagnostic only); ICAO MRZ check digits are non-cryptographic syntax checks; and internal SHA-256 hash-chain logging is not equivalent to external blockchain authentication or issuer proof.
          </div>
        </div>
      </section>

      {/* Problem & Solution */}
      <section className="py-20 border-b border-[#24354F] bg-[#172438]">
        <div className="max-w-6xl mx-auto px-6">
          <div className="text-center mb-14">
            <span className="text-xs font-mono text-[#94A3B8] tracking-widest uppercase">PROBLEM STATEMENT SIH26188</span>
            <h2 className="text-3xl font-bold text-white mt-2">The Counterfeit Identity Crisis</h2>
            <p className="text-sm text-[#94A3B8] max-w-2xl mx-auto mt-2">
              Sophisticated document tampering, photo swapping, and synthetic deepfake images challenge law enforcement and border agencies.
            </p>
          </div>

          <div className="grid md:grid-cols-2 gap-8">
            <div className="p-6 rounded-xl bg-[#0F1A2C] border border-[#24354F]">
              <div className="flex items-center space-x-3 text-[#CBD5E1] mb-4 font-mono font-bold text-sm">
                <AlertTriangle className="w-5 h-5 text-white" />
                <span>CURRENT SCREENING VULNERABILITIES</span>
              </div>
              <ul className="space-y-3 text-sm text-[#94A3B8]">
                <li className="flex items-start space-x-2">
                  <span className="text-white font-bold">•</span>
                  <span>Human inspectors miss spliced text and subtle digital photo recompression artifacts.</span>
                </li>
                <li className="flex items-start space-x-2">
                  <span className="text-white font-bold">•</span>
                  <span>Traditional systems treat documents as isolated silos without cross-document reconciliation.</span>
                </li>
                <li className="flex items-start space-x-2">
                  <span className="text-white font-bold">•</span>
                  <span>Suspected synthetic portraits or recompression artifacts require cautious heuristic triage rather than unproven assumptions.</span>
                </li>
                <li className="flex items-start space-x-2">
                  <span className="text-white font-bold">•</span>
                  <span>Unstructured screening without hash-chained audit logs hinders post-screening evidence traceability.</span>
                </li>
              </ul>
            </div>

            <div className="p-6 rounded-xl bg-[#0F1A2C] border border-[#24354F]">
              <div className="flex items-center space-x-3 text-white mb-4 font-mono font-bold text-sm">
                <CheckCircle2 className="w-5 h-5 text-white" />
                <span>THE SENTINEL ID APPROACH</span>
              </div>
              <ul className="space-y-3 text-sm text-[#CBD5E1]">
                <li className="flex items-start space-x-2">
                  <span className="text-white font-bold">•</span>
                  <span>Uncalibrated ELA heatmaps alongside weight-0.0 Noise and ORB diagnostic telemetry support analyst inspection without phantom score inflation.</span>
                </li>
                <li className="flex items-start space-x-2">
                  <span className="text-white font-bold">•</span>
                  <span>Automated token and strict identifier reconciliation surfaces local contradictions across multiple documents.</span>
                </li>
                <li className="flex items-start space-x-2">
                  <span className="text-white font-bold">•</span>
                  <span>2D FFT azimuthal inspection computes uncalibrated spectral heuristic telemetry on consented portraits rather than claiming synthetic-face proof.</span>
                </li>
                <li className="flex items-start space-x-2">
                  <span className="text-white font-bold">•</span>
                  <span>Uploaded bytes are SHA-256 fingerprinted into an internal sequential hash-chain ledger (distinct from external blockchain authentication or document authenticity proof).</span>
                </li>
              </ul>
            </div>
          </div>
        </div>
      </section>

      {/* Interactive System Flow */}
      <section className="py-20 border-b border-[#24354F]">
        <div className="max-w-6xl mx-auto px-6">
          <div className="text-center mb-12">
            <span className="text-xs font-mono text-[#94A3B8] tracking-widest uppercase">SYSTEM ARCHITECTURE</span>
            <h2 className="text-3xl font-bold text-white mt-2">End-to-End Processing Architecture</h2>
            <p className="text-sm text-[#94A3B8] max-w-2xl mx-auto mt-2">
              Every pipeline stage records explicit execution, missing, heuristic, and review states without synthetic or simulated scores.
            </p>
          </div>

          {/* Interactive Stepper */}
          <div className="flex flex-wrap items-center justify-center gap-2 mb-8">
            {pipelineSteps.map((step, idx) => (
              <button
                key={idx}
                onClick={() => setActiveStep(idx)}
                className={`px-3 py-1.5 rounded text-xs font-mono transition-all ${
                  activeStep === idx
                    ? "bg-[#3B82F6] text-white font-bold shadow-md scale-105"
                    : "bg-[#0F1A2C] text-[#94A3B8] hover:text-[#F8FAFC] border border-[#24354F]"
                }`}
              >
                {step.title}
              </button>
            ))}
          </div>

          {/* Active Step Card */}
          <div className="p-8 rounded-2xl bg-[#172438] border border-[#24354F] max-w-2xl mx-auto text-center shadow-md">
            <div className="text-[#94A3B8] font-mono text-xs uppercase tracking-wider mb-1">
              PIPELINE STAGE {activeStep + 1} OF {pipelineSteps.length}
            </div>
            <h3 className="text-2xl font-bold text-white font-mono">{pipelineSteps[activeStep].title}</h3>
            <p className="text-sm text-[#CBD5E1] mt-3 leading-relaxed font-sans">
              {pipelineSteps[activeStep].desc}
            </p>
          </div>
        </div>
      </section>

      {/* Footer */}
      <footer className="py-8 bg-[#0F1A2C] border-t border-[#24354F] text-center text-xs font-mono text-[#94A3B8]">
        <div className="max-w-6xl mx-auto px-6 flex flex-col sm:flex-row items-center justify-between gap-4">
          <div className="flex items-center space-x-2">
            <ShieldAlert className="w-4 h-4 text-white" />
            <span className="text-[#E2E8F0] font-bold">SENTINEL ID</span>
            <span>— Ministry of Home Affairs | SIH26188</span>
          </div>
          <div>
            Built with Next.js, FastAPI, OpenCV, and internal SHA-256 / HMAC-SHA256 integrity chains.
          </div>
        </div>
      </footer>
    </div>
  );
}

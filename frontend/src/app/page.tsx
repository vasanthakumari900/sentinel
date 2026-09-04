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
    { title: "UPLOAD", desc: "User submits identity document (Aadhaar, PAN, Passport, DL) + optional live selfie capture." },
    { title: "VALIDATE", desc: "Binary signature validation confirms true JPEG/PNG/WEBP/PDF headers and enforces size limits." },
    { title: "PREPROCESS", desc: "Resolution calibration, Laplacian blur variance check, and noise floor estimation." },
    { title: "OCR EXTRACTION", desc: "Deep neural OCR (EasyOCR/PyMuPDF) extracts visible text and structured fields." },
    { title: "FORENSICS", desc: "Error Level Analysis (ELA), grid noise variance, and ORB copy-move clone detection." },
    { title: "FACE MATCHING", desc: "Normalized structural face embedding extraction and cosine similarity verification." },
    { title: "QR / MRZ", desc: "Decodes 2D barcode payload and verifies ICAO Doc 9303 modulus-10 check digits." },
    { title: "CROSS-CHECK", desc: "Multi-document fuzzy token reconciliation (Name, DOB, Document IDs)." },
    { title: "RISK ENGINE", desc: "Weighted rule aggregation engine calculates transparent 0-100 Identity Trust Score." },
    { title: "BLOCKCHAIN", desc: "Generates SHA-256 fingerprint and records tamper-evident cryptographic ledger entry." },
    { title: "DOSSIER", desc: "Exports high-assurance, tamper-evident PDF forensic screening dossier." },
  ];

  return (
    <div className="min-h-screen bg-black text-zinc-100 selection:bg-white selection:text-black">
      {/* Top Header */}
      <header className="border-b border-zinc-800 bg-black/90 backdrop-blur sticky top-0 z-50">
        <div className="max-w-7xl mx-auto px-6 h-16 flex items-center justify-between">
          <div className="flex items-center space-x-3">
            <div className="w-8 h-8 rounded bg-white flex items-center justify-center text-black font-bold shadow-sm">
              <ShieldAlert className="w-5 h-5 text-black" />
            </div>
            <div>
              <div className="font-bold text-white text-base tracking-widest">SENTINEL ID</div>
              <div className="text-[10px] text-zinc-400 font-mono tracking-widest uppercase">
                MINISTRY OF HOME AFFAIRS • SIH26188
              </div>
            </div>
          </div>

          <div className="flex items-center space-x-4">
            <Link
              href="/verify"
              className="text-xs font-mono text-zinc-400 hover:text-white px-3 py-1.5 transition hidden sm:inline-block"
            >
              VERIFY DOCUMENT
            </Link>
            <Link
              href="/dashboard"
              className="flex items-center space-x-2 px-4 py-2 rounded bg-white hover:bg-zinc-200 text-black text-xs font-bold font-mono tracking-wider transition"
            >
              <span>ACCESS CONSOLE</span>
              <ArrowRight className="w-3.5 h-3.5" />
            </Link>
          </div>
        </div>
      </header>

      {/* Hero Section */}
      <section className="relative overflow-hidden pt-20 pb-24 border-b border-zinc-800">
        <div className="absolute inset-0 cyber-grid opacity-20 pointer-events-none" />
        <div className="max-w-5xl mx-auto px-6 text-center relative z-10">
          <div className="inline-flex items-center space-x-2 px-3.5 py-1.5 rounded-full border border-zinc-700 bg-zinc-900 text-zinc-300 text-xs font-mono mb-6">
            <Sparkles className="w-3.5 h-3.5 text-white" />
            <span>AI-BASED FAKE IDENTITY & DOCUMENT SCREENING SYSTEM</span>
          </div>

          <h1 className="text-4xl sm:text-6xl font-black tracking-tight text-white leading-tight">
            SENTINEL ID
            <span className="block mt-2 text-zinc-400 font-normal">
              Intelligence for a Safer Tomorrow
            </span>
          </h1>

          <p className="mt-6 text-base sm:text-lg text-zinc-300 max-w-3xl mx-auto leading-relaxed font-sans">
            Multi-layer forensic screening engineered for high-assurance identity verification.
            Combines digital image forensics, deep neural OCR, biometric facial consistency, ICAO MRZ checksums,
            and cryptographic blockchain integrity records — with <span className="text-white font-semibold">zero mock data</span>.
          </p>

          <div className="mt-10 flex flex-wrap justify-center gap-4">
            <Link
              href="/screening/new"
              className="px-6 py-3 rounded bg-white hover:bg-zinc-200 text-black font-mono font-bold text-xs tracking-wider shadow-lg flex items-center space-x-2 transition"
            >
              <Fingerprint className="w-4 h-4" />
              <span>START LIVE SCREENING</span>
            </Link>
            <Link
              href="/verify"
              className="px-6 py-3 rounded bg-zinc-900 hover:bg-zinc-800 border border-zinc-700 text-zinc-200 font-mono text-xs tracking-wider flex items-center space-x-2 transition"
            >
              <FileSearch className="w-4 h-4 text-white" />
              <span>VERIFY EXISTING DOCUMENT</span>
            </Link>
          </div>

          {/* Quick Metrics Banner */}
          <div className="mt-16 grid grid-cols-2 md:grid-cols-4 gap-4 max-w-4xl mx-auto text-left">
            {[
              { label: "AI FORENSIC LAYERS", val: "6 Pillars", sub: "ELA, Noise, FFT, MRZ" },
              { label: "TRUST SCORE", val: "0 — 100", sub: "Deterministic & Explainable" },
              { label: "LEDGER SECURITY", val: "SHA-256", sub: "Tamper-Evident Proofs" },
              { label: "ACCURACY POLICY", val: "100% Real", sub: "Strictly Zero Mock Data" },
            ].map((stat, i) => (
              <div key={i} className="p-4 rounded-xl bg-zinc-950 border border-zinc-800">
                <div className="text-[10px] font-mono text-zinc-500 tracking-wider uppercase">{stat.label}</div>
                <div className="text-2xl font-black text-white mt-1 font-mono">{stat.val}</div>
                <div className="text-[11px] text-zinc-400 mt-0.5">{stat.sub}</div>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* Problem & Solution */}
      <section className="py-20 border-b border-zinc-800 bg-zinc-950">
        <div className="max-w-6xl mx-auto px-6">
          <div className="text-center mb-14">
            <span className="text-xs font-mono text-zinc-500 tracking-widest uppercase">PROBLEM STATEMENT SIH26188</span>
            <h2 className="text-3xl font-bold text-white mt-2">The Counterfeit Identity Crisis</h2>
            <p className="text-sm text-zinc-400 max-w-2xl mx-auto mt-2">
              Sophisticated document tampering, photo swapping, and synthetic deepfake images challenge law enforcement and border agencies.
            </p>
          </div>

          <div className="grid md:grid-cols-2 gap-8">
            <div className="p-6 rounded-xl bg-black border border-zinc-800">
              <div className="flex items-center space-x-3 text-zinc-300 mb-4 font-mono font-bold text-sm">
                <AlertTriangle className="w-5 h-5 text-white" />
                <span>CURRENT SCREENING VULNERABILITIES</span>
              </div>
              <ul className="space-y-3 text-sm text-zinc-400">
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
                  <span>AI-generated synthetic faces (GAN/Diffusion) easily bypass basic liveness checks.</span>
                </li>
                <li className="flex items-start space-x-2">
                  <span className="text-white font-bold">•</span>
                  <span>Absence of immutable cryptographic audit trails permits post-screening evidence tampering.</span>
                </li>
              </ul>
            </div>

            <div className="p-6 rounded-xl bg-black border border-zinc-800">
              <div className="flex items-center space-x-3 text-white mb-4 font-mono font-bold text-sm">
                <CheckCircle2 className="w-5 h-5 text-white" />
                <span>THE SENTINEL ID SOLUTION</span>
              </div>
              <ul className="space-y-3 text-sm text-zinc-300">
                <li className="flex items-start space-x-2">
                  <span className="text-white font-bold">•</span>
                  <span>Pixel-level Error Level Analysis (ELA) and noise inconsistency heatmaps reveal digital splicing.</span>
                </li>
                <li className="flex items-start space-x-2">
                  <span className="text-white font-bold">•</span>
                  <span>Automated token reconciliation normalizes and matches identity fields across multiple proofs.</span>
                </li>
                <li className="flex items-start space-x-2">
                  <span className="text-white font-bold">•</span>
                  <span>2D Fast Fourier Transform (FFT) detects periodic spectral artifacts characteristic of synthetic AI faces.</span>
                </li>
                <li className="flex items-start space-x-2">
                  <span className="text-white font-bold">•</span>
                  <span>Every document is cryptographically fingerprinted (SHA-256) into a tamper-evident blockchain ledger.</span>
                </li>
              </ul>
            </div>
          </div>
        </div>
      </section>

      {/* Interactive System Flow */}
      <section className="py-20 border-b border-zinc-800">
        <div className="max-w-6xl mx-auto px-6">
          <div className="text-center mb-12">
            <span className="text-xs font-mono text-zinc-500 tracking-widest uppercase">SYSTEM ARCHITECTURE</span>
            <h2 className="text-3xl font-bold text-white mt-2">End-to-End Processing Architecture</h2>
            <p className="text-sm text-zinc-400 max-w-2xl mx-auto mt-2">
              Every step executes real deterministic algorithms without placeholders or simulated data.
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
                    ? "bg-white text-black font-bold shadow-md scale-105"
                    : "bg-zinc-900 text-zinc-400 hover:text-white border border-zinc-800"
                }`}
              >
                {step.title}
              </button>
            ))}
          </div>

          {/* Active Step Card */}
          <div className="p-8 rounded-2xl bg-zinc-950 border border-zinc-800 max-w-2xl mx-auto text-center shadow-xl">
            <div className="text-zinc-500 font-mono text-xs uppercase tracking-wider mb-1">
              PIPELINE STAGE {activeStep + 1} OF {pipelineSteps.length}
            </div>
            <h3 className="text-2xl font-bold text-white font-mono">{pipelineSteps[activeStep].title}</h3>
            <p className="text-sm text-zinc-300 mt-3 leading-relaxed font-sans">
              {pipelineSteps[activeStep].desc}
            </p>
          </div>
        </div>
      </section>

      {/* Footer */}
      <footer className="py-8 bg-black border-t border-zinc-900 text-center text-xs font-mono text-zinc-500">
        <div className="max-w-6xl mx-auto px-6 flex flex-col sm:flex-row items-center justify-between gap-4">
          <div className="flex items-center space-x-2">
            <ShieldAlert className="w-4 h-4 text-white" />
            <span className="text-zinc-200 font-bold">SENTINEL ID</span>
            <span>— Ministry of Home Affairs | SIH26188</span>
          </div>
          <div>
            Built with Next.js, FastAPI, OpenCV, PyTorch, and Cryptographic Blockchain Ledgers.
          </div>
        </div>
      </footer>
    </div>
  );
}

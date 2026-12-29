"use client";

import React, { useState } from "react";
import Link from "next/link";
import {
  ArrowRight,
  ChevronRight,
  FileSearch,
  Fingerprint,
  KeyRound,
  Lock,
  ScanLine,
  ScrollText,
  ShieldCheck,
  Sparkles,
  UserCheck,
  Scale,
} from "lucide-react";

const CAPABILITIES = [
  {
    icon: ScanLine,
    title: "Intelligent Document Screening",
    desc: "Binary signature checks, boundary preprocessing, OCR text extraction, and conditional QR/MRZ syntax validation across supported identity documents.",
    accent: "text-[#D6B36A]",
  },
  {
    icon: Fingerprint,
    title: "Biometric Verification",
    desc: "Consent-gated 1:1 selfie comparison with explicit withdrawal, legal-hold preservation, and transparent reporting of uncalibrated heuristic scope.",
    accent: "text-[#55D6C2]",
  },
  {
    icon: Scale,
    title: "Evidence-Based Trust Assessment",
    desc: "Explainable 0–100 non-probabilistic assessment index decomposed across Coverage, Technical Validity, and Cross-Document Consistency.",
    accent: "text-[#D6B36A]",
  },
  {
    icon: ShieldCheck,
    title: "Digital Evidence Integrity",
    desc: "Encrypted evidence storage with SHA-256 byte fingerprinting, sequential internal hash-chain logging, and HMAC-signed audit trail verification.",
    accent: "text-[#55D6C2]",
  },
];

const WORKFLOW_STAGES = [
  {
    step: "01",
    title: "Document Upload",
    detail: "Submit Aadhaar, PAN, Passport, or Driving Licence files plus optional consented selfie capture.",
  },
  {
    step: "02",
    title: "Document Preprocessing",
    detail: "Signature validation, perspective correction, resolution checks, and blur telemetry run before extraction.",
  },
  {
    step: "03",
    title: "Identity Verification",
    detail: "OCR parsing, conditional QR decoding, non-cryptographic MRZ check digits, and optional face heuristic.",
  },
  {
    step: "04",
    title: "Evidence Assessment",
    detail: "Cross-document normalization reconciles identifiers while keeping uncalibrated diagnostics transparent.",
  },
  {
    step: "05",
    title: "Trust Score",
    detail: "Deterministic 0–100 technical index records evidence coverage, missing signals, and assurance bounds.",
  },
  {
    step: "06",
    title: "Screening Decision",
    detail: "Immutable PASS, REVIEW, or FAIL outcomes support human adjudication, dual-control review, and PDF dossiers.",
  },
];

const SECURITY_PILLARS = [
  {
    icon: KeyRound,
    title: "Authentication",
    desc: "Two-step sign-in combines bcrypt password verification with single-use six-digit email OTP and optional TOTP MFA.",
  },
  {
    icon: UserCheck,
    title: "Role-Based Access",
    desc: "Least-privilege separation across Standard Account, Verification Officer, Investigator, and Administrator scopes.",
  },
  {
    icon: Lock,
    title: "Evidence Integrity",
    desc: "AES-256-GCM encrypted file storage with immutable SHA-256 hashes recorded inside the internal sequential ledger.",
  },
  {
    icon: ScrollText,
    title: "Audit Verification",
    desc: "Tamper-evident HMAC-SHA256 chained audit records track logins, denials, decisions, overrides, and exports.",
  },
];

export default function LandingPage() {
  const [activeStage, setActiveStage] = useState(0);

  return (
    <div className="min-h-screen bg-[#0A1422] text-[#F5F7FA]">
      {/* Header */}
      <header className="sticky top-0 z-50 border-b border-[#243449] bg-[#0A1422]/90 backdrop-blur-md">
        <div className="max-w-7xl mx-auto px-5 sm:px-8 h-16 flex items-center justify-between gap-4">
          <Link href="/" className="flex items-center space-x-3 min-w-0">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img
              src="/sentinel-logo.png"
              alt="SENTINEL ID Logo"
              className="w-9 h-9 rounded-lg border border-[#D6B36A]/35 bg-[#101C2C] object-contain p-0.5 mix-blend-lighten shrink-0"
            />
            <div className="min-w-0">
              <div className="font-bold text-[#F5F7FA] text-sm sm:text-base tracking-[0.16em] leading-none truncate">
                SENTINEL ID
              </div>
              <div className="text-[11px] text-[#55D6C2] font-medium tracking-wider uppercase mt-0.5 truncate">
                Identity Intelligence Platform
              </div>
            </div>
          </Link>

          <nav className="hidden md:flex items-center gap-6 text-xs font-medium text-[#9AA9BA]" aria-label="Landing navigation">
            <a href="#capabilities" className="hover:text-[#F0D9A3] transition-colors">
              Capabilities
            </a>
            <a href="#workflow" className="hover:text-[#F0D9A3] transition-colors">
              Workflow
            </a>
            <a href="#security" className="hover:text-[#F0D9A3] transition-colors">
              Security
            </a>
            <Link href="/verify" className="hover:text-[#55D6C2] transition-colors">
              Check File Hash
            </Link>
          </nav>

          <div className="flex items-center gap-2.5 shrink-0">
            <Link
              href="/login"
              className="px-3.5 py-2 rounded-lg border border-[#D6B36A]/35 bg-[#101C2C] hover:bg-[#1B2A3C] text-[#F0D9A3] text-xs font-medium whitespace-nowrap transition-colors"
            >
              Sign In
            </Link>
            <Link
              href="/dashboard"
              className="hidden sm:inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-[#D6B36A] hover:bg-[#F0D9A3] text-[#0A1422] text-xs font-semibold whitespace-nowrap transition-colors shadow-[0_6px_18px_-8px_rgba(214,179,106,0.55)]"
            >
              <span>Console</span>
              <ArrowRight className="w-3.5 h-3.5" aria-hidden="true" />
            </Link>
          </div>
        </div>
      </header>

      {/* Hero Section */}
      <section className="relative overflow-hidden aurelion-hero-bg border-b border-[#243449]">
        <div className="absolute inset-0 aurelion-grid opacity-30 pointer-events-none" aria-hidden="true" />
        {/* Elegant sweeping champagne gold decorative curves */}
        <svg
          aria-hidden="true"
          viewBox="0 0 1440 620"
          fill="none"
          preserveAspectRatio="none"
          className="absolute inset-0 w-full h-full pointer-events-none opacity-65"
        >
          <path d="M-40 540 C280 390 660 610 1480 210" stroke="#D6B36A" strokeOpacity="0.22" strokeWidth="1.4" />
          <path d="M-40 580 C340 430 780 620 1480 280" stroke="#55D6C2" strokeOpacity="0.14" strokeWidth="1.1" />
          <path d="M880 -20 C980 180 1200 220 1480 140" stroke="#F0D9A3" strokeOpacity="0.14" strokeWidth="1.2" />
        </svg>

        <div className="max-w-7xl mx-auto px-5 sm:px-8 py-16 sm:py-20 lg:py-24 grid lg:grid-cols-12 gap-10 lg:gap-8 items-center relative z-10">
          <div className="lg:col-span-6 space-y-6">
            <div className="inline-flex items-center gap-2 px-3.5 py-1.5 rounded-full border border-[#D6B36A]/40 bg-[#101C2C]/85 text-[#F0D9A3] text-xs font-medium">
              <Sparkles className="w-3.5 h-3.5 text-[#D6B36A] shrink-0" aria-hidden="true" />
              <span>Evidence-Based Identity &amp; Document Screening</span>
            </div>

            <h1 className="text-4xl sm:text-5xl xl:text-[56px] font-extrabold tracking-tight text-[#F5F7FA] leading-[1.08]">
              Intelligent Identity.{" "}
              <span className="block bg-gradient-to-r from-[#F0D9A3] via-[#D6B36A] to-[#A98B51] bg-clip-text text-transparent mt-1">
                Trusted Verification.
              </span>
            </h1>

            <p className="text-sm sm:text-base text-[#9AA9BA] max-w-xl leading-relaxed">
              An institutional identity screening and forensic evidence workspace built for verification desks, HR onboarding teams, and campus admissions offices. Every outcome separates extracted facts, syntax checks, and uncalibrated diagnostics — never fabricated scores.
            </p>

            <div className="flex flex-wrap items-center gap-3.5 pt-2">
              <a
                href="#capabilities"
                className="inline-flex items-center gap-2 px-6 py-3 rounded-xl bg-[#D6B36A] hover:bg-[#F0D9A3] text-[#0A1422] font-semibold text-sm transition-colors shadow-[0_10px_24px_-10px_rgba(214,179,106,0.65)]"
              >
                <span>Explore Platform</span>
                <ArrowRight className="w-4 h-4" aria-hidden="true" />
              </a>
              <Link
                href="/login"
                className="inline-flex items-center gap-2 px-6 py-3 rounded-xl bg-[#1B2A3C]/85 hover:bg-[#243449] border border-[#D6B36A]/40 text-[#F5F7FA] font-medium text-sm transition-colors"
              >
                <KeyRound className="w-4 h-4 text-[#D6B36A]" aria-hidden="true" />
                <span>Sign In</span>
              </Link>
              <Link
                href="/verify"
                className="inline-flex items-center gap-1.5 px-3 py-2 text-xs font-medium text-[#55D6C2] hover:text-[#F5F7FA] transition-colors"
              >
                <FileSearch className="w-3.5 h-3.5" aria-hidden="true" />
                <span>Check File Hash</span>
              </Link>
            </div>

            <div className="grid grid-cols-3 gap-4 pt-6 max-w-lg border-t border-[#243449]">
              <div>
                <div className="text-lg sm:text-xl font-bold text-[#F0D9A3] tabular-nums">0–100</div>
                <div className="text-[11px] text-[#9AA9BA]">Technical Index</div>
              </div>
              <div>
                <div className="text-lg sm:text-xl font-bold text-[#55D6C2]">SHA-256</div>
                <div className="text-[11px] text-[#9AA9BA]">Internal Chain</div>
              </div>
              <div>
                <div className="text-lg sm:text-xl font-bold text-[#F5F7FA]">3 Tiers</div>
                <div className="text-[11px] text-[#9AA9BA]">Pass / Review / Fail</div>
              </div>
            </div>
          </div>

          <div className="lg:col-span-6 flex items-center justify-center">
            <div className="relative w-full max-w-[540px] animate-aurelion-float">
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img
                src="/images/sentinel/hero-identity-security.svg"
                alt="Digital identity shield with fingerprint verification and scanned document"
                className="w-full h-auto object-contain drop-shadow-[0_24px_48px_rgba(4,10,20,0.6)]"
              />
            </div>
          </div>
        </div>
      </section>

      {/* Section 1 — Platform Capabilities */}
      <section id="capabilities" className="py-16 sm:py-20 bg-[#101C2C] border-b border-[#243449]">
        <div className="max-w-7xl mx-auto px-5 sm:px-8">
          <div className="max-w-2xl mb-12">
            <div className="text-xs font-semibold tracking-[0.18em] uppercase text-[#D6B36A]">
              Platform Capabilities
            </div>
            <h2 className="text-2xl sm:text-3xl font-bold text-[#F5F7FA] mt-2 tracking-tight">
              Structured Assurance Across Every Verification Layer
            </h2>
            <p className="text-sm text-[#9AA9BA] mt-2.5 leading-relaxed">
              Four core operational pillars keep extraction, review decisions, and evidence custody explainable and auditable.
            </p>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-5">
            {CAPABILITIES.map((item) => {
              const Icon = item.icon;
              return (
                <div
                  key={item.title}
                  className="p-6 rounded-2xl bg-[#1B2A3C] border border-[#243449] aurelion-card-glow flex flex-col gap-4"
                >
                  <div className="w-11 h-11 rounded-xl bg-[#101C2C] border border-[#D6B36A]/30 flex items-center justify-center">
                    <Icon className={`w-5 h-5 ${item.accent}`} aria-hidden="true" />
                  </div>
                  <div className="space-y-2">
                    <h3 className="text-[15px] font-semibold text-[#F5F7FA] tracking-tight">
                      {item.title}
                    </h3>
                    <p className="text-xs sm:text-[13px] text-[#9AA9BA] leading-relaxed">
                      {item.desc}
                    </p>
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      </section>

      {/* Section 2 — Verification Workflow */}
      <section id="workflow" className="py-16 sm:py-20 bg-[#0A1422] border-b border-[#243449]">
        <div className="max-w-7xl mx-auto px-5 sm:px-8">
          <div className="text-center max-w-2xl mx-auto mb-12">
            <div className="text-xs font-semibold tracking-[0.18em] uppercase text-[#55D6C2]">
              Verification Workflow
            </div>
            <h2 className="text-2xl sm:text-3xl font-bold text-[#F5F7FA] mt-2 tracking-tight">
              From Intake to Auditable Screening Decision
            </h2>
            <p className="text-sm text-[#9AA9BA] mt-2.5 leading-relaxed">
              Select any stage below to inspect how evidence progresses deterministically through the platform.
            </p>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-6 gap-3 mb-6">
            {WORKFLOW_STAGES.map((stage, idx) => {
              const active = idx === activeStage;
              return (
                <button
                  key={stage.step}
                  type="button"
                  onClick={() => setActiveStage(idx)}
                  aria-pressed={active}
                  className={`relative p-4 rounded-xl border text-left transition-all ${
                    active
                      ? "bg-[#1B2A3C] border-[#D6B36A]/70 shadow-[0_10px_24px_-12px_rgba(214,179,106,0.35)]"
                      : "bg-[#101C2C] border-[#243449] hover:border-[#D6B36A]/35"
                  }`}
                >
                  <div className={`text-[11px] font-mono font-semibold ${active ? "text-[#D6B36A]" : "text-[#55D6C2]"}`}>
                    STAGE {stage.step}
                  </div>
                  <div className="text-xs sm:text-[13px] font-semibold text-[#F5F7FA] mt-1 leading-snug">
                    {stage.title}
                  </div>
                  {idx < WORKFLOW_STAGES.length - 1 && (
                    <ChevronRight
                      className="hidden lg:block w-4 h-4 text-[#A98B51]/60 absolute -right-2.5 top-1/2 -translate-y-1/2 z-10 bg-[#0A1422] rounded-full"
                      aria-hidden="true"
                    />
                  )}
                </button>
              );
            })}
          </div>

          <div className="max-w-3xl mx-auto p-6 sm:p-7 rounded-2xl bg-[#1B2A3C] border border-[#D6B36A]/35 text-center">
            <div className="text-[11px] font-mono uppercase tracking-[0.18em] text-[#D6B36A]">
              Step {WORKFLOW_STAGES[activeStage].step} of 06
            </div>
            <h3 className="text-lg sm:text-xl font-bold text-[#F5F7FA] mt-1.5">
              {WORKFLOW_STAGES[activeStage].title}
            </h3>
            <p className="text-sm text-[#9AA9BA] mt-2 leading-relaxed">
              {WORKFLOW_STAGES[activeStage].detail}
            </p>
          </div>
        </div>
      </section>

      {/* Section 3 — Security and Integrity */}
      <section id="security" className="py-16 sm:py-20 bg-[#101C2C] border-b border-[#243449]">
        <div className="max-w-7xl mx-auto px-5 sm:px-8 grid lg:grid-cols-12 gap-10 items-center">
          <div className="lg:col-span-5 flex justify-center">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img
              src="/images/sentinel/evidence-integrity.svg"
              alt=""
              aria-hidden="true"
              className="w-full max-w-[380px] h-auto object-contain"
            />
          </div>

          <div className="lg:col-span-7 space-y-6">
            <div>
              <div className="text-xs font-semibold tracking-[0.18em] uppercase text-[#D6B36A]">
                Security &amp; Integrity
              </div>
              <h2 className="text-2xl sm:text-3xl font-bold text-[#F5F7FA] mt-2 tracking-tight">
                Engineered for Evidence Accountability
              </h2>
              <p className="text-sm text-[#9AA9BA] mt-2.5 leading-relaxed">
                Security controls operate continuously around every session, uploaded file, review decision, and administrative event.
              </p>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              {SECURITY_PILLARS.map((pillar) => {
                const Icon = pillar.icon;
                return (
                  <div
                    key={pillar.title}
                    className="p-5 rounded-xl bg-[#1B2A3C] border border-[#243449] space-y-2"
                  >
                    <div className="flex items-center gap-2.5">
                      <Icon className="w-4 h-4 text-[#55D6C2] shrink-0" aria-hidden="true" />
                      <h3 className="text-sm font-semibold text-[#F5F7FA]">{pillar.title}</h3>
                    </div>
                    <p className="text-xs sm:text-[13px] text-[#9AA9BA] leading-relaxed">
                      {pillar.desc}
                    </p>
                  </div>
                );
              })}
            </div>

            <div className="p-4 rounded-xl bg-[#0A1422]/75 border border-[#243449] text-xs text-[#9AA9BA] leading-relaxed">
              <span className="text-[#F0D9A3] font-semibold">Assessment Scope Notice: </span>
              Identity Trust Scores are non-probabilistic technical assessment indices, not proof of issuer authenticity. ELA, HOG face similarity, and 2D FFT are uncalibrated heuristics; ICAO MRZ check digits are non-cryptographic syntax checks; and the internal SHA-256 hash chain is distinct from external blockchain anchoring.
            </div>
          </div>
        </div>
      </section>

      {/* Section 4 — Call to Action */}
      <section className="py-16 sm:py-20 aurelion-hero-bg">
        <div className="max-w-4xl mx-auto px-5 sm:px-8 text-center space-y-6">
          <div className="aurelion-gold-divider max-w-xs mx-auto" aria-hidden="true" />
          <h2 className="text-2xl sm:text-4xl font-bold text-[#F5F7FA] tracking-tight">
            Ready to Begin Evidence-Based Screening?
          </h2>
          <p className="text-sm sm:text-base text-[#9AA9BA] max-w-2xl mx-auto leading-relaxed">
            Authorized operators and registered accounts can sign in with email OTP verification to screen documents, inspect dossiers, and audit integrity records.
          </p>
          <div className="flex flex-wrap justify-center gap-3.5 pt-2">
            <Link
              href="/login"
              className="inline-flex items-center gap-2 px-6 py-3 rounded-xl bg-[#D6B36A] hover:bg-[#F0D9A3] text-[#0A1422] font-semibold text-sm transition-colors shadow-[0_10px_24px_-10px_rgba(214,179,106,0.6)]"
            >
              <span>Sign In to Platform</span>
              <ArrowRight className="w-4 h-4" aria-hidden="true" />
            </Link>
            <Link
              href="/register"
              className="inline-flex items-center gap-2 px-6 py-3 rounded-xl bg-[#1B2A3C] hover:bg-[#243449] border border-[#D6B36A]/40 text-[#F5F7FA] font-medium text-sm transition-colors"
            >
              <span>Create Account</span>
            </Link>
          </div>
        </div>
      </section>

      {/* Footer */}
      <footer className="py-8 bg-[#0A1422] border-t border-[#243449]">
        <div className="max-w-7xl mx-auto px-5 sm:px-8 flex flex-col sm:flex-row items-center justify-between gap-4 text-xs text-[#9AA9BA]">
          <div className="flex items-center gap-2.5">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img
              src="/sentinel-logo.png"
              alt=""
              aria-hidden="true"
              className="w-6 h-6 rounded object-contain mix-blend-lighten"
            />
            <span className="font-semibold tracking-[0.14em] text-[#F5F7FA]">SENTINEL ID</span>
            <span className="text-[#718096]">•</span>
            <span>Digital Identity Screening &amp; Integrity Workspace</span>
          </div>
          <div className="flex items-center gap-5">
            <Link href="/login" className="hover:text-[#F0D9A3] transition-colors">
              Sign In
            </Link>
            <Link href="/register" className="hover:text-[#F0D9A3] transition-colors">
              Register
            </Link>
            <Link href="/verify" className="hover:text-[#55D6C2] transition-colors">
              Hash Lookup
            </Link>
          </div>
        </div>
      </footer>
    </div>
  );
}

"use client";

import React, { useCallback, useState } from "react";
import dynamic from "next/dynamic";
import Link from "next/link";
import {
  ArrowRight,
  ChevronLeft,
  ChevronRight,
  FileSearch,
  Fingerprint,
  KeyRound,
  Layers,
  Lock,
  ScanLine,
  Scale,
  ScrollText,
  ShieldCheck,
  UserCheck,
} from "lucide-react";
import { LandingNavbar } from "./LandingNavbar";
import { SceneFallback } from "@/components/three/SceneFallback";
import { PIPELINE_STAGES } from "@/components/three/pipelineStages";
import type { LayerMode } from "@/components/three/HeroSecurityScene";
import { useScrollReveal } from "@/components/three/useScrollReveal";

const HeroSecurityScene = dynamic(
  () => import("@/components/three/HeroSecurityScene"),
  {
    ssr: false,
    loading: () => <SceneFallback reason="loading" />,
  }
);

const PipelineStageScene = dynamic(
  () => import("@/components/three/PipelineStageScene"),
  {
    ssr: false,
    loading: () => (
      <div className="w-full h-[260px] sm:h-[340px] lg:h-[400px] rounded-2xl border border-[#1B2D45] bg-[#060E1C]/80 flex items-center justify-center text-xs font-mono text-[#9AA9BA]">
        Initializing 3D pipeline view…
      </div>
    ),
  }
);

const LAYER_CONTROLS: { id: LayerMode; label: string }[] = [
  { id: "assembled", label: "Assembled" },
  { id: "exploded", label: "Explode Layers" },
  { id: "ocr", label: "OCR ROI" },
  { id: "mrz", label: "MRZ / QR" },
  { id: "integrity", label: "Integrity Mesh" },
];

const CAPABILITIES = [
  {
    icon: ScanLine,
    title: "Intelligent Document Screening",
    desc: "Binary signature validation, boundary preprocessing, structured OCR extraction, and conditional QR/MRZ syntax checks across supported identity documents.",
    accent: "text-[#22D3EE]",
    ring: "border-[#22D3EE]/30",
  },
  {
    icon: Fingerprint,
    title: "Consent-Gated Biometrics",
    desc: "1:1 selfie comparison governed by explicit consent capture, withdrawal, legal-hold controls, and clear disclosure of uncalibrated heuristic scope.",
    accent: "text-[#60A5FA]",
    ring: "border-[#60A5FA]/30",
  },
  {
    icon: Scale,
    title: "Evidence-Based Trust Index",
    desc: "Explainable 0–100 non-probabilistic assessment index separating Coverage, Technical Validity, Consistency, and unavailable external verification channels.",
    accent: "text-[#D6B36A]",
    ring: "border-[#D6B36A]/30",
  },
  {
    icon: ShieldCheck,
    title: "Cryptographic Evidence Custody",
    desc: "AES-256-GCM encrypted file storage with SHA-256 byte fingerprinting, sequential internal hash-chain logging, and HMAC-signed audit trails.",
    accent: "text-[#55D6C2]",
    ring: "border-[#55D6C2]/30",
  },
];

const SECURITY_PILLARS = [
  {
    icon: KeyRound,
    title: "Two-Step Authentication",
    desc: "Bcrypt password verification paired with single-use six-digit email OTP challenges and optional TOTP MFA for privileged staff.",
  },
  {
    icon: UserCheck,
    title: "Least-Privilege RBAC",
    desc: "Isolated authorization across Standard Account, Verification Officer, Investigator, and Administrator scopes with strict case separation.",
  },
  {
    icon: Lock,
    title: "Encrypted Evidence Integrity",
    desc: "Immutable SHA-256 digests recorded inside the internal sequential ledger alongside AES-256-GCM encryption at rest.",
  },
  {
    icon: ScrollText,
    title: "Tamper-Evident Audit Chain",
    desc: "HMAC-SHA256 chained audit records capture sign-ins, access denials, automated decisions, human adjudications, and exports.",
  },
];

export function AurelionLandingExperience() {
  const [layerMode, setLayerMode] = useState<LayerMode>("exploded");
  const [activeStage, setActiveStage] = useState(0);
  const [heroWebGLReady, setHeroWebGLReady] = useState<boolean | null>(null);

  const handleWebGLStatus = useCallback((ready: boolean) => {
    setHeroWebGLReady(ready);
  }, []);

  const [capRef, capVisible] = useScrollReveal<HTMLElement>(0.1);
  const [pipeRef, pipeVisible] = useScrollReveal<HTMLElement>(0.08);
  const [secRef, secVisible] = useScrollReveal<HTMLElement>(0.1);
  const [ctaRef, ctaVisible] = useScrollReveal<HTMLElement>(0.12);

  const currentStage = PIPELINE_STAGES[activeStage];

  const stepStage = (delta: number) => {
    setActiveStage((prev) => (prev + delta + PIPELINE_STAGES.length) % PIPELINE_STAGES.length);
  };

  return (
    <div className="min-h-screen bg-[#040812] text-[#F5F7FA] overflow-x-clip">
      <LandingNavbar />

      {/* HERO — AURELION 3D */}
      <section className="relative aurelion-3d-stage-bg border-b border-[#1B2D45] overflow-hidden">
        <div className="absolute inset-0 aurelion-depth-grid opacity-60 pointer-events-none" aria-hidden="true" />
        {/* Restrained architectural depth arcs */}
        <svg
          aria-hidden="true"
          viewBox="0 0 1440 680"
          fill="none"
          preserveAspectRatio="none"
          className="absolute inset-0 w-full h-full pointer-events-none opacity-45"
        >
          <path d="M-80 590 C280 410 680 650 1520 190" stroke="#06B6D4" strokeOpacity="0.24" strokeWidth="1.2" />
          <path d="M-40 640 C360 470 760 660 1480 265" stroke="#3B82F6" strokeOpacity="0.18" strokeWidth="1.0" />
          <path d="M840 -20 C980 180 1210 230 1500 130" stroke="#D6B36A" strokeOpacity="0.18" strokeWidth="1.0" />
        </svg>

        <div className="relative z-10 max-w-7xl mx-auto px-5 sm:px-8 pt-5 pb-8 sm:pt-12 sm:pb-16 lg:pt-20 lg:pb-20 grid lg:grid-cols-12 gap-5 sm:gap-8 lg:gap-6 items-center">
          <div className="lg:col-span-6 space-y-3.5 sm:space-y-5">
            <div className="inline-flex items-center gap-2 px-3 py-1.5 rounded-full aurelion-glass text-[10px] sm:text-[11px] font-mono uppercase tracking-[0.1em] sm:tracking-[0.14em] text-[#E6FBFF]">
              <span className="w-1.5 h-1.5 rounded-full bg-[#22D3EE] shrink-0" aria-hidden="true" />
              <span className="sm:hidden">AURELION 3D • Evidence Intelligence</span>
              <span className="hidden sm:inline">AURELION 3D • Intelligence Beyond Verification</span>
            </div>

            <h1 className="font-display text-[32px] sm:text-5xl xl:text-[56px] font-bold tracking-[-0.025em] leading-[1.06] text-[#F8FAFC]">
              Identity Screening.{" "}
              <span className="block mt-1 aurelion-neon-cyan">
                Engineered in Evidence.
              </span>
            </h1>

            <p className="text-[14px] sm:text-[15px] lg:text-base text-[#CBD5E1] max-w-xl leading-relaxed">
              An institutional identity and document intelligence platform built for verification desks, compliance reviewers, and academic screening teams. Every outcome separates extracted facts, syntax checks, and uncalibrated forensic diagnostics — never fabricated scores.
            </p>

            <div className="flex flex-wrap items-center gap-2.5 sm:gap-3 pt-0.5 sm:pt-1">
              <a
                href="#pipeline"
                className="inline-flex items-center gap-2 px-5 py-2.5 sm:px-6 sm:py-3 rounded-xl bg-[#D6B36A] hover:bg-[#F0D9A3] text-[#040812] font-semibold text-xs sm:text-sm transition-colors shadow-[0_12px_28px_-12px_rgba(214,179,106,0.65)]"
              >
                <span>Explore Pipeline</span>
                <ArrowRight className="w-4 h-4" aria-hidden="true" />
              </a>
              <Link
                href="/login"
                className="inline-flex items-center gap-2 px-5 py-2.5 sm:px-6 sm:py-3 rounded-xl aurelion-glass hover:border-[#22D3EE]/45 text-[#F5F7FA] font-medium text-xs sm:text-sm transition-colors"
              >
                <KeyRound className="w-4 h-4 text-[#22D3EE]" aria-hidden="true" />
                <span>Sign In</span>
              </Link>
              <Link
                href="/register"
                className="hidden sm:inline-flex items-center gap-1.5 px-4 py-3 text-xs font-medium text-[#E6FBFF] hover:text-[#22D3EE] transition-colors"
              >
                <span>Create Account</span>
                <ChevronRight className="w-3.5 h-3.5" aria-hidden="true" />
              </Link>
            </div>

            <div className="hidden sm:grid grid-cols-3 gap-4 pt-6 max-w-lg border-t border-[#1B2D45]">
              <div>
                <div className="font-display text-lg sm:text-xl font-bold text-[#F0D9A3]">7 Stages</div>
                <div className="text-[11px] text-[#9AA9BA]">Document Workflow</div>
              </div>
              <div>
                <div className="font-display text-lg sm:text-xl font-bold aurelion-neon-blue">SHA-256</div>
                <div className="text-[11px] text-[#9AA9BA]">Internal Hash Chain</div>
              </div>
              <div>
                <div className="font-display text-lg sm:text-xl font-bold text-[#F5F7FA]">3 Outcomes</div>
                <div className="text-[11px] text-[#9AA9BA]">Pass / Review / Fail</div>
              </div>
            </div>
          </div>

          {/* 3D Floating Identity Document Showcase */}
          <div className="lg:col-span-6 space-y-2.5 sm:space-y-3">
            <div className="relative rounded-3xl p-1.5 sm:p-2 aurelion-glass border border-[#22D3EE]/30 shadow-[0_24px_60px_-24px_rgba(14,165,233,0.42)]">
              <div
                className="rounded-[18px] sm:rounded-[20px] overflow-hidden"
                style={{
                  background:
                    "radial-gradient(68% 68% at 50% 50%, #0E2540 0%, #081527 62%, #050C18 100%)",
                }}
              >
                <HeroSecurityScene
                  layerMode={layerMode}
                  onWebGLStatusChange={handleWebGLStatus}
                />
              </div>

              <div className="absolute top-3.5 left-3.5 right-3.5 sm:top-5 sm:left-5 sm:right-5 flex items-center justify-between gap-2 pointer-events-none">
                <div className="px-2.5 py-1 rounded-md bg-[#040812]/80 border border-[#22D3EE]/30 text-[10px] font-mono tracking-[0.14em] uppercase text-[#E6FBFF]">
                  Schematic Model • Non-Live
                </div>
                <div className="hidden sm:block px-2.5 py-1 rounded-md bg-[#040812]/80 border border-[#1B2D45] text-[10px] font-mono text-[#9AA9BA]">
                  {heroWebGLReady === false ? "2D Fallback" : "Drag to tilt"}
                </div>
              </div>
            </div>

            {/* Interactive Holographic Layer Switcher */}
            <div
              className="flex flex-wrap items-center justify-center gap-2"
              role="group"
              aria-label="Inspect holographic document layers"
            >
              <span className="inline-flex items-center gap-1 text-[11px] font-mono text-[#9AA9BA] mr-1">
                <Layers className="w-3.5 h-3.5 text-[#22D3EE]" aria-hidden="true" />
                <span>Layers:</span>
              </span>
              {LAYER_CONTROLS.map((ctrl) => {
                const active = layerMode === ctrl.id;
                return (
                  <button
                    key={ctrl.id}
                    type="button"
                    onClick={() => setLayerMode(ctrl.id)}
                    aria-pressed={active}
                    className={`px-3 py-1.5 rounded-lg border text-[11px] font-mono transition-all ${
                      active
                        ? "bg-[#0D2136] border-[#22D3EE]/65 text-[#E0F7FA] shadow-[0_0_16px_-6px_rgba(34,211,238,0.55)]"
                        : "bg-[#070D19]/80 border-[#1B2D45] text-[#9AA9BA] hover:border-[#3B82F6]/45 hover:text-[#F5F7FA]"
                    }`}
                  >
                    {ctrl.label}
                  </button>
                );
              })}
            </div>
          </div>
        </div>
      </section>

      {/* SECTION 1 — PLATFORM CAPABILITIES */}
      <section
        id="capabilities"
        ref={capRef}
        data-visible={capVisible}
        className="scroll-mt-16 py-10 sm:py-16 lg:py-20 bg-[#070D19] border-b border-[#1B2D45] aurelion-reveal"
      >
        <div className="max-w-7xl mx-auto px-5 sm:px-8">
          <div className="max-w-2xl mb-6 sm:mb-10">
            <div className="text-[11px] font-mono font-semibold tracking-[0.2em] uppercase text-[#22D3EE]">
              Platform Capabilities
            </div>
            <h2 className="font-display text-2xl sm:text-4xl font-bold text-[#F8FAFC] mt-1.5 tracking-tight">
              Structured Assurance Across Every Verification Layer
            </h2>
            <p className="text-[14px] sm:text-[15px] text-[#CBD5E1] mt-2 leading-relaxed">
              Four core operational pillars keep document intake, extraction, review outcomes, and evidence custody explainable and auditable.
            </p>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-3.5 sm:gap-5">
            {CAPABILITIES.map((item) => {
              const Icon = item.icon;
              return (
                <div
                  key={item.title}
                  className="p-4 sm:p-6 rounded-2xl aurelion-glass aurelion-glass-interactive flex flex-col gap-3"
                >
                  <div className={`w-10 h-10 sm:w-11 sm:h-11 rounded-xl bg-[#040812]/80 border ${item.ring} flex items-center justify-center`}>
                    <Icon className={`w-5 h-5 ${item.accent}`} aria-hidden="true" />
                  </div>
                  <div className="space-y-1.5">
                    <h3 className="font-display text-[16px] font-semibold text-[#F8FAFC] tracking-tight">
                      {item.title}
                    </h3>
                    <p className="text-[13.5px] sm:text-[13.5px] text-[#B8C4D4] leading-relaxed">
                      {item.desc}
                    </p>
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      </section>

      {/* SECTION 2 — INTERACTIVE 7-STAGE 3D SCREENING PIPELINE */}
      <section
        id="pipeline"
        ref={pipeRef}
        data-visible={pipeVisible}
        className="scroll-mt-16 relative py-10 sm:py-16 lg:py-20 bg-[#040812] border-b border-[#1B2D45] aurelion-reveal overflow-hidden"
      >
        <div className="absolute inset-0 aurelion-depth-grid opacity-30 pointer-events-none" aria-hidden="true" />
        <div className="relative z-10 max-w-7xl mx-auto px-5 sm:px-8">
          <div className="flex flex-col md:flex-row md:items-end justify-between gap-3 mb-5 sm:mb-7">
            <div className="max-w-2xl">
              <div className="text-[11px] font-mono font-semibold tracking-[0.2em] uppercase text-[#60A5FA]">
                Interactive 3D Pipeline
              </div>
              <h2 className="font-display text-2xl sm:text-4xl font-bold text-[#F8FAFC] mt-1.5 tracking-tight">
                Seven-Stage Screening Architecture
              </h2>
              <p className="text-[14px] sm:text-[15px] text-[#CBD5E1] mt-2 leading-relaxed">
                Select any monolith in the 3D scene or use the controls below to inspect the actual deterministic SENTINEL ID screening flow. Visual representation only — no simulated live scores.
              </p>
            </div>
            <div className="flex items-center gap-2 shrink-0">
              <button
                type="button"
                onClick={() => stepStage(-1)}
                aria-label="Previous screening stage"
                className="w-9 h-9 rounded-lg aurelion-glass hover:border-[#22D3EE]/50 flex items-center justify-center text-[#E0F7FA] transition-colors"
              >
                <ChevronLeft className="w-4 h-4" />
              </button>
              <span className="text-xs font-mono text-[#9AA9BA] min-w-[68px] text-center tabular-nums">
                {currentStage.step} / 07
              </span>
              <button
                type="button"
                onClick={() => stepStage(1)}
                aria-label="Next screening stage"
                className="w-9 h-9 rounded-lg aurelion-glass hover:border-[#22D3EE]/50 flex items-center justify-center text-[#E0F7FA] transition-colors"
              >
                <ChevronRight className="w-4 h-4" />
              </button>
            </div>
          </div>

          <PipelineStageScene
            activeStage={activeStage}
            onSelectStage={setActiveStage}
          />

          {/* Horizontal 7-stage accessible rail */}
          <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-7 gap-2 sm:gap-2.5 mt-4 sm:mt-6">
            {PIPELINE_STAGES.map((stage, idx) => {
              const active = idx === activeStage;
              return (
                <button
                  key={stage.step}
                  type="button"
                  onClick={() => setActiveStage(idx)}
                  aria-pressed={active}
                  className={`p-2.5 sm:p-3 rounded-xl border text-left transition-all ${
                    idx === PIPELINE_STAGES.length - 1 ? "col-span-2 sm:col-span-1" : ""
                  } ${
                    active
                      ? "bg-[#0D1E33] border-[#22D3EE]/65 shadow-[0_10px_24px_-12px_rgba(6,182,212,0.45)]"
                      : "bg-[#070D19]/85 border-[#1B2D45] hover:border-[#3B82F6]/45"
                  }`}
                >
                  <div
                    className="text-[10.5px] font-mono font-semibold"
                    style={{ color: active ? stage.accentHex : "#94A3B8" }}
                  >
                    STAGE {stage.step}
                  </div>
                  <div className="text-[12.5px] sm:text-xs font-semibold text-[#F8FAFC] mt-0.5 leading-snug">
                    {stage.shortTitle}
                  </div>
                </button>
              );
            })}
          </div>

          {/* Focused Stage Explanation Panel */}
          <div className="mt-4 p-4 sm:p-6 rounded-2xl aurelion-glass border border-[#22D3EE]/25 grid md:grid-cols-12 gap-4 items-center">
            <div className="md:col-span-8 space-y-1.5">
              <div
                className="text-[11px] font-mono uppercase tracking-[0.16em]"
                style={{ color: currentStage.accentHex }}
              >
                Stage {currentStage.step} of 07 • Schematic Workflow
              </div>
              <h3 className="font-display text-lg sm:text-2xl font-bold text-[#F8FAFC] tracking-tight">
                {currentStage.title}
              </h3>
              <p className="text-[14px] sm:text-[15px] text-[#CBD5E1] leading-relaxed">
                {currentStage.summary}
              </p>
            </div>
            <div className="md:col-span-4 p-3.5 sm:p-4 rounded-xl bg-[#040812]/80 border border-[#1B2D45] text-[13px] text-[#B8C4D4] leading-relaxed">
              <div className="font-mono text-[10.5px] uppercase tracking-[0.14em] text-[#F0D9A3] mb-1">
                Assurance Boundary
              </div>
              {currentStage.scopeNote}
            </div>
          </div>
        </div>
      </section>

      {/* SECTION 3 — SECURITY & INTEGRITY */}
      <section
        id="security"
        ref={secRef}
        data-visible={secVisible}
        className="scroll-mt-16 py-10 sm:py-16 lg:py-20 bg-[#070D19] border-b border-[#1B2D45] aurelion-reveal"
      >
        <div className="max-w-7xl mx-auto px-5 sm:px-8 grid lg:grid-cols-12 gap-6 sm:gap-10 items-center">
          <div className="lg:col-span-5 flex justify-center">
            <div className="relative p-4 sm:p-6 rounded-3xl aurelion-glass border border-[#22D3EE]/18 max-w-[300px] sm:max-w-[380px] w-full">
              <div
                className="absolute inset-4 rounded-2xl pointer-events-none"
                style={{
                  background:
                    "radial-gradient(circle at 50% 45%, rgba(6,182,212,0.14), rgba(59,130,246,0.05) 55%, transparent 78%)",
                }}
                aria-hidden="true"
              />
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img
                src="/images/sentinel/evidence-integrity.svg"
                alt="Cryptographic hash-chain and evidence custody schematic"
                className="relative z-10 w-full h-auto object-contain"
              />
            </div>
          </div>

          <div className="lg:col-span-7 space-y-6">
            <div>
              <div className="text-[11px] font-mono font-semibold tracking-[0.2em] uppercase text-[#D6B36A]">
                Security &amp; Governance
              </div>
              <h2 className="font-display text-2xl sm:text-4xl font-bold text-[#F5F7FA] mt-2 tracking-tight">
                Engineered for Evidence Accountability
              </h2>
              <p className="text-sm text-[#9AA9BA] mt-2.5 leading-relaxed">
                Defense-in-depth controls operate across every authenticated session, encrypted upload, screening decision, and administrative event.
              </p>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 sm:gap-4">
              {SECURITY_PILLARS.map((pillar) => {
                const Icon = pillar.icon;
                return (
                  <div
                    key={pillar.title}
                    className="p-4 sm:p-5 rounded-xl aurelion-glass aurelion-glass-interactive space-y-1.5"
                  >
                    <div className="flex items-center gap-2.5">
                      <Icon className="w-4 h-4 text-[#22D3EE] shrink-0" aria-hidden="true" />
                      <h3 className="font-display text-[15px] font-semibold text-[#F8FAFC]">
                        {pillar.title}
                      </h3>
                    </div>
                    <p className="text-[13.5px] sm:text-[13.5px] text-[#B8C4D4] leading-relaxed">
                      {pillar.desc}
                    </p>
                  </div>
                );
              })}
            </div>

            <div className="p-4 rounded-xl bg-[#040812]/80 border border-[#1B2D45] text-[13px] text-[#B8C4D4] leading-relaxed">
              <span className="text-[#F0D9A3] font-semibold">Assessment Scope Notice: </span>
              Identity Trust Scores are non-probabilistic technical assessment indices, not proof of issuer authenticity. ELA, HOG face similarity, and 2D FFT are uncalibrated heuristics; ICAO MRZ check digits are non-cryptographic syntax checks; external official issuer APIs remain unconfigured until authorized credentials are provisioned; and the internal SHA-256 hash chain is distinct from external blockchain anchoring.
            </div>
          </div>
        </div>
      </section>

      {/* SECTION 4 — CALL TO ACTION */}
      <section
        ref={ctaRef}
        data-visible={ctaVisible}
        className="py-12 sm:py-16 lg:py-20 aurelion-3d-stage-bg aurelion-reveal"
      >
        <div className="max-w-4xl mx-auto px-5 sm:px-8 text-center space-y-6">
          <div className="aurelion-cyan-divider max-w-xs mx-auto" aria-hidden="true" />
          <h2 className="font-display text-3xl sm:text-4xl font-bold text-[#F5F7FA] tracking-tight">
            Ready to Enter the{" "}
            <span className="aurelion-neon-gold">Screening Console?</span>
          </h2>
          <p className="text-sm sm:text-base text-[#9AA9BA] max-w-2xl mx-auto leading-relaxed">
            Authorized personnel and registered accounts sign in with password authentication and single-use six-digit email OTP verification.
          </p>
          <div className="flex flex-wrap justify-center gap-3.5 pt-2">
            <Link
              href="/login"
              className="inline-flex items-center gap-2 px-6 py-3 rounded-xl bg-[#D6B36A] hover:bg-[#F0D9A3] text-[#040812] font-semibold text-sm transition-colors shadow-[0_12px_28px_-12px_rgba(214,179,106,0.65)]"
            >
              <span>Sign In to Platform</span>
              <ArrowRight className="w-4 h-4" aria-hidden="true" />
            </Link>
            <Link
              href="/register"
              className="inline-flex items-center gap-2 px-6 py-3 rounded-xl aurelion-glass hover:border-[#22D3EE]/45 text-[#F5F7FA] font-medium text-sm transition-colors"
            >
              <span>Create Account</span>
            </Link>
            <Link
              href="/verify"
              className="inline-flex items-center gap-1.5 px-4 py-3 text-xs font-medium text-[#55D6C2] hover:text-[#E0F7FA] transition-colors"
            >
              <FileSearch className="w-3.5 h-3.5" aria-hidden="true" />
              <span>Check File Hash</span>
            </Link>
          </div>
        </div>
      </section>

      {/* FOOTER */}
      <footer className="py-8 bg-[#040812] border-t border-[#1B2D45]">
        <div className="max-w-7xl mx-auto px-5 sm:px-8 flex flex-col sm:flex-row items-center justify-between gap-4 text-xs text-[#9AA9BA]">
          <div className="flex items-center gap-2.5">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img
              src="/sentinel-logo.png"
              alt=""
              aria-hidden="true"
              className="w-6 h-6 rounded object-contain mix-blend-lighten"
            />
            <span className="font-display font-semibold tracking-[0.14em] text-[#F5F7FA]">
              SENTINEL ID
            </span>
            <span className="text-[#475569]">•</span>
            <span>AURELION 3D — Evidence-Based Identity Screening</span>
          </div>
          <div className="flex items-center gap-5">
            <Link href="/login" className="hover:text-[#F0D9A3] transition-colors">
              Sign In
            </Link>
            <Link href="/register" className="hover:text-[#F0D9A3] transition-colors">
              Register
            </Link>
            <Link href="/verify" className="hover:text-[#22D3EE] transition-colors">
              Hash Lookup
            </Link>
          </div>
        </div>
      </footer>
    </div>
  );
}

"use client";

import React, { useEffect, useRef, useState } from "react";
import Link from "next/link";
import OtpVerificationCard from "@/components/OtpVerificationCard";
import { apiRequest, getErrorMessage } from "@/lib/api";
import {
  AuthFlowState,
  PendingLoginChallenge,
  clearPendingChallenge,
  loadPendingChallenge,
  savePendingChallenge,
} from "@/lib/auth-challenge";
import { sanitizeCallbackUrl } from "@/lib/clientHelpers";
import {
  AlertCircle,
  Building2,
  CheckCircle2,
  Eye,
  EyeOff,
  FileCheck2,
  GraduationCap,
  KeyRound,
  Lock,
  Mail,
  ShieldCheck,
} from "lucide-react";

interface LoginChallengeApiResponse {
  status: "OTP_REQUIRED" | "MFA_REQUIRED";
  challenge_id: string;
  challenge_token: string;
  masked_email: string;
  expires_in_seconds: number;
  resend_cooldown_seconds: number;
  mfa_required: boolean;
  message: string;
}

export default function LoginPage() {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [pendingChallenge, setPendingChallenge] = useState<PendingLoginChallenge | null>(null);
  const [flowState, setFlowState] = useState<AuthFlowState>("LOGIN_IDLE");
  const submittingRef = useRef(false);

  useEffect(() => {
    const existing = loadPendingChallenge();
    const params =
      typeof window !== "undefined" ? new URLSearchParams(window.location.search) : null;
    const isJustRegistered = params?.get("registered") === "1";
    Promise.resolve().then(() => {
      if (existing) {
        setPendingChallenge(existing);
        setFlowState(existing.stage);
      } else if (isJustRegistered) {
        setNotice(
          "Registration successful. Please log in using your registered email address and password."
        );
      }
    });
  }, []);

  const isLoading = flowState === "LOGIN_LOADING" || flowState === "OTP_EMAIL_SENDING";

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (submittingRef.current || isLoading) return;

    const cleanEmail = email.trim().toLowerCase();
    if (!cleanEmail || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(cleanEmail)) {
      setFlowState("AUTHENTICATION_FAILED");
      setNotice("");
      setError("Please enter a valid registered email address.");
      return;
    }
    if (!password) {
      setFlowState("AUTHENTICATION_FAILED");
      setNotice("");
      setError("Please enter your password.");
      return;
    }

    submittingRef.current = true;
    setError("");
    setNotice("");
    setFlowState("LOGIN_LOADING");
    clearPendingChallenge();

    const params =
      typeof window !== "undefined" ? new URLSearchParams(window.location.search) : null;
    const callbackUrl = sanitizeCallbackUrl(params?.get("callbackUrl"), "/dashboard");

    try {
      setFlowState("OTP_EMAIL_SENDING");
      const data = await apiRequest<LoginChallengeApiResponse>("/api/v1/auth/login", {
        method: "POST",
        body: JSON.stringify({
          email: cleanEmail,
          password,
        }),
      });

      // Clear password from component state immediately after submission succeeds.
      setPassword("");

      const challenge: PendingLoginChallenge = {
        challengeId: data.challenge_id,
        challengeToken: data.challenge_token,
        maskedEmail: data.masked_email,
        expiresAtMs: Date.now() + data.expires_in_seconds * 1000,
        resendAvailableAtMs: Date.now() + data.resend_cooldown_seconds * 1000,
        stage: data.status === "MFA_REQUIRED" ? "MFA_PENDING" : "OTP_PENDING",
        callbackUrl,
        statusMessage: data.message,
      };
      savePendingChallenge(challenge);
      setFlowState(challenge.stage);
      setPendingChallenge(challenge);
    } catch (err: unknown) {
      setFlowState("AUTHENTICATION_FAILED");
      setError(getErrorMessage(err, "Invalid email or password."));
    } finally {
      submittingRef.current = false;
    }
  };

  if (pendingChallenge) {
    return (
      <OtpVerificationCard
        initialChallenge={pendingChallenge}
        onCancel={() => {
          setPendingChallenge(null);
          setFlowState("LOGIN_IDLE");
          setError("");
        }}
      />
    );
  }

  return (
    <div className="min-h-screen bg-[#0B1220] text-[#F8FAFC] flex flex-col lg:flex-row">
      {/* Enterprise & Campus Brand Panel */}
      <div className="hidden lg:flex lg:w-1/2 xl:w-[54%] relative overflow-hidden border-r border-[#24354F] bg-[#111C2E] p-12 xl:p-16 flex-col justify-between">
        <div className="absolute inset-0 cyber-grid opacity-40 pointer-events-none" />

        <div className="relative z-10 flex items-center justify-between gap-4">
          <div className="flex items-center space-x-3.5">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img
              src="/sentinel-logo.png"
              alt="SENTINEL ID Logo"
              className="w-11 h-11 rounded-xl border border-border-subtle bg-inset object-contain p-0.5 shadow-lg"
            />
            <div>
              <div className="text-lg font-black tracking-[0.18em] text-text-primary">SENTINEL ID</div>
              <div className="text-[11px] font-medium tracking-wider uppercase text-accent">
                Enterprise &amp; Campus Identity Screening
              </div>
            </div>
          </div>
          <Link
            href="/"
            className="text-xs font-medium text-text-secondary hover:text-text-primary transition-colors whitespace-nowrap"
          >
            ← Overview
          </Link>
        </div>

        <div className="relative z-10 space-y-8 max-w-xl">
          <div className="space-y-4">
            <h1 className="text-3xl xl:text-4xl font-black tracking-tight text-white leading-tight">
              Verify identities and documents with{" "}
              <span className="text-[#06B6D4]">transparent evidence.</span>
            </h1>
            <p className="text-sm text-[#94A3B8] leading-relaxed">
              Built for IT onboarding teams, HR verification desks, and university admissions offices.
              Every screening result separates extracted OCR text, rule-based QR/MRZ syntax checks, and
              uncalibrated diagnostic heuristics—never fabricated scores.
            </p>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div className="p-4 rounded-xl bg-[#172438]/70 border border-[#24354F]/80 space-y-1.5">
              <div className="flex items-center space-x-2 text-xs font-mono font-bold text-white">
                <Building2 className="w-4 h-4 text-[#06B6D4]" />
                <span>IT &amp; ENTERPRISE TEAMS</span>
              </div>
              <p className="text-xs text-[#94A3B8] leading-relaxed">
                Pre-onboarding screening, contractor ID triage, duplicate file-hash checks, and case-scoped RBAC.
              </p>
            </div>
            <div className="p-4 rounded-xl bg-[#172438]/70 border border-[#24354F]/80 space-y-1.5">
              <div className="flex items-center space-x-2 text-xs font-mono font-bold text-white">
                <GraduationCap className="w-4 h-4 text-[#06B6D4]" />
                <span>COLLEGES &amp; UNIVERSITIES</span>
              </div>
              <p className="text-xs text-[#94A3B8] leading-relaxed">
                Admissions packet review, exam identity checks, consent-gated processing, and exportable dossiers.
              </p>
            </div>
          </div>

          <div className="flex flex-wrap gap-x-6 gap-y-2 text-[11px] font-mono text-[#94A3B8] pt-2">
            <span className="flex items-center space-x-1.5">
              <ShieldCheck className="w-3.5 h-3.5 text-[#06B6D4]" />
              <span>Email OTP + TOTP MFA</span>
            </span>
            <span className="flex items-center space-x-1.5">
              <Lock className="w-3.5 h-3.5 text-[#06B6D4]" />
              <span>AES-256-GCM Storage</span>
            </span>
            <span className="flex items-center space-x-1.5">
              <FileCheck2 className="w-3.5 h-3.5 text-[#06B6D4]" />
              <span>HMAC-SHA256 Audit Chain</span>
            </span>
          </div>
        </div>

        <div className="relative z-10 text-[11px] font-mono text-[#94A3B8] flex items-center justify-between">
          <span>SENTINEL ID PLATFORM</span>
          <span>Non-probabilistic technical assessment</span>
        </div>
      </div>

      {/* Sign-In Panel */}
      <div className="flex-1 flex flex-col justify-center items-center p-6 sm:p-10 relative">
        <div className="w-full max-w-md space-y-6">
          {/* Mobile Brand Header */}
          <div className="flex lg:hidden flex-col items-center text-center mb-2">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img
              src="/sentinel-logo.png"
              alt="SENTINEL ID Logo"
              className="w-14 h-14 rounded-2xl border border-[#24354F] bg-[#0F1A2C] object-contain p-1 shadow-md mb-3"
            />
            <h1 className="text-2xl font-black tracking-[0.16em] text-white">SENTINEL ID</h1>
            <div className="text-[10px] font-mono tracking-[0.18em] uppercase text-[#06B6D4] mt-1">
              Enterprise &amp; Campus Identity Screening
            </div>
          </div>

          <div className="bg-[#172438]/90 border border-[#24354F] rounded-2xl shadow-lg p-7 sm:p-8 space-y-6">
            <div className="space-y-1.5">
              <h2 className="text-xl font-bold text-white tracking-tight">Sign in to your workspace</h2>
              <p className="text-xs text-[#94A3B8] leading-relaxed">
                Enter your registered credentials to receive a one-time six-digit email verification code.
              </p>
            </div>

            {notice && !error && (
              <div
                role="status"
                className="p-3 rounded-lg bg-[#10B981]/12 border border-[#10B981]/35 text-[#A7F3D0] text-xs flex items-start space-x-2"
              >
                <CheckCircle2 className="w-4 h-4 shrink-0 text-[#10B981] mt-0.5" />
                <span>{notice}</span>
              </div>
            )}

            {error && (
              <div
                role="alert"
                className="p-3 rounded-lg bg-[#EF4444]/15 border border-[#EF4444]/40 text-red-100 text-xs flex items-start space-x-2"
              >
                <AlertCircle className="w-4 h-4 shrink-0 text-[#EF4444] mt-0.5" />
                <span>{error}</span>
              </div>
            )}

            <form onSubmit={handleSubmit} noValidate className="space-y-4">
              <div>
                <label
                  htmlFor="login-email"
                  className="block text-[11px] font-mono text-[#CBD5E1] uppercase tracking-wider mb-1.5"
                >
                  Email Address
                </label>
                <div className="relative">
                  <Mail className="w-4 h-4 text-[#94A3B8] absolute left-3 top-3" />
                  <input
                    id="login-email"
                    type="email"
                    required
                    autoComplete="email"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder="you@example.com"
                    disabled={isLoading}
                    className="w-full bg-inset border border-border-subtle focus:border-[#3B82F6] focus:ring-1 focus:ring-[#3B82F6]/30 rounded-lg pl-9 pr-4 py-2.5 text-sm text-text-primary placeholder:text-text-muted outline-none font-mono transition disabled:opacity-60"
                  />
                </div>
              </div>

              <div>
                <div className="flex items-center justify-between mb-1.5">
                  <label
                    htmlFor="login-password"
                    className="block text-[11px] font-mono text-[#CBD5E1] uppercase tracking-wider"
                  >
                    Password
                  </label>
                  <Link
                    href="/forgot-password"
                    className="text-[11px] font-mono text-[#60A5FA] hover:text-[#93C5FD] transition"
                  >
                    Forgot password?
                  </Link>
                </div>
                <div className="relative">
                  <Lock className="w-4 h-4 text-[#94A3B8] absolute left-3 top-3" />
                  <input
                    id="login-password"
                    type={showPassword ? "text" : "password"}
                    required
                    autoComplete="current-password"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder="Enter your password"
                    disabled={isLoading}
                    className="w-full bg-inset border border-border-subtle focus:border-[#3B82F6] focus:ring-1 focus:ring-[#3B82F6]/30 rounded-lg pl-9 pr-10 py-2.5 text-sm text-text-primary placeholder:text-text-muted outline-none font-mono transition disabled:opacity-60"
                  />
                  <button
                    type="button"
                    aria-label={showPassword ? "Hide password" : "Show password"}
                    onClick={() => setShowPassword(!showPassword)}
                    className="absolute right-3 top-2.5 p-0.5 text-[#94A3B8] hover:text-[#E2E8F0] transition"
                  >
                    {showPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                  </button>
                </div>
              </div>

              <button
                type="submit"
                disabled={isLoading}
                className="w-full mt-2 py-3 rounded-lg bg-primary hover:bg-primary-hover text-white font-semibold text-sm tracking-wide transition disabled:opacity-50 flex items-center justify-center space-x-2 shadow-sm"
              >
                {isLoading ? (
                  <>
                    <div className="w-4 h-4 border-2 border-white border-t-transparent rounded-full animate-spin" />
                    <span>
                      {flowState === "OTP_EMAIL_SENDING" ? "SENDING CODE..." : "SIGNING IN..."}
                    </span>
                  </>
                ) : (
                  <>
                    <KeyRound className="w-4 h-4" />
                    <span>Login</span>
                  </>
                )}
              </button>
            </form>

            <div className="pt-4 border-t border-border-subtle flex items-center justify-between text-xs text-text-muted">
              <span>New to SENTINEL ID?</span>
              <Link
                href="/register"
                className="font-semibold text-[#60A5FA] hover:text-[#93C5FD] transition"
              >
                Create Account
              </Link>
            </div>
            <div className="flex lg:hidden justify-center pt-1">
              <Link href="/" className="text-xs text-text-muted hover:text-text-primary transition">
                ← Back to Overview
              </Link>
            </div>
          </div>

          <p className="text-center text-xs text-text-muted leading-relaxed">
            Every sign-in requires email OTP verification. Login attempts, access denials, and verification events are recorded in the tamper-evident HMAC audit trail.
          </p>
        </div>
      </div>
    </div>
  );
}

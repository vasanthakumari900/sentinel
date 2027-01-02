"use client";

import React, { useEffect, useRef, useState } from "react";
import dynamic from "next/dynamic";
import Link from "next/link";
import OtpVerificationCard from "@/components/OtpVerificationCard";

const AuthShieldScene = dynamic(() => import("@/components/three/AuthShieldScene"), {
  ssr: false,
  loading: () => (
    /* eslint-disable-next-line @next/next/no-img-element */
    <img
      src="/images/sentinel/secure-authentication.svg"
      alt="Biometric fingerprint authentication illustration"
      className="w-full max-w-[300px] h-auto object-contain animate-aurelion-float"
    />
  ),
});
import { apiRequest, clearApiCache, getErrorMessage } from "@/lib/api";
import {
  AuthFlowState,
  PendingLoginChallenge,
  clearPendingChallenge,
  loadPendingChallenge,
  savePendingChallenge,
} from "@/lib/auth-challenge";
import { authTokenStore } from "@/lib/auth-token";
import { sanitizeCallbackUrl } from "@/lib/clientHelpers";
import {
  AlertCircle,
  CheckCircle2,
  Eye,
  EyeOff,
  FileCheck2,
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
    const params =
      typeof window !== "undefined" ? new URLSearchParams(window.location.search) : null;
    const isJustRegistered = params?.get("registered") === "1";
    const isJustReset = params?.get("reset") === "1";
    if (isJustReset) {
      clearPendingChallenge();
      clearApiCache();
      authTokenStore.clear();
    }
    const existing = isJustReset ? null : loadPendingChallenge();
    Promise.resolve().then(() => {
      if (isJustReset) {
        setPendingChallenge(null);
        setFlowState("LOGIN_IDLE");
        setError("");
        setNotice(
          "Password reset successfully. Please sign in using your new password and complete email OTP verification."
        );
      } else if (existing) {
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
    <div className="min-h-screen bg-[#040812] text-[#F5F7FA] flex flex-col lg:flex-row">
      {/* AURELION 3D Brand Panel */}
      <div className="hidden lg:flex lg:w-1/2 xl:w-[54%] relative overflow-hidden border-r border-[#1B2D45] aurelion-3d-stage-bg p-10 xl:p-14 flex-col justify-between">
        <div className="absolute inset-0 aurelion-depth-grid opacity-45 pointer-events-none" aria-hidden="true" />
        <svg
          aria-hidden="true"
          viewBox="0 0 800 900"
          fill="none"
          preserveAspectRatio="none"
          className="absolute inset-0 w-full h-full pointer-events-none opacity-45"
        >
          <path d="M-40 760 C220 560 480 820 840 420" stroke="#06B6D4" strokeOpacity="0.24" strokeWidth="1.2" />
          <path d="M-40 820 C280 620 540 860 840 520" stroke="#D6B36A" strokeOpacity="0.18" strokeWidth="1.0" />
        </svg>

        <div className="relative z-10 flex items-center justify-between gap-4">
          <Link href="/" className="flex items-center space-x-3.5">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img
              src="/sentinel-logo.png"
              alt="SENTINEL ID Logo"
              className="w-11 h-11 rounded-xl border border-[#22D3EE]/35 bg-[#070D19] object-contain p-0.5 mix-blend-lighten shadow-lg"
            />
            <div>
              <div className="font-display text-lg font-bold tracking-[0.16em] text-[#F5F7FA]">SENTINEL ID</div>
              <div className="text-[11px] font-mono tracking-[0.14em] uppercase text-[#22D3EE]">
                AURELION 3D Access
              </div>
            </div>
          </Link>
          <Link
            href="/"
            className="text-xs font-medium text-[#9AA9BA] hover:text-[#E6FBFF] transition-colors whitespace-nowrap"
          >
            ← Overview
          </Link>
        </div>

        <div className="relative z-10 flex flex-col items-center text-center space-y-5 my-auto py-4">
          <AuthShieldScene
            fallbackSrc="/images/sentinel/secure-authentication.svg"
            fallbackAlt="Biometric fingerprint authentication illustration"
            accent="cyan"
          />
          <div className="space-y-2.5 max-w-md">
            <h1 className="font-display text-2xl xl:text-3xl font-bold tracking-tight text-[#F5F7FA] leading-tight">
              Protected Access.{" "}
              <span className="aurelion-neon-gold">Verified Sessions.</span>
            </h1>
            <p className="text-sm text-[#9AA9BA] leading-relaxed">
              Every login requires password authentication followed by a single-use six-digit email OTP code — recorded in the tamper-evident audit chain.
            </p>
          </div>

          <div className="flex flex-wrap justify-center gap-x-5 gap-y-2 text-[11px] font-medium text-[#9AA9BA] pt-1">
            <span className="flex items-center space-x-1.5">
              <ShieldCheck className="w-3.5 h-3.5 text-[#55D6C2]" />
              <span>Email OTP + TOTP MFA</span>
            </span>
            <span className="flex items-center space-x-1.5">
              <Lock className="w-3.5 h-3.5 text-[#D6B36A]" />
              <span>AES-256-GCM Storage</span>
            </span>
            <span className="flex items-center space-x-1.5">
              <FileCheck2 className="w-3.5 h-3.5 text-[#55D6C2]" />
              <span>HMAC-SHA256 Audit Chain</span>
            </span>
          </div>
        </div>

        <div className="relative z-10 text-[11px] font-mono text-[#9AA9BA] flex items-center justify-between">
          <span>SENTINEL ID PLATFORM</span>
          <span className="text-[#D6B36A]/90">Evidence-based screening</span>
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
              className="w-14 h-14 rounded-2xl border border-[#D6B36A]/35 bg-[#07111F] object-contain p-1 mix-blend-lighten shadow-md mb-3"
            />
            <h1 className="text-2xl font-black tracking-[0.16em] text-[#F5F7FA]">SENTINEL ID</h1>
            <div className="text-[11px] font-medium tracking-[0.16em] uppercase text-[#55D6C2] mt-1">
              Identity Intelligence Platform
            </div>
          </div>

          <div className="aurelion-glass border-[#D6B36A]/25 rounded-2xl p-7 sm:p-8 space-y-6">
            <div className="space-y-1.5">
              <h2 className="font-display text-xl font-bold text-[#F5F7FA] tracking-tight">Sign in to your workspace</h2>
              <p className="text-xs sm:text-[13px] text-[#9AA9BA] leading-relaxed">
                Enter your registered credentials to receive a one-time six-digit email verification code.
              </p>
            </div>

            {notice && !error && (
              <div
                role="status"
                className="p-3 rounded-lg bg-[#22C55E]/15 border border-[#22C55E]/35 text-[#BBF7D0] text-xs flex items-start space-x-2"
              >
                <CheckCircle2 className="w-4 h-4 shrink-0 text-[#22C55E] mt-0.5" />
                <span>{notice}</span>
              </div>
            )}

            {error && (
              <div
                role="alert"
                className="p-3 rounded-lg bg-[#F87171]/15 border border-[#F87171]/40 text-[#FECACA] text-xs flex items-start space-x-2"
              >
                <AlertCircle className="w-4 h-4 shrink-0 text-[#F87171] mt-0.5" />
                <span>{error}</span>
              </div>
            )}

            <form onSubmit={handleSubmit} noValidate className="space-y-4">
              <div>
                <label
                  htmlFor="login-email"
                  className="block text-[11px] font-mono text-[#F5F7FA]/90 uppercase tracking-wider mb-1.5"
                >
                  Email Address
                </label>
                <div className="relative">
                  <Mail className="w-4 h-4 text-[#9AA9BA] absolute left-3 top-3" />
                  <input
                    id="login-email"
                    type="email"
                    required
                    autoComplete="email"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder="you@example.com"
                    disabled={isLoading}
                    className="w-full bg-[#07111F] border border-[#1B2D45] focus:border-[#D6B36A] focus:ring-1 focus:ring-[#D6B36A]/35 rounded-lg pl-9 pr-4 py-2.5 text-sm text-[#F5F7FA] placeholder:text-[#9AA9BA] outline-none font-mono transition disabled:opacity-60"
                  />
                </div>
              </div>

              <div>
                <div className="flex items-center justify-between mb-1.5">
                  <label
                    htmlFor="login-password"
                    className="block text-[11px] font-mono text-[#F5F7FA]/90 uppercase tracking-wider"
                  >
                    Password
                  </label>
                  <Link
                    href="/forgot-password"
                    className="text-[11px] font-mono text-[#F0D9A3] hover:text-[#D6B36A] transition"
                  >
                    Forgot password?
                  </Link>
                </div>
                <div className="relative">
                  <Lock className="w-4 h-4 text-[#9AA9BA] absolute left-3 top-3" />
                  <input
                    id="login-password"
                    type={showPassword ? "text" : "password"}
                    required
                    autoComplete="current-password"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder="Enter your password"
                    disabled={isLoading}
                    className="w-full bg-[#07111F] border border-[#1B2D45] focus:border-[#D6B36A] focus:ring-1 focus:ring-[#D6B36A]/35 rounded-lg pl-9 pr-10 py-2.5 text-sm text-[#F5F7FA] placeholder:text-[#9AA9BA] outline-none font-mono transition disabled:opacity-60"
                  />
                  <button
                    type="button"
                    aria-label={showPassword ? "Hide password" : "Show password"}
                    onClick={() => setShowPassword(!showPassword)}
                    className="absolute right-3 top-2.5 p-0.5 text-[#9AA9BA] hover:text-[#F5F7FA] transition"
                  >
                    {showPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                  </button>
                </div>
              </div>

              <button
                type="submit"
                disabled={isLoading}
                className="w-full mt-2 py-3 rounded-lg bg-[#D6B36A] hover:bg-[#F0D9A3] text-[#040812] font-semibold text-sm tracking-wide transition disabled:opacity-50 flex items-center justify-center space-x-2 shadow-[0_8px_20px_-8px_rgba(214,179,106,0.55)]"
              >
                {isLoading ? (
                  <>
                    <div className="w-4 h-4 border-2 border-[#040812] border-t-transparent rounded-full animate-spin" />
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

            <div className="pt-4 border-t border-[#1B2D45] flex items-center justify-between text-xs text-[#9AA9BA]">
              <span>New to SENTINEL ID?</span>
              <Link
                href="/register"
                className="font-semibold text-[#F0D9A3] hover:text-[#D6B36A] transition"
              >
                Create Account
              </Link>
            </div>
            <div className="flex lg:hidden justify-center pt-1">
              <Link href="/" className="text-xs text-[#9AA9BA] hover:text-[#F5F7FA] transition">
                ← Back to Overview
              </Link>
            </div>
          </div>

          <p className="text-center text-xs text-[#9AA9BA] leading-relaxed">
            Every sign-in requires email OTP verification. Login attempts, access denials, and verification events are recorded in the tamper-evident HMAC audit trail.
          </p>
        </div>
      </div>
    </div>
  );
}

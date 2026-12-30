"use client";

import React, { useRef, useState } from "react";
import dynamic from "next/dynamic";
import Link from "next/link";

const AuthShieldScene = dynamic(() => import("@/components/three/AuthShieldScene"), {
  ssr: false,
  loading: () => (
    /* eslint-disable-next-line @next/next/no-img-element */
    <img
      src="/images/sentinel/password-recovery.svg"
      alt="Secure password recovery vault and key illustration"
      className="w-full max-w-[300px] h-auto object-contain animate-aurelion-float"
    />
  ),
});
import { apiRequest, getErrorMessage } from "@/lib/api";
import { AlertCircle, ArrowLeft, CheckCircle2, Mail, Send } from "lucide-react";

export default function ForgotPasswordPage() {
  const [email, setEmail] = useState("");
  const [error, setError] = useState("");
  const [sentMessage, setSentMessage] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const submittingRef = useRef(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (submittingRef.current || submitting) return;
    const cleanEmail = email.trim().toLowerCase();
    if (!cleanEmail || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(cleanEmail)) {
      setError("Please enter a valid email address.");
      return;
    }
    submittingRef.current = true;
    setError("");
    setSubmitting(true);
    try {
      const res = await apiRequest<{ message: string }>("/api/v1/auth/forgot-password", {
        method: "POST",
        body: JSON.stringify({ email: cleanEmail }),
      });
      setSentMessage(
        res.message ||
          "If an eligible account exists for this email address, a password reset link has been sent."
      );
    } catch (err: unknown) {
      setError(getErrorMessage(err, "Unable to process password reset request. Please try again later."));
    } finally {
      setSubmitting(false);
      submittingRef.current = false;
    }
  };

  return (
    <div className="min-h-screen bg-[#040812] text-[#F5F7FA] flex flex-col lg:flex-row">
      {/* Left Recovery 3D Panel */}
      <div className="hidden lg:flex lg:w-[48%] relative overflow-hidden border-r border-[#1E2E44] aurelion-3d-stage-bg p-12 flex-col justify-between">
        <div className="absolute inset-0 aurelion-depth-grid opacity-45 pointer-events-none" aria-hidden="true" />
        <div className="relative z-10 flex items-center justify-between">
          <Link href="/" className="flex items-center space-x-3">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img
              src="/sentinel-logo.png"
              alt="SENTINEL ID Logo"
              className="w-10 h-10 rounded-xl border border-[#22D3EE]/35 bg-[#070D19] object-contain p-0.5 mix-blend-lighten"
            />
            <div>
              <div className="font-display text-base font-bold tracking-[0.16em] text-[#F5F7FA]">SENTINEL ID</div>
              <div className="text-[11px] font-mono tracking-[0.12em] uppercase text-[#22D3EE]">
                Account Recovery
              </div>
            </div>
          </Link>
        </div>

        <div className="relative z-10 flex flex-col items-center text-center space-y-5 my-auto">
          <AuthShieldScene
            fallbackSrc="/images/sentinel/password-recovery.svg"
            fallbackAlt="Secure password recovery vault and key illustration"
            accent="blue"
          />
          <div className="space-y-2 max-w-sm">
            <h1 className="font-display text-2xl font-bold text-[#F5F7FA] tracking-tight">
              Secure Account <span className="aurelion-neon-gold">Recovery</span>
            </h1>
            <p className="text-sm text-[#9AA9BA] leading-relaxed">
              Reset links are single-use, time-limited, and issued exclusively to registered email addresses.
            </p>
          </div>
        </div>

        <div className="relative z-10 text-[11px] font-mono text-[#9AA9BA]">
          SENTINEL ID PLATFORM
        </div>
      </div>

      {/* Right Recovery Form */}
      <div className="flex-1 flex items-center justify-center p-4 sm:p-8">
        <div className="w-full max-w-md space-y-6">
          <div className="flex lg:hidden flex-col items-center text-center">
            <div className="p-1.5 rounded-2xl bg-[#101C2C] border border-[#D6B36A]/35 shadow-lg mb-3">
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img
                src="/sentinel-logo.png"
                alt="SENTINEL ID Logo"
                width={64}
                height={64}
                className="w-14 h-14 aspect-square object-contain block rounded-xl mix-blend-lighten"
              />
            </div>
            <h1 className="text-xl font-black tracking-[0.18em] text-[#F5F7FA]">SENTINEL ID</h1>
            <p className="text-[11px] font-medium uppercase tracking-[0.16em] text-[#55D6C2] mt-1">
              Account Recovery
            </p>
          </div>

          <div className="aurelion-glass border-[#D6B36A]/25 rounded-2xl p-6 sm:p-8 space-y-5">
            <div className="space-y-1">
              <h2 className="font-display text-lg font-bold text-[#F5F7FA] tracking-tight">Forgot your password?</h2>
              <p className="text-xs text-[#9AA9BA] leading-relaxed">
                Enter your registered email address and we will send a single-use password reset link.
              </p>
            </div>

            {error && (
              <div
                role="alert"
                className="p-3 rounded-lg bg-[#F87171]/15 border border-[#F87171]/40 text-[#FECACA] text-xs flex items-start space-x-2"
              >
                <AlertCircle className="w-4 h-4 shrink-0 text-[#F87171] mt-0.5" />
                <span>{error}</span>
              </div>
            )}

            {sentMessage ? (
              <div
                role="status"
                className="p-4 rounded-xl bg-[#22C55E]/15 border border-[#22C55E]/35 text-[#BBF7D0] text-xs flex items-start gap-2.5"
              >
                <CheckCircle2 className="w-4 h-4 shrink-0 text-[#22C55E] mt-0.5" />
                <span>{sentMessage}</span>
              </div>
            ) : (
              <form onSubmit={handleSubmit} noValidate className="space-y-4">
                <div>
                  <label
                    htmlFor="forgot-email"
                    className="block text-[11px] font-mono text-[#F5F7FA]/90 uppercase tracking-wider mb-1.5"
                  >
                    Registered Email Address
                  </label>
                  <div className="relative">
                    <Mail className="w-4 h-4 text-[#9AA9BA] absolute left-3 top-3" />
                    <input
                      id="forgot-email"
                      type="email"
                      required
                      autoComplete="email"
                      value={email}
                      onChange={(e) => setEmail(e.target.value)}
                      placeholder="you@example.com"
                      disabled={submitting}
                      className="w-full bg-[#101C2C] border border-[#243449] focus:border-[#D6B36A] focus:ring-1 focus:ring-[#D6B36A]/35 rounded-lg pl-9 pr-4 py-2.5 text-sm text-[#F5F7FA] placeholder:text-[#9AA9BA] outline-none font-mono transition disabled:opacity-60"
                    />
                  </div>
                </div>
                <button
                  type="submit"
                  disabled={submitting}
                  className="w-full py-3 rounded-lg bg-[#D6B36A] hover:bg-[#F0D9A3] text-[#0A1422] font-semibold text-sm transition disabled:opacity-50 flex items-center justify-center space-x-2"
                >
                  <Send className="w-4 h-4" />
                  <span>{submitting ? "SENDING..." : "Send Reset Link"}</span>
                </button>
              </form>
            )}

            <div className="pt-4 border-t border-[#243449] flex justify-between items-center text-xs">
              <Link
                href="/login"
                className="inline-flex items-center gap-1.5 font-medium text-[#9AA9BA] hover:text-[#F5F7FA] transition"
              >
                <ArrowLeft className="w-3.5 h-3.5" />
                <span>Back to Sign In</span>
              </Link>
              <Link href="/register" className="font-semibold text-[#F0D9A3] hover:text-[#D6B36A] transition">
                Create Account
              </Link>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}

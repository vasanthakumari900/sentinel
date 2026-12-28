"use client";

import React, { useRef, useState } from "react";
import Link from "next/link";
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
    <div className="min-h-screen bg-[radial-gradient(ellipse_at_top,#132445_0%,#0B1220_48%,#060B16_100%)] text-[#F8FAFC] flex items-center justify-center p-4 sm:p-8">
      <div className="w-full max-w-md space-y-6">
        <div className="flex flex-col items-center text-center">
          <div className="p-1.5 rounded-2xl bg-[#000000] border border-[#304970]/80 shadow-lg mb-3">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img
              src="/sentinel-logo.png"
              alt="SENTINEL ID Logo"
              width={64}
              height={64}
              className="w-14 h-14 sm:w-16 sm:h-16 aspect-square object-contain block"
            />
          </div>
          <h1 className="text-xl font-black tracking-[0.18em] text-white">SENTINEL ID</h1>
          <p className="text-[10px] font-mono uppercase tracking-[0.18em] text-[#06B6D4] mt-1">
            Account Recovery
          </p>
        </div>

        <div className="bg-[#111C2E]/85 backdrop-blur-xl border border-[#304970]/70 rounded-2xl shadow-2xl p-6 sm:p-8 space-y-5">
          <div className="space-y-1">
            <h2 className="text-lg font-bold text-white tracking-tight">Forgot your password?</h2>
            <p className="text-xs text-[#94A3B8] leading-relaxed">
              Enter your registered email address and we will send a single-use password reset link.
            </p>
          </div>

          {error && (
            <div
              role="alert"
              className="p-3 rounded-lg bg-[#EF4444]/15 border border-[#EF4444]/40 text-red-100 text-xs flex items-start space-x-2"
            >
              <AlertCircle className="w-4 h-4 shrink-0 text-[#EF4444] mt-0.5" />
              <span>{error}</span>
            </div>
          )}

          {sentMessage ? (
            <div
              role="status"
              className="p-4 rounded-xl bg-[#10B981]/12 border border-[#10B981]/35 text-[#A7F3D0] text-xs flex items-start gap-2.5"
            >
              <CheckCircle2 className="w-4 h-4 shrink-0 text-[#10B981] mt-0.5" />
              <span>{sentMessage}</span>
            </div>
          ) : (
            <form onSubmit={handleSubmit} noValidate className="space-y-4">
              <div>
                <label
                  htmlFor="forgot-email"
                  className="block text-[11px] font-mono text-[#CBD5E1] uppercase tracking-wider mb-1.5"
                >
                  Registered Email Address
                </label>
                <div className="relative">
                  <Mail className="w-4 h-4 text-[#94A3B8] absolute left-3 top-3" />
                  <input
                    id="forgot-email"
                    type="email"
                    required
                    autoComplete="email"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder="you@example.com"
                    disabled={submitting}
                    className="w-full bg-[#0F1A2C] border border-[#24354F] focus:border-[#3B82F6] focus:ring-1 focus:ring-[#3B82F6]/30 rounded-lg pl-9 pr-4 py-2.5 text-xs text-white placeholder-[#64748B] outline-none font-mono transition disabled:opacity-60"
                  />
                </div>
              </div>
              <button
                type="submit"
                disabled={submitting}
                className="w-full py-3 rounded-lg bg-[#3B82F6] hover:bg-[#2563EB] text-white font-mono font-bold text-xs tracking-wider uppercase transition disabled:opacity-50 flex items-center justify-center space-x-2"
              >
                <Send className="w-4 h-4" />
                <span>{submitting ? "SENDING..." : "Send Reset Link"}</span>
              </button>
            </form>
          )}

          <div className="pt-4 border-t border-[#24354F]/80 flex justify-between items-center text-[11px]">
            <Link
              href="/login"
              className="inline-flex items-center gap-1.5 font-mono text-[#94A3B8] hover:text-white transition"
            >
              <ArrowLeft className="w-3.5 h-3.5" />
              <span>Back to Sign In</span>
            </Link>
            <Link href="/register" className="font-mono text-[#60A5FA] hover:text-[#93C5FD] transition">
              Create Account
            </Link>
          </div>
        </div>
      </div>
    </div>
  );
}

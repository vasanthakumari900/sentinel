"use client";

import React, { Suspense, useMemo, useRef, useState } from "react";
import dynamic from "next/dynamic";
import Link from "next/link";
import { useSearchParams } from "next/navigation";

const AuthShieldScene = dynamic(() => import("@/components/three/AuthShieldScene"), {
  ssr: false,
  loading: () => (
    /* eslint-disable-next-line @next/next/no-img-element */
    <img
      src="/images/sentinel/password-recovery.svg"
      alt="Secure password reset illustration"
      className="w-full max-w-[300px] h-auto object-contain animate-aurelion-float"
    />
  ),
});
import { apiRequest, getErrorMessage } from "@/lib/api";
import { evaluatePasswordStrength } from "@/lib/passwordStrength";
import { AlertCircle, ArrowLeft, CheckCircle2, Eye, EyeOff, KeyRound, Lock } from "lucide-react";

function ResetPasswordForm() {
  const params = useSearchParams();
  const token = (params.get("token") || "").trim();
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [showNew, setShowNew] = useState(false);
  const [showConfirm, setShowConfirm] = useState(false);
  const [error, setError] = useState("");
  const [doneMessage, setDoneMessage] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const submittingRef = useRef(false);

  const strength = useMemo(() => evaluatePasswordStrength(newPassword), [newPassword]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (submittingRef.current || submitting) return;
    if (!token || token.length < 20) {
      setError("Invalid or missing password reset token. Please request a new reset link.");
      return;
    }
    if (!strength.checks.length12 || !strength.checks.threeClassesOr16 || !strength.checks.within72Bytes) {
      setError("Password must be 12–72 bytes and include at least 3 of: uppercase, lowercase, digit, symbol (or 16+ characters).");
      return;
    }
    if (newPassword !== confirmPassword) {
      setError("Passwords do not match.");
      return;
    }
    submittingRef.current = true;
    setError("");
    setSubmitting(true);
    try {
      const res = await apiRequest<{ message: string }>("/api/v1/auth/reset-password", {
        method: "POST",
        body: JSON.stringify({
          token,
          new_password: newPassword,
          confirm_password: confirmPassword,
        }),
      });
      setNewPassword("");
      setConfirmPassword("");
      setDoneMessage(res.message || "Password reset successfully. Please sign in with your new password.");
    } catch (err: unknown) {
      setError(getErrorMessage(err, "Unable to reset password. The link may have expired or already been used."));
    } finally {
      setSubmitting(false);
      submittingRef.current = false;
    }
  };

  return (
    <div className="aurelion-glass border-[#D6B36A]/25 rounded-2xl p-6 sm:p-8 space-y-5">
      <div className="space-y-1">
        <h2 className="font-display text-lg font-bold text-[#F5F7FA] tracking-tight">Choose a new password</h2>
        <p className="text-xs text-[#9AA9BA] leading-relaxed">
          Completing this reset immediately signs out all previously active sessions.
        </p>
      </div>

      {error && (
        <div
          role="alert"
          className="p-3 rounded-lg bg-[#F87171]/15 border border-[#F87171]/40 text-red-100 text-xs flex items-start space-x-2"
        >
          <AlertCircle className="w-4 h-4 shrink-0 text-[#F87171] mt-0.5" />
          <span>{error}</span>
        </div>
      )}

      {doneMessage ? (
        <div className="space-y-4">
          <div
            role="status"
            className="p-4 rounded-xl bg-[#22C55E]/15 border border-[#22C55E]/35 text-[#A7F3D0] text-xs flex items-start gap-2.5"
          >
            <CheckCircle2 className="w-4 h-4 shrink-0 text-[#22C55E] mt-0.5" />
            <span>{doneMessage}</span>
          </div>
          <Link
            href="/login"
            className="w-full py-3 rounded-lg bg-primary hover:bg-primary-hover text-[#0A1422] font-semibold text-sm transition flex items-center justify-center"
          >
            Proceed to Sign In
          </Link>
        </div>
      ) : (
        <form onSubmit={handleSubmit} noValidate className="space-y-4">
          <div>
            <label
              htmlFor="reset-new-password"
              className="block text-[11px] font-mono text-[#CBD5E1] uppercase tracking-wider mb-1.5"
            >
              New Password
            </label>
            <div className="relative">
              <Lock className="w-4 h-4 text-[#9AA9BA] absolute left-3 top-3" />
              <input
                id="reset-new-password"
                type={showNew ? "text" : "password"}
                required
                autoComplete="new-password"
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
                placeholder="12–72 bytes, 3+ types or 16+ chars"
                disabled={submitting}
                className="w-full bg-inset border border-border-subtle focus:border-[#D6B36A] focus:ring-1 focus:ring-[#D6B36A]/35 rounded-lg pl-9 pr-10 py-2.5 text-sm text-text-primary placeholder:text-text-muted outline-none font-mono transition disabled:opacity-60"
              />
              <button
                type="button"
                aria-label={showNew ? "Hide password" : "Show password"}
                onClick={() => setShowNew(!showNew)}
                className="absolute right-3 top-2.5 p-0.5 text-[#9AA9BA] hover:text-[#E2E8F0] transition"
              >
                {showNew ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
              </button>
            </div>
            <p className="mt-1.5 text-[10px] font-mono text-[#9AA9BA]">
              12–72 bytes (UTF-8); at least 3 of uppercase, lowercase, digit, symbol — OR 16+ characters.
            </p>
            {newPassword && (
              <div className="mt-2 space-y-1.5">
                <div className="grid grid-cols-4 gap-1">
                  {[1, 2, 3, 4].map((seg) => (
                    <div
                      key={seg}
                      className={`h-1.5 rounded-full transition-colors ${
                        strength.score >= seg ? strength.barClass : "bg-[#243449]"
                      }`}
                    />
                  ))}
                </div>
                <p className="text-[10px] font-mono text-[#9AA9BA]">Strength: {strength.label}</p>
              </div>
            )}
          </div>

          <div>
            <label
              htmlFor="reset-confirm-password"
              className="block text-[11px] font-mono text-[#CBD5E1] uppercase tracking-wider mb-1.5"
            >
              Confirm New Password
            </label>
            <div className="relative">
              <Lock className="w-4 h-4 text-[#9AA9BA] absolute left-3 top-3" />
              <input
                id="reset-confirm-password"
                type={showConfirm ? "text" : "password"}
                required
                autoComplete="new-password"
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
                placeholder="Re-enter your new password"
                disabled={submitting}
                className="w-full bg-inset border border-border-subtle focus:border-[#D6B36A] focus:ring-1 focus:ring-[#D6B36A]/35 rounded-lg pl-9 pr-10 py-2.5 text-sm text-text-primary placeholder:text-text-muted outline-none font-mono transition disabled:opacity-60"
              />
              <button
                type="button"
                aria-label={showConfirm ? "Hide confirm password" : "Show confirm password"}
                onClick={() => setShowConfirm(!showConfirm)}
                className="absolute right-3 top-2.5 p-0.5 text-[#9AA9BA] hover:text-[#E2E8F0] transition"
              >
                {showConfirm ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
              </button>
            </div>
          </div>

          <button
            type="submit"
            disabled={submitting}
            className="w-full py-3 rounded-lg bg-primary hover:bg-primary-hover text-[#0A1422] font-semibold text-sm transition disabled:opacity-50 flex items-center justify-center space-x-2"
          >
            <KeyRound className="w-4 h-4" />
            <span>{submitting ? "UPDATING..." : "Reset Password"}</span>
          </button>
        </form>
      )}

      <div className="pt-4 border-t border-[#243449]/80">
        <Link
          href="/login"
          className="inline-flex items-center gap-1.5 text-[11px] font-mono text-[#9AA9BA] hover:text-white transition"
        >
          <ArrowLeft className="w-3.5 h-3.5" />
          <span>Back to Sign In</span>
        </Link>
      </div>
    </div>
  );
}

export default function ResetPasswordPage() {
  return (
    <div className="min-h-screen bg-[#040812] text-[#F5F7FA] flex flex-col lg:flex-row">
      <div className="hidden lg:flex lg:w-[48%] relative overflow-hidden border-r border-[#1E2E44] aurelion-3d-stage-bg p-12 flex-col justify-between">
        <div className="absolute inset-0 aurelion-depth-grid opacity-45 pointer-events-none" aria-hidden="true" />
        <div className="relative z-10 flex items-center space-x-3">
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img
            src="/sentinel-logo.png"
            alt="SENTINEL ID Logo"
            className="w-10 h-10 rounded-xl border border-[#22D3EE]/35 bg-[#070D19] object-contain p-0.5 mix-blend-lighten"
          />
          <div>
            <div className="font-display text-base font-bold tracking-[0.16em] text-[#F5F7FA]">SENTINEL ID</div>
            <div className="text-[11px] font-mono tracking-[0.12em] uppercase text-[#22D3EE]">
              Password Reset
            </div>
          </div>
        </div>
        <div className="relative z-10 flex flex-col items-center text-center space-y-5 my-auto">
          <AuthShieldScene
            fallbackSrc="/images/sentinel/password-recovery.svg"
            fallbackAlt="Secure password reset illustration"
            accent="blue"
          />
          <div className="space-y-2 max-w-sm">
            <h1 className="font-display text-2xl font-bold text-[#F5F7FA] tracking-tight">
              Restore Protected <span className="aurelion-neon-gold">Access</span>
            </h1>
            <p className="text-sm text-[#9AA9BA] leading-relaxed">
              Setting a new password immediately invalidates all prior sessions across devices.
            </p>
          </div>
        </div>
        <div className="relative z-10 text-[11px] font-mono text-[#9AA9BA]">SENTINEL ID PLATFORM</div>
      </div>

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
              Password Reset
            </p>
          </div>

          <Suspense
            fallback={
              <div className="bg-[#1B2A3C]/90 border border-[#D6B36A]/25 rounded-2xl p-8 text-center text-xs font-mono text-[#9AA9BA]">
                Loading reset form...
              </div>
            }
          >
            <ResetPasswordForm />
          </Suspense>
        </div>
      </div>
    </div>
  );
}

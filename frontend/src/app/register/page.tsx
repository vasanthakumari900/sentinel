"use client";

import React, { useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { apiRequest, getErrorMessage } from "@/lib/api";
import { clearPendingChallenge } from "@/lib/auth-challenge";
import { evaluatePasswordStrength } from "@/lib/passwordStrength";
import {
  AlertCircle,
  CheckCircle2,
  Eye,
  EyeOff,
  Lock,
  Mail,
  UserPlus,
  User as UserIcon,
} from "lucide-react";

interface SignupConfirmationResponse {
  status: string;
  email_verified: boolean;
  account_status: string;
  message: string;
}

export default function RegisterPage() {
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [showConfirm, setShowConfirm] = useState(false);
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const submittingRef = useRef(false);
  const router = useRouter();

  const strength = useMemo(() => evaluatePasswordStrength(password), [password]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (submittingRef.current || submitting) return;

    const cleanName = fullName.trim();
    const cleanEmail = email.trim().toLowerCase();
    if (cleanName.length < 2) {
      setError("Please enter your full name (at least 2 characters).");
      return;
    }
    if (!cleanEmail || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(cleanEmail)) {
      setError("Please enter a valid email address.");
      return;
    }
    if (!strength.checks.length12 || !strength.checks.threeClassesOr16 || !strength.checks.within72Bytes) {
      setError("Password must be 12–72 bytes and include at least 3 of: uppercase, lowercase, digit, symbol (or 16+ characters).");
      return;
    }
    if (password !== confirmPassword) {
      setError("Passwords do not match.");
      return;
    }

    submittingRef.current = true;
    setError("");
    setSubmitting(true);
    clearPendingChallenge();

    try {
      await apiRequest<SignupConfirmationResponse>("/api/v1/auth/signup", {
        method: "POST",
        body: JSON.stringify({
          full_name: cleanName,
          email: cleanEmail,
          password,
          confirm_password: confirmPassword,
        }),
      });
      setPassword("");
      setConfirmPassword("");
      clearPendingChallenge();
      router.push("/login?registered=1");
    } catch (err: unknown) {
      setError(getErrorMessage(err, "Unable to create account. Please review your details and try again."));
    } finally {
      setSubmitting(false);
      submittingRef.current = false;
    }
  };

  return (
    <div className="min-h-screen bg-[radial-gradient(ellipse_at_top,#132445_0%,#0B1220_48%,#060B16_100%)] text-[#F8FAFC] flex items-center justify-center p-4 sm:p-8 relative overflow-hidden">
      <div className="absolute inset-0 cyber-grid opacity-30 pointer-events-none" aria-hidden="true" />
      <div className="relative z-10 w-full max-w-md space-y-6">
        <div className="flex flex-col items-center text-center">
          <div className="p-1.5 rounded-2xl bg-inset border border-border-strong shadow-lg mb-3">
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
            Create Your Account
          </p>
        </div>

        <div className="bg-[#111C2E]/85 backdrop-blur-xl border border-[#304970]/70 rounded-2xl shadow-2xl p-6 sm:p-8 space-y-5">
          <div className="space-y-1">
            <h2 className="text-lg font-bold text-white tracking-tight">Register for SENTINEL ID</h2>
            <p className="text-xs text-[#94A3B8] leading-relaxed">
              Create your account below. After registering, sign in on the login page to verify your email with a six-digit OTP.
            </p>
          </div>

          {error && (
            <div
              role="alert"
              className="p-3 rounded-lg bg-[#EF4444]/15 border border-[#EF4444]/40 text-red-100 text-xs flex items-start space-x-2"
            >
              <AlertCircle className="w-4 h-4 shrink-0 text-[#EF4444] mt-0.5" />
              <div className="space-y-1">
                <div>{error}</div>
                {/already registered/i.test(error) && (
                  <Link
                    href="/login"
                    className="inline-block font-mono font-semibold text-[#93C5FD] underline hover:text-white transition"
                  >
                    Go to Login
                  </Link>
                )}
              </div>
            </div>
          )}

          <form onSubmit={handleSubmit} noValidate className="space-y-4">
            <div>
              <label
                htmlFor="register-full-name"
                className="block text-[11px] font-mono text-[#CBD5E1] uppercase tracking-wider mb-1.5"
              >
                Full Name
              </label>
              <div className="relative">
                <UserIcon className="w-4 h-4 text-[#94A3B8] absolute left-3 top-3" />
                <input
                  id="register-full-name"
                  type="text"
                  required
                  autoComplete="name"
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                  placeholder="Enter your full name"
                  disabled={submitting}
                  className="w-full bg-inset border border-border-subtle focus:border-[#3B82F6] focus:ring-1 focus:ring-[#3B82F6]/30 rounded-lg pl-9 pr-4 py-2.5 text-sm text-text-primary placeholder:text-text-muted outline-none transition disabled:opacity-60"
                />
              </div>
            </div>

            <div>
              <label
                htmlFor="register-email"
                className="block text-[11px] font-mono text-[#CBD5E1] uppercase tracking-wider mb-1.5"
              >
                Email Address
              </label>
              <div className="relative">
                <Mail className="w-4 h-4 text-[#94A3B8] absolute left-3 top-3" />
                <input
                  id="register-email"
                  type="email"
                  required
                  autoComplete="email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="you@example.com"
                  disabled={submitting}
                  className="w-full bg-inset border border-border-subtle focus:border-[#3B82F6] focus:ring-1 focus:ring-[#3B82F6]/30 rounded-lg pl-9 pr-4 py-2.5 text-sm text-text-primary placeholder:text-text-muted outline-none font-mono transition disabled:opacity-60"
                />
              </div>
            </div>

            <div>
              <label
                htmlFor="register-password"
                className="block text-[11px] font-mono text-[#CBD5E1] uppercase tracking-wider mb-1.5"
              >
                Password
              </label>
              <div className="relative">
                <Lock className="w-4 h-4 text-[#94A3B8] absolute left-3 top-3" />
                <input
                  id="register-password"
                  type={showPassword ? "text" : "password"}
                  required
                  autoComplete="new-password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="12–72 bytes, 3+ types or 16+ chars"
                  disabled={submitting}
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
              <ul className="mt-2 space-y-1 text-xs text-text-muted">
                <li className="flex items-center gap-1.5">
                  <CheckCircle2
                    className={`w-3.5 h-3.5 shrink-0 ${
                      strength.checks.length12 && strength.checks.within72Bytes
                        ? "text-status-success"
                        : "text-text-muted"
                    }`}
                  />
                  <span>12–72 bytes (UTF-8)</span>
                </li>
                <li className="flex items-center gap-1.5">
                  <CheckCircle2
                    className={`w-3.5 h-3.5 shrink-0 ${
                      strength.checks.threeClassesOr16 ? "text-status-success" : "text-text-muted"
                    }`}
                  />
                  <span>At least 3 of: uppercase, lowercase, digit, symbol — OR 16+ characters</span>
                </li>
              </ul>
              {password && (
                <div className="mt-2 space-y-1.5" data-testid="password-strength-indicator">
                  <div className="grid grid-cols-4 gap-1">
                    {[1, 2, 3, 4].map((seg) => (
                      <div
                        key={seg}
                        className={`h-1.5 rounded-full transition-colors ${
                          strength.score >= seg ? strength.barClass : "bg-[#24354F]"
                        }`}
                      />
                    ))}
                  </div>
                  <div className="text-[10px] font-mono text-[#94A3B8]">
                    <span>Strength: {strength.label}</span>
                  </div>
                </div>
              )}
            </div>

            <div>
              <label
                htmlFor="register-confirm-password"
                className="block text-[11px] font-mono text-[#CBD5E1] uppercase tracking-wider mb-1.5"
              >
                Confirm Password
              </label>
              <div className="relative">
                <Lock className="w-4 h-4 text-[#94A3B8] absolute left-3 top-3" />
                <input
                  id="register-confirm-password"
                  type={showConfirm ? "text" : "password"}
                  required
                  autoComplete="new-password"
                  value={confirmPassword}
                  onChange={(e) => setConfirmPassword(e.target.value)}
                  placeholder="Re-enter your password"
                  disabled={submitting}
                  className="w-full bg-inset border border-border-subtle focus:border-[#3B82F6] focus:ring-1 focus:ring-[#3B82F6]/30 rounded-lg pl-9 pr-10 py-2.5 text-sm text-text-primary placeholder:text-text-muted outline-none font-mono transition disabled:opacity-60"
                />
                <button
                  type="button"
                  aria-label={showConfirm ? "Hide confirm password" : "Show confirm password"}
                  onClick={() => setShowConfirm(!showConfirm)}
                  className="absolute right-3 top-2.5 p-0.5 text-[#94A3B8] hover:text-[#E2E8F0] transition"
                >
                  {showConfirm ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                </button>
              </div>
            </div>

            <button
              type="submit"
              disabled={submitting}
              className="w-full mt-2 py-3 rounded-lg bg-primary hover:bg-primary-hover text-white font-semibold text-sm tracking-wide transition disabled:opacity-50 flex items-center justify-center space-x-2 shadow-sm"
            >
              {submitting ? (
                <>
                  <div className="w-4 h-4 border-2 border-white border-t-transparent rounded-full animate-spin" />
                  <span>CREATING ACCOUNT...</span>
                </>
              ) : (
                <>
                  <UserPlus className="w-4 h-4" />
                  <span>Create Account</span>
                </>
              )}
            </button>
          </form>

          <div className="pt-4 border-t border-[#24354F]/80 flex items-center justify-between text-[11px] text-[#94A3B8]">
            <span>Already have an account?</span>
            <Link href="/login" className="font-mono font-semibold text-[#60A5FA] hover:text-[#93C5FD] transition">
              Sign In
            </Link>
          </div>
        </div>

        <p className="text-center text-xs text-text-muted leading-relaxed">
          Passwords are stored exclusively as bcrypt hashes. A six-digit email OTP is required on every login before any session begins.
        </p>
      </div>
    </div>
  );
}

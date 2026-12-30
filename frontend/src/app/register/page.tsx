"use client";

import React, { useMemo, useRef, useState } from "react";
import dynamic from "next/dynamic";
import Link from "next/link";
import { useRouter } from "next/navigation";

const AuthShieldScene = dynamic(() => import("@/components/three/AuthShieldScene"), {
  ssr: false,
  loading: () => (
    /* eslint-disable-next-line @next/next/no-img-element */
    <img
      src="/images/sentinel/secure-registration.svg"
      alt="Protected account registration illustration"
      className="w-full max-w-[300px] h-auto object-contain animate-aurelion-float"
    />
  ),
});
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
    <div className="min-h-screen bg-[#040812] text-[#F5F7FA] flex flex-col lg:flex-row relative overflow-hidden">
      {/* Left AURELION 3D Registration Panel */}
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
                Identity Registration
              </div>
            </div>
          </Link>
          <Link href="/" className="text-xs font-medium text-[#9AA9BA] hover:text-[#E6FBFF] transition-colors">
            ← Overview
          </Link>
        </div>

        <div className="relative z-10 flex flex-col items-center text-center space-y-5 my-auto">
          <AuthShieldScene
            fallbackSrc="/images/sentinel/secure-registration.svg"
            fallbackAlt="Protected account registration illustration"
            accent="gold"
          />
          <div className="space-y-2 max-w-sm">
            <h1 className="font-display text-2xl font-bold text-[#F5F7FA] tracking-tight">
              Protected Identity <span className="aurelion-neon-gold">Onboarding</span>
            </h1>
            <p className="text-sm text-[#9AA9BA] leading-relaxed">
              Credentials are protected with bcrypt hashing. Every sign-in requires email OTP verification before any session begins.
            </p>
          </div>
        </div>

        <div className="relative z-10 text-[11px] font-mono text-[#9AA9BA] flex justify-between">
          <span>SENTINEL ID PLATFORM</span>
          <span className="text-[#D6B36A]/90">Zero plaintext storage</span>
        </div>
      </div>

      {/* Right Form Panel */}
      <div className="flex-1 flex items-center justify-center p-4 sm:p-8">
        <div className="relative z-10 w-full max-w-md space-y-6">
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
              Create Your Account
            </p>
          </div>

          <div className="aurelion-glass border-[#D6B36A]/25 rounded-2xl p-6 sm:p-8 space-y-5">
            <div className="space-y-1">
              <h2 className="font-display text-lg font-bold text-[#F5F7FA] tracking-tight">Register for SENTINEL ID</h2>
              <p className="text-xs text-[#9AA9BA] leading-relaxed">
                Create your account below. After registering, sign in on the login page to verify your email with a six-digit OTP.
              </p>
            </div>

            {error && (
              <div
                role="alert"
                className="p-3 rounded-lg bg-[#F87171]/15 border border-[#F87171]/40 text-[#FECACA] text-xs flex items-start space-x-2"
              >
                <AlertCircle className="w-4 h-4 shrink-0 text-[#F87171] mt-0.5" />
                <div className="space-y-1">
                  <div>{error}</div>
                  {/already registered/i.test(error) && (
                    <Link
                      href="/login"
                      className="inline-block font-mono font-semibold text-[#F0D9A3] underline hover:text-white transition"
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
                  className="block text-[11px] font-mono text-[#F5F7FA]/90 uppercase tracking-wider mb-1.5"
                >
                  Full Name
                </label>
                <div className="relative">
                  <UserIcon className="w-4 h-4 text-[#9AA9BA] absolute left-3 top-3" />
                  <input
                    id="register-full-name"
                    type="text"
                    required
                    autoComplete="name"
                    value={fullName}
                    onChange={(e) => setFullName(e.target.value)}
                    placeholder="Enter your full name"
                    disabled={submitting}
                    className="w-full bg-[#101C2C] border border-[#243449] focus:border-[#D6B36A] focus:ring-1 focus:ring-[#D6B36A]/35 rounded-lg pl-9 pr-4 py-2.5 text-sm text-[#F5F7FA] placeholder:text-[#9AA9BA] outline-none transition disabled:opacity-60"
                  />
                </div>
              </div>

              <div>
                <label
                  htmlFor="register-email"
                  className="block text-[11px] font-mono text-[#F5F7FA]/90 uppercase tracking-wider mb-1.5"
                >
                  Email Address
                </label>
                <div className="relative">
                  <Mail className="w-4 h-4 text-[#9AA9BA] absolute left-3 top-3" />
                  <input
                    id="register-email"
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

              <div>
                <label
                  htmlFor="register-password"
                  className="block text-[11px] font-mono text-[#F5F7FA]/90 uppercase tracking-wider mb-1.5"
                >
                  Password
                </label>
                <div className="relative">
                  <Lock className="w-4 h-4 text-[#9AA9BA] absolute left-3 top-3" />
                  <input
                    id="register-password"
                    type={showPassword ? "text" : "password"}
                    required
                    autoComplete="new-password"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder="12–72 bytes, 3+ types or 16+ chars"
                    disabled={submitting}
                    className="w-full bg-[#101C2C] border border-[#243449] focus:border-[#D6B36A] focus:ring-1 focus:ring-[#D6B36A]/35 rounded-lg pl-9 pr-10 py-2.5 text-sm text-[#F5F7FA] placeholder:text-[#9AA9BA] outline-none font-mono transition disabled:opacity-60"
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
                <ul className="mt-2 space-y-1 text-xs text-[#9AA9BA]">
                  <li className="flex items-center gap-1.5">
                    <CheckCircle2
                      className={`w-3.5 h-3.5 shrink-0 ${
                        strength.checks.length12 && strength.checks.within72Bytes
                          ? "text-[#22C55E]"
                          : "text-[#718096]"
                      }`}
                    />
                    <span>12–72 bytes (UTF-8)</span>
                  </li>
                  <li className="flex items-center gap-1.5">
                    <CheckCircle2
                      className={`w-3.5 h-3.5 shrink-0 ${
                        strength.checks.threeClassesOr16 ? "text-[#22C55E]" : "text-[#718096]"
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
                            strength.score >= seg ? strength.barClass : "bg-[#243449]"
                          }`}
                        />
                      ))}
                    </div>
                    <div className="text-[11px] font-mono text-[#9AA9BA]">
                      <span>Strength: {strength.label}</span>
                    </div>
                  </div>
                )}
              </div>

              <div>
                <label
                  htmlFor="register-confirm-password"
                  className="block text-[11px] font-mono text-[#F5F7FA]/90 uppercase tracking-wider mb-1.5"
                >
                  Confirm Password
                </label>
                <div className="relative">
                  <Lock className="w-4 h-4 text-[#9AA9BA] absolute left-3 top-3" />
                  <input
                    id="register-confirm-password"
                    type={showConfirm ? "text" : "password"}
                    required
                    autoComplete="new-password"
                    value={confirmPassword}
                    onChange={(e) => setConfirmPassword(e.target.value)}
                    placeholder="Re-enter your password"
                    disabled={submitting}
                    className="w-full bg-[#101C2C] border border-[#243449] focus:border-[#D6B36A] focus:ring-1 focus:ring-[#D6B36A]/35 rounded-lg pl-9 pr-10 py-2.5 text-sm text-[#F5F7FA] placeholder:text-[#9AA9BA] outline-none font-mono transition disabled:opacity-60"
                  />
                  <button
                    type="button"
                    aria-label={showConfirm ? "Hide confirm password" : "Show confirm password"}
                    onClick={() => setShowConfirm(!showConfirm)}
                    className="absolute right-3 top-2.5 p-0.5 text-[#9AA9BA] hover:text-[#F5F7FA] transition"
                  >
                    {showConfirm ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                  </button>
                </div>
              </div>

              <button
                type="submit"
                disabled={submitting}
                className="w-full mt-2 py-3 rounded-lg bg-[#D6B36A] hover:bg-[#F0D9A3] text-[#0A1422] font-semibold text-sm tracking-wide transition disabled:opacity-50 flex items-center justify-center space-x-2 shadow-[0_8px_20px_-8px_rgba(214,179,106,0.55)]"
              >
                {submitting ? (
                  <>
                    <div className="w-4 h-4 border-2 border-[#0A1422] border-t-transparent rounded-full animate-spin" />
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

            <div className="pt-4 border-t border-[#243449] flex items-center justify-between text-xs text-[#9AA9BA]">
              <span>Already have an account?</span>
              <Link href="/login" className="font-semibold text-[#F0D9A3] hover:text-[#D6B36A] transition">
                Sign In
              </Link>
            </div>
          </div>

          <p className="text-center text-xs text-[#9AA9BA] leading-relaxed">
            Passwords are stored exclusively as bcrypt hashes. A six-digit email OTP is required on every login before any session begins.
          </p>
        </div>
      </div>
    </div>
  );
}

"use client";

import React, { useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import {
  AlertCircle,
  ArrowLeft,
  CheckCircle2,
  Clock,
  MailCheck,
  RefreshCw,
  ShieldCheck,
  Smartphone,
} from "lucide-react";
import { ApiError, apiRequest, getErrorMessage } from "@/lib/api";
import {
  AuthFlowState,
  PendingLoginChallenge,
  applyOtpDigitInput,
  clearPendingChallenge,
  formatCountdown,
  savePendingChallenge,
} from "@/lib/auth-challenge";
import { useAuth, User } from "@/lib/auth-context";
import { sanitizeCallbackUrl } from "@/lib/clientHelpers";

interface AuthSessionResponse {
  access_token: string;
  token_type: string;
  user: User;
}

interface ChallengeContinuationResponse {
  status: "OTP_REQUIRED" | "MFA_REQUIRED";
  challenge_id: string;
  challenge_token: string;
  masked_email: string;
  expires_in_seconds: number;
  resend_cooldown_seconds: number;
  mfa_required: boolean;
  message: string;
}

interface OtpVerificationCardProps {
  initialChallenge: PendingLoginChallenge;
}

function SecurityLockIllustration({ isMfa }: { isMfa: boolean }) {
  return (
    <div className="relative flex items-center justify-center w-28 h-28 mx-auto mb-5 select-none">
      {/* Subtle radial depth halo */}
      <div
        className="absolute inset-1 rounded-full bg-gradient-to-br from-[#3B82F6]/30 via-[#06B6D4]/20 to-transparent blur-xl"
        aria-hidden="true"
      />
      <svg
        viewBox="0 0 140 140"
        className="relative w-28 h-28 drop-shadow-[0_14px_26px_rgba(0,0,0,0.55)]"
        role="img"
        aria-label="SENTINEL ID 3D Security Lock"
      >
        <defs>
          <linearGradient id="shackleGrad" x1="0%" y1="0%" x2="100%" y2="100%">
            <stop offset="0%" stopColor="#E2E8F0" />
            <stop offset="45%" stopColor="#94A3B8" />
            <stop offset="100%" stopColor="#334155" />
          </linearGradient>
          <linearGradient id="lockBodyOuter" x1="0%" y1="0%" x2="100%" y2="100%">
            <stop offset="0%" stopColor="#2B4B82" />
            <stop offset="50%" stopColor="#172A4D" />
            <stop offset="100%" stopColor="#0C172B" />
          </linearGradient>
          <linearGradient id="lockBodyInner" x1="15%" y1="0%" x2="85%" y2="100%">
            <stop offset="0%" stopColor="#3B82F6" stopOpacity="0.35" />
            <stop offset="60%" stopColor="#0F1F3A" stopOpacity="0.92" />
            <stop offset="100%" stopColor="#06B6D4" stopOpacity="0.22" />
          </linearGradient>
          <linearGradient id="shieldAccent" x1="0%" y1="0%" x2="0%" y2="100%">
            <stop offset="0%" stopColor={isMfa ? "#22D3EE" : "#60A5FA"} />
            <stop offset="100%" stopColor={isMfa ? "#0284C7" : "#2563EB"} />
          </linearGradient>
        </defs>

        {/* Ground reflection */}
        <ellipse cx="70" cy="126" rx="34" ry="6" fill="#020617" opacity="0.7" />

        {/* 3D Bevelled Shackle */}
        <path
          d="M46 62 V43 C46 27 56.5 16 70 16 C83.5 16 94 27 94 43 V62"
          fill="none"
          stroke="url(#shackleGrad)"
          strokeWidth="12"
          strokeLinecap="round"
        />
        <path
          d="M49 60 V43 C49 30 58 20 70 20 C82 20 91 30 91 43 V60"
          fill="none"
          stroke="#F8FAFC"
          strokeOpacity="0.28"
          strokeWidth="2.5"
          strokeLinecap="round"
        />

        {/* Back depth slab */}
        <rect x="30" y="57" width="84" height="62" rx="18" fill="#060D1A" opacity="0.85" />
        {/* Main padlock body */}
        <rect
          x="26"
          y="53"
          width="88"
          height="64"
          rx="18"
          fill="url(#lockBodyOuter)"
          stroke="#4E75B8"
          strokeOpacity="0.65"
          strokeWidth="1.5"
        />
        {/* Glass inner face */}
        <rect
          x="33"
          y="60"
          width="74"
          height="50"
          rx="13"
          fill="url(#lockBodyInner)"
          stroke="#93C5FD"
          strokeOpacity="0.18"
          strokeWidth="1"
        />
        {/* Specular top edge */}
        <path d="M44 63 H96" stroke="#FFFFFF" strokeOpacity="0.32" strokeWidth="1.6" strokeLinecap="round" />

        {/* Integrated SENTINEL ID shield mark */}
        <path
          d="M70 67 L86 73.5 V85.5 C86 94.5 79.5 101 70 105 C60.5 101 54 94.5 54 85.5 V73.5 Z"
          fill="url(#shieldAccent)"
          stroke="#E0F2FE"
          strokeOpacity="0.6"
          strokeWidth="1.2"
        />
        <path
          d="M64.5 85.5 L68.5 89.5 L76.5 80.5"
          fill="none"
          stroke="#F8FAFC"
          strokeWidth="2.6"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      </svg>
    </div>
  );
}

export default function OtpVerificationCard({ initialChallenge }: OtpVerificationCardProps) {
  const [challenge, setChallenge] = useState<PendingLoginChallenge>(initialChallenge);
  const [flowState, setFlowState] = useState<AuthFlowState>(initialChallenge.stage);
  const [digits, setDigits] = useState<string[]>(["", "", "", "", "", ""]);
  const [errorMsg, setErrorMsg] = useState("");
  const [statusMsg, setStatusMsg] = useState(
    initialChallenge.stage === "MFA_PENDING"
      ? "Email verified. Enter your 6-digit authenticator app code."
      : "Verification code sent successfully."
  );
  const [nowMs, setNowMs] = useState(() => Date.now());
  const [resending, setResending] = useState(false);
  const inputRefs = useRef<Array<HTMLInputElement | null>>([]);
  const submittingRef = useRef(false);
  const { login } = useAuth();
  const router = useRouter();

  useEffect(() => {
    const timer = window.setInterval(() => setNowMs(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, []);

  useEffect(() => {
    inputRefs.current[0]?.focus();
  }, [flowState]);

  const secondsRemaining = Math.max(0, Math.ceil((challenge.expiresAtMs - nowMs) / 1000));
  const resendCooldown = Math.max(0, Math.ceil((challenge.resendAvailableAtMs - nowMs) / 1000));
  const isExpired = secondsRemaining <= 0;
  const codeValue = useMemo(() => digits.join(""), [digits]);
  const isMfaStage = flowState === "MFA_PENDING" || challenge.stage === "MFA_PENDING";
  const isVerifying = flowState === "OTP_VERIFYING";
  const isComplete = codeValue.length === 6 && /^\d{6}$/.test(codeValue);

  const handleDigitChange = (index: number, raw: string) => {
    if (isVerifying) return;
    setErrorMsg("");
    const { next, focusIndex } = applyOtpDigitInput(digits, index, raw);
    setDigits(next);
    window.requestAnimationFrame(() => {
      inputRefs.current[focusIndex]?.focus();
    });
  };

  const handleKeyDown = (index: number, e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "Backspace") {
      if (!digits[index] && index > 0) {
        e.preventDefault();
        const next = [...digits];
        next[index - 1] = "";
        setDigits(next);
        inputRefs.current[index - 1]?.focus();
      }
      return;
    }
    if (e.key === "ArrowLeft" && index > 0) {
      e.preventDefault();
      inputRefs.current[index - 1]?.focus();
      return;
    }
    if (e.key === "ArrowRight" && index < 5) {
      e.preventDefault();
      inputRefs.current[index + 1]?.focus();
    }
  };

  const handlePaste = (e: React.ClipboardEvent<HTMLInputElement>) => {
    e.preventDefault();
    if (isVerifying) return;
    const pasted = e.clipboardData.getData("text");
    const { next, focusIndex } = applyOtpDigitInput(digits, 0, pasted);
    setErrorMsg("");
    setDigits(next);
    window.requestAnimationFrame(() => {
      inputRefs.current[focusIndex]?.focus();
    });
  };

  const handleVerifySubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (submittingRef.current || isVerifying || !isComplete || isExpired) return;
    submittingRef.current = true;
    setErrorMsg("");
    setStatusMsg("");
    setFlowState("OTP_VERIFYING");

    try {
      if (isMfaStage) {
        const session = await apiRequest<AuthSessionResponse>("/api/v1/auth/verify-mfa", {
          method: "POST",
          body: JSON.stringify({
            challenge_id: challenge.challengeId,
            challenge_token: challenge.challengeToken,
            totp_code: codeValue,
          }),
        });
        clearPendingChallenge();
        setDigits(["", "", "", "", "", ""]);
        setFlowState("AUTHENTICATED");
        login(session.access_token, session.user);
        const dest = session.user?.must_change_password
          ? "/settings"
          : sanitizeCallbackUrl(challenge.callbackUrl, "/dashboard");
        router.push(dest);
        return;
      }

      const res = await apiRequest<AuthSessionResponse | ChallengeContinuationResponse>(
        "/api/v1/auth/verify-email-otp",
        {
          method: "POST",
          body: JSON.stringify({
            challenge_id: challenge.challengeId,
            challenge_token: challenge.challengeToken,
            otp_code: codeValue,
          }),
        }
      );

      if ("status" in res && res.status === "MFA_REQUIRED") {
        const updated: PendingLoginChallenge = {
          ...challenge,
          expiresAtMs: Date.now() + res.expires_in_seconds * 1000,
          resendAvailableAtMs: Date.now(),
          stage: "MFA_PENDING",
        };
        savePendingChallenge(updated);
        setChallenge(updated);
        setDigits(["", "", "", "", "", ""]);
        setStatusMsg(res.message || "Email verified. Enter your 6-digit authenticator app code.");
        setFlowState("MFA_PENDING");
        return;
      }

      const session = res as AuthSessionResponse;
      clearPendingChallenge();
      setDigits(["", "", "", "", "", ""]);
      setFlowState("AUTHENTICATED");
      login(session.access_token, session.user);
      const dest = session.user?.must_change_password
        ? "/settings"
        : sanitizeCallbackUrl(challenge.callbackUrl, "/dashboard");
      router.push(dest);
    } catch (err: unknown) {
      setFlowState(isMfaStage ? "MFA_PENDING" : "OTP_PENDING");
      setDigits(["", "", "", "", "", ""]);
      const msg = getErrorMessage(err, "Incorrect verification code. Please try again.");
      setErrorMsg(msg);
      if (
        err instanceof ApiError &&
        (err.status === 429 ||
          /too many incorrect attempts|no longer active|already been used|expired prior|sign in again|restart/i.test(
            msg
          ))
      ) {
        if (/restart|sign in again|no longer active|already been used/i.test(msg)) {
          clearPendingChallenge();
        }
      }
      window.requestAnimationFrame(() => inputRefs.current[0]?.focus());
    } finally {
      submittingRef.current = false;
    }
  };

  const handleResend = async () => {
    if (resending || resendCooldown > 0 || isMfaStage) return;
    setResending(true);
    setErrorMsg("");
    setStatusMsg("");
    try {
      const res = await apiRequest<ChallengeContinuationResponse>("/api/v1/auth/resend-email-otp", {
        method: "POST",
        body: JSON.stringify({
          challenge_id: challenge.challengeId,
          challenge_token: challenge.challengeToken,
        }),
      });
      const updated: PendingLoginChallenge = {
        ...challenge,
        expiresAtMs: Date.now() + res.expires_in_seconds * 1000,
        resendAvailableAtMs: Date.now() + res.resend_cooldown_seconds * 1000,
        stage: "OTP_PENDING",
      };
      savePendingChallenge(updated);
      setChallenge(updated);
      setDigits(["", "", "", "", "", ""]);
      setStatusMsg(res.message || "Verification code sent successfully.");
      setNowMs(Date.now());
      window.requestAnimationFrame(() => inputRefs.current[0]?.focus());
    } catch (err: unknown) {
      setErrorMsg(getErrorMessage(err, "Unable to send verification email. Please try again later."));
    } finally {
      setResending(false);
    }
  };

  const handleCancel = async () => {
    try {
      await apiRequest("/api/v1/auth/cancel-login", {
        method: "POST",
        body: JSON.stringify({
          challenge_id: challenge.challengeId,
          challenge_token: challenge.challengeToken,
        }),
      });
    } catch {}
    clearPendingChallenge();
    setDigits(["", "", "", "", "", ""]);
    router.replace("/login");
  };

  return (
    <div className="min-h-screen w-full relative overflow-hidden bg-[radial-gradient(ellipse_at_top,#132445_0%,#0B1220_48%,#060B16_100%)] text-[#F8FAFC] flex items-center justify-center p-4 sm:p-8">
      <div className="absolute inset-0 cyber-grid opacity-35 pointer-events-none" aria-hidden="true" />
      <div
        className="absolute -top-24 left-1/2 -translate-x-1/2 w-[540px] h-[340px] rounded-full bg-[#3B82F6]/12 blur-3xl pointer-events-none"
        aria-hidden="true"
      />

      <div className="relative z-10 w-full max-w-[440px]">
        {/* Top brand micro-header */}
        <div className="flex items-center justify-center gap-2.5 mb-6">
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img
            src="/sentinel-logo.png"
            alt="SENTINEL ID Logo"
            className="w-8 h-8 rounded-lg border border-[#24354F] bg-[#0F1A2C] object-contain p-0.5"
          />
          <div className="text-left">
            <div className="text-sm font-extrabold tracking-[0.2em] text-white leading-none">
              SENTINEL ID
            </div>
            <div className="text-[9px] font-mono uppercase tracking-[0.18em] text-[#06B6D4] mt-0.5">
              Enterprise &amp; Campus Identity Screening
            </div>
          </div>
        </div>

        {/* Premium glassmorphic verification card */}
        <div className="rounded-3xl border border-[#304970]/70 bg-[#111C2E]/75 backdrop-blur-xl shadow-[0_24px_64px_rgba(0,0,0,0.55)] p-7 sm:p-9">
          <SecurityLockIllustration isMfa={isMfaStage} />

          <div className="text-center space-y-2">
            <h1 className="text-2xl sm:text-[26px] font-bold tracking-tight text-white">
              {isMfaStage ? "Authenticator code" : "6 digit code"}
            </h1>
            <p className="text-xs sm:text-[13px] text-[#94A3B8] leading-relaxed">
              {isMfaStage
                ? "Your email OTP is verified. Enter the 6-digit code from your authenticator app to finish signing in."
                : "Please enter the 6-digit OTP verification code sent to your registered email address."}
            </p>
            {!isMfaStage && (
              <div
                data-testid="masked-email-display"
                className="inline-flex items-center gap-1.5 mt-1 px-3 py-1 rounded-full bg-[#0F1A2C]/90 border border-[#24354F] font-mono text-xs text-[#E2E8F0]"
              >
                <MailCheck className="w-3.5 h-3.5 text-[#38BDF8]" />
                <span>{challenge.maskedEmail}</span>
              </div>
            )}
            {isMfaStage && (
              <div className="inline-flex items-center gap-1.5 mt-1 px-3 py-1 rounded-full bg-[#0F1A2C]/90 border border-[#06B6D4]/40 font-mono text-[11px] text-[#22D3EE]">
                <Smartphone className="w-3.5 h-3.5" />
                <span>TOTP MFA (AAL2) Required</span>
              </div>
            )}
          </div>

          {statusMsg && !errorMsg && (
            <div
              role="status"
              className="mt-5 p-3 rounded-xl bg-[#10B981]/12 border border-[#10B981]/35 text-[#A7F3D0] text-xs flex items-start gap-2"
            >
              <CheckCircle2 className="w-4 h-4 shrink-0 text-[#10B981] mt-0.5" />
              <span>{statusMsg}</span>
            </div>
          )}

          {errorMsg && (
            <div
              role="alert"
              className="mt-5 p-3 rounded-xl bg-[#EF4444]/15 border border-[#EF4444]/40 text-red-100 text-xs flex items-start gap-2"
            >
              <AlertCircle className="w-4 h-4 shrink-0 text-[#EF4444] mt-0.5" />
              <span>{errorMsg}</span>
            </div>
          )}

          <form onSubmit={handleVerifySubmit} className="mt-6 space-y-5">
            <div
              className="grid grid-cols-6 gap-2 sm:gap-2.5"
              role="group"
              aria-label={isMfaStage ? "Six-digit authenticator code" : "Six-digit email verification code"}
            >
              {digits.map((digit, idx) => (
                <input
                  key={idx}
                  ref={(el) => {
                    inputRefs.current[idx] = el;
                  }}
                  type="text"
                  inputMode="numeric"
                  pattern="[0-9]*"
                  autoComplete={idx === 0 ? "one-time-code" : "off"}
                  aria-label={`Digit ${idx + 1} of 6`}
                  maxLength={6}
                  value={digit}
                  disabled={isVerifying || isExpired}
                  onChange={(e) => handleDigitChange(idx, e.target.value)}
                  onKeyDown={(e) => handleKeyDown(idx, e)}
                  onPaste={handlePaste}
                  className={`h-12 sm:h-14 w-full text-center font-mono text-xl sm:text-2xl font-bold rounded-xl bg-[#0B1220]/90 text-white border outline-none transition ${
                    errorMsg
                      ? "border-[#EF4444]/80 focus:border-[#EF4444] focus:ring-2 focus:ring-[#EF4444]/30"
                      : digit
                        ? "border-[#3B82F6]/80 focus:border-[#60A5FA] focus:ring-2 focus:ring-[#3B82F6]/35"
                        : "border-[#24354F] focus:border-[#3B82F6] focus:ring-2 focus:ring-[#3B82F6]/30"
                  } disabled:opacity-50`}
                />
              ))}
            </div>

            <div className="flex items-center justify-between text-[11px] font-mono text-[#94A3B8] px-0.5">
              <span
                className={`inline-flex items-center gap-1.5 ${
                  isExpired ? "text-[#F87171]" : secondsRemaining <= 60 ? "text-[#FBBF24]" : "text-[#94A3B8]"
                }`}
              >
                <Clock className="w-3.5 h-3.5" />
                <span>
                  {isExpired
                    ? "Code expired"
                    : `Expires in ${formatCountdown(secondsRemaining)}`}
                </span>
              </span>
              {!isMfaStage && (
                <button
                  type="button"
                  onClick={handleResend}
                  disabled={resending || resendCooldown > 0 || isVerifying}
                  className="inline-flex items-center gap-1 font-mono text-[#60A5FA] hover:text-[#93C5FD] disabled:text-[#64748B] disabled:cursor-not-allowed transition"
                >
                  <RefreshCw className={`w-3 h-3 ${resending ? "animate-spin" : ""}`} />
                  <span>
                    {resending
                      ? "Sending..."
                      : resendCooldown > 0
                        ? `Resend Code (${resendCooldown}s)`
                        : "Resend Code"}
                  </span>
                </button>
              )}
            </div>

            <button
              type="submit"
              disabled={!isComplete || isVerifying || isExpired}
              className="w-full py-3.5 rounded-xl bg-gradient-to-r from-[#2563EB] to-[#3B82F6] hover:from-[#1D4ED8] hover:to-[#2563EB] text-white font-mono font-bold text-xs tracking-wider uppercase shadow-lg shadow-[#1D4ED8]/25 transition disabled:opacity-45 disabled:cursor-not-allowed flex items-center justify-center gap-2"
            >
              {isVerifying ? (
                <>
                  <span className="w-4 h-4 border-2 border-white border-t-transparent rounded-full animate-spin" />
                  <span>VERIFYING...</span>
                </>
              ) : (
                <>
                  <ShieldCheck className="w-4 h-4" />
                  <span>{isMfaStage ? "Verify Authenticator Code" : "Verify Code"}</span>
                </>
              )}
            </button>
          </form>

          <div className="mt-6 pt-4 border-t border-[#24354F]/70 flex items-center justify-between text-[11px] text-[#94A3B8]">
            <button
              type="button"
              onClick={handleCancel}
              className="inline-flex items-center gap-1.5 hover:text-[#F8FAFC] transition font-mono"
            >
              <ArrowLeft className="w-3.5 h-3.5" />
              <span>Back to Sign In</span>
            </button>
            <span className="font-mono text-[10px] text-[#64748B]">Single-use • TLS</span>
          </div>
        </div>

        <p className="mt-5 text-center text-[10px] font-mono text-[#64748B] leading-relaxed">
          All verification attempts and challenge transitions are logged in the HMAC-SHA256 audit chain.
        </p>
      </div>
    </div>
  );
}

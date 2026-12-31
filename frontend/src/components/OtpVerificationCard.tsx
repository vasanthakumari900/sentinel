"use client";

import React, { useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import {
  AlertCircle,
  ArrowLeft,
  CheckCircle2,
  Clock,
  Lock,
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
  onCancel?: () => void;
}

function OfficialLogoAndLockHeader({ isMfa }: { isMfa: boolean }) {
  return (
    <div className="flex flex-col items-center mb-5 select-none">
      {/* Prominent official SENTINEL ID logo preserving exact 1:1 proportions and colors */}
      <div className="relative flex items-center justify-center p-2 rounded-2xl bg-inset border border-[#D6B36A]/40 shadow-[0_14px_32px_rgba(4,10,20,0.65)]">
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img
          src="/sentinel-logo.png"
          alt="SENTINEL ID Logo"
          width={96}
          height={96}
          className="w-20 h-20 sm:w-24 sm:h-24 aspect-square object-contain block rounded-xl mix-blend-lighten"
        />
        <span
          className={`absolute -bottom-2 -right-2 inline-flex items-center justify-center w-8 h-8 rounded-full border shadow-md ${
            isMfa
              ? "bg-[#07111F] border-[#55D6C2]/70 text-[#55D6C2]"
              : "bg-[#07111F] border-[#D6B36A]/70 text-[#F0D9A3]"
          }`}
          aria-hidden="true"
        >
          {isMfa ? <Smartphone className="w-4 h-4" /> : <Lock className="w-4 h-4" />}
        </span>
      </div>
      <div className="mt-4 text-center">
        <div className="text-sm font-extrabold tracking-[0.22em] text-[#F5F7FA] leading-none">
          SENTINEL ID
        </div>
        <div className="text-[11px] font-medium uppercase tracking-[0.16em] text-[#55D6C2] mt-1">
          Identity Intelligence Platform
        </div>
      </div>
    </div>
  );
}

export default function OtpVerificationCard({ initialChallenge, onCancel }: OtpVerificationCardProps) {
  const [challenge, setChallenge] = useState<PendingLoginChallenge>(initialChallenge);
  const [flowState, setFlowState] = useState<AuthFlowState>(initialChallenge.stage);
  const [digits, setDigits] = useState<string[]>(["", "", "", "", "", ""]);
  const [errorMsg, setErrorMsg] = useState("");
  const [statusMsg, setStatusMsg] = useState(
    initialChallenge.statusMessage ||
      (initialChallenge.stage === "MFA_PENDING"
        ? "Email verified. Enter your 6-digit authenticator app code."
        : "Verification code submitted to your registered email address. Check your inbox and spam folder.")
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
      const msg = getErrorMessage(err, "Incorrect verification code.");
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
      setStatusMsg(res.message || "New verification code submitted to your registered email address. Check your inbox and spam folder.");
      setNowMs(Date.now());
      window.requestAnimationFrame(() => inputRefs.current[0]?.focus());
    } catch (err: unknown) {
      setErrorMsg(getErrorMessage(err, "We could not send your verification code. Please try again later."));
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
    if (onCancel) {
      onCancel();
    } else {
      router.replace("/login");
    }
  };

  return (
    <div className="min-h-screen w-full relative overflow-hidden aurelion-3d-stage-bg text-[#F5F7FA] flex items-center justify-center p-4 sm:p-8">
      <div className="absolute inset-0 aurelion-depth-grid opacity-45 pointer-events-none" aria-hidden="true" />
      <svg
        aria-hidden="true"
        viewBox="0 0 1440 900"
        fill="none"
        preserveAspectRatio="none"
        className="absolute inset-0 w-full h-full pointer-events-none opacity-45"
      >
        <path d="M-40 760 C320 560 720 820 1480 380" stroke="#06B6D4" strokeOpacity="0.2" strokeWidth="1.2" />
        <path d="M-40 820 C360 620 760 880 1480 460" stroke="#D6B36A" strokeOpacity="0.16" strokeWidth="1.0" />
      </svg>

      <div className="relative z-10 w-full max-w-[456px]">
        {/* Premium AURELION 3D verification card */}
        <div className="rounded-3xl aurelion-glass border-[#22D3EE]/25 p-7 sm:p-9">
          <OfficialLogoAndLockHeader isMfa={isMfaStage} />

          <div className="text-center space-y-2">
            <h1 className="font-display text-2xl sm:text-[26px] font-bold tracking-tight text-[#F5F7FA]">
              {isMfaStage ? "Authenticator code" : "Verify Your Email"}
            </h1>
            <p className="text-xs sm:text-[13px] text-[#9AA9BA] leading-relaxed">
              {isMfaStage
                ? "Your email OTP is verified. Enter the 6-digit code from your authenticator app to finish signing in."
                : "Please enter the 6-digit OTP verification code sent to your registered email address."}
            </p>
            {!isMfaStage && (
              <div
                data-testid="masked-email-display"
                className="inline-flex items-center gap-1.5 mt-1 px-3.5 py-1 rounded-full bg-[#07111F] border border-[#D6B36A]/35 font-mono text-xs text-[#F0D9A3]"
              >
                <MailCheck className="w-3.5 h-3.5 text-[#55D6C2]" />
                <span>{challenge.maskedEmail}</span>
              </div>
            )}
            {isMfaStage && (
              <div className="inline-flex items-center gap-1.5 mt-1 px-3.5 py-1 rounded-full bg-[#07111F] border border-[#55D6C2]/45 font-mono text-[11px] text-[#55D6C2]">
                <Smartphone className="w-3.5 h-3.5" />
                <span>TOTP MFA (AAL2) Required</span>
              </div>
            )}
          </div>

          {statusMsg && !errorMsg && (
            <div
              role="status"
              className="mt-5 p-3 rounded-xl bg-[#22C55E]/15 border border-[#22C55E]/35 text-[#BBF7D0] text-xs flex items-start gap-2"
            >
              <CheckCircle2 className="w-4 h-4 shrink-0 text-[#22C55E] mt-0.5" />
              <span>{statusMsg}</span>
            </div>
          )}

          {errorMsg && (
            <div
              role="alert"
              className="mt-5 p-3 rounded-xl bg-[#F87171]/15 border border-[#F87171]/40 text-[#FECACA] text-xs flex items-start gap-2"
            >
              <AlertCircle className="w-4 h-4 shrink-0 text-[#F87171] mt-0.5" />
              <span>{errorMsg}</span>
            </div>
          )}

          <form onSubmit={handleVerifySubmit} className="mt-6 space-y-5">
            <div
              className="grid grid-cols-6 gap-2.5 sm:gap-3"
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
                  className={`h-12 sm:h-14 w-full text-center font-mono text-xl sm:text-2xl font-bold rounded-xl bg-[#070D19]/95 text-[#F5F7FA] border outline-none transition ${
                    errorMsg
                      ? "border-[#F87171]/80 focus:border-[#F87171] focus:ring-2 focus:ring-[#F87171]/30"
                      : digit
                        ? "border-[#22D3EE]/70 focus:border-[#22D3EE] focus:ring-2 focus:ring-[#22D3EE]/30"
                        : "border-[#1B2D45] focus:border-[#22D3EE] focus:ring-2 focus:ring-[#22D3EE]/30 focus:shadow-[0_0_16px_-6px_rgba(34,211,238,0.55)]"
                  } disabled:opacity-50`}
                />
              ))}
            </div>

            <div className="flex items-center justify-between text-xs font-mono tabular-nums text-[#9AA9BA] px-0.5">
              <span
                className={`inline-flex items-center gap-1.5 ${
                  isExpired ? "text-[#F87171]" : secondsRemaining <= 60 ? "text-[#FBBF24]" : "text-[#9AA9BA]"
                }`}
              >
                <Clock className="w-3.5 h-3.5 text-[#D6B36A]" />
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
                  className="inline-flex items-center gap-1 font-medium text-[#55D6C2] hover:text-[#F0D9A3] disabled:text-[#9AA9BA] disabled:cursor-not-allowed transition"
                >
                  <RefreshCw className={`w-3 h-3 ${resending ? "animate-spin" : ""}`} />
                  <span>
                    {resending
                      ? "Sending..."
                      : resendCooldown > 0
                        ? `Resend OTP (${resendCooldown}s)`
                        : "Resend OTP"}
                  </span>
                </button>
              )}
            </div>

            <button
              type="submit"
              disabled={!isComplete || isVerifying || isExpired}
              className="w-full py-3.5 rounded-xl bg-[#D6B36A] hover:bg-[#F0D9A3] text-[#040812] font-semibold text-sm tracking-wide shadow-[0_8px_20px_-8px_rgba(214,179,106,0.55)] transition disabled:opacity-45 disabled:cursor-not-allowed flex items-center justify-center gap-2"
            >
              {isVerifying ? (
                <>
                  <span className="w-4 h-4 border-2 border-[#040812] border-t-transparent rounded-full animate-spin" />
                  <span>VERIFYING...</span>
                </>
              ) : (
                <>
                  <ShieldCheck className="w-4 h-4" />
                  <span>{isMfaStage ? "Verify Authenticator Code" : "Verify OTP"}</span>
                </>
              )}
            </button>
          </form>

          <div className="mt-6 pt-4 border-t border-[#1B2D45] flex items-center justify-between text-xs text-[#9AA9BA]">
            <button
              type="button"
              onClick={handleCancel}
              className="inline-flex items-center gap-1.5 hover:text-[#F5F7FA] transition font-medium"
            >
              <ArrowLeft className="w-3.5 h-3.5" />
              <span>Back to Login</span>
            </button>
            <span className="text-xs text-[#55D6C2]">Single-use • TLS</span>
          </div>
        </div>

        <p className="mt-5 text-center text-xs text-[#9AA9BA] leading-relaxed">
          All verification attempts and challenge transitions are logged in the HMAC-SHA256 audit chain.
        </p>
      </div>
    </div>
  );
}

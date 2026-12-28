// Pre-authentication login challenge helpers (strictly sessionStorage — never localStorage,
// never stores OTP digits, passwords, or full authentication JWTs).

export type AuthFlowState =
  | "LOGIN_IDLE"
  | "LOGIN_LOADING"
  | "OTP_EMAIL_SENDING"
  | "OTP_PENDING"
  | "OTP_VERIFYING"
  | "MFA_PENDING"
  | "AUTHENTICATED"
  | "AUTHENTICATION_FAILED";

export interface PendingLoginChallenge {
  challengeId: string;
  challengeToken: string;
  maskedEmail: string;
  expiresAtMs: number;
  resendAvailableAtMs: number;
  stage: "OTP_PENDING" | "MFA_PENDING";
  callbackUrl: string;
  statusMessage?: string;
}

export const PENDING_CHALLENGE_STORAGE_KEY = "sentinel_login_challenge";

export function savePendingChallenge(challenge: PendingLoginChallenge): void {
  if (typeof window === "undefined") return;
  try {
    window.sessionStorage.setItem(PENDING_CHALLENGE_STORAGE_KEY, JSON.stringify(challenge));
  } catch {
    // Ignore storage quota / privacy mode restrictions gracefully.
  }
}

export function clearPendingChallenge(): void {
  if (typeof window === "undefined") return;
  try {
    window.sessionStorage.removeItem(PENDING_CHALLENGE_STORAGE_KEY);
  } catch {}
}

export function loadPendingChallenge(nowMs = Date.now()): PendingLoginChallenge | null {
  if (typeof window === "undefined") return null;
  try {
    const raw = window.sessionStorage.getItem(PENDING_CHALLENGE_STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as Partial<PendingLoginChallenge>;
    if (
      !parsed ||
      typeof parsed.challengeId !== "string" ||
      typeof parsed.challengeToken !== "string" ||
      typeof parsed.maskedEmail !== "string" ||
      typeof parsed.expiresAtMs !== "number" ||
      typeof parsed.resendAvailableAtMs !== "number" ||
      (parsed.stage !== "OTP_PENDING" && parsed.stage !== "MFA_PENDING")
    ) {
      clearPendingChallenge();
      return null;
    }
    if (parsed.expiresAtMs <= nowMs) {
      clearPendingChallenge();
      return null;
    }
    return {
      challengeId: parsed.challengeId,
      challengeToken: parsed.challengeToken,
      maskedEmail: parsed.maskedEmail,
      expiresAtMs: parsed.expiresAtMs,
      resendAvailableAtMs: parsed.resendAvailableAtMs,
      stage: parsed.stage,
      callbackUrl: typeof parsed.callbackUrl === "string" ? parsed.callbackUrl : "/dashboard",
      statusMessage: typeof parsed.statusMessage === "string" ? parsed.statusMessage : undefined,
    };
  } catch {
    clearPendingChallenge();
    return null;
  }
}

export function formatCountdown(totalSeconds: number): string {
  const safe = Math.max(0, Math.floor(totalSeconds));
  const mins = Math.floor(safe / 60);
  const secs = safe % 60;
  return `${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
}

export function applyOtpDigitInput(current: string[], index: number, rawInput: string): {
  next: string[];
  focusIndex: number;
} {
  const digitsOnly = rawInput.replace(/\D/g, "");
  const next = [...current];
  if (!digitsOnly) {
    next[index] = "";
    return { next, focusIndex: index };
  }
  if (digitsOnly.length > 1) {
    const slice = digitsOnly.slice(0, 6);
    for (let i = 0; i < 6; i += 1) {
      next[i] = slice[i] ?? "";
    }
    return { next, focusIndex: Math.min(5, slice.length - 1) };
  }
  next[index] = digitsOnly[0];
  return { next, focusIndex: Math.min(5, index + 1) };
}

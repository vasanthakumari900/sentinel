"use client";

import React, { useState } from "react";
import { useRouter } from "next/navigation";
import { useAuth, User } from "@/lib/auth-context";
import { ApiError, apiRequest, getErrorMessage } from "@/lib/api";
import { ShieldAlert, Lock, Mail, Eye, EyeOff, KeyRound, AlertCircle, Smartphone } from "lucide-react";

interface LoginResponse {
  access_token: string;
  token_type: string;
  user: User;
}

export default function LoginPage() {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [totpCode, setTotpCode] = useState("");
  const [mfaRequired, setMfaRequired] = useState(false);
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState("");
  const [isLoading, setIsLoading] = useState(false);
  const { login } = useAuth();
  const router = useRouter();

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    setIsLoading(true);

    try {
      const data = await apiRequest<LoginResponse>("/api/v1/auth/login", {
        method: "POST",
        body: JSON.stringify({
          email,
          password,
          ...(mfaRequired && totpCode ? { totp_code: totpCode } : {}),
        }),
      });

      login(data.user);
      router.push(data.user?.must_change_password ? "/settings" : "/dashboard");
    } catch (err: unknown) {
      if (err instanceof ApiError && err.status === 403 && err.message === "MFA_REQUIRED") {
        setMfaRequired(true);
        setError("Multi-Factor Authentication required. Enter your 6-digit authenticator code.");
      } else {
        setError(getErrorMessage(err, "Invalid authentication credentials."));
      }
    } finally {
      setIsLoading(false);
    }
  };

  return (
    <div className="min-h-screen bg-black flex items-center justify-center p-6 cyber-grid relative">
      <div className="w-full max-w-md bg-zinc-950 border border-zinc-800 rounded-2xl shadow-2xl p-8 relative z-10">
        <div className="flex flex-col items-center text-center mb-8">
          <div className="w-12 h-12 rounded-xl bg-white text-black flex items-center justify-center mb-4 font-bold shadow-lg">
            <ShieldAlert className="w-6 h-6 text-black" />
          </div>
          <h2 className="text-2xl font-black tracking-wider text-white">SENTINEL ID</h2>
          <div className="text-[11px] text-zinc-400 font-mono tracking-widest uppercase mt-0.5">
            GOVERNMENT OF INDIA • MHA SIH26188
          </div>
          <p className="text-xs text-zinc-400 mt-2">
            Secure Authentication Portal for Authorized Screening Personnel
          </p>
        </div>

        {error && (
          <div className="mb-6 p-3 rounded-lg bg-zinc-900 border border-zinc-700 text-white text-xs flex items-center space-x-2">
            <AlertCircle className="w-4 h-4 shrink-0 text-white" />
            <span>{error}</span>
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label className="block text-xs font-mono text-zinc-300 uppercase mb-1">
              OPERATOR EMAIL
            </label>
            <div className="relative">
              <Mail className="w-4 h-4 text-zinc-500 absolute left-3 top-3" />
              <input
                type="email"
                required
                autoComplete="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="operator@sentinel.gov.in"
                className="w-full bg-black border border-zinc-800 focus:border-zinc-500 rounded-lg pl-9 pr-4 py-2.5 text-xs text-white placeholder-zinc-600 outline-none font-mono transition"
              />
            </div>
          </div>

          <div>
            <label className="block text-xs font-mono text-zinc-300 uppercase mb-1">
              SECURITY KEY (PASSWORD)
            </label>
            <div className="relative">
              <Lock className="w-4 h-4 text-zinc-500 absolute left-3 top-3" />
              <input
                type={showPassword ? "text" : "password"}
                required
                autoComplete="current-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="••••••••••••"
                className="w-full bg-black border border-zinc-800 focus:border-zinc-500 rounded-lg pl-9 pr-10 py-2.5 text-xs text-white placeholder-zinc-600 outline-none font-mono transition"
              />
              <button
                type="button"
                onClick={() => setShowPassword(!showPassword)}
                className="absolute right-3 top-3 text-zinc-500 hover:text-zinc-300"
              >
                {showPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
              </button>
            </div>
          </div>

          {mfaRequired && (
            <div>
              <label className="block text-xs font-mono text-zinc-300 uppercase mb-1">
                TOTP AUTHENTICATOR CODE (6 DIGITS)
              </label>
              <div className="relative">
                <Smartphone className="w-4 h-4 text-zinc-500 absolute left-3 top-3" />
                <input
                  type="text"
                  inputMode="numeric"
                  pattern="[0-9]{6}"
                  maxLength={6}
                  required
                  autoFocus
                  value={totpCode}
                  onChange={(e) => setTotpCode(e.target.value)}
                  placeholder="000000"
                  className="w-full bg-black border border-zinc-700 focus:border-white rounded-lg pl-9 pr-4 py-2.5 text-xs text-white placeholder-zinc-600 outline-none font-mono tracking-widest transition"
                />
              </div>
            </div>
          )}

          <button
            type="submit"
            disabled={isLoading}
            className="w-full mt-2 py-3 rounded-lg bg-white hover:bg-zinc-200 text-black font-mono font-bold text-xs tracking-wider uppercase transition disabled:opacity-50 flex items-center justify-center space-x-2"
          >
            {isLoading ? (
              <div className="w-4 h-4 border-2 border-black border-t-transparent rounded-full animate-spin" />
            ) : (
              <>
                <KeyRound className="w-4 h-4" />
                <span>{mfaRequired ? "VERIFY MFA & SIGN IN" : "AUTHENTICATE & ACCESS"}</span>
              </>
            )}
          </button>
        </form>

        <div className="mt-6 pt-5 border-t border-zinc-800 text-center text-[10px] font-mono text-zinc-500">
          Authorized personnel only. All login attempts and session events are cryptographically audited.
        </div>
      </div>
    </div>
  );
}

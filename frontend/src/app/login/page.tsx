"use client";

import React, { useState } from "react";
import { useRouter } from "next/navigation";
import { useAuth } from "@/lib/auth-context";
import { apiRequest } from "@/lib/api";
import { ShieldAlert, Lock, Mail, Eye, EyeOff, KeyRound, UserCheck, AlertCircle } from "lucide-react";

export default function LoginPage() {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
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
      const data: any = await apiRequest("/api/v1/auth/login", {
        method: "POST",
        body: JSON.stringify({ email, password }),
      });

      login(data.access_token, data.user);
      router.push("/dashboard");
    } catch (err: any) {
      setError(err.message || "Invalid authentication credentials.");
    } finally {
      setIsLoading(false);
    }
  };

  const handleQuickDemoSelect = (roleEmail: string, rolePass: string) => {
    setEmail(roleEmail);
    setPassword(rolePass);
  };

  return (
    <div className="min-h-screen bg-black flex items-center justify-center p-6 cyber-grid relative">
      <div className="w-full max-w-md bg-zinc-950 border border-zinc-800 rounded-2xl shadow-2xl p-8 relative z-10">
        {/* Brand Header */}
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

        {/* Error Alert */}
        {error && (
          <div className="mb-6 p-3 rounded-lg bg-zinc-900 border border-zinc-700 text-white text-xs flex items-center space-x-2">
            <AlertCircle className="w-4 h-4 shrink-0 text-white" />
            <span>{error}</span>
          </div>
        )}

        {/* Form */}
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
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="officer@sentinel.gov.in"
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
                <span>AUTHENTICATE & ACCESS</span>
              </>
            )}
          </button>
        </form>

        {/* Hackathon Demo Account Quick Select */}
        <div className="mt-8 pt-6 border-t border-zinc-800">
          <div className="text-[10px] font-mono text-zinc-500 uppercase tracking-wider mb-2.5 text-center">
            QUICK ROLE DEMONSTRATOR
          </div>
          <div className="grid grid-cols-3 gap-2 text-[10px] font-mono">
            <button
              onClick={() => handleQuickDemoSelect("admin@sentinel.gov.in", "SentinelAdmin@2026")}
              className="p-2 rounded bg-zinc-900 hover:bg-zinc-800 border border-zinc-800 text-white text-center transition"
            >
              ADMIN
            </button>
            <button
              onClick={() => handleQuickDemoSelect("investigator@sentinel.gov.in", "Investigator@2026")}
              className="p-2 rounded bg-zinc-900 hover:bg-zinc-800 border border-zinc-800 text-zinc-300 text-center transition"
            >
              INVESTIGATOR
            </button>
            <button
              onClick={() => handleQuickDemoSelect("officer@sentinel.gov.in", "Officer@2026")}
              className="p-2 rounded bg-zinc-900 hover:bg-zinc-800 border border-zinc-800 text-zinc-300 text-center transition"
            >
              VERIFIER
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}

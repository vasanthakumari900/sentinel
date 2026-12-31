"use client";

import React from "react";
import Link from "next/link";
import { AlertTriangle, RefreshCw, ArrowLeft } from "lucide-react";

export default function GlobalError({
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  return (
    <div className="min-h-screen aurelion-3d-stage-bg relative overflow-hidden text-text-primary flex items-center justify-center p-6">
      <div className="absolute inset-0 aurelion-depth-grid opacity-40 pointer-events-none" aria-hidden="true" />
      <div className="relative z-10 w-full max-w-md rounded-2xl aurelion-glass border-[#F87171]/25 p-7 sm:p-8 text-center space-y-5">
        <div className="w-12 h-12 rounded-full bg-[#F87171]/15 border border-[#F87171]/40 flex items-center justify-center mx-auto">
          <AlertTriangle className="w-6 h-6 text-status-error-text" aria-hidden="true" />
        </div>
        <div className="space-y-2">
          <h1 className="font-display text-xl font-semibold text-text-primary tracking-tight">Something went wrong</h1>
          <p className="text-sm text-text-muted leading-relaxed">
            This screen encountered an unexpected issue. Your data and session security remain protected. Try reloading the view or return to the dashboard.
          </p>
        </div>
        <div className="flex flex-wrap items-center justify-center gap-3 pt-1">
          <button
            type="button"
            onClick={() => reset()}
            className="inline-flex items-center gap-2 px-4 py-2.5 rounded-lg bg-[#D6B36A] hover:bg-[#F0D9A3] text-[#040812] text-sm font-semibold transition-colors"
          >
            <RefreshCw className="w-4 h-4" />
            <span>Try again</span>
          </button>
          <Link
            href="/dashboard"
            className="inline-flex items-center gap-2 px-4 py-2.5 rounded-lg bg-[#07111F] hover:bg-[#13233A] border border-[#1B2D45] hover:border-[#22D3EE]/40 text-text-primary text-sm font-medium transition-colors"
          >
            <ArrowLeft className="w-4 h-4" />
            <span>Dashboard</span>
          </Link>
        </div>
      </div>
    </div>
  );
}

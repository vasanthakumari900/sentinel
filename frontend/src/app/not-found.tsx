import React from "react";
import Link from "next/link";
import { FileQuestion, ArrowLeft } from "lucide-react";

export default function NotFound() {
  return (
    <div className="min-h-screen aurelion-3d-stage-bg relative overflow-hidden text-text-primary flex items-center justify-center p-6">
      <div className="absolute inset-0 aurelion-depth-grid opacity-40 pointer-events-none" aria-hidden="true" />
      <div className="relative z-10 w-full max-w-md rounded-2xl aurelion-glass border-[#22D3EE]/25 p-7 sm:p-8 text-center space-y-5">
        <div className="w-12 h-12 rounded-full bg-[#06B6D4]/15 border border-[#22D3EE]/35 flex items-center justify-center mx-auto">
          <FileQuestion className="w-6 h-6 text-[#22D3EE]" aria-hidden="true" />
        </div>
        <div className="space-y-2">
          <div className="font-mono text-xs text-[#22D3EE] tracking-widest">HTTP 404</div>
          <h1 className="font-display text-xl font-semibold text-text-primary tracking-tight">Page not found</h1>
          <p className="text-sm text-text-muted leading-relaxed">
            The requested page does not exist or may have moved. Use the button below to return to the SENTINEL ID console.
          </p>
        </div>
        <div className="flex flex-wrap items-center justify-center gap-3 pt-1">
          <Link
            href="/dashboard"
            className="inline-flex items-center gap-2 px-4 py-2.5 rounded-lg bg-[#D6B36A] hover:bg-[#F0D9A3] text-[#040812] text-sm font-semibold transition-colors"
          >
            <ArrowLeft className="w-4 h-4" />
            <span>Go to Dashboard</span>
          </Link>
          <Link
            href="/"
            className="inline-flex items-center gap-2 px-4 py-2.5 rounded-lg bg-[#07111F] hover:bg-[#13233A] border border-[#1B2D45] hover:border-[#22D3EE]/40 text-text-primary text-sm font-medium transition-colors"
          >
            <span>Overview</span>
          </Link>
        </div>
      </div>
    </div>
  );
}

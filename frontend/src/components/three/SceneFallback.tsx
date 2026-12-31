"use client";

import React from "react";
import { ShieldCheck } from "lucide-react";

interface SceneFallbackProps {
  compact?: boolean;
  reason?: "loading" | "unavailable" | "lost";
}

/**
 * Accessible zero-CLS fallback rendered during lazy WebGL initialization,
 * when WebGL is unavailable, or after a WebGL context-loss event.
 */
export function SceneFallback({ compact = false, reason = "loading" }: SceneFallbackProps) {
  return (
    <div
      className={`relative w-full h-full flex items-center justify-center rounded-3xl overflow-hidden aurelion-glass ${
        compact ? "min-h-[260px]" : "h-[270px] sm:h-[390px] lg:h-[500px]"
      }`}
      data-testid="aurelion-3d-fallback"
      data-fallback-reason={reason}
    >
      <div className="absolute inset-0 aurelion-depth-grid opacity-55 pointer-events-none" aria-hidden="true" />
      <div
        className="absolute inset-0 pointer-events-none"
        style={{
          background:
            "radial-gradient(50% 50% at 50% 45%, rgba(6,182,212,0.16) 0%, rgba(59,130,246,0.08) 45%, rgba(4,8,18,0) 78%)",
        }}
        aria-hidden="true"
      />
      <div className="relative z-10 w-full max-w-[440px] px-6 py-4 flex flex-col items-center">
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img
          src="/images/sentinel/hero-identity-security.svg"
          alt="Schematic identity document with holographic verification layers"
          className="w-full h-auto object-contain drop-shadow-[0_24px_48px_rgba(4,10,20,0.75)] animate-aurelion-float"
        />
        {reason !== "loading" && (
          <div className="mt-2 inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-[#040812]/85 border border-[#22D3EE]/30 text-[11px] font-mono text-[#9AA9BA]">
            <ShieldCheck className="w-3.5 h-3.5 text-[#22D3EE]" aria-hidden="true" />
            <span>Interactive 2D schematic mode (WebGL inactive)</span>
          </div>
        )}
      </div>
    </div>
  );
}

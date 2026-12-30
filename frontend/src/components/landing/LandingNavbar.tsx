"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { ArrowRight, Menu, X } from "lucide-react";

const NAV_LINKS = [
  { href: "#capabilities", label: "Capabilities" },
  { href: "#pipeline", label: "Pipeline" },
  { href: "#security", label: "Security" },
];

export function LandingNavbar() {
  const [mobileOpen, setMobileOpen] = useState(false);

  useEffect(() => {
    if (!mobileOpen) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") setMobileOpen(false);
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [mobileOpen]);

  return (
    <header className="sticky top-0 z-50 border-b border-[#243449]/80 bg-[#040812]/80 backdrop-blur-xl">
      <div className="max-w-7xl mx-auto px-5 sm:px-8 h-16 flex items-center justify-between gap-4">
        <Link href="/" className="flex items-center gap-3 min-w-0">
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img
            src="/sentinel-logo.png"
            alt="SENTINEL ID Logo"
            className="w-9 h-9 rounded-lg border border-[#22D3EE]/35 bg-[#070D19] object-contain p-0.5 mix-blend-lighten shrink-0"
          />
          <div className="min-w-0">
            <div className="font-display font-bold text-[#F5F7FA] text-sm sm:text-[15px] tracking-[0.16em] leading-none truncate">
              SENTINEL ID
            </div>
            <div className="text-[11px] text-[#22D3EE] font-mono tracking-[0.12em] uppercase mt-0.5 truncate">
              AURELION 3D
            </div>
          </div>
        </Link>

        <nav
          className="hidden lg:flex items-center gap-7 text-xs font-medium text-[#9AA9BA]"
          aria-label="Landing navigation"
        >
          {NAV_LINKS.map((link) => (
            <a
              key={link.href}
              href={link.href}
              className="whitespace-nowrap hover:text-[#E0F7FA] transition-colors"
            >
              {link.label}
            </a>
          ))}
          <Link href="/verify" className="whitespace-nowrap hover:text-[#55D6C2] transition-colors">
            Check File Hash
          </Link>
        </nav>

        <div className="flex items-center gap-2.5 shrink-0">
          <Link
            href="/register"
            className="hidden lg:inline-flex px-3.5 py-2 rounded-lg text-[#9AA9BA] hover:text-[#F5F7FA] text-xs font-medium whitespace-nowrap transition-colors"
          >
            Register
          </Link>
          <Link
            href="/login"
            className="hidden sm:inline-flex px-3.5 py-2 rounded-lg border border-[#22D3EE]/35 bg-[#0B1628]/90 hover:bg-[#132238] text-[#E0F7FA] text-xs font-medium whitespace-nowrap transition-colors"
          >
            Sign In
          </Link>
          <Link
            href="/dashboard"
            className="hidden sm:inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-[#D6B36A] hover:bg-[#F0D9A3] text-[#040812] text-xs font-semibold whitespace-nowrap transition-colors shadow-[0_6px_20px_-8px_rgba(214,179,106,0.55)]"
          >
            <span>Console</span>
            <ArrowRight className="w-3.5 h-3.5" aria-hidden="true" />
          </Link>

          <button
            type="button"
            onClick={() => setMobileOpen((prev) => !prev)}
            aria-expanded={mobileOpen}
            aria-controls="mobile-landing-menu"
            aria-label={mobileOpen ? "Close navigation menu" : "Open navigation menu"}
            className="lg:hidden inline-flex items-center justify-center w-9 h-9 rounded-lg border border-[#243449] bg-[#0B1628] text-[#F5F7FA]"
          >
            {mobileOpen ? <X className="w-4 h-4" /> : <Menu className="w-4 h-4" />}
          </button>
        </div>
      </div>

      {mobileOpen && (
        <div
          id="mobile-landing-menu"
          className="lg:hidden border-t border-[#243449] bg-[#040812]/95 px-5 py-4 space-y-3"
        >
          <nav className="flex flex-col gap-2.5 text-sm text-[#9AA9BA]" aria-label="Mobile landing navigation">
            {NAV_LINKS.map((link) => (
              <a
                key={link.href}
                href={link.href}
                onClick={() => setMobileOpen(false)}
                className="py-1.5 hover:text-[#E0F7FA] transition-colors"
              >
                {link.label}
              </a>
            ))}
            <Link
              href="/verify"
              onClick={() => setMobileOpen(false)}
              className="py-1.5 hover:text-[#55D6C2] transition-colors"
            >
              Check File Hash
            </Link>
          </nav>
          <div className="pt-3 border-t border-[#243449] grid grid-cols-2 gap-2.5">
            <Link
              href="/login"
              onClick={() => setMobileOpen(false)}
              className="text-center px-3.5 py-2.5 rounded-lg border border-[#22D3EE]/35 bg-[#0B1628] text-[#E0F7FA] text-xs font-medium"
            >
              Sign In
            </Link>
            <Link
              href="/register"
              onClick={() => setMobileOpen(false)}
              className="text-center px-3.5 py-2.5 rounded-lg bg-[#D6B36A] text-[#040812] text-xs font-semibold"
            >
              Register
            </Link>
          </div>
        </div>
      )}
    </header>
  );
}

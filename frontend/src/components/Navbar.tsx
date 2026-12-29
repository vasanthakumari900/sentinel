"use client";

import React from "react";
import { usePathname } from "next/navigation";
import { useAuth } from "@/lib/auth-context";
import { Menu, ShieldCheck } from "lucide-react";

interface NavbarProps {
  onOpenMobileMenu?: () => void;
}

function getPageTitle(pathname: string): { section: string; title: string } {
  if (pathname === "/dashboard") return { section: "Screening", title: "Dashboard" };
  if (pathname === "/screening/new") return { section: "Screening", title: "New Screening" };
  if (pathname.startsWith("/screening/")) return { section: "Screening", title: "Screening Dossier" };
  if (pathname === "/history") return { section: "Screening", title: "Screening History" };
  if (pathname === "/verify") return { section: "Assurance", title: "Integrity Hash Check" };
  if (pathname === "/forensics") return { section: "Assurance", title: "AI Forensics" };
  if (pathname === "/analytics") return { section: "Assurance", title: "Fraud Risk & Analytics" };
  if (pathname === "/ledger") return { section: "Assurance", title: "Integrity Ledger" };
  if (pathname === "/audit") return { section: "System", title: "Audit Logs" };
  if (pathname === "/settings") return { section: "System", title: "Security & Settings" };
  return { section: "Workspace", title: "SENTINEL ID" };
}

function formatRoleBadge(role: string): string {
  switch (role) {
    case "CUSTOMER":
      return "Standard Account";
    case "VERIFICATION_OFFICER":
      return "Verification Officer";
    case "INVESTIGATOR":
      return "Investigator";
    case "ADMINISTRATOR":
      return "Administrator";
    default:
      return role;
  }
}

export default function Navbar({ onOpenMobileMenu }: NavbarProps) {
  const pathname = usePathname();
  const { user } = useAuth();
  const ctx = getPageTitle(pathname || "");

  return (
    <header className="h-14 bg-surface/95 backdrop-blur border-b border-border-subtle px-4 sm:px-6 flex items-center justify-between shrink-0 no-print relative">
      <div className="absolute inset-x-0 bottom-0 h-px bg-gradient-to-r from-transparent via-[#D6B36A]/25 to-transparent pointer-events-none" aria-hidden="true" />
      <div className="flex items-center space-x-3 min-w-0">
        {onOpenMobileMenu && (
          <button
            type="button"
            onClick={onOpenMobileMenu}
            aria-label="Open navigation menu"
            className="lg:hidden p-2 rounded-lg bg-card border border-border-subtle text-text-muted hover:text-[#F0D9A3] hover:border-[#D6B36A]/40 transition-colors"
          >
            <Menu className="w-4 h-4" />
          </button>
        )}
        <div className="flex items-center space-x-2 text-xs sm:text-[13px] min-w-0">
          <span className="hidden sm:inline text-text-muted font-medium">{ctx.section}</span>
          <span className="hidden sm:inline text-[#A98B51]" aria-hidden="true">
            /
          </span>
          <span className="text-text-primary font-semibold truncate">{ctx.title}</span>
        </div>
      </div>

      <div className="flex items-center space-x-3 shrink-0">
        <div className="hidden md:flex items-center space-x-1.5 bg-[#0A1422]/70 px-3 py-1 rounded-md border border-[#55D6C2]/25 text-text-muted text-xs">
          <ShieldCheck className="w-3.5 h-3.5 text-[#55D6C2] shrink-0" aria-hidden="true" />
          <span>Evidence Console</span>
        </div>

        {user && (
          <span className="px-2.5 py-1 rounded-md text-xs font-medium border border-[#D6B36A]/40 bg-[#D6B36A]/15 text-[#F0D9A3] whitespace-nowrap">
            {formatRoleBadge(user.role)}
          </span>
        )}
      </div>
    </header>
  );
}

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
    <header className="h-14 bg-surface/95 backdrop-blur border-b border-border-subtle px-4 sm:px-6 flex items-center justify-between shrink-0 no-print">
      <div className="flex items-center space-x-3 min-w-0">
        {onOpenMobileMenu && (
          <button
            type="button"
            onClick={onOpenMobileMenu}
            aria-label="Open navigation menu"
            className="lg:hidden p-2 rounded-lg bg-card border border-border-subtle text-text-muted hover:text-text-primary transition-colors"
          >
            <Menu className="w-4 h-4" />
          </button>
        )}
        <div className="flex items-center space-x-2 text-xs sm:text-[13px] min-w-0">
          <span className="hidden sm:inline text-text-muted font-medium">{ctx.section}</span>
          <span className="hidden sm:inline text-border-strong" aria-hidden="true">
            /
          </span>
          <span className="text-text-primary font-semibold truncate">{ctx.title}</span>
        </div>
      </div>

      <div className="flex items-center space-x-3 shrink-0">
        <div className="hidden md:flex items-center space-x-1.5 bg-inset px-3 py-1 rounded-md border border-border-subtle text-text-muted text-xs">
          <ShieldCheck className="w-3.5 h-3.5 text-accent shrink-0" aria-hidden="true" />
          <span>Evidence Console</span>
        </div>

        {user && (
          <span className="px-2.5 py-1 rounded-md text-xs font-medium border border-[#3B82F6]/40 bg-[#2563EB]/20 text-[#BFDBFE] whitespace-nowrap">
            {formatRoleBadge(user.role)}
          </span>
        )}
      </div>
    </header>
  );
}

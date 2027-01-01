"use client";

import React, { useEffect, useState } from "react";
import dynamic from "next/dynamic";
import { usePathname } from "next/navigation";
import { useAuth } from "@/lib/auth-context";
import { Menu, ShieldCheck, Compass } from "lucide-react";

const CommandHubModal = dynamic(() => import("@/components/CommandHubModal"), {
  ssr: false,
});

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
  const [hubOpen, setHubOpen] = useState(false);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setHubOpen((v) => !v);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  return (
    <>
    <header className="h-14 bg-[#070D19]/90 backdrop-blur-xl border-b border-[#1B2D45] px-4 sm:px-6 flex items-center justify-between shrink-0 no-print relative">
      <div className="absolute inset-x-0 bottom-0 h-px bg-gradient-to-r from-transparent via-[#22D3EE]/25 via-50% to-[#D6B36A]/25 pointer-events-none" aria-hidden="true" />
      <div className="flex items-center space-x-3 min-w-0">
        {onOpenMobileMenu && (
          <button
            type="button"
            onClick={onOpenMobileMenu}
            aria-label="Open navigation menu"
            className="lg:hidden p-2 rounded-lg bg-[#0D1A2C] border border-[#1B2D45] text-text-muted hover:text-[#E6FBFF] hover:border-[#22D3EE]/40 transition-colors"
          >
            <Menu className="w-4 h-4" />
          </button>
        )}
        <div className="flex items-center space-x-2 text-xs sm:text-[13px] min-w-0">
          <span className="hidden sm:inline text-text-muted font-medium">{ctx.section}</span>
          <span className="hidden sm:inline text-[#D6B36A]/70" aria-hidden="true">
            /
          </span>
          <span className="font-display text-text-primary font-semibold truncate tracking-tight">{ctx.title}</span>
        </div>
      </div>

      <div className="flex items-center space-x-2.5 shrink-0">
        {user && (
          <button
            type="button"
            onClick={() => setHubOpen(true)}
            data-testid="open-global-3d-hub"
            className="inline-flex items-center space-x-1.5 bg-[#06B6D4]/12 hover:bg-[#06B6D4]/22 px-2.5 py-1 rounded-md border border-[#22D3EE]/35 text-[#E6FBFF] text-xs font-mono transition-colors"
            title="Open Global 3D Intelligence Hub (Ctrl+K)"
          >
            <Compass className="w-3.5 h-3.5 text-[#22D3EE] shrink-0" aria-hidden="true" />
            <span className="hidden sm:inline">3D HUB</span>
          </button>
        )}

        <div className="hidden lg:flex items-center space-x-1.5 bg-[#040812]/80 px-3 py-1 rounded-md border border-[#22D3EE]/25 text-[#9AA9BA] text-xs font-mono">
          <ShieldCheck className="w-3.5 h-3.5 text-[#22D3EE] shrink-0" aria-hidden="true" />
          <span>AURELION 3D</span>
        </div>

        {user && (
          <span className="px-2.5 py-1 rounded-md text-xs font-medium border border-[#D6B36A]/40 bg-[#D6B36A]/15 text-[#F0D9A3] whitespace-nowrap">
            {formatRoleBadge(user.role)}
          </span>
        )}
      </div>
    </header>
    {hubOpen && <CommandHubModal open={hubOpen} onClose={() => setHubOpen(false)} />}
    </>
  );
}

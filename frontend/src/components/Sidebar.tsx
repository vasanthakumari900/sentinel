"use client";

import React from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useAuth } from "@/lib/auth-context";
import {
  LayoutDashboard,
  PlusCircle,
  History,
  FileCheck2,
  Microscope,
  BarChart3,
  Blocks,
  ScrollText,
  Settings,
  LogOut,
  ShieldCheck,
  X,
} from "lucide-react";

interface SidebarProps {
  mobileOpen?: boolean;
  onCloseMobile?: () => void;
}

export default function Sidebar({ mobileOpen = false, onCloseMobile }: SidebarProps) {
  const pathname = usePathname();
  const { user, logout, isAdmin, isInvestigator } = useAuth();

  const navItems = [
    { label: "DASHBOARD", href: "/dashboard", icon: LayoutDashboard, show: true },
    { label: "NEW SCREENING", href: "/screening/new", icon: PlusCircle, show: isInvestigator },
    { label: "SCREENING HISTORY", href: "/history", icon: History, show: true },
    { label: "INTEGRITY HASH CHECK", href: "/verify", icon: FileCheck2, show: true },
    { label: "AI FORENSICS", href: "/forensics", icon: Microscope, show: true },
    { label: "FRAUD RISK & ANALYTICS", href: "/analytics", icon: BarChart3, show: true },
    { label: "INTEGRITY LEDGER", href: "/ledger", icon: Blocks, show: true },
    { label: "AUDIT LOGS", href: "/audit", icon: ScrollText, show: isAdmin },
    { label: "SECURITY & SETTINGS", href: "/settings", icon: Settings, show: true },
  ];

  const content = (
    <aside className="w-64 h-full bg-black border-r border-zinc-800 flex flex-col justify-between shrink-0 select-none overflow-y-auto">
      <div>
        <div className="p-5 border-b border-zinc-800 flex items-center justify-between">
          <div className="flex items-center space-x-3">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img
              src="/sentinel-logo.png"
              alt="SENTINEL ID Logo"
              className="w-9 h-9 rounded-lg border border-zinc-800 bg-black object-contain p-0.5 shrink-0"
            />
            <div>
              <span className="font-bold text-white tracking-widest text-sm">SENTINEL ID</span>
              <div className="text-[10px] text-sky-400/80 font-mono tracking-widest uppercase">
                ENTERPRISE • CAMPUS
              </div>
            </div>
          </div>
          {onCloseMobile && (
            <button
              type="button"
              onClick={onCloseMobile}
              aria-label="Close navigation menu"
              className="lg:hidden p-1.5 rounded text-zinc-400 hover:text-white hover:bg-zinc-900"
            >
              <X className="w-4 h-4" />
            </button>
          )}
        </div>

        <nav className="p-3 space-y-1">
          {navItems
            .filter((item) => item.show)
            .map((item) => {
              const Icon = item.icon;
              const isActive =
                pathname === item.href || (item.href !== "/dashboard" && pathname.startsWith(item.href));

              return (
                <Link
                  key={item.label}
                  href={item.href}
                  onClick={onCloseMobile}
                  className={`flex items-center space-x-3 px-3 py-2.5 rounded-lg text-xs font-mono tracking-wide transition-all ${
                    isActive
                      ? "bg-zinc-800 text-white border border-zinc-700 font-bold"
                      : "text-zinc-400 hover:text-white hover:bg-zinc-900"
                  }`}
                >
                  <Icon className={`w-4 h-4 ${isActive ? "text-white" : "text-zinc-400"}`} />
                  <span>{item.label}</span>
                </Link>
              );
            })}
        </nav>
      </div>

      {user && (
        <div className="p-4 border-t border-zinc-800 bg-zinc-950 space-y-3">
          <div className="flex items-center space-x-3">
            <div className="w-7 h-7 rounded-full bg-zinc-800 border border-zinc-700 flex items-center justify-center text-xs font-bold text-white shrink-0">
              {user.name.charAt(0)}
            </div>
            <div className="overflow-hidden">
              <p className="text-xs font-semibold text-zinc-200 truncate">{user.name}</p>
              <p className="text-[10px] text-zinc-400 font-mono truncate">{user.role}</p>
            </div>
          </div>

          <div className="flex items-center justify-between text-[10px] font-mono text-zinc-400">
            <span className="flex items-center space-x-1">
              <ShieldCheck className="w-3 h-3 text-zinc-300" />
              <span>MFA: {user.mfa_enabled ? "ENABLED" : "NOT SET"}</span>
            </span>
          </div>

          <button
            onClick={logout}
            className="w-full flex items-center justify-center space-x-2 px-3 py-1.5 rounded bg-zinc-900 hover:bg-zinc-800 border border-zinc-700 text-zinc-200 text-[11px] font-mono transition"
          >
            <LogOut className="w-3.5 h-3.5" />
            <span>SIGN OUT</span>
          </button>
        </div>
      )}
    </aside>
  );

  return (
    <>
      <div className="hidden lg:flex h-full shrink-0">{content}</div>
      {mobileOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <div
            className="fixed inset-0 bg-black/75 backdrop-blur-xs"
            onClick={onCloseMobile}
            aria-hidden="true"
          />
          <div className="relative z-10 h-full">{content}</div>
        </div>
      )}
    </>
  );
}

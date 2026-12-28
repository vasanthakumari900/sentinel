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

  const canScreen = isInvestigator || user?.role === "CUSTOMER";
  const navItems = [
    { label: "Dashboard", href: "/dashboard", icon: LayoutDashboard, show: true },
    { label: "New Screening", href: "/screening/new", icon: PlusCircle, show: canScreen },
    { label: "Screening History", href: "/history", icon: History, show: true },
    { label: "Integrity Hash Check", href: "/verify", icon: FileCheck2, show: true },
    { label: "AI Forensics", href: "/forensics", icon: Microscope, show: true },
    { label: "Fraud Risk & Analytics", href: "/analytics", icon: BarChart3, show: true },
    { label: "Integrity Ledger", href: "/ledger", icon: Blocks, show: true },
    { label: "Audit Logs", href: "/audit", icon: ScrollText, show: isAdmin },
    { label: "Security & Settings", href: "/settings", icon: Settings, show: true },
  ];

  const content = (
    <aside className="w-64 h-full bg-[#111C2E] border-r border-[#24354F] flex flex-col justify-between shrink-0 select-none overflow-y-auto">
      <div>
        <div className="px-5 py-4 border-b border-[#24354F] flex items-center justify-between">
          <Link href="/dashboard" onClick={onCloseMobile} className="flex items-center space-x-3 group">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img
              src="/sentinel-logo.png"
              alt="SENTINEL ID Logo"
              className="w-9 h-9 rounded-lg border border-[#24354F] bg-[#0B1220] object-contain p-0.5 shrink-0 transition-colors group-hover:border-[#3B82F6]/60"
            />
            <div>
              <span className="font-bold text-[#F8FAFC] tracking-[0.12em] text-sm block leading-tight">
                SENTINEL ID
              </span>
              <div className="text-[10px] text-[#06B6D4] font-mono tracking-wider uppercase mt-0.5">
                Enterprise • Campus
              </div>
            </div>
          </Link>
          {onCloseMobile && (
            <button
              type="button"
              onClick={onCloseMobile}
              aria-label="Close navigation menu"
              className="lg:hidden p-1.5 rounded-md text-[#94A3B8] hover:text-[#F8FAFC] hover:bg-[#172438] transition-colors"
            >
              <X className="w-4 h-4" />
            </button>
          )}
        </div>

        <nav className="p-3 space-y-1" aria-label="Primary navigation">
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
                  aria-current={isActive ? "page" : undefined}
                  className={`flex items-center space-x-3 px-3 py-2.5 rounded-lg text-[13px] font-medium transition-colors border ${
                    isActive
                      ? "bg-[#3B82F6]/15 text-[#F8FAFC] border-[#3B82F6]/40"
                      : "border-transparent text-[#94A3B8] hover:text-[#F8FAFC] hover:bg-[#172438]"
                  }`}
                >
                  <Icon
                    className={`w-4 h-4 shrink-0 ${
                      isActive ? "text-[#3B82F6]" : "text-[#94A3B8]"
                    }`}
                  />
                  <span className="truncate">{item.label}</span>
                </Link>
              );
            })}
        </nav>
      </div>

      {user && (
        <div className="p-4 border-t border-[#24354F] bg-[#0F1A2C] space-y-3">
          <div className="flex items-center space-x-3">
            <div className="w-8 h-8 rounded-full bg-[#3B82F6]/15 border border-[#3B82F6]/40 flex items-center justify-center text-xs font-bold text-[#F8FAFC] shrink-0">
              {user.name.charAt(0).toUpperCase()}
            </div>
            <div className="overflow-hidden min-w-0">
              <p className="text-xs font-semibold text-[#F8FAFC] truncate">{user.name}</p>
              <p className="text-[10px] text-[#94A3B8] font-mono truncate">
                {user.role === "CUSTOMER" ? "STANDARD ACCOUNT" : user.role}
              </p>
            </div>
          </div>

          <div className="flex items-center justify-between text-[10px] font-mono text-[#94A3B8]">
            <span className="flex items-center space-x-1.5">
              <ShieldCheck
                className={`w-3.5 h-3.5 ${
                  user.mfa_enabled ? "text-[#10B981]" : "text-[#F59E0B]"
                }`}
              />
              <span>MFA: {user.mfa_enabled ? "ENABLED" : "NOT SET"}</span>
            </span>
          </div>

          <button
            onClick={logout}
            className="w-full flex items-center justify-center space-x-2 px-3 py-2 rounded-lg bg-[#172438] hover:bg-[#1E2F4A] border border-[#24354F] hover:border-[#334B6E] text-[#F8FAFC] text-xs font-medium transition-colors"
          >
            <LogOut className="w-3.5 h-3.5 text-[#94A3B8]" />
            <span>Sign Out</span>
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
            className="fixed inset-0 bg-[#0B1220]/80 backdrop-blur-sm"
            onClick={onCloseMobile}
            aria-hidden="true"
          />
          <div className="relative z-10 h-full">{content}</div>
        </div>
      )}
    </>
  );
}

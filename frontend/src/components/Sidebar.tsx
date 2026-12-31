"use client";

import React, { useEffect, useRef, useState } from "react";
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
  PanelLeftClose,
  PanelLeftOpen,
} from "lucide-react";

interface SidebarProps {
  mobileOpen?: boolean;
  onCloseMobile?: () => void;
  overlayOnly?: boolean;
}

interface NavItem {
  label: string;
  href: string;
  icon: React.ComponentType<{ className?: string }>;
  show: boolean;
}

interface NavGroup {
  heading: string;
  items: NavItem[];
}

export default function Sidebar({ mobileOpen = false, onCloseMobile, overlayOnly = false }: SidebarProps) {
  const pathname = usePathname();
  const { user, logout, isAdmin, isInvestigator } = useAuth();
  const [collapsed, setCollapsed] = useState(false);
  const closeBtnRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!mobileOpen) return;
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    closeBtnRef.current?.focus();

    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        onCloseMobile?.();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => {
      document.body.style.overflow = prevOverflow;
      window.removeEventListener("keydown", onKeyDown);
    };
  }, [mobileOpen, onCloseMobile]);

  const canScreen = isInvestigator || user?.role === "CUSTOMER";
  const navGroups: NavGroup[] = [
    {
      heading: "Screening",
      items: [
        { label: "Dashboard", href: "/dashboard", icon: LayoutDashboard, show: true },
        { label: "New Screening", href: "/screening/new", icon: PlusCircle, show: canScreen },
        { label: "Screening History", href: "/history", icon: History, show: true },
      ],
    },
    {
      heading: "Assurance",
      items: [
        { label: "Integrity Hash Check", href: "/verify", icon: FileCheck2, show: true },
        { label: "AI Forensics", href: "/forensics", icon: Microscope, show: true },
        { label: "Fraud Risk & Analytics", href: "/analytics", icon: BarChart3, show: true },
        { label: "Integrity Ledger", href: "/ledger", icon: Blocks, show: true },
      ],
    },
    {
      heading: "System",
      items: [
        { label: "Audit Logs", href: "/audit", icon: ScrollText, show: isAdmin },
        { label: "Security & Settings", href: "/settings", icon: Settings, show: true },
      ],
    },
  ];

  const roleLabel =
    user?.role === "CUSTOMER"
      ? "Standard Account"
      : user?.role === "VERIFICATION_OFFICER"
        ? "Verification Officer"
        : user?.role === "INVESTIGATOR"
          ? "Investigator"
          : user?.role === "ADMINISTRATOR"
            ? "Administrator"
            : user?.role || "";

  const renderAside = (isMobileDrawer: boolean) => {
    const isRail = collapsed && !isMobileDrawer;
    return (
      <aside
        className={`${
          isRail ? "w-[72px]" : "w-64"
        } h-full bg-[#070D19] border-r border-[#1B2D45] flex flex-col justify-between shrink-0 select-none overflow-y-auto transition-[width] duration-200`}
      >
        <div>
          <div
            className={`px-4 py-4 border-b border-border-subtle flex items-center ${
              isRail ? "justify-center" : "justify-between"
            }`}
          >
            <Link
              href="/dashboard"
              onClick={isMobileDrawer ? onCloseMobile : undefined}
              className="flex items-center space-x-3 group min-w-0"
              title="SENTINEL ID Dashboard"
            >
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img
                src="/sentinel-logo.png"
                alt="SENTINEL ID Logo"
                className="w-9 h-9 rounded-lg border border-[#D6B36A]/30 bg-inset object-contain p-0.5 shrink-0 mix-blend-lighten transition-colors group-hover:border-[#D6B36A]/70"
              />
              {!isRail && (
                <div className="min-w-0">
                  <span className="font-display font-bold text-text-primary tracking-[0.15em] text-sm block leading-tight truncate">
                    SENTINEL ID
                  </span>
                  <div className="text-[11px] font-mono text-[#22D3EE] tracking-[0.1em] mt-0.5 truncate">
                    AURELION 3D
                  </div>
                </div>
              )}
            </Link>

            {isMobileDrawer && onCloseMobile && (
              <button
                ref={closeBtnRef}
                type="button"
                onClick={onCloseMobile}
                aria-label="Close navigation menu"
                className={`${overlayOnly ? "" : "lg:hidden"} p-1.5 rounded-md text-text-muted hover:text-text-primary hover:bg-card transition-colors`}
              >
                <X className="w-4 h-4" />
              </button>
            )}
          </div>

          <nav className="p-3 space-y-5" aria-label="Primary navigation">
            {navGroups.map((group) => {
              const visibleItems = group.items.filter((item) => item.show);
              if (visibleItems.length === 0) return null;
              return (
                <div key={group.heading} className="space-y-1">
                  {!isRail && (
                    <div className="px-3 pb-1 text-[11px] font-semibold uppercase tracking-wider text-text-muted">
                      {group.heading}
                    </div>
                  )}
                  {visibleItems.map((item) => {
                    const Icon = item.icon;
                    const isActive =
                      pathname === item.href ||
                      (item.href !== "/dashboard" && pathname.startsWith(item.href));

                    return (
                      <Link
                        key={item.label}
                        href={item.href}
                        onClick={isMobileDrawer ? onCloseMobile : undefined}
                        aria-current={isActive ? "page" : undefined}
                        title={isRail ? item.label : undefined}
                        className={`relative flex items-center ${
                          isRail ? "justify-center px-2" : "space-x-3 px-3"
                        } py-2.5 rounded-lg text-[13px] font-medium transition-colors border ${
                          isActive
                            ? "bg-[#D6B36A]/15 text-[#F5F7FA] border-[#D6B36A]/35 shadow-[inset_3px_0_0_#D6B36A]"
                            : "border-transparent text-text-muted hover:text-text-primary hover:bg-card"
                        }`}
                      >
                        <Icon
                          className={`w-4 h-4 shrink-0 ${
                            isActive ? "text-[#D6B36A]" : "text-text-muted"
                          }`}
                        />
                        {!isRail && <span className="truncate">{item.label}</span>}
                      </Link>
                    );
                  })}
                </div>
              );
            })}
          </nav>
        </div>

        <div className="p-3 border-t border-border-subtle bg-inset space-y-3">
          {!isMobileDrawer && (
            <button
              type="button"
              onClick={() => setCollapsed((prev) => !prev)}
              aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
              className={`hidden lg:flex w-full items-center ${
                isRail ? "justify-center" : "justify-between px-2.5"
              } py-1.5 rounded-lg text-xs text-text-muted hover:text-text-primary hover:bg-card transition-colors`}
            >
              {!isRail && <span>Collapse sidebar</span>}
              {collapsed ? (
                <PanelLeftOpen className="w-4 h-4 shrink-0" />
              ) : (
                <PanelLeftClose className="w-4 h-4 shrink-0" />
              )}
            </button>
          )}

          {user && (
            <>
              <div className={`flex items-center ${isRail ? "justify-center" : "space-x-3 px-1"}`}>
                <div
                  className="w-8 h-8 rounded-full bg-[#D6B36A]/15 border border-[#D6B36A]/45 flex items-center justify-center text-xs font-bold text-[#F0D9A3] shrink-0"
                  title={isRail ? `${user.name} (${roleLabel})` : undefined}
                >
                  {user.name.charAt(0).toUpperCase()}
                </div>
                {!isRail && (
                  <div className="overflow-hidden min-w-0">
                    <p className="text-xs font-semibold text-text-primary truncate">{user.name}</p>
                    <p className="text-[11px] text-text-muted truncate">{roleLabel}</p>
                  </div>
                )}
              </div>

              {!isRail && (
                <div className="flex items-center justify-between px-1 text-[11px] text-text-muted">
                  <span className="flex items-center space-x-1.5">
                    <ShieldCheck
                      className={`w-3.5 h-3.5 ${
                        user.mfa_enabled ? "text-status-success" : "text-status-warning"
                      }`}
                    />
                    <span>MFA: {user.mfa_enabled ? "Enabled" : "Not set"}</span>
                  </span>
                </div>
              )}

              <button
                type="button"
                onClick={logout}
                title={isRail ? "Sign Out" : undefined}
                className={`w-full flex items-center justify-center ${
                  isRail ? "px-2" : "space-x-2 px-3"
                } py-2 rounded-lg bg-card hover:bg-surface-hover border border-border-subtle hover:border-border-strong text-text-primary text-xs font-medium transition-colors`}
              >
                <LogOut className="w-3.5 h-3.5 text-text-muted shrink-0" />
                {!isRail && <span>Sign Out</span>}
              </button>
            </>
          )}
        </div>
      </aside>
    );
  };

  return (
    <>
      {!overlayOnly && <div className="hidden lg:flex h-full shrink-0">{renderAside(false)}</div>}
      {mobileOpen && (
        <div
          className={`fixed inset-0 z-50 flex ${overlayOnly ? "" : "lg:hidden"}`}
          role="dialog"
          aria-modal="true"
          aria-label="Navigation menu"
        >
          <div
            className="fixed inset-0 bg-background/80 backdrop-blur-sm"
            onClick={onCloseMobile}
            aria-hidden="true"
          />
          <div className="relative z-10 h-full">{renderAside(true)}</div>
        </div>
      )}
    </>
  );
}

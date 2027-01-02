"use client";

import React from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  LayoutDashboard,
  PlusCircle,
  Microscope,
  FileCheck2,
  Blocks,
  BarChart3,
  History,
  ScrollText,
  Settings,
  Compass,
  Menu,
  LogOut,
  ArrowLeft,
  Maximize2,
  Minimize2,
  Eye,
  X,
  Box,
  LayoutList,
  RotateCcw,
  ZoomIn,
  Globe,
} from "lucide-react";
import { useAuth } from "@/lib/auth-context";
import { useFacilityWorld } from "./FacilityWorldContext";
import { FACILITY_ROOMS } from "./types";

/**
 * Floating translucent HUD chrome over the full-viewport 3D cybersecurity facility.
 * Leaves ~68% of the screen completely open and interactive on desktop while preserving
 * 100% accessible navigation, role indicators, keyboard shortcuts, and conventional drawer access.
 */
export function SpatialHUD({ onOpenMenu }: { onOpenMenu: () => void }) {
  const pathname = usePathname();
  const { user, logout, isAdmin, isInvestigator } = useAuth();
  const {
    activeRoom,
    hudMode,
    cycleHudMode,
    viewMode,
    toggleViewMode,
    triggerCameraPreset,
    hoverTooltip,
    hubOpen,
    setHubOpen,
    navigateToRoom,
  } = useFacilityWorld();

  const canScreen = isInvestigator || user?.role === "CUSTOMER";
  const roomMeta = activeRoom ? FACILITY_ROOMS[activeRoom] : FACILITY_ROOMS.command;

  const portalLinks = [
    { label: "Command", fullLabel: "Central Command Centre", href: "/dashboard", icon: LayoutDashboard, show: true, accent: "#22D3EE" },
    { label: "Screening", fullLabel: "Identity Verification Lab", href: "/screening/new", icon: PlusCircle, show: canScreen, accent: "#D6B36A" },
    { label: "Forensics", fullLabel: "Document Forensics Lab", href: "/forensics", icon: Microscope, show: true, accent: "#60A5FA" },
    { label: "Verify", fullLabel: "Cryptographic Security Chamber", href: "/verify", icon: FileCheck2, show: true, accent: "#55D6C2" },
    { label: "Ledger", fullLabel: "Cryptographic Ledger Vault", href: "/ledger", icon: Blocks, show: true, accent: "#22C55E" },
    { label: "Analytics", fullLabel: "Intelligence Analytics Centre", href: "/analytics", icon: BarChart3, show: true, accent: "#FBBF24" },
    { label: "History", fullLabel: "Investigation Archive", href: "/history", icon: History, show: true, accent: "#94A3B8" },
    { label: "Audit", fullLabel: "HMAC Audit Trail", href: "/audit", icon: ScrollText, show: isAdmin, accent: "#F87171" },
    { label: "Settings", fullLabel: "Security Ops Centre", href: "/settings", icon: Settings, show: true, accent: "#F0D9A3" },
  ].filter((p) => p.show);

  const roleBadge =
    user?.role === "CUSTOMER"
      ? "Standard"
      : user?.role === "VERIFICATION_OFFICER"
        ? "Officer"
        : user?.role === "INVESTIGATOR"
          ? "Investigator"
          : user?.role === "ADMINISTRATOR"
            ? "Admin"
            : user?.role || "";

  return (
    <>
      {/* TOP FLOATING TELEMETRY BAR (full-width frosted backdrop on mobile to prevent scroll overlap) */}
      <header className="fixed z-30 pointer-events-none flex items-center justify-between gap-2 no-print lg:top-3 lg:left-3 lg:right-3 max-lg:top-0 max-lg:left-0 max-lg:right-0 max-lg:px-3 max-lg:pt-[max(0.625rem,env(safe-area-inset-top))] max-lg:pb-2.5 max-lg:bg-[#050C18]/95 max-lg:backdrop-blur-xl max-lg:border-b max-lg:border-[#1B2D45] max-lg:shadow-[0_10px_28px_-12px_rgba(0,0,0,0.9)] max-lg:pointer-events-auto">
        <div className="pointer-events-auto flex items-center gap-2 rounded-full bg-[#050C18]/85 backdrop-blur-xl border border-[#22D3EE]/25 pl-2 pr-3 py-1.5 shadow-[0_12px_36px_-18px_rgba(0,0,0,0.95)] min-w-0">
          <button
            type="button"
            onClick={onOpenMenu}
            aria-label="Open navigation menu"
            className="p-1.5 rounded-full bg-[#0A1628]/90 hover:bg-[#13233A] border border-[#1B2D45] text-[#CBD5E1] hover:text-[#E6FBFF] transition-colors shrink-0"
          >
            <Menu className="w-4 h-4" />
          </button>

          <Link href="/dashboard" className="flex items-center gap-2 min-w-0" title="Return to Central Command Centre">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img
              src="/sentinel-logo.png"
              alt="SENTINEL ID"
              className="w-6 h-6 rounded border border-[#D6B36A]/35 object-contain mix-blend-lighten shrink-0"
            />
            <span className="hidden sm:inline font-display text-xs font-bold tracking-[0.14em] text-[#F5F7FA] shrink-0">
              SENTINEL ID
            </span>
          </Link>

          <span className="hidden md:inline text-[#334155]" aria-hidden="true">/</span>
          <div className="hidden md:flex items-center gap-1.5 min-w-0">
            <span
              className="w-1.5 h-1.5 rounded-full shrink-0"
              style={{ backgroundColor: roomMeta.accentHex }}
              aria-hidden="true"
            />
            <span className="text-[11px] font-mono text-[#E2E8F0] truncate max-w-[200px]">
              {roomMeta.label}
            </span>
          </div>

          {activeRoom !== "command" && (
            <Link
              href="/dashboard"
              className="hidden lg:inline-flex items-center gap-1 ml-1 px-2 py-0.5 rounded-full bg-[#0A1628]/90 border border-[#1B2D45] text-[10px] font-mono text-[#22D3EE] hover:border-[#22D3EE]/50 transition-colors shrink-0"
            >
              <ArrowLeft className="w-3 h-3" />
              <span>COMMAND</span>
            </Link>
          )}
        </div>

        <div className="pointer-events-auto flex items-center gap-1.5 rounded-full bg-[#050C18]/85 backdrop-blur-xl border border-[#1B2D45] px-2 py-1.5 shadow-[0_12px_36px_-18px_rgba(0,0,0,0.95)] shrink-0">
          <button
            type="button"
            onClick={() => setHubOpen(true)}
            data-testid="open-global-3d-hub"
            title="Spatial Navigation Hub (Ctrl+K)"
            className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-[#06B6D4]/15 hover:bg-[#06B6D4]/28 border border-[#22D3EE]/40 text-[#E6FBFF] text-[11px] font-mono transition-colors"
          >
            <Compass className="w-3.5 h-3.5 text-[#22D3EE]" aria-hidden="true" />
            <span className="hidden sm:inline">FACILITY HUB</span>
          </button>

          <button
            type="button"
            onClick={toggleViewMode}
            data-testid="toggle-view-mode"
            title={viewMode === "immersive3d" ? "Switch to Classic 2D View" : "Switch to Immersive 3D World"}
            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full bg-[#0A1628]/90 hover:bg-[#13233A] border border-[#1B2D45] text-[#CBD5E1] text-[10px] font-mono transition-colors"
          >
            {viewMode === "immersive3d" ? (
              <>
                <LayoutList className="w-3 h-3 text-[#F0D9A3]" />
                <span className="hidden sm:inline">2D VIEW</span>
              </>
            ) : (
              <>
                <Box className="w-3 h-3 text-[#22D3EE]" />
                <span className="hidden sm:inline">3D WORLD</span>
              </>
            )}
          </button>

          {viewMode === "immersive3d" && (
            <button
              type="button"
              onClick={cycleHudMode}
              data-testid="toggle-hud-mode"
              title={`HUD View: ${hudMode.toUpperCase()} (click to cycle)`}
              className="hidden lg:inline-flex items-center gap-1 px-2.5 py-1 rounded-full bg-[#0A1628]/90 hover:bg-[#13233A] border border-[#1B2D45] text-[#CBD5E1] text-[10px] font-mono transition-colors"
            >
              {hudMode === "expanded" ? (
                <Minimize2 className="w-3 h-3 text-[#D6B36A]" />
              ) : hudMode === "immersive" ? (
                <Eye className="w-3 h-3 text-[#22D3EE]" />
              ) : (
                <Maximize2 className="w-3 h-3 text-[#22D3EE]" />
              )}
              <span>{hudMode === "docked" ? "DOCKED" : hudMode === "expanded" ? "EXPANDED" : "3D ONLY"}</span>
            </button>
          )}

          {user && (
            <span
              title="Authenticated session • Role-scoped access"
              className="hidden sm:inline-flex items-center gap-1.5 px-2 py-1 rounded-full text-[10px] font-mono font-semibold border border-[#D6B36A]/35 bg-[#D6B36A]/10 text-[#F0D9A3]"
            >
              <span className="w-1.5 h-1.5 rounded-full bg-[#22C55E]" aria-hidden="true" />
              <span>{roleBadge}</span>
            </span>
          )}

          {user && (
            <Link
              href="/settings"
              aria-label="Security Settings"
              title="Security & Platform Settings"
              className="hidden sm:inline-flex p-1.5 rounded-full bg-[#0A1628]/90 hover:bg-[#13233A] border border-[#1B2D45] hover:border-[#D6B36A]/40 text-[#CBD5E1] hover:text-[#F5F7FA] transition-colors"
            >
              <Settings className="w-3.5 h-3.5" aria-hidden="true" />
            </Link>
          )}

          {user && (
            <button
              type="button"
              onClick={logout}
              aria-label="Sign Out"
              title="Sign Out"
              className="p-1.5 rounded-full bg-[#0A1628]/90 hover:bg-[#F87171]/20 border border-[#1B2D45] hover:border-[#F87171]/45 text-[#CBD5E1] hover:text-[#FCA5A5] transition-colors"
            >
              <LogOut className="w-3.5 h-3.5" />
            </button>
          )}
        </div>
      </header>

      {/* ACCESSIBLE CAMERA PRESET PILLS (OVERVIEW / CLOSE-UP / RESET VIEW) */}
      {viewMode === "immersive3d" && (
        <div
          aria-label="3D camera controls"
          data-testid="camera-preset-bar"
          className="hidden lg:flex pointer-events-auto fixed bottom-[18px] left-4 z-30 items-center gap-1 rounded-full bg-[#050C18]/80 backdrop-blur-xl border border-[#1B2D45] px-1.5 py-1 shadow-[0_12px_30px_-14px_rgba(0,0,0,0.95)] no-print"
        >
          <button
            type="button"
            onClick={() => triggerCameraPreset("overview")}
            className="inline-flex items-center gap-1 px-2 py-1 rounded-full text-[10px] font-mono text-[#CBD5E1] hover:text-white hover:bg-[#0D1A2C] transition-colors"
            title="Wide architectural overview"
            aria-label="OVERVIEW"
          >
            <Globe className="w-3 h-3 text-[#22D3EE]" />
            <span className="hidden 2xl:inline">OVERVIEW</span>
          </button>
          <button
            type="button"
            onClick={() => triggerCameraPreset("closeup")}
            className="inline-flex items-center gap-1 px-2 py-1 rounded-full text-[10px] font-mono text-[#CBD5E1] hover:text-white hover:bg-[#0D1A2C] transition-colors"
            title="Close-up inspection view"
            aria-label="CLOSE-UP"
          >
            <ZoomIn className="w-3 h-3 text-[#D6B36A]" />
            <span className="hidden 2xl:inline">CLOSE-UP</span>
          </button>
          <button
            type="button"
            onClick={() => triggerCameraPreset("reset")}
            className="inline-flex items-center gap-1 px-2 py-1 rounded-full text-[10px] font-mono text-[#CBD5E1] hover:text-white hover:bg-[#0D1A2C] transition-colors"
            title="Reset default room camera"
            aria-label="RESET"
          >
            <RotateCcw className="w-3 h-3 text-[#9AA9BA]" />
            <span className="hidden 2xl:inline">RESET</span>
          </button>
        </div>
      )}

      {/* LIVE CONTEXTUAL HOVER TOOLTIP OVER 3D OBJECTS */}
      {viewMode === "immersive3d" && hoverTooltip && (
        <div
          role="tooltip"
          data-testid="world-hover-tooltip"
          style={{ left: Math.min(hoverTooltip.x + 14, typeof window !== "undefined" ? window.innerWidth - 260 : hoverTooltip.x), top: Math.max(12, hoverTooltip.y - 46) }}
          className="fixed z-40 pointer-events-none rounded-lg bg-[#050C18]/95 backdrop-blur-md border border-[#22D3EE]/45 px-2.5 py-1.5 shadow-xl max-w-[240px]"
        >
          <div className="text-[11px] font-mono font-bold text-[#F5F7FA] truncate">
            {hoverTooltip.title}
          </div>
          {hoverTooltip.sub && (
            <div className="text-[10px] font-mono text-[#9AA9BA] truncate mt-0.5">
              {hoverTooltip.sub}
            </div>
          )}
        </div>
      )}

      {/* BOTTOM FLOATING SPATIAL PORTAL DOCK (safe-area full-width bar on mobile) */}
      <nav
        aria-label="Facility room portals"
        className="pointer-events-auto fixed z-30 overflow-x-auto bg-[#050C18]/95 lg:bg-[#050C18]/80 backdrop-blur-xl border border-[#1B2D45] shadow-[0_16px_42px_-16px_rgba(0,0,0,0.95)] no-print flex items-center gap-1 lg:bottom-3 lg:left-1/2 lg:-translate-x-1/2 lg:max-w-[calc(100vw-24px)] lg:rounded-full lg:px-2 lg:py-1.5 max-lg:bottom-0 max-lg:left-0 max-lg:right-0 max-lg:rounded-none max-lg:border-x-0 max-lg:border-b-0 max-lg:justify-around max-lg:px-1.5 max-lg:pt-2 max-lg:pb-[max(0.5rem,env(safe-area-inset-bottom))]"
      >
        {portalLinks.map((item) => {
          const Icon = item.icon;
          const isActive =
            pathname === item.href ||
            (item.href !== "/dashboard" && pathname.startsWith(item.href));
          return (
            <Link
              key={item.href}
              href={item.href}
              aria-current={isActive ? "page" : undefined}
              title={item.fullLabel}
              className={`inline-flex items-center gap-1.5 px-2.5 sm:px-3 py-1.5 rounded-full text-[11px] font-mono transition-all whitespace-nowrap shrink-0 border ${
                isActive
                  ? "bg-[#0C1D33]/95 text-[#F5F7FA] border-[#22D3EE]/50"
                  : "bg-transparent border-transparent text-[#9AA9BA] hover:text-[#F5F7FA] hover:bg-[#0D1A2C]/80"
              }`}
            >
              <Icon
                className="w-3.5 h-3.5 shrink-0"
                style={{ color: isActive ? item.accent : undefined }}
                aria-hidden="true"
              />
              <span className="hidden md:inline">{item.label}</span>
            </Link>
          );
        })}
      </nav>

      {/* GLOBAL SPATIAL FACILITY HUB OVERLAY (Ctrl+K) */}
      {hubOpen && (
        <div
          className="fixed inset-0 z-50 bg-[#02060E]/[0.72] backdrop-blur-md flex items-center justify-center p-4"
          onClick={(e) => {
            if (e.target === e.currentTarget) setHubOpen(false);
          }}
        >
          <div
            role="dialog"
            aria-modal="true"
            aria-label="Global Spatial Navigation Hub"
            data-testid="global-3d-hub-modal"
            className="w-full max-w-4xl rounded-2xl bg-[#060E1C]/90 backdrop-blur-2xl border border-[#22D3EE]/35 p-5 sm:p-6 space-y-4 shadow-[0_32px_90px_-24px_rgba(0,0,0,0.98)]"
          >
            <div className="flex items-center justify-between gap-3">
              <div>
                <div className="text-[10px] font-mono tracking-[0.18em] text-[#22D3EE] uppercase">
                  SENTINEL NATIONAL SECURITY FACILITY • PORTAL DIRECTORY
                </div>
                <h2 className="font-display text-lg font-bold text-[#F5F7FA] mt-0.5">
                  Spatial Environment Switcher
                </h2>
              </div>
              <button
                type="button"
                onClick={() => setHubOpen(false)}
                aria-label="Close Facility Hub"
                className="p-2 rounded-lg bg-[#0A1628] border border-[#1B2D45] text-[#9AA9BA] hover:text-[#F5F7FA] hover:border-[#22D3EE]/40 transition-colors"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2.5">
              {portalLinks.map((item) => {
                const Icon = item.icon;
                const active =
                  pathname === item.href ||
                  (item.href !== "/dashboard" && pathname.startsWith(item.href));
                return (
                  <button
                    key={item.href}
                    type="button"
                    onClick={() => navigateToRoom(item.href)}
                    className={`p-3.5 rounded-xl border text-left transition-all flex items-start gap-3 ${
                      active
                        ? "bg-[#0D213A]/90 border-[#22D3EE]/55 text-[#F5F7FA]"
                        : "bg-[#07111F]/80 border-[#1B2D45] text-[#CBD5E1] hover:border-[#22D3EE]/40 hover:bg-[#0D1A2C]/90"
                    }`}
                  >
                    <div
                      className="w-9 h-9 rounded-lg flex items-center justify-center shrink-0 border"
                      style={{
                        borderColor: `${item.accent}45`,
                        backgroundColor: `${item.accent}18`,
                        color: item.accent,
                      }}
                    >
                      <Icon className="w-4 h-4" />
                    </div>
                    <div className="min-w-0">
                      <div className="font-display text-xs font-bold text-[#F5F7FA] truncate">
                        {item.fullLabel}
                      </div>
                      <div className="text-[10px] font-mono text-[#9AA9BA] mt-0.5 truncate">
                        {item.href}
                      </div>
                    </div>
                  </button>
                );
              })}
            </div>
            <p className="text-[10px] font-mono text-[#9AA9BA] text-center">
              Click any environment to fly seamlessly across the persistent 3D facility • Press Esc to close • Ctrl+K anytime
            </p>
          </div>
        </div>
      )}
    </>
  );
}

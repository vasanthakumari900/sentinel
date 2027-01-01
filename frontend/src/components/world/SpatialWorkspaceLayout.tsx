"use client";

import React from "react";
import { Maximize2, Minimize2, PanelRightOpen } from "lucide-react";
import { useFacilityWorld } from "./FacilityWorldContext";
import { FACILITY_ROOMS, FacilityRoomId } from "./types";

interface SpatialWorkspaceLayoutProps {
  room: FacilityRoomId;
  kicker?: string;
  title?: string;
  hint?: string;
  children: React.ReactNode;
}

/**
 * Spatial overlay wrapper placed inside every transformed page.
 * Supports:
 * - immersive3d + docked: floating right frosted drawer while camera.setViewOffset centers the 3D world left!
 * - immersive3d + expanded: spacious centered translucent workspace for dense forensic tables.
 * - immersive3d + immersive: 100% pure 3D exploration with a compact restore chip.
 * - classic2d: full-width conventional accessible layout (zero WebGL canvas, persisted preference).
 */
export function SpatialWorkspaceLayout({
  room,
  kicker,
  title,
  hint = "Drag to orbit • Scroll to zoom • Click 3D stations to focus",
  children,
}: SpatialWorkspaceLayoutProps) {
  const { hudMode, setHudMode, viewMode } = useFacilityWorld();
  const meta = FACILITY_ROOMS[room];

  if (viewMode === "classic2d") {
    return (
      <div
        data-testid="classic-2d-layout"
        className="pointer-events-auto min-h-[calc(100vh-124px)] w-full bg-[#050B16]"
      >
        <div className="max-w-5xl mx-auto px-4 sm:px-6 py-4 space-y-4 pb-24">
          <div className="rounded-xl bg-[#07111F] border border-[#1B2D45] px-4 py-3 flex flex-wrap items-center justify-between gap-2">
            <div>
              <div className="text-[10px] font-mono uppercase tracking-[0.18em]" style={{ color: meta.accentHex }}>
                {kicker || meta.sector} • CLASSIC 2D VIEW
              </div>
              <div className="font-display text-base font-bold text-[#F5F7FA]">
                {title || meta.label}
              </div>
            </div>
            <span className="text-[10px] font-mono text-[#9AA9BA]">
              Preference saved automatically • Toggle 3D WORLD anytime
            </span>
          </div>
          {children}
        </div>
      </div>
    );
  }

  return (
    <div className="relative w-full h-full pointer-events-none">
      {/* Subtle floating spatial location stamp over the open left 3D viewport */}
      <div className="hidden lg:block fixed bottom-[70px] left-5 z-20 pointer-events-none max-w-sm">
        <div className="text-[10px] font-mono tracking-[0.2em] uppercase" style={{ color: meta.accentHex }}>
          {kicker || meta.sector}
        </div>
        <div className="font-display text-lg font-bold text-[#F5F7FA] drop-shadow-[0_2px_10px_rgba(0,0,0,0.85)]">
          {title || meta.label}
        </div>
        <div className="text-[10px] font-mono text-[#CBD5E1]/85 drop-shadow-[0_1px_6px_rgba(0,0,0,0.9)] mt-0.5">
          {hint}
        </div>
      </div>

      {/* Restore chip when user enters 100% pure 3D immersive mode */}
      {hudMode === "immersive" ? (
        <div className="fixed right-4 top-20 z-20 pointer-events-auto">
          <button
            type="button"
            onClick={() => setHudMode("docked")}
            className="inline-flex items-center gap-2 px-3.5 py-2 rounded-full bg-[#060E1C]/90 backdrop-blur-xl border border-[#22D3EE]/45 text-xs font-mono text-[#E6FBFF] shadow-lg hover:bg-[#0D213A] transition-colors"
          >
            <PanelRightOpen className="w-3.5 h-3.5 text-[#22D3EE]" />
            <span>Open Control Panel</span>
          </button>
        </div>
      ) : (
        <aside
          data-testid="spatial-hud-drawer"
          className={`pointer-events-auto transition-all duration-200 ${
            hudMode === "expanded"
              ? "fixed inset-x-3 lg:inset-x-6 top-[68px] bottom-[68px] z-20 mx-auto max-w-6xl rounded-2xl bg-[#050C18]/90 backdrop-blur-2xl border border-[#22D3EE]/28 overflow-y-auto p-4 sm:p-6 shadow-[0_28px_80px_-20px_rgba(0,0,0,0.95)]"
              : "lg:fixed lg:right-4 lg:top-[68px] lg:bottom-[68px] lg:w-[420px] xl:w-[465px] lg:z-20 lg:rounded-2xl lg:bg-[#050C18]/85 lg:backdrop-blur-2xl lg:border lg:border-[#22D3EE]/25 lg:overflow-y-auto lg:p-4 lg:shadow-[0_24px_64px_-20px_rgba(0,0,0,0.92)] max-lg:mt-[24vh] max-lg:mb-24 max-lg:mx-2 max-lg:rounded-2xl max-lg:bg-[#050C18]/[0.96] max-lg:backdrop-blur-xl max-lg:border max-lg:border-[#22D3EE]/30 max-lg:p-4 max-lg:shadow-2xl max-lg:scroll-mt-20"
          }`}
        >
          <div className="hidden lg:flex items-center justify-between gap-2 pb-3 mb-3 border-b border-[#1B2D45]/80">
            <span className="text-[10px] font-mono uppercase tracking-[0.16em]" style={{ color: meta.accentHex }}>
              {meta.shortLabel} • Live Interface
            </span>
            <div className="flex items-center gap-1.5">
              <button
                type="button"
                onClick={() => setHudMode(hudMode === "expanded" ? "docked" : "expanded")}
                className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-[#0A1628]/90 border border-[#1B2D45] text-[10px] font-mono text-[#CBD5E1] hover:text-white hover:border-[#22D3EE]/45 transition-colors"
                title={hudMode === "expanded" ? "Dock panel right" : "Expand full workspace"}
              >
                {hudMode === "expanded" ? <Minimize2 className="w-3 h-3" /> : <Maximize2 className="w-3 h-3" />}
                <span>{hudMode === "expanded" ? "Dock" : "Expand"}</span>
              </button>
              <button
                type="button"
                onClick={() => setHudMode("immersive")}
                className="px-2 py-0.5 rounded bg-[#0A1628]/90 border border-[#1B2D45] text-[10px] font-mono text-[#9AA9BA] hover:text-[#22D3EE] transition-colors"
                title="Hide panel for 100% 3D world view"
              >
                Hide
              </button>
            </div>
          </div>

          <div className="space-y-4">{children}</div>
        </aside>
      )}
    </div>
  );
}

"use client";

import React, { useRef, useState } from "react";
import dynamic from "next/dynamic";
import { ZoomIn, ZoomOut, RotateCcw, Layers, Eye, ShieldAlert, Box } from "lucide-react";

const ForensicStackScene = dynamic(() => import("@/components/three/ForensicStackScene"), {
  ssr: false,
  loading: () => (
    <div className="w-full h-[360px] sm:h-[440px] flex items-center justify-center text-xs font-mono text-[#9AA9BA]">
      Initializing 3D forensic layer stack…
    </div>
  ),
});

interface Region {
  x: number;
  y: number;
  w: number;
  h: number;
  reason?: string;
}

interface Props {
  originalSrc: string;
  originalLabel?: string;
  processedSrc?: string;
  derivedHeatmapSrc?: string;
  suspiciousRegions?: Region[];
  title?: string;
}

export default function ForensicViewer({
  originalSrc,
  originalLabel = "01 Original",
  processedSrc,
  derivedHeatmapSrc,
  suspiciousRegions = [],
  title = "DOCUMENT FORENSIC INSPECTOR",
}: Props) {
  const [zoom, setZoom] = useState(1);
  const [opacity, setOpacity] = useState(0.6);
  const [showOverlay, setShowOverlay] = useState(true);
  const [showBoxes, setShowBoxes] = useState(true);
  const [showOrigLayer, setShowOrigLayer] = useState(true);
  const [showProcLayer, setShowProcLayer] = useState(true);
  const [exploded3D, setExploded3D] = useState(true);
  const [viewMode, setViewMode] = useState<"OVERLAY" | "COMPARE" | "STACK3D">("OVERLAY");
  const [naturalSize, setNaturalSize] = useState<{ w: number; h: number } | null>(null);
  const imgRef = useRef<HTMLImageElement>(null);

  const handleZoomIn = () => setZoom((prev) => Math.min(prev + 0.25, 3));
  const handleZoomOut = () => setZoom((prev) => Math.max(prev - 0.25, 0.5));
  const handleReset = () => {
    setZoom(1);
    setOpacity(0.6);
  };

  const handleImageLoad = () => {
    if (imgRef.current && imgRef.current.naturalWidth > 0) {
      setNaturalSize({
        w: imgRef.current.naturalWidth,
        h: imgRef.current.naturalHeight,
      });
    }
  };

  return (
    <div className="bg-[#1B2A3C] border border-[#243449] rounded-xl overflow-hidden shadow-lg flex flex-col">
      <div className="bg-[#101C2C] px-4 py-3 border-b border-[#243449] flex flex-wrap items-center justify-between gap-3 text-xs font-mono">
        <div className="flex items-center space-x-2 text-white font-semibold">
          <Layers className="w-4 h-4 text-[#9AA9BA]" />
          <span>{title}</span>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-[#CBD5E1]">
          <div className="flex items-center bg-[#070D19] border border-[#1E2E44] rounded p-1 space-x-1">
            <button
              type="button"
              onClick={() => setViewMode("OVERLAY")}
              aria-pressed={viewMode === "OVERLAY"}
              className={`px-2 py-0.5 rounded text-[11px] font-mono ${
                viewMode === "OVERLAY" ? "bg-[#D6B36A] hover:bg-[#F0D9A3] text-[#040812] font-bold" : "text-[#9AA9BA] hover:text-[#F5F7FA]"
              }`}
            >
              OVERLAY
            </button>
            {processedSrc && (
              <button
                type="button"
                onClick={() => setViewMode("COMPARE")}
                aria-pressed={viewMode === "COMPARE"}
                className={`px-2 py-0.5 rounded text-[11px] font-mono ${
                  viewMode === "COMPARE" ? "bg-[#55D6C2] text-[#040812] font-bold" : "text-[#9AA9BA] hover:text-[#F5F7FA]"
                }`}
              >
                ORIGINAL VS PROCESSED
              </button>
            )}
            <button
              type="button"
              onClick={() => setViewMode("STACK3D")}
              aria-pressed={viewMode === "STACK3D"}
              className={`inline-flex items-center gap-1 px-2 py-0.5 rounded text-[11px] font-mono ${
                viewMode === "STACK3D" ? "bg-[#22D3EE] text-[#040812] font-bold" : "text-[#9AA9BA] hover:text-[#E6FBFF]"
              }`}
            >
              <Box className="w-3 h-3" aria-hidden="true" />
              <span>3D LAYER STACK</span>
            </button>
          </div>

          <div className="flex items-center bg-[#101C2C] border border-[#243449] rounded p-1 space-x-1">
            <button
              type="button"
              onClick={handleZoomOut}
              className="p-1 hover:bg-[#243449] rounded text-[#9AA9BA] hover:text-[#F5F7FA]"
              title="Zoom Out"
              aria-label="Zoom out"
            >
              <ZoomOut className="w-3.5 h-3.5" />
            </button>
            <span className="px-2 text-[11px] font-mono text-white font-bold">{Math.round(zoom * 100)}%</span>
            <button
              type="button"
              onClick={handleZoomIn}
              className="p-1 hover:bg-[#243449] rounded text-[#9AA9BA] hover:text-[#F5F7FA]"
              title="Zoom In"
              aria-label="Zoom in"
            >
              <ZoomIn className="w-3.5 h-3.5" />
            </button>
            <button
              type="button"
              onClick={handleReset}
              className="p-1 hover:bg-[#243449] rounded text-[#9AA9BA] hover:text-[#F5F7FA]"
              title="Reset Zoom"
              aria-label="Reset zoom and opacity"
            >
              <RotateCcw className="w-3.5 h-3.5" />
            </button>
          </div>

          {derivedHeatmapSrc && (
            <div className="flex items-center space-x-2 bg-[#101C2C] border border-[#243449] rounded px-2 py-1">
              <button
                type="button"
                onClick={() => setShowOverlay(!showOverlay)}
                aria-pressed={showOverlay}
                className={`flex items-center space-x-1 px-2 py-0.5 rounded text-[11px] font-mono ${
                  showOverlay ? "bg-[#D6B36A] hover:bg-[#F0D9A3] text-[#0A1422] font-bold" : "text-[#9AA9BA]"
                }`}
              >
                <Eye className="w-3 h-3" />
                <span>ELA HEATMAP</span>
              </button>

              {showOverlay && (
                <input
                  type="range"
                  min="0.1"
                  max="1.0"
                  step="0.05"
                  value={opacity}
                  onChange={(e) => setOpacity(parseFloat(e.target.value))}
                  className="w-16 h-1 accent-white cursor-pointer"
                  title="Heatmap Opacity"
                  aria-label="Heatmap opacity"
                />
              )}
            </div>
          )}

          {suspiciousRegions.length > 0 && (
            <button
              type="button"
              onClick={() => setShowBoxes(!showBoxes)}
              aria-pressed={showBoxes}
              className={`flex items-center space-x-1 px-2 py-1 rounded border text-[11px] font-mono ${
                showBoxes
                  ? "bg-[#243449] text-white border-[#344A63]"
                  : "bg-[#1B2A3C] text-[#9AA9BA] border-[#243449]"
              }`}
            >
              <ShieldAlert className="w-3.5 h-3.5 text-[#CBD5E1]" />
              <span>{suspiciousRegions.length} ANOMALIES</span>
            </button>
          )}
        </div>
      </div>

      <div className="relative w-full min-h-[460px] bg-[#070D19] overflow-auto flex flex-col items-center justify-center p-4 cyber-grid select-none">
        {viewMode === "STACK3D" ? (
          <div className="w-full space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2 px-1 text-[11px] font-mono">
              <div className="flex flex-wrap items-center gap-1.5">
                <button
                  type="button"
                  onClick={() => setShowOrigLayer((v) => !v)}
                  aria-pressed={showOrigLayer}
                  className={`px-2.5 py-1 rounded border ${
                    showOrigLayer
                      ? "bg-[#1B2A3C] border-[#F0D9A3]/60 text-[#F0D9A3]"
                      : "bg-[#040812] border-[#1E2E44] text-[#9AA9BA]"
                  }`}
                >
                  {originalLabel}
                </button>
                <button
                  type="button"
                  disabled={!processedSrc}
                  onClick={() => setShowProcLayer((v) => !v)}
                  aria-pressed={Boolean(processedSrc && showProcLayer)}
                  className={`px-2.5 py-1 rounded border disabled:opacity-45 disabled:cursor-not-allowed ${
                    processedSrc && showProcLayer
                      ? "bg-[#1B2A3C] border-[#55D6C2]/60 text-[#55D6C2]"
                      : "bg-[#040812] border-[#1E2E44] text-[#9AA9BA]"
                  }`}
                >
                  {processedSrc ? "02 Preprocessed" : "02 Preprocessed (Unavailable)"}
                </button>
                <button
                  type="button"
                  disabled={!derivedHeatmapSrc}
                  onClick={() => setShowOverlay((v) => !v)}
                  aria-pressed={Boolean(derivedHeatmapSrc && showOverlay)}
                  className={`px-2.5 py-1 rounded border disabled:opacity-45 disabled:cursor-not-allowed ${
                    derivedHeatmapSrc && showOverlay
                      ? "bg-[#1B2A3C] border-[#22D3EE]/60 text-[#22D3EE]"
                      : "bg-[#040812] border-[#1E2E44] text-[#9AA9BA]"
                  }`}
                >
                  {derivedHeatmapSrc ? "03 ELA Heatmap" : "03 ELA Heatmap (Unavailable)"}
                </button>
                <button
                  type="button"
                  disabled={suspiciousRegions.length === 0}
                  onClick={() => setShowBoxes((v) => !v)}
                  aria-pressed={suspiciousRegions.length > 0 && showBoxes}
                  className={`px-2.5 py-1 rounded border disabled:opacity-45 disabled:cursor-not-allowed ${
                    suspiciousRegions.length > 0 && showBoxes
                      ? "bg-[#1B2A3C] border-[#60A5FA]/60 text-[#DBEAFE]"
                      : "bg-[#040812] border-[#1E2E44] text-[#9AA9BA]"
                  }`}
                >
                  {suspiciousRegions.length > 0
                    ? `04 Anomaly ROI (${suspiciousRegions.length})`
                    : "04 Anomaly ROI (None Reported)"}
                </button>
              </div>
              <button
                type="button"
                onClick={() => setExploded3D((v) => !v)}
                aria-pressed={exploded3D}
                className="px-2.5 py-1 rounded border border-[#22D3EE]/45 bg-[#0D2136] text-[#E6FBFF]"
              >
                {exploded3D ? "Collapse Stack" : "Explode Stack"}
              </button>
            </div>
            <div className="rounded-xl border border-[#1E2E44] bg-[#040812]/80 overflow-hidden">
              <ForensicStackScene
                originalSrc={originalSrc}
                processedSrc={processedSrc}
                heatmapSrc={derivedHeatmapSrc}
                suspiciousRegions={suspiciousRegions}
                showOriginal={showOrigLayer}
                showProcessed={Boolean(processedSrc && showProcLayer)}
                showHeatmap={Boolean(derivedHeatmapSrc && showOverlay)}
                showRegions={suspiciousRegions.length > 0 && showBoxes}
                exploded={exploded3D}
              />
            </div>
            <div className="text-[10px] font-mono text-[#9AA9BA] text-center">
              Drag to orbit • Displays actual authenticated evidence blobs only • Unavailable layers are never fabricated.
            </div>
          </div>
        ) : viewMode === "COMPARE" && processedSrc ? (
          <div
            className="grid grid-cols-1 md:grid-cols-2 gap-4 w-full max-w-4xl transition-transform duration-150 origin-center"
            style={{ transform: `scale(${zoom})` }}
          >
            <div className="space-y-2 flex flex-col items-center">
              <div className="text-[10px] font-mono text-[#9AA9BA] uppercase tracking-wider">
                ORIGINAL EVIDENCE (UNCHANGED BYTES)
              </div>
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img
                src={originalSrc}
                alt="Original Uploaded Document"
                className="max-h-[380px] max-w-full object-contain rounded border border-[#243449] shadow-lg block"
              />
            </div>
            <div className="space-y-2 flex flex-col items-center">
              <div className="text-[10px] font-mono text-[#55D6C2] uppercase tracking-wider">
                PROCESSED / ALIGNED PREVIEW (DERIVED)
              </div>
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img
                src={processedSrc}
                alt="Preprocessed and Aligned Document Preview"
                className="max-h-[380px] max-w-full object-contain rounded border border-[#55D6C2]/50 shadow-lg block"
              />
            </div>
          </div>
        ) : (
        <div
          className="relative inline-block transition-transform duration-150 origin-center"
          style={{ transform: `scale(${zoom})` }}
        >
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img
            ref={imgRef}
            src={originalSrc}
            alt="Original Evidence"
            onLoad={handleImageLoad}
            className="max-h-[400px] max-w-full object-contain rounded border border-[#243449] shadow-lg block"
          />

          {derivedHeatmapSrc && showOverlay && (
            // eslint-disable-next-line @next/next/no-img-element
            <img
              src={derivedHeatmapSrc}
              alt="ELA Heatmap Overlay"
              className="absolute inset-0 w-full h-full object-contain pointer-events-none rounded mix-blend-screen"
              style={{ opacity }}
            />
          )}

          {showBoxes &&
            naturalSize &&
            suspiciousRegions.map((region, i) => {
              const leftPct = Math.max(0, Math.min(100, (region.x / naturalSize.w) * 100));
              const topPct = Math.max(0, Math.min(100, (region.y / naturalSize.h) * 100));
              const widthPct = Math.max(1, Math.min(100 - leftPct, (region.w / naturalSize.w) * 100));
              const heightPct = Math.max(1, Math.min(100 - topPct, (region.h / naturalSize.h) * 100));

              return (
                <div
                  key={i}
                  className="absolute border-2 border-[#55D6C2] bg-[#55D6C2]/15 pointer-events-auto cursor-help group"
                  style={{
                    left: `${leftPct}%`,
                    top: `${topPct}%`,
                    width: `${widthPct}%`,
                    height: `${heightPct}%`,
                  }}
                >
                  {region.reason && (
                    <div className="hidden group-hover:block absolute bottom-full mb-1 left-0 bg-[#101C2C] border border-[#344A63] text-white text-[10px] font-mono px-2 py-1 rounded shadow-lg whitespace-nowrap z-30">
                      {region.reason}
                    </div>
                  )}
                </div>
              );
            })}
        </div>
        )}
      </div>

      <div className="bg-[#101C2C] px-4 py-2 border-t border-[#243449] text-[11px] font-mono text-[#9AA9BA] flex items-center justify-between">
        <span>MODE: HIGH-RESOLUTION FORENSIC OVERLAY</span>
        <div className="flex items-center space-x-3">
          <span className="flex items-center space-x-1">
            <span className="w-2.5 h-2.5 rounded-full bg-[#3B82F6] inline-block" />
            <span>Neutral: Uniform baseline</span>
          </span>
          <span className="flex items-center space-x-1">
            <span className="w-2.5 h-2.5 rounded-full bg-[#55D6C2] inline-block" />
            <span>Highlight: Recompression error variance</span>
          </span>
        </div>
      </div>
    </div>
  );
}

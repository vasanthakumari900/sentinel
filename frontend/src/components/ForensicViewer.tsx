"use client";

import React, { useState } from "react";
import { ZoomIn, ZoomOut, RotateCcw, Layers, Eye, ShieldAlert } from "lucide-react";

interface Region {
  x: number;
  y: number;
  w: number;
  h: number;
  reason?: string;
}

interface Props {
  originalSrc: string;
  derivedHeatmapSrc?: string;
  suspiciousRegions?: Region[];
  title?: string;
}

export default function ForensicViewer({
  originalSrc,
  derivedHeatmapSrc,
  suspiciousRegions = [],
  title = "DOCUMENT FORENSIC INSPECTOR"
}: Props) {
  const [zoom, setZoom] = useState(1);
  const [opacity, setOpacity] = useState(0.6);
  const [showOverlay, setShowOverlay] = useState(true);
  const [showBoxes, setShowBoxes] = useState(true);

  const handleZoomIn = () => setZoom((prev) => Math.min(prev + 0.25, 3));
  const handleZoomOut = () => setZoom((prev) => Math.max(prev - 0.25, 0.5));
  const handleReset = () => {
    setZoom(1);
    setOpacity(0.6);
  };

  return (
    <div className="bg-zinc-950 border border-zinc-800 rounded-xl overflow-hidden shadow-2xl flex flex-col">
      {/* Control Bar */}
      <div className="bg-black px-4 py-3 border-b border-zinc-800 flex flex-wrap items-center justify-between gap-3 text-xs font-mono">
        <div className="flex items-center space-x-2 text-white font-semibold">
          <Layers className="w-4 h-4 text-zinc-400" />
          <span>{title}</span>
        </div>

        <div className="flex items-center space-x-3 text-zinc-300">
          {/* Zoom Controls */}
          <div className="flex items-center bg-zinc-900 border border-zinc-800 rounded p-1 space-x-1">
            <button
              onClick={handleZoomOut}
              className="p-1 hover:bg-zinc-800 rounded text-zinc-400 hover:text-white"
              title="Zoom Out"
            >
              <ZoomOut className="w-3.5 h-3.5" />
            </button>
            <span className="px-2 text-[11px] font-mono text-white font-bold">{Math.round(zoom * 100)}%</span>
            <button
              onClick={handleZoomIn}
              className="p-1 hover:bg-zinc-800 rounded text-zinc-400 hover:text-white"
              title="Zoom In"
            >
              <ZoomIn className="w-3.5 h-3.5" />
            </button>
            <button
              onClick={handleReset}
              className="p-1 hover:bg-zinc-800 rounded text-zinc-400 hover:text-white"
              title="Reset Zoom"
            >
              <RotateCcw className="w-3.5 h-3.5" />
            </button>
          </div>

          {/* Overlay Heatmap Toggle & Opacity */}
          {derivedHeatmapSrc && (
            <div className="flex items-center space-x-2 bg-zinc-900 border border-zinc-800 rounded px-2 py-1">
              <button
                onClick={() => setShowOverlay(!showOverlay)}
                className={`flex items-center space-x-1 px-2 py-0.5 rounded text-[11px] font-mono ${
                  showOverlay ? "bg-white text-black font-bold" : "text-zinc-500"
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
                />
              )}
            </div>
          )}

          {/* Bounding Boxes Toggle */}
          {suspiciousRegions.length > 0 && (
            <button
              onClick={() => setShowBoxes(!showBoxes)}
              className={`flex items-center space-x-1 px-2 py-1 rounded border text-[11px] font-mono ${
                showBoxes
                  ? "bg-zinc-800 text-white border-zinc-600"
                  : "bg-zinc-950 text-zinc-500 border-zinc-800"
              }`}
            >
              <ShieldAlert className="w-3.5 h-3.5 text-zinc-300" />
              <span>{suspiciousRegions.length} ANOMALIES</span>
            </button>
          )}
        </div>
      </div>

      {/* Canvas Viewport */}
      <div className="relative w-full h-[460px] bg-black overflow-auto flex items-center justify-center p-4 cyber-grid select-none">
        <div
          className="relative transition-transform duration-150 origin-center max-w-full"
          style={{ transform: `scale(${zoom})` }}
        >
          {/* Base Document Image */}
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img
            src={originalSrc}
            alt="Original Evidence"
            className="max-h-[400px] object-contain rounded border border-zinc-800 shadow-2xl block"
          />

          {/* ELA Heatmap Overlay */}
          {derivedHeatmapSrc && showOverlay && (
            // eslint-disable-next-line @next/next/no-img-element
            <img
              src={derivedHeatmapSrc}
              alt="ELA Heatmap Overlay"
              className="absolute inset-0 w-full h-full object-contain pointer-events-none rounded mix-blend-screen"
              style={{ opacity }}
            />
          )}

          {/* Bounding Boxes */}
          {showBoxes &&
            suspiciousRegions.map((region, i) => (
              <div
                key={i}
                className="absolute border-2 border-white bg-white/10 pointer-events-auto cursor-help group"
                style={{
                  left: `${region.x}px`,
                  top: `${region.y}px`,
                  width: `${region.w}px`,
                  height: `${region.h}px`,
                }}
              >
                {region.reason && (
                  <div className="hidden group-hover:block absolute bottom-full mb-1 left-0 bg-black border border-zinc-700 text-white text-[10px] font-mono px-2 py-1 rounded shadow-lg whitespace-nowrap z-30">
                    {region.reason}
                  </div>
                )}
              </div>
            ))}
        </div>
      </div>

      {/* Footer Legend */}
      <div className="bg-black px-4 py-2 border-t border-zinc-800 text-[11px] font-mono text-zinc-400 flex items-center justify-between">
        <span>MODE: HIGH-RESOLUTION FORENSIC OVERLAY</span>
        <div className="flex items-center space-x-3">
          <span className="flex items-center space-x-1">
            <span className="w-2.5 h-2.5 rounded-full bg-zinc-600 inline-block"></span>
            <span>Neutral: Uniform baseline</span>
          </span>
          <span className="flex items-center space-x-1">
            <span className="w-2.5 h-2.5 rounded-full bg-white inline-block"></span>
            <span>Highlight: Recompression error variance</span>
          </span>
        </div>
      </div>
    </div>
  );
}

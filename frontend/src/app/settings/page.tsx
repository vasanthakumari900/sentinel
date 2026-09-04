"use client";

import React, { useState } from "react";
import AppShell from "@/components/AppShell";
import { Settings, Sliders, Shield, Database, Save, Check } from "lucide-react";

export default function SettingsPage() {
  const [faceThreshold, setFaceThreshold] = useState("0.60");
  const [elaThreshold, setElaThreshold] = useState("18.0");
  const [noiseThreshold, setNoiseThreshold] = useState("22.0");
  const [blockchainRpc, setBlockchainRpc] = useState("http://127.0.0.1:8545");
  const [ocrEngine, setOcrEngine] = useState("EASYOCR_DEEP_NEURAL");
  const [saved, setSaved] = useState(false);

  const handleSave = (e: React.FormEvent) => {
    e.preventDefault();
    setSaved(true);
    setTimeout(() => setSaved(false), 2500);
  };

  return (
    <AppShell>
      <div className="max-w-4xl mx-auto space-y-6">
        {/* Header */}
        <div className="border-b border-zinc-800 pb-4">
          <div className="text-[11px] font-mono text-zinc-400 tracking-widest uppercase">
            SYSTEM CALIBRATION
          </div>
          <h1 className="text-2xl font-black text-white tracking-wide">
            Platform Settings & Thresholds
          </h1>
          <p className="text-xs text-zinc-400 mt-1">
            Configure algorithmic sensitivities, forensic thresholds, and blockchain nodes.
          </p>
        </div>

        {saved && (
          <div className="p-3 rounded-lg bg-zinc-900 border border-zinc-700 text-white text-xs font-mono flex items-center space-x-2">
            <Check className="w-4 h-4 text-white" />
            <span>Configuration parameters successfully committed to memory.</span>
          </div>
        )}

        <form onSubmit={handleSave} className="space-y-6">
          {/* Forensic Model Sensitivities */}
          <div className="p-6 rounded-xl bg-zinc-950 border border-zinc-800 space-y-4 font-mono text-xs">
            <div className="flex items-center space-x-2 text-white font-bold uppercase">
              <Sliders className="w-4 h-4 text-zinc-300" />
              <span>FORENSIC DETECTION THRESHOLDS</span>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              <div>
                <label className="block text-zinc-400 uppercase mb-1">
                  BIOMETRIC FACE SIMILARITY CUTOFF
                </label>
                <input
                  type="text"
                  value={faceThreshold}
                  onChange={(e) => setFaceThreshold(e.target.value)}
                  className="w-full bg-black border border-zinc-800 focus:border-zinc-500 rounded-lg p-2.5 text-white outline-none"
                />
                <span className="text-[10px] text-zinc-500 mt-0.5 block">Default: 0.60 (Cosine distance)</span>
              </div>

              <div>
                <label className="block text-zinc-400 uppercase mb-1">
                  ERROR LEVEL ANALYSIS (ELA) ANOMALY CUTOFF
                </label>
                <input
                  type="text"
                  value={elaThreshold}
                  onChange={(e) => setElaThreshold(e.target.value)}
                  className="w-full bg-black border border-zinc-800 focus:border-zinc-500 rounded-lg p-2.5 text-white outline-none"
                />
                <span className="text-[10px] text-zinc-500 mt-0.5 block">Default: 18.0 variance units</span>
              </div>

              <div>
                <label className="block text-zinc-400 uppercase mb-1">
                  GRID NOISE DISPARITY CUTOFF
                </label>
                <input
                  type="text"
                  value={noiseThreshold}
                  onChange={(e) => setNoiseThreshold(e.target.value)}
                  className="w-full bg-black border border-zinc-800 focus:border-zinc-500 rounded-lg p-2.5 text-white outline-none"
                />
                <span className="text-[10px] text-zinc-500 mt-0.5 block">Default: 22.0 std units</span>
              </div>

              <div>
                <label className="block text-zinc-400 uppercase mb-1">
                  PREFERRED OCR ENGINE
                </label>
                <select
                  value={ocrEngine}
                  onChange={(e) => setOcrEngine(e.target.value)}
                  className="w-full bg-black border border-zinc-800 focus:border-zinc-500 rounded-lg p-2.5 text-white outline-none"
                >
                  <option value="EASYOCR_DEEP_NEURAL">EasyOCR Deep Neural Reader</option>
                  <option value="TESSERACT_OCR">Tesseract OCR Engine</option>
                  <option value="AUTO_SELECT">Auto-Detect & Fallback</option>
                </select>
                <span className="text-[10px] text-zinc-500 mt-0.5 block">Native PDF streams always prioritize direct vector streams</span>
              </div>
            </div>
          </div>

          {/* Blockchain Node Configuration */}
          <div className="p-6 rounded-xl bg-zinc-950 border border-zinc-800 space-y-4 font-mono text-xs">
            <div className="flex items-center space-x-2 text-white font-bold uppercase">
              <Database className="w-4 h-4 text-zinc-300" />
              <span>BLOCKCHAIN INTEGRITY RPC ENDPOINT</span>
            </div>

            <div>
              <label className="block text-zinc-400 uppercase mb-1">
                ETHEREUM / EVM COMPATIBLE RPC URL
              </label>
              <input
                type="text"
                value={blockchainRpc}
                onChange={(e) => setBlockchainRpc(e.target.value)}
                placeholder="http://localhost:8545 or https://sepolia.infura.io/v3/..."
                className="w-full bg-black border border-zinc-800 focus:border-zinc-500 rounded-lg p-2.5 text-white outline-none"
              />
              <span className="text-[10px] text-zinc-500 mt-0.5 block">
                Leave empty or default for local tamper-evident cryptographic ledger mode.
              </span>
            </div>
          </div>

          <div className="flex justify-end">
            <button
              type="submit"
              className="px-6 py-2.5 rounded-lg bg-white hover:bg-zinc-200 text-black font-mono font-bold text-xs tracking-wider uppercase transition flex items-center space-x-2"
            >
              <Save className="w-4 h-4" />
              <span>SAVE CONFIGURATION</span>
            </button>
          </div>
        </form>
      </div>
    </AppShell>
  );
}

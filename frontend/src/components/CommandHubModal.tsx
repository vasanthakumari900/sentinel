"use client";

import React, { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import dynamic from "next/dynamic";
import {
  LayoutDashboard,
  FilePlus2,
  History,
  Fingerprint,
  FlaskConical,
  BarChart3,
  Link2,
  ScrollText,
  Settings,
  X,
  ArrowRight,
  Compass,
} from "lucide-react";
import { useAuth } from "@/lib/auth-context";
import type { CommandStationItem } from "@/components/three/CommandCentreHubScene";

const CommandCentreHubScene = dynamic(
  () => import("@/components/three/CommandCentreHubScene"),
  {
    ssr: false,
    loading: () => (
      <div className="w-full h-[300px] rounded-xl bg-[#040812] border border-[#1B2D45] flex items-center justify-center text-xs font-mono text-[#9AA9BA]">
        Initializing Global 3D Command Hub…
      </div>
    ),
  }
);

interface CommandHubModalProps {
  open: boolean;
  onClose: () => void;
}

export default function CommandHubModal({ open, onClose }: CommandHubModalProps) {
  const { user, isAdmin, isInvestigator } = useAuth();
  const canScreen = isInvestigator || user?.role === "CUSTOMER";
  const [selectedId, setSelectedId] = useState("dashboard");

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  const stations = useMemo<CommandStationItem[]>(
    () => [
      {
        id: "dashboard",
        label: "Command Centre",
        shortLabel: "DASHBOARD",
        href: "/dashboard",
        metric: "Live Hub",
        colorHex: "#22D3EE",
        colorNum: 0x22d3ee,
        description: "Operational overview, real screening metrics, and pending review queue.",
      },
      ...(canScreen
        ? [
            {
              id: "screening",
              label: "Identity Screening",
              shortLabel: "NEW CASE",
              href: "/screening/new",
              metric: "Upload Lab",
              colorHex: "#D6B36A",
              colorNum: 0xd6b36a,
              description: "Upload documents into the 3D Inspection Lab and execute screening.",
            },
          ]
        : []),
      {
        id: "forensics",
        label: "Document Forensics",
        shortLabel: "FORENSICS",
        href: "/forensics",
        metric: "Methodology",
        colorHex: "#60A5FA",
        colorNum: 0x60a5fa,
        description: "Explore ELA, noise, copy-move, and FFT diagnostic layers.",
      },
      {
        id: "verify",
        label: "Integrity Verification",
        shortLabel: "HASH CHECK",
        href: "/verify",
        metric: "SHA-256",
        colorHex: "#55D6C2",
        colorNum: 0x55d6c2,
        description: "Verify exact file bytes against the internal integrity ledger.",
      },
      {
        id: "ledger",
        label: "Security Ledger",
        shortLabel: "LEDGER",
        href: "/ledger",
        metric: "Hash Chain",
        colorHex: "#22C55E",
        colorNum: 0x22c55e,
        description: "Inspect the sequential internal HMAC-SHA256 integrity chain.",
      },
      {
        id: "analytics",
        label: "Analytics",
        shortLabel: "ANALYTICS",
        href: "/analytics",
        metric: "Live Data",
        colorHex: "#FBBF24",
        colorNum: 0xfbbf24,
        description: "Proportional 3D outcome columns and category availability metrics.",
      },
      {
        id: "history",
        label: "Investigation History",
        shortLabel: "HISTORY",
        href: "/history",
        metric: "Archive",
        colorHex: "#94A3B8",
        colorNum: 0x94a3b8,
        description: "Search, filter, and revisit authorized screening dossiers.",
      },
      ...(isAdmin
        ? [
            {
              id: "audit",
              label: "Audit Logs",
              shortLabel: "AUDIT",
              href: "/audit",
              metric: "Admin",
              colorHex: "#F87171",
              colorNum: 0xf87171,
              description: "Verify append-only HMAC audit trail continuity.",
            },
          ]
        : []),
      {
        id: "settings",
        label: "System Settings",
        shortLabel: "SETTINGS",
        href: "/settings",
        metric: "Security",
        colorHex: "#F0D9A3",
        colorNum: 0xf0d9a3,
        description: "Credentials, TOTP MFA, and authorized platform posture.",
      },
    ],
    [canScreen, isAdmin]
  );

  if (!open) return null;

  const active = stations.find((s) => s.id === selectedId) || stations[0];
  const iconFor = (id: string) => {
    switch (id) {
      case "dashboard": return LayoutDashboard;
      case "screening": return FilePlus2;
      case "forensics": return FlaskConical;
      case "verify": return Fingerprint;
      case "ledger": return Link2;
      case "analytics": return BarChart3;
      case "history": return History;
      case "audit": return ScrollText;
      default: return Settings;
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 bg-[#040812]/85 backdrop-blur-md flex items-center justify-center p-4"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Global 3D Command Hub"
        data-testid="global-3d-hub-modal"
        className="w-full max-w-4xl max-h-[92vh] overflow-y-auto rounded-2xl aurelion-glass border-[#22D3EE]/35 p-5 sm:p-6 space-y-4"
      >
        <div className="flex items-center justify-between gap-3">
          <div className="flex items-center gap-2.5 min-w-0">
            <Compass className="w-5 h-5 text-[#22D3EE] shrink-0" aria-hidden="true" />
            <div>
              <h2 className="font-display text-base sm:text-lg font-bold text-[#F5F7FA] tracking-tight">
                Global 3D Intelligence Hub
              </h2>
              <p className="text-[11px] font-mono text-[#9AA9BA]">
                Click a 3D station or select below • Esc to close
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close 3D Hub"
            className="p-2 rounded-lg bg-[#07111F] border border-[#1B2D45] text-[#9AA9BA] hover:text-[#F5F7FA] hover:border-[#22D3EE]/40 transition-colors"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <CommandCentreHubScene
          stations={stations}
          selectedId={active.id}
          onSelect={setSelectedId}
          totalCases={1}
          pendingCases={0}
        />

        <div className="grid grid-cols-1 md:grid-cols-3 gap-4 items-center rounded-xl bg-[#060E1C]/90 border border-[#1B2D45] p-4">
          <div className="md:col-span-2 space-y-1">
            <div className="text-[11px] font-mono text-[#22D3EE] uppercase tracking-widest">
              {active.metric}
            </div>
            <div className="font-display text-base font-bold text-[#F5F7FA]">{active.label}</div>
            <p className="text-xs text-[#9AA9BA] leading-relaxed">{active.description}</p>
          </div>
          <div className="flex md:justify-end">
            <Link
              href={active.href}
              onClick={onClose}
              className="inline-flex items-center gap-2 px-4 py-2.5 rounded-lg bg-[#D6B36A] hover:bg-[#F0D9A3] text-[#040812] text-xs font-semibold transition-colors"
            >
              <span>Open {active.label}</span>
              <ArrowRight className="w-4 h-4" />
            </Link>
          </div>
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 gap-2">
          {stations.map((s) => {
            const Icon = iconFor(s.id);
            const isSel = s.id === active.id;
            return (
              <Link
                key={s.id}
                href={s.href}
                onClick={onClose}
                onMouseEnter={() => setSelectedId(s.id)}
                className={`p-2.5 rounded-lg border text-xs flex items-center gap-2 transition-colors ${
                  isSel
                    ? "bg-[#0C1828] border-[#22D3EE]/55 text-[#F5F7FA]"
                    : "bg-[#07111F]/80 border-[#1B2D45] text-[#9AA9BA] hover:text-[#F5F7FA]"
                }`}
              >
                <Icon className="w-3.5 h-3.5 shrink-0" style={{ color: s.colorHex }} aria-hidden="true" />
                <span className="truncate">{s.label}</span>
              </Link>
            );
          })}
        </div>
      </div>
    </div>
  );
}

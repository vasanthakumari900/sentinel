export type FacilityRoomId =
  | "command"
  | "screening"
  | "forensics"
  | "verify"
  | "ledger"
  | "analytics"
  | "timeline"
  | "settings";

export type HudMode = "docked" | "expanded" | "immersive";
export type ViewMode = "immersive3d" | "classic2d";
export type CameraPreset = "overview" | "closeup" | "reset";

export interface HoverTooltipPayload {
  title: string;
  sub?: string;
  x: number;
  y: number;
}

export interface ForensicRegionPayload {
  id: string;
  x: number;
  y: number;
  w: number;
  h: number;
  reason?: string;
}

export interface RoomMeta {
  id: FacilityRoomId;
  label: string;
  shortLabel: string;
  sector: string;
  href: string;
  accentHex: string;
  accentNum: number;
  subtitle: string;
}

export const FACILITY_ROOMS: Record<FacilityRoomId, RoomMeta> = {
  command: {
    id: "command",
    label: "Central Command Centre",
    shortLabel: "Command",
    sector: "SECTOR 01 • ATRIUM",
    href: "/dashboard",
    accentHex: "#22D3EE",
    accentNum: 0x22d3ee,
    subtitle: "Holographic operations core & 8 live station consoles",
  },
  screening: {
    id: "screening",
    label: "Identity Verification Lab",
    shortLabel: "Screening",
    sector: "SECTOR 02 • INTAKE BAY",
    href: "/screening/new",
    accentHex: "#D6B36A",
    accentNum: 0xd6b36a,
    subtitle: "3D clean-room inspection table & real-time pipeline stages",
  },
  forensics: {
    id: "forensics",
    label: "Document Forensics Lab",
    shortLabel: "Forensics",
    sector: "SECTOR 03 • OPTICS LAB",
    href: "/forensics",
    accentHex: "#60A5FA",
    accentNum: 0x60a5fa,
    subtitle: "Suspended multi-layer optical evidence examination bay",
  },
  verify: {
    id: "verify",
    label: "Cryptographic Security Chamber",
    shortLabel: "Verify",
    sector: "SECTOR 04 • CIPHER VAULT",
    href: "/verify",
    accentHex: "#55D6C2",
    accentNum: 0x55d6c2,
    subtitle: "SHA-256 fingerprint inspection vault (internal ledger)",
  },
  ledger: {
    id: "ledger",
    label: "Cryptographic Ledger Vault",
    shortLabel: "Ledger",
    sector: "SECTOR 05 • CHAIN HALL",
    href: "/ledger",
    accentHex: "#22C55E",
    accentNum: 0x22c55e,
    subtitle: "Sequential HMAC-SHA256 internal integrity monolith rail",
  },
  analytics: {
    id: "analytics",
    label: "Intelligence Analytics Centre",
    shortLabel: "Analytics",
    sector: "SECTOR 06 • OBSERVATORY",
    href: "/analytics",
    accentHex: "#FBBF24",
    accentNum: 0xfbbf24,
    subtitle: "Spatial outcome distribution towers from live backend data",
  },
  timeline: {
    id: "timeline",
    label: "Investigation Operations Room",
    shortLabel: "Timeline",
    sector: "SECTOR 07 • ARCHIVE HALL",
    href: "/history",
    accentHex: "#94A3B8",
    accentNum: 0x94a3b8,
    subtitle: "Curved chronological event gallery (cases & HMAC audit)",
  },
  settings: {
    id: "settings",
    label: "Security Administration Centre",
    shortLabel: "Settings",
    sector: "SECTOR 08 • OPS CORE",
    href: "/settings",
    accentHex: "#F0D9A3",
    accentNum: 0xf0d9a3,
    subtitle: "7-station security posture & policy administration core",
  },
};

export const FACILITY_ROOM_ORDER: FacilityRoomId[] = [
  "command",
  "screening",
  "forensics",
  "verify",
  "ledger",
  "analytics",
  "timeline",
  "settings",
];

export function resolveRoomFromPath(pathname: string | null | undefined): FacilityRoomId | null {
  if (!pathname) return null;
  if (pathname === "/dashboard") return "command";
  if (pathname === "/screening/new") return "screening";
  if (pathname.startsWith("/screening/")) return "forensics";
  if (pathname.startsWith("/forensics")) return "forensics";
  if (pathname.startsWith("/verify")) return "verify";
  if (pathname.startsWith("/ledger")) return "ledger";
  if (pathname.startsWith("/analytics")) return "analytics";
  if (pathname.startsWith("/history") || pathname.startsWith("/audit")) return "timeline";
  if (pathname.startsWith("/settings")) return "settings";
  return null;
}

export interface CommandStationPayload {
  id: string;
  label: string;
  shortLabel: string;
  href: string;
  metric: string;
  sub: string;
  colorHex: string;
  colorNum: number;
}

export interface ForensicsLayerPayload {
  id: string;
  label: string;
  sub: string;
  status: string;
  imageUrl?: string | null;
  regions?: ForensicRegionPayload[];
  naturalWidth?: number | null;
  naturalHeight?: number | null;
  colorHex: string;
  colorNum: number;
}

export interface TrustNodePayload {
  key: string;
  label: string;
  status: string;
  scoreText: string;
}

export interface LedgerBlockPayload {
  id: string;
  seq: number;
  caseId: string;
  hashShort: string;
  status: "VALID" | "LEGACY" | "INVALID" | "UNKNOWN";
}

export interface AnalyticsTowerPayload {
  key: string;
  label: string;
  count: number;
  colorHex: string;
  colorNum: number;
}

export interface TimelineBladePayload {
  id: string;
  label: string;
  subLabel: string;
  meta?: string;
  statusLabel?: string;
  classification?: string;
  tone: "success" | "warning" | "error" | "info" | "neutral";
}

export interface SettingsStationPayload {
  id: string;
  label: string;
  shortLabel: string;
  statusText: string;
  ok: boolean;
}

export interface FacilityRoomData {
  command?: {
    totalCases: number;
    processedCases: number;
    pendingCases: number;
    totalDocuments?: number;
    ledgerCount?: number | null;
    decisions?: {
      pass: number;
      review: number;
      fail: number;
      pendingAdj: number;
    };
    riskBars?: Array<{
      key: string;
      label: string;
      count: number;
      colorHex: string;
      colorNum: number;
    }>;
    recentCases?: Array<{
      caseId: string;
      status: string;
      riskLabel: string;
    }>;
    systemLine?: string;
    apiStatus?: "CONNECTED" | "DEGRADED" | "OFFLINE" | "LOADING";
    stations: CommandStationPayload[];
  };
  screening?: {
    previewUrl?: string | null;
    filename?: string | null;
    fileSizeKB?: number;
    sha256Short?: string | null;
    stageCode: string;
    isProcessing: boolean;
  };
  forensics?: {
    mode: "methodology" | "case";
    caseId?: string | null;
    explodeFactor?: number;
    viewTab?: "layers" | "trust";
    layers?: ForensicsLayerPayload[];
    trustNodes?: TrustNodePayload[];
    trustScoreLabel?: string;
  };
  verify?: {
    status: "IDLE" | "CHECKING" | "EXACT_MATCH" | "NO_MATCH" | "ERROR";
    sha256?: string;
  };
  ledger?: {
    blocks: LedgerBlockPayload[];
    selectedIndex: number;
    auditStatus?: "IDLE" | "VALID" | "LEGACY" | "INVALID";
  };
  analytics?: {
    towers: AnalyticsTowerPayload[];
    lifecycle: Array<{ label: string; count: number; colorNum: number }>;
    timelinePoints?: Array<{ date: string; count: number }>;
    totalCompleted: number;
    meanScoreLabel: string;
  };
  timeline?: {
    variant: "history" | "audit";
    events: TimelineBladePayload[];
    selectedIndex: number;
    chainValid?: boolean | null;
  };
  settings?: {
    mfaEnabled: boolean;
    stations: SettingsStationPayload[];
  };
}

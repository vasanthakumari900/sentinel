/**
 * Pure client-side helpers for API error formatting, safe redirect targets,
 * and UX-only JWT expiration checks (never used for authorization).
 */

export function formatApiErrorDetail(data: unknown, fallback = "Request failed"): string {
  if (!data) return fallback;
  if (typeof data === "string") {
    const trimmed = data.trim();
    return trimmed || fallback;
  }
  if (typeof data !== "object") return fallback;

  const detail = (data as { detail?: unknown }).detail;
  if (typeof detail === "string") {
    const trimmed = detail.trim();
    return trimmed || fallback;
  }
  if (Array.isArray(detail)) {
    const parts = detail
      .map((entry) => {
        if (typeof entry === "string") return entry.trim();
        if (entry && typeof entry === "object") {
          const rec = entry as { loc?: unknown; msg?: unknown };
          const msg = typeof rec.msg === "string" ? rec.msg.trim() : "";
          const loc = Array.isArray(rec.loc)
            ? rec.loc
                .filter((segment) => segment !== "body" && segment !== "query" && segment !== "path")
                .map((segment) => String(segment))
                .join(".")
            : "";
          if (loc && msg) return `${loc}: ${msg}`;
          if (msg) return msg;
        }
        return "";
      })
      .filter(Boolean);
    if (parts.length > 0) return parts.join("; ");
  }
  if (detail && typeof detail === "object") {
    const msg = (detail as { message?: unknown }).message;
    if (typeof msg === "string" && msg.trim()) return msg.trim();
  }
  return fallback;
}

export function sanitizeCallbackUrl(raw: string | null | undefined, defaultPath = "/dashboard"): string {
  if (!raw || typeof raw !== "string") return defaultPath;
  const trimmed = raw.trim();
  if (!trimmed.startsWith("/") || trimmed.startsWith("//") || trimmed.includes("\\")) {
    return defaultPath;
  }
  if (/[\u0000-\u001f\u007f]/.test(trimmed)) return defaultPath;
  if (trimmed === "/login" || trimmed.startsWith("/login?") || trimmed.startsWith("/login/")) {
    return defaultPath;
  }
  return trimmed;
}

export function parseUtcTimestamp(raw: string | null | undefined): Date | null {
  if (!raw || typeof raw !== "string") return null;
  const trimmed = raw.trim();
  if (!trimmed) return null;
  // SQLite/FastAPI can return naive UTC strings without trailing 'Z' or offset.
  const hasZone = /(?:Z|[+-]\d{2}:?\d{2})$/i.test(trimmed);
  const normalized = trimmed.includes("T") ? trimmed : trimmed.replace(" ", "T");
  const candidate = hasZone ? normalized : `${normalized}Z`;
  const dt = new Date(candidate);
  return Number.isNaN(dt.getTime()) ? null : dt;
}

export function formatLocalDateTime(raw: string | null | undefined, fallback = "N/A"): string {
  const dt = parseUtcTimestamp(raw);
  if (!dt) return fallback;
  return dt.toLocaleString(undefined, {
    year: "numeric",
    month: "short",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    timeZoneName: "short",
  });
}

export function isJwtExpiredUxOnly(token: string | null | undefined, nowMs = Date.now()): boolean {
  if (!token || typeof token !== "string") return true;
  const parts = token.split(".");
  if (parts.length !== 3) return false;
  try {
    const base64 = parts[1].replace(/-/g, "+").replace(/_/g, "/");
    const padded = base64 + "=".repeat((4 - (base64.length % 4)) % 4);
    const decoded =
      typeof atob === "function"
        ? atob(padded)
        : Buffer.from(padded, "base64").toString("utf-8");
    const payload = JSON.parse(decoded) as { exp?: unknown };
    if (typeof payload.exp !== "number" || !Number.isFinite(payload.exp)) {
      return false;
    }
    return payload.exp * 1000 <= nowMs;
  } catch {
    return false;
  }
}

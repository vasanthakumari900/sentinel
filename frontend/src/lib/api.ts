const API_BASE = process.env.NEXT_PUBLIC_API_URL || "";

import { authTokenStore } from "./auth-token";
import { formatApiErrorDetail } from "./clientHelpers";

export class ApiError extends Error {
  status: number;
  data: unknown;

  constructor(message: string, status: number, data: unknown) {
    super(message);
    this.status = status;
    this.data = data;
  }
}

export function getErrorMessage(err: unknown, fallback = "Request failed"): string {
  if (err instanceof Error && err.message) return err.message;
  return fallback;
}

function getCsrfToken(): string | null {
  if (typeof document === "undefined") return null;
  const match = document.cookie.match(/(?:^|;\s*)sentinel_csrf=([^;]+)/);
  return match ? decodeURIComponent(match[1]) : null;
}

function buildHeaders(options: RequestInit): Record<string, string> {
  const headers: Record<string, string> = {
    ...((options.headers as Record<string, string>) || {}),
  };

  const token = authTokenStore.get();
  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }

  if (!(options.body instanceof FormData) && !headers["Content-Type"]) {
    headers["Content-Type"] = "application/json";
  }

  const method = (options.method || "GET").toUpperCase();
  if (!["GET", "HEAD", "OPTIONS"].includes(method)) {
    const csrf = getCsrfToken();
    if (csrf) {
      headers["X-CSRF-Token"] = csrf;
    }
    headers["X-Requested-With"] = "XMLHttpRequest";
  }

  return headers;
}

async function tryRefreshSession(): Promise<string | null> {
  try {
    const csrf = getCsrfToken();
    // Cookie-backed /auth/refresh requires the double-submit CSRF cookie; skip calling it
    // when unauthenticated so public pages do not trigger spurious 401s or burn rate-limit quota.
    if (!csrf) {
      return null;
    }
    const res = await fetch(`${API_BASE}/api/v1/auth/refresh`, {
      method: "POST",
      credentials: "include",
      headers: {
        "Content-Type": "application/json",
        "X-Requested-With": "XMLHttpRequest",
        "X-CSRF-Token": csrf,
      },
    });
    if (!res.ok) {
      return null;
    }
    const data = (await res.json()) as { access_token?: string };
    return data.access_token ?? null;
  } catch {
    return null;
  }
}

export interface ApiRequestOptions extends RequestInit {
  /** Opt-in short TTL cache (ms) for safe read-only GET endpoints. Auto-cleared on mutations and session changes. */
  cacheTtlMs?: number;
  /** Bypass cache and force a fresh network GET request. */
  skipCache?: boolean;
}

const MAX_CACHE_ENTRIES = 64;
const responseCache = new Map<string, { data: unknown; expiresAt: number }>();
const inFlightGets = new Map<string, Promise<unknown>>();

export function clearApiCache(): void {
  responseCache.clear();
  inFlightGets.clear();
}

export async function apiRequest<T>(
  endpoint: string,
  options: ApiRequestOptions = {},
  _retried = false
): Promise<T> {
  const { cacheTtlMs = 0, skipCache = false, ...fetchOptions } = options;
  const method = (fetchOptions.method || "GET").toUpperCase();
  const isGet = method === "GET";
  const hasSignal = Boolean(fetchOptions.signal);
  const canUseCache = isGet && !_retried && !skipCache && cacheTtlMs > 0;
  const cacheKey = endpoint;

  if (!isGet) {
    // Invalidate read-only caches whenever state changes.
    responseCache.clear();
  }

  if (canUseCache) {
    const cached = responseCache.get(cacheKey);
    if (cached && cached.expiresAt > Date.now()) {
      return cached.data as T;
    }
    if (cached) {
      responseCache.delete(cacheKey);
    }
  }

  const canDedupe = isGet && !_retried && !hasSignal;
  if (canDedupe) {
    const existing = inFlightGets.get(cacheKey);
    if (existing) {
      return existing as Promise<T>;
    }
  }

  const exec = (async (): Promise<T> => {
    const response = await fetch(`${API_BASE}${endpoint}`, {
      ...fetchOptions,
      credentials: "include",
      headers: buildHeaders(fetchOptions),
    });

    if (
      response.status === 401 &&
      !_retried &&
      !endpoint.includes("/auth/login") &&
      !endpoint.includes("/auth/signup") &&
      !endpoint.includes("/auth/forgot-password") &&
      !endpoint.includes("/auth/reset-password") &&
      !endpoint.includes("/auth/verify-email-otp") &&
      !endpoint.includes("/auth/resend-email-otp") &&
      !endpoint.includes("/auth/verify-mfa") &&
      !endpoint.includes("/auth/cancel-login") &&
      !endpoint.includes("/auth/refresh")
    ) {
      const newToken = await tryRefreshSession();
      if (newToken) {
        authTokenStore.set(newToken);
        return apiRequest<T>(endpoint, options, true);
      }
      authTokenStore.clear();
      clearApiCache();
    }

    if (!response.ok) {
      let errorData: unknown = null;
      try {
        errorData = await response.json();
      } catch {
        errorData = { detail: response.statusText };
      }
      throw new ApiError(
        formatApiErrorDetail(errorData, response.statusText || "Request failed"),
        response.status,
        errorData
      );
    }

    if (response.status === 204) {
      return undefined as T;
    }
    const data = (await response.json()) as T;
    if (isGet && cacheTtlMs > 0) {
      if (responseCache.size >= MAX_CACHE_ENTRIES) {
        const oldestKey = responseCache.keys().next().value;
        if (oldestKey !== undefined) responseCache.delete(oldestKey);
      }
      responseCache.set(cacheKey, { data, expiresAt: Date.now() + cacheTtlMs });
    }
    return data;
  })();

  if (canDedupe) {
    inFlightGets.set(cacheKey, exec);
    exec.finally(() => {
      if (inFlightGets.get(cacheKey) === exec) {
        inFlightGets.delete(cacheKey);
      }
    });
  }

  return exec;
}

function buildProtectedGetHeaders(): Record<string, string> {
  const token = authTokenStore.get();
  return token ? { Authorization: `Bearer ${token}` } : {};
}

export async function fetchProtectedBlobUrl(endpoint: string): Promise<string> {
  let response = await fetch(`${API_BASE}${endpoint}`, {
    method: "GET",
    credentials: "include",
    headers: buildProtectedGetHeaders(),
  });
  if (response.status === 401) {
    const newToken = await tryRefreshSession();
    if (newToken) {
      authTokenStore.set(newToken);
      response = await fetch(`${API_BASE}${endpoint}`, {
        method: "GET",
        credentials: "include",
        headers: buildProtectedGetHeaders(),
      });
    } else {
      authTokenStore.clear();
    }
  }
  if (!response.ok) {
    throw new ApiError("Failed to fetch protected artifact", response.status, null);
  }
  const blob = await response.blob();
  return URL.createObjectURL(blob);
}

export async function downloadProtectedFile(endpoint: string, filename: string): Promise<void> {
  let response = await fetch(`${API_BASE}${endpoint}`, {
    method: "GET",
    credentials: "include",
    headers: buildProtectedGetHeaders(),
  });
  if (response.status === 401) {
    const newToken = await tryRefreshSession();
    if (newToken) {
      authTokenStore.set(newToken);
      response = await fetch(`${API_BASE}${endpoint}`, {
        method: "GET",
        credentials: "include",
        headers: buildProtectedGetHeaders(),
      });
    } else {
      authTokenStore.clear();
    }
  }
  if (!response.ok) {
    let msg = "Download failed";
    try {
      const errData = await response.json();
      msg = formatApiErrorDetail(errData, msg);
    } catch {}
    throw new ApiError(msg, response.status, null);
  }
  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 5000);
}

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "";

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

async function tryRefreshSession(): Promise<boolean> {
  try {
    const csrf = getCsrfToken();
    const res = await fetch(`${API_BASE}/api/v1/auth/refresh`, {
      method: "POST",
      credentials: "include",
      headers: {
        "Content-Type": "application/json",
        "X-Requested-With": "XMLHttpRequest",
        ...(csrf ? { "X-CSRF-Token": csrf } : {}),
      },
    });
    return res.ok;
  } catch {
    return false;
  }
}

export async function apiRequest<T>(
  endpoint: string,
  options: RequestInit = {},
  _retried = false
): Promise<T> {
  const response = await fetch(`${API_BASE}${endpoint}`, {
    ...options,
    credentials: "include",
    headers: buildHeaders(options),
  });

  if (
    response.status === 401 &&
    !_retried &&
    !endpoint.includes("/auth/login") &&
    !endpoint.includes("/auth/refresh")
  ) {
    const refreshed = await tryRefreshSession();
    if (refreshed) {
      return apiRequest<T>(endpoint, options, true);
    }
  }

  if (!response.ok) {
    let errorData: { detail?: string } | null = null;
    try {
      errorData = (await response.json()) as { detail?: string };
    } catch {
      errorData = { detail: response.statusText };
    }
    throw new ApiError(errorData?.detail || "Request failed", response.status, errorData);
  }

  if (response.status === 204) {
    return undefined as T;
  }
  return response.json() as Promise<T>;
}

export async function fetchProtectedBlobUrl(endpoint: string): Promise<string> {
  let response = await fetch(`${API_BASE}${endpoint}`, {
    method: "GET",
    credentials: "include",
  });
  if (response.status === 401 && (await tryRefreshSession())) {
    response = await fetch(`${API_BASE}${endpoint}`, {
      method: "GET",
      credentials: "include",
    });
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
  });
  if (response.status === 401 && (await tryRefreshSession())) {
    response = await fetch(`${API_BASE}${endpoint}`, {
      method: "GET",
      credentials: "include",
    });
  }
  if (!response.ok) {
    let msg = "Download failed";
    try {
      const err = (await response.json()) as { detail?: string };
      msg = err?.detail || msg;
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

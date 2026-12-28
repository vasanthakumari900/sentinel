import { NextResponse } from "next/server";
import type { NextRequest } from "next/server";
import { isJwtExpiredUxOnly } from "./src/lib/clientHelpers";

// Routes that require an authenticated session.
const PROTECTED_PREFIXES = [
  "/dashboard",
  "/screening",
  "/verify",
  "/history",
  "/analytics",
  "/forensics",
  "/settings",
  "/audit",
  "/ledger",
];

// Public routes that an authenticated user should be redirected away from.
const AUTH_ROUTES = ["/login", "/register", "/forgot-password", "/reset-password"];

// Cookie name set by the backend on successful login.
const ACCESS_TOKEN_COOKIE = "sentinel_access_token";

function isProtected(pathname: string): boolean {
  return PROTECTED_PREFIXES.some((prefix) => pathname === prefix || pathname.startsWith(prefix + "/"));
}

function isAuthRoute(pathname: string): boolean {
  return AUTH_ROUTES.some((route) => pathname === route);
}

function generateNonce(): string {
  const bytes = new Uint8Array(16);
  crypto.getRandomValues(bytes);
  let binary = "";
  for (let i = 0; i < bytes.length; i += 1) {
    binary += String.fromCharCode(bytes[i]);
  }
  return btoa(binary);
}

function buildContentSecurityPolicy(nonce: string, upgradeInsecure: boolean): string {
  const isProduction = process.env.NODE_ENV === "production";
  // Production eliminates 'unsafe-inline' and 'unsafe-eval' from script-src via per-request nonces.
  const scriptSrc = isProduction
    ? `script-src 'self' 'nonce-${nonce}' 'strict-dynamic'`
    : "script-src 'self' 'unsafe-inline' 'unsafe-eval'";
  const directives = [
    "default-src 'self'",
    scriptSrc,
    "style-src 'self' 'unsafe-inline'",
    "img-src 'self' data: blob:",
    "font-src 'self' data:",
    "connect-src 'self'",
    "object-src 'none'",
    "worker-src 'self' blob:",
    "manifest-src 'self'",
    "frame-ancestors 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    ...(upgradeInsecure ? ["upgrade-insecure-requests"] : []),
  ];
  return directives.join("; ");
}

export function middleware(request: NextRequest) {
  const { pathname } = request.nextUrl;
  const nonce = generateNonce();
  const forwardedProto = request.headers.get("x-forwarded-proto")?.split(",")[0].trim().toLowerCase();
  const isHttps = forwardedProto === "https" || (!forwardedProto && request.nextUrl.protocol === "https:");
  const csp = buildContentSecurityPolicy(nonce, process.env.NODE_ENV === "production" && isHttps);

  const token = request.cookies.get(ACCESS_TOKEN_COOKIE)?.value;
  // UX-only expiry check to prevent /login <-> /dashboard loops on stale cookies;
  // the backend always performs authoritative JWT signature/revocation verification.
  const hasUsableCookie = Boolean(token && token.trim().length > 0 && !isJwtExpiredUxOnly(token));

  // Redirect users with a non-expired access cookie away from login and landing pages.
  if (hasUsableCookie && (isAuthRoute(pathname) || pathname === "/")) {
    const redirectRes = NextResponse.redirect(new URL("/dashboard", request.url));
    redirectRes.headers.set("Content-Security-Policy", csp);
    return redirectRes;
  }

  // Redirect unauthenticated users to login for protected routes.
  if (!hasUsableCookie && isProtected(pathname)) {
    const loginUrl = new URL("/login", request.url);
    loginUrl.searchParams.set("callbackUrl", pathname);
    const redirectRes = NextResponse.redirect(loginUrl);
    redirectRes.headers.set("Content-Security-Policy", csp);
    return redirectRes;
  }

  const requestHeaders = new Headers(request.headers);
  requestHeaders.set("x-nonce", nonce);
  requestHeaders.set("Content-Security-Policy", csp);

  const response = NextResponse.next({
    request: { headers: requestHeaders },
  });
  response.headers.set("Content-Security-Policy", csp);
  return response;
}

export const config = {
  matcher: [
    "/dashboard",
    "/screening/:path*",
    "/verify",
    "/history",
    "/analytics",
    "/forensics",
    "/settings",
    "/audit",
    "/ledger",
    "/login",
    "/login/verify",
    "/register",
    "/forgot-password",
    "/reset-password",
    "/",
  ],
};

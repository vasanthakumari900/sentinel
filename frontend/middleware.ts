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
const AUTH_ROUTES = ["/login"];

// Cookie name set by the backend on successful login.
const ACCESS_TOKEN_COOKIE = "sentinel_access_token";

function isProtected(pathname: string): boolean {
  return PROTECTED_PREFIXES.some((prefix) => pathname === prefix || pathname.startsWith(prefix + "/"));
}

function isAuthRoute(pathname: string): boolean {
  return AUTH_ROUTES.some((route) => pathname === route);
}

export function middleware(request: NextRequest) {
  const { pathname } = request.nextUrl;
  const token = request.cookies.get(ACCESS_TOKEN_COOKIE)?.value;
  // UX-only expiry check to prevent /login <-> /dashboard loops on stale cookies;
  // the backend always performs authoritative JWT signature/revocation verification.
  const hasUsableCookie = Boolean(token && token.trim().length > 0 && !isJwtExpiredUxOnly(token));

  // Redirect users with a non-expired access cookie away from login and landing pages.
  if (hasUsableCookie && (isAuthRoute(pathname) || pathname === "/")) {
    return NextResponse.redirect(new URL("/dashboard", request.url));
  }

  // Redirect unauthenticated users to login for protected routes.
  if (!hasUsableCookie && isProtected(pathname)) {
    const loginUrl = new URL("/login", request.url);
    loginUrl.searchParams.set("callbackUrl", pathname);
    return NextResponse.redirect(loginUrl);
  }

  return NextResponse.next();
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
    "/",
  ],
};

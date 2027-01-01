"use client";

import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { apiRequest, clearApiCache } from "./api";
import { clearPendingChallenge } from "./auth-challenge";
import { authTokenStore } from "./auth-token";

export interface User {
  id: string;
  name: string;
  email: string;
  role: "ADMINISTRATOR" | "INVESTIGATOR" | "VERIFICATION_OFFICER" | "CUSTOMER";
  mfa_enabled?: boolean;
  must_change_password?: boolean;
  email_verified?: boolean | null;
  account_status?: string | null;
}

interface AuthContextType {
  user: User | null;
  accessToken: string | null;
  isLoading: boolean;
  login: (accessToken: string, user: User) => void;
  logout: () => Promise<void>;
  refreshUser: () => Promise<void>;
  isAdmin: boolean;
  isInvestigator: boolean;
  isOfficer: boolean;
}

const AuthContext = createContext<AuthContextType | undefined>(undefined);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const router = useRouter();
  const refreshUser = useCallback(async () => {
    try {
      const me = await apiRequest<User>("/api/v1/auth/me");
      setUser(me);
    } catch {
      setUser(null);
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    // Clean up any legacy insecure client-stored token keys from earlier versions
    try {
      localStorage.removeItem("sentinel_token");
      localStorage.removeItem("sentinel_user");
    } catch {}
    const hasCsrfCookie =
      typeof document !== "undefined" && /(?:^|;\s*)sentinel_csrf=/.test(document.cookie);
    const onPublicEntry =
      typeof window !== "undefined" &&
      (window.location.pathname === "/login" ||
        window.location.pathname === "/login/verify" ||
        window.location.pathname === "/register" ||
        window.location.pathname === "/forgot-password" ||
        window.location.pathname === "/reset-password" ||
        window.location.pathname === "/");
    if (onPublicEntry && !hasCsrfCookie) {
      Promise.resolve().then(() => {
        if (active) {
          setUser(null);
          setIsLoading(false);
        }
      });
      return () => {
        active = false;
      };
    }
    apiRequest<User>("/api/v1/auth/me")
      .then((me) => {
        if (active) setUser(me);
      })
      .catch(() => {
        if (active) setUser(null);
      })
      .finally(() => {
        if (active) setIsLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  const login = (accessToken: string, authenticatedUser: User) => {
    clearApiCache();
    clearPendingChallenge();
    authTokenStore.set(accessToken);
    setUser(authenticatedUser);
    setIsLoading(false);
  };

  const logout = async () => {
    clearApiCache();
    clearPendingChallenge();
    authTokenStore.clear();
    try {
      await apiRequest("/api/v1/auth/logout", { method: "POST" });
    } catch {}
    setUser(null);
    router.push("/login");
  };

  return (
    <AuthContext.Provider
      value={{
        user,
        accessToken: authTokenStore.get(),
        isLoading,
        login,
        logout,
        refreshUser,
        isAdmin: user?.role === "ADMINISTRATOR",
        isInvestigator: user?.role === "INVESTIGATOR" || user?.role === "ADMINISTRATOR",
        isOfficer: Boolean(user),
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error("useAuth must be used within an AuthProvider");
  }
  return context;
}

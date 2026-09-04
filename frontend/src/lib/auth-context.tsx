"use client";

import React, { createContext, useContext, useState, useEffect } from "react";

export interface User {
  id: string;
  name: string;
  email: string;
  role: "ADMINISTRATOR" | "INVESTIGATOR" | "VERIFICATION_OFFICER";
}

export const DEFAULT_USER: User = {
  id: "fe01cf9c-9409-440c-a9c2-3413da119c3e",
  name: "Chief Security Admin",
  email: "admin@sentinel.gov.in",
  role: "ADMINISTRATOR",
};

export const DEFAULT_TOKEN =
  "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJleHAiOjE3ODg2MTAzMjMsInN1YiI6ImZlMDFjZjljLTk0MDktNDQwYy1hOWMyLTM0MTNkYTExOWMzZSIsInJvbGUiOiJBRE1JTklTVFJBVE9SIiwidHlwZSI6ImFjY2VzcyJ9.3LwFR7VAsnTmtW1yUTmb3DBLqpMzNExSqu3wB_Fsfe4";

interface AuthContextType {
  user: User;
  token: string;
  isLoading: boolean;
  login: (token: string, user: User) => void;
  logout: () => void;
  switchRole: (role: "ADMINISTRATOR" | "INVESTIGATOR" | "VERIFICATION_OFFICER") => void;
  isAdmin: boolean;
  isInvestigator: boolean;
  isOfficer: boolean;
}

const AuthContext = createContext<AuthContextType | undefined>(undefined);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  // Always initialize with default active session so no page ever blocks or spins
  const [user, setUser] = useState<User>(DEFAULT_USER);
  const [token, setToken] = useState<string>(DEFAULT_TOKEN);
  const [isLoading, setIsLoading] = useState(false);

  useEffect(() => {
    try {
      const savedToken = localStorage.getItem("sentinel_token");
      const savedUser = localStorage.getItem("sentinel_user");
      if (savedToken && savedUser) {
        setToken(savedToken);
        setUser(JSON.parse(savedUser));
      } else {
        localStorage.setItem("sentinel_token", DEFAULT_TOKEN);
        localStorage.setItem("sentinel_user", JSON.stringify(DEFAULT_USER));
      }
    } catch (e) {
      console.warn("Storage access notice:", e);
    }
  }, []);

  const login = (newToken: string, newUser: User) => {
    setToken(newToken);
    setUser(newUser);
    try {
      localStorage.setItem("sentinel_token", newToken);
      localStorage.setItem("sentinel_user", JSON.stringify(newUser));
    } catch (e) {}
  };

  const switchRole = (newRole: "ADMINISTRATOR" | "INVESTIGATOR" | "VERIFICATION_OFFICER") => {
    let newName = "Chief Security Admin";
    let newEmail = "admin@sentinel.gov.in";
    if (newRole === "INVESTIGATOR") {
      newName = "Inspector Vikram Rao";
      newEmail = "investigator@sentinel.gov.in";
    } else if (newRole === "VERIFICATION_OFFICER") {
      newName = "Officer Priya Sharma";
      newEmail = "officer@sentinel.gov.in";
    }
    const updated: User = { id: user.id, name: newName, email: newEmail, role: newRole };
    setUser(updated);
    try {
      localStorage.setItem("sentinel_user", JSON.stringify(updated));
    } catch (e) {}
  };

  const logout = () => {
    // Reset to default active session rather than locking the user out
    setUser(DEFAULT_USER);
    setToken(DEFAULT_TOKEN);
    try {
      localStorage.setItem("sentinel_token", DEFAULT_TOKEN);
      localStorage.setItem("sentinel_user", JSON.stringify(DEFAULT_USER));
    } catch (e) {}
  };

  return (
    <AuthContext.Provider
      value={{
        user,
        token,
        isLoading: false,
        login,
        logout,
        switchRole,
        isAdmin: user.role === "ADMINISTRATOR",
        isInvestigator: user.role === "INVESTIGATOR" || user.role === "ADMINISTRATOR",
        isOfficer: true,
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

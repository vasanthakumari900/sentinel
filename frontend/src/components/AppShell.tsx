"use client";

import React, { useEffect } from "react";
import { useRouter } from "next/navigation";
import Sidebar from "@/components/Sidebar";
import { useAuth } from "@/lib/auth-context";
import { KpiGridSkeleton, Skeleton, TableSkeleton } from "@/components/ui/Skeleton";
import { useFacilityWorld } from "@/components/world/FacilityWorldContext";
import { SpatialHUD } from "@/components/world/SpatialHUD";

export default function AppShell({ children }: { children: React.ReactNode }) {
  const { user, isLoading } = useAuth();
  const router = useRouter();
  const { isWorldRoute, menuOpen, setMenuOpen } = useFacilityWorld();

  useEffect(() => {
    if (!isLoading && !user) {
      router.replace("/login");
    }
  }, [isLoading, user, router]);

  if (isLoading || !user) {
    return (
      <div
        className="flex h-screen bg-background text-text-primary p-4 sm:p-6"
        role="status"
        aria-label="Verifying authenticated session"
      >
        <div className="max-w-7xl mx-auto w-full space-y-6">
          <div className="flex items-center justify-between border-b border-border-subtle pb-4">
            <div className="space-y-2">
              <Skeleton className="h-3.5 w-40" />
              <Skeleton className="h-6 w-64" />
            </div>
            <Skeleton className="h-9 w-36" />
          </div>
          <KpiGridSkeleton count={4} />
          <div className="p-6 rounded-xl bg-card border border-border-subtle">
            <TableSkeleton rows={5} cols={4} />
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className={`relative min-h-screen text-text-primary ${isWorldRoute ? "bg-transparent pointer-events-none" : "bg-[#040812]"}`}>
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:top-3 focus:left-3 focus:z-[60] focus:px-4 focus:py-2 focus:rounded-lg focus:bg-[#D6B36A] focus:text-[#040812] focus:text-sm focus:font-semibold focus:shadow-lg pointer-events-auto"
      >
        Skip to main content
      </a>

      <SpatialHUD onOpenMenu={() => setMenuOpen(true)} />

      {/* Accessible conventional navigation drawer available on desktop and mobile */}
      <div className="pointer-events-auto">
        <Sidebar
          mobileOpen={menuOpen}
          onCloseMobile={() => setMenuOpen(false)}
          overlayOnly
        />
      </div>

      <main
        id="main-content"
        tabIndex={-1}
        className="relative z-10 min-h-screen pt-[60px] pb-[64px] outline-none pointer-events-none"
      >
        {children}
      </main>
    </div>
  );
}

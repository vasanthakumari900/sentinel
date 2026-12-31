import React from "react";
import { KpiGridSkeleton, Skeleton, TableSkeleton } from "@/components/ui/Skeleton";

export default function AppLoading() {
  return (
    <div
      className="min-h-screen aurelion-3d-stage-bg text-text-primary p-4 sm:p-6"
      role="status"
      aria-label="Loading workspace"
    >
      <div className="max-w-7xl mx-auto space-y-6">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-border-subtle pb-5">
          <div className="space-y-2">
            <Skeleton className="h-3.5 w-44" />
            <Skeleton className="h-7 w-72" />
          </div>
          <Skeleton className="h-10 w-44" />
        </div>
        <KpiGridSkeleton count={4} />
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
          <div className="p-6 rounded-xl bg-card border border-border-subtle space-y-4">
            <Skeleton className="h-5 w-44" />
            <TableSkeleton rows={4} cols={2} />
          </div>
          <div className="lg:col-span-2 p-6 rounded-xl bg-card border border-border-subtle space-y-4">
            <Skeleton className="h-5 w-48" />
            <TableSkeleton rows={5} cols={4} />
          </div>
        </div>
      </div>
    </div>
  );
}

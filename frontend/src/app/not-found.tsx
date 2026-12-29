import React from "react";
import Link from "next/link";
import { FileQuestion, ArrowLeft } from "lucide-react";

export default function NotFound() {
  return (
    <div className="min-h-screen bg-background text-text-primary flex items-center justify-center p-6">
      <div className="w-full max-w-md rounded-2xl bg-card border border-border-subtle p-7 sm:p-8 text-center space-y-5 shadow-xl">
        <div className="w-12 h-12 rounded-full bg-inset border border-border-subtle flex items-center justify-center mx-auto">
          <FileQuestion className="w-6 h-6 text-accent" aria-hidden="true" />
        </div>
        <div className="space-y-2">
          <div className="font-mono text-xs text-accent tracking-wider">HTTP 404</div>
          <h1 className="text-xl font-semibold text-text-primary">Page not found</h1>
          <p className="text-sm text-text-muted leading-relaxed">
            The requested page does not exist or may have moved. Use the button below to return to the SENTINEL ID console.
          </p>
        </div>
        <div className="flex flex-wrap items-center justify-center gap-3 pt-1">
          <Link
            href="/dashboard"
            className="inline-flex items-center gap-2 px-4 py-2.5 rounded-lg bg-primary hover:bg-primary-hover text-[#0A1422] text-sm font-medium transition-colors"
          >
            <ArrowLeft className="w-4 h-4" />
            <span>Go to Dashboard</span>
          </Link>
          <Link
            href="/"
            className="inline-flex items-center gap-2 px-4 py-2.5 rounded-lg bg-inset hover:bg-surface-hover border border-border-strong text-text-primary text-sm font-medium transition-colors"
          >
            <span>Overview</span>
          </Link>
        </div>
      </div>
    </div>
  );
}

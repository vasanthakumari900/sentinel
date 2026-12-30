import React from "react";
import { clsx } from "clsx";

export function Card({
  className,
  ...props
}: React.HTMLAttributes<HTMLDivElement>) {
  return (
    <div
      className={clsx(
        "rounded-xl bg-[#0D1A2C]/90 border border-[#1E2E44] shadow-[inset_0_1px_0_rgba(224,247,250,0.05),0_12px_32px_-18px_rgba(2,6,16,0.85)] p-5 sm:p-6",
        className
      )}
      {...props}
    />
  );
}

export function CardHeader({
  className,
  ...props
}: React.HTMLAttributes<HTMLDivElement>) {
  return (
    <div
      className={clsx("flex flex-wrap items-start justify-between gap-3 mb-4", className)}
      {...props}
    />
  );
}

export function CardTitle({
  className,
  ...props
}: React.HTMLAttributes<HTMLHeadingElement>) {
  return (
    <h2
      className={clsx("text-sm sm:text-[15px] font-semibold text-text-primary tracking-tight", className)}
      {...props}
    />
  );
}

export function CardDescription({
  className,
  ...props
}: React.HTMLAttributes<HTMLParagraphElement>) {
  return (
    <p
      className={clsx("text-xs sm:text-[13px] text-text-muted leading-relaxed", className)}
      {...props}
    />
  );
}

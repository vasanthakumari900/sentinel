import React from "react";
import { clsx } from "clsx";

export type BadgeVariant = "neutral" | "primary" | "info" | "success" | "warning" | "error";

const BADGE_CLASSES: Record<BadgeVariant, string> = {
  neutral: "bg-inset text-text-secondary border-border-strong",
  primary: "bg-[#2563EB]/20 text-[#BFDBFE] border-[#3B82F6]/45",
  info: "bg-[#06B6D4]/15 text-[#67E8F9] border-[#06B6D4]/40",
  success: "bg-[#10B981]/15 text-[#6EE7B7] border-[#10B981]/40",
  warning: "bg-[#F59E0B]/15 text-[#FCD34D] border-[#F59E0B]/40",
  error: "bg-[#EF4444]/15 text-[#FCA5A5] border-[#EF4444]/40",
};

export interface BadgeProps extends React.HTMLAttributes<HTMLSpanElement> {
  variant?: BadgeVariant;
}

export function Badge({ className, variant = "neutral", ...props }: BadgeProps) {
  return (
    <span
      className={clsx(
        "inline-flex items-center px-2.5 py-0.5 rounded-md border text-xs font-medium whitespace-nowrap",
        BADGE_CLASSES[variant],
        className
      )}
      {...props}
    />
  );
}

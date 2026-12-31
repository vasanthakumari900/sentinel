import React from "react";
import { clsx } from "clsx";

export type BadgeVariant = "neutral" | "primary" | "info" | "success" | "warning" | "error";

const BADGE_CLASSES: Record<BadgeVariant, string> = {
  neutral: "bg-[#07111F] text-[#9AA9BA] border-[#1B2D45]",
  primary: "bg-[#D6B36A]/15 text-[#F0D9A3] border-[#D6B36A]/45",
  info: "bg-[#06B6D4]/15 text-[#22D3EE] border-[#22D3EE]/35",
  success: "bg-[#22C55E]/15 text-[#86EFAC] border-[#22C55E]/40",
  warning: "bg-[#FBBF24]/15 text-[#FDE68A] border-[#FBBF24]/40",
  error: "bg-[#F87171]/15 text-[#FECACA] border-[#F87171]/40",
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

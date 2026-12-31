import React from "react";
import { clsx } from "clsx";
import { AlertCircle, CheckCircle2, Info, AlertTriangle } from "lucide-react";

export type AlertVariant = "info" | "success" | "warning" | "error";

const ALERT_CLASSES: Record<AlertVariant, string> = {
  info: "bg-[#07111F]/90 border-[#22D3EE]/30 text-[#CBD5E1]",
  success: "bg-[#22C55E]/15 border-[#22C55E]/40 text-[#BBF7D0]",
  warning: "bg-[#FBBF24]/15 border-[#FBBF24]/40 text-[#FDE68A]",
  error: "bg-[#F87171]/15 border-[#F87171]/45 text-[#FECACA]",
};

const ALERT_ICON = {
  info: Info,
  success: CheckCircle2,
  warning: AlertTriangle,
  error: AlertCircle,
};

const ICON_COLOR: Record<AlertVariant, string> = {
  info: "text-accent",
  success: "text-status-success",
  warning: "text-status-warning",
  error: "text-status-error-text",
};

export interface AlertProps extends React.HTMLAttributes<HTMLDivElement> {
  variant?: AlertVariant;
  title?: string;
}

export function Alert({
  className,
  variant = "info",
  title,
  children,
  ...props
}: AlertProps) {
  const Icon = ALERT_ICON[variant];
  const role = variant === "error" || variant === "warning" ? "alert" : "status";
  return (
    <div
      role={role}
      className={clsx(
        "p-3.5 rounded-lg border flex items-start gap-2.5 text-xs sm:text-[13px] leading-relaxed",
        ALERT_CLASSES[variant],
        className
      )}
      {...props}
    >
      <Icon className={clsx("w-4 h-4 shrink-0 mt-0.5", ICON_COLOR[variant])} aria-hidden="true" />
      <div className="min-w-0 flex-1 space-y-0.5">
        {title && <div className="font-semibold text-text-primary">{title}</div>}
        <div>{children}</div>
      </div>
    </div>
  );
}

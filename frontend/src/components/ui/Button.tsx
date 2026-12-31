import React from "react";
import { clsx } from "clsx";

export type ButtonVariant = "primary" | "secondary" | "ghost" | "danger";
export type ButtonSize = "sm" | "md" | "lg";

export interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
  size?: ButtonSize;
  loading?: boolean;
}

const VARIANT_CLASSES: Record<ButtonVariant, string> = {
  primary:
    "bg-[#D6B36A] hover:bg-[#F0D9A3] text-[#040812] font-semibold border border-[#F0D9A3]/35 shadow-[0_8px_24px_-10px_rgba(214,179,106,0.55)] disabled:opacity-50",
  secondary:
    "bg-[#0C1828] hover:bg-[#13233A] text-[#F5F7FA] border border-[#1B2D45] hover:border-[#22D3EE]/45 shadow-[inset_0_1px_0_rgba(224,247,250,0.06)] disabled:opacity-50",
  ghost:
    "bg-transparent hover:bg-[#13233A]/80 text-[#9AA9BA] hover:text-[#F5F7FA] border border-transparent disabled:opacity-50",
  danger:
    "bg-[#F87171]/15 hover:bg-[#F87171]/25 text-[#FECACA] border border-[#F87171]/40 disabled:opacity-50",
};

const SIZE_CLASSES: Record<ButtonSize, string> = {
  sm: "px-3 py-1.5 text-xs rounded-lg gap-1.5",
  md: "px-4 py-2 text-xs sm:text-[13px] rounded-lg gap-2",
  lg: "px-5 py-3 text-sm rounded-xl gap-2",
};

export const Button = React.forwardRef<HTMLButtonElement, ButtonProps>(
  ({ className, variant = "primary", size = "md", loading = false, disabled, children, type = "button", ...props }, ref) => {
    return (
      <button
        ref={ref}
        type={type}
        disabled={disabled || loading}
        className={clsx(
          "inline-flex items-center justify-center font-medium transition-colors whitespace-nowrap disabled:cursor-not-allowed",
          VARIANT_CLASSES[variant],
          SIZE_CLASSES[size],
          className
        )}
        {...props}
      >
        {loading && (
          <span
            aria-hidden="true"
            className="w-3.5 h-3.5 border-2 border-current border-t-transparent rounded-full animate-spin shrink-0"
          />
        )}
        {children}
      </button>
    );
  }
);
Button.displayName = "Button";

import React from "react";
import { clsx } from "clsx";

export interface InputProps extends React.InputHTMLAttributes<HTMLInputElement> {
  hasError?: boolean;
}

export const Input = React.forwardRef<HTMLInputElement, InputProps>(
  ({ className, hasError = false, ...props }, ref) => (
    <input
      ref={ref}
      className={clsx(
        "w-full rounded-lg bg-inset border px-3.5 py-2.5 text-sm text-text-primary placeholder:text-text-muted outline-none transition-colors disabled:opacity-60",
        hasError
          ? "border-[#EF4444]/70 focus:border-[#F87171] focus:ring-1 focus:ring-[#EF4444]/30"
          : "border-border-subtle focus:border-[#3B82F6] focus:ring-1 focus:ring-[#3B82F6]/30",
        className
      )}
      {...props}
    />
  )
);
Input.displayName = "Input";

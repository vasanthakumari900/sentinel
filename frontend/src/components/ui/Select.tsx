import React from "react";
import { clsx } from "clsx";

export type SelectProps = React.SelectHTMLAttributes<HTMLSelectElement>;

export const Select = React.forwardRef<HTMLSelectElement, SelectProps>(
  ({ className, children, ...props }, ref) => (
    <select
      ref={ref}
      className={clsx(
        "rounded-lg bg-inset border border-[#1B2D45] focus:border-[#22D3EE]/70 focus:ring-1 focus:ring-[#22D3EE]/30 px-3 py-2 text-xs sm:text-[13px] text-text-secondary outline-none transition-colors disabled:opacity-60",
        className
      )}
      {...props}
    >
      {children}
    </select>
  )
);
Select.displayName = "Select";

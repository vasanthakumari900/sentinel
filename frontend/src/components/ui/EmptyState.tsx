import React from "react";
import { clsx } from "clsx";

export interface EmptyStateProps {
  icon?: React.ReactNode;
  illustrationSrc?: string;
  title: string;
  description: string;
  action?: React.ReactNode;
  className?: string;
}

export function EmptyState({
  icon,
  illustrationSrc,
  title,
  description,
  action,
  className,
}: EmptyStateProps) {
  return (
    <div
      className={clsx(
        "py-12 px-4 flex flex-col items-center justify-center text-center",
        className
      )}
    >
      {illustrationSrc ? (
        /* eslint-disable-next-line @next/next/no-img-element */
        <img
          src={illustrationSrc}
          alt=""
          aria-hidden="true"
          className="w-40 h-32 object-contain mb-3 opacity-95"
        />
      ) : (
        <div className="w-12 h-12 rounded-full bg-[#060E1C] border border-[#22D3EE]/30 flex items-center justify-center text-[#22D3EE] mb-3 shadow-[0_0_24px_-8px_rgba(34,211,238,0.45)]">
          {icon}
        </div>
      )}
      <h3 className="text-sm font-semibold text-text-primary">{title}</h3>
      <p className="text-xs sm:text-[13px] text-text-muted max-w-md mt-1.5 leading-relaxed">
        {description}
      </p>
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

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
        <div className="w-12 h-12 rounded-full bg-inset border border-[#D6B36A]/25 flex items-center justify-center text-[#D6B36A] mb-3">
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

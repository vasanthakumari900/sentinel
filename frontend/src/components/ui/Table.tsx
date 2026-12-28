import React from "react";
import { clsx } from "clsx";

export function TableContainer({
  className,
  ...props
}: React.HTMLAttributes<HTMLDivElement>) {
  return (
    <div className={clsx("w-full overflow-x-auto", className)} {...props} />
  );
}

export function Table({
  className,
  ...props
}: React.TableHTMLAttributes<HTMLTableElement>) {
  return (
    <table
      className={clsx("w-full text-left text-xs sm:text-[13px] border-collapse", className)}
      {...props}
    />
  );
}

export function Th({
  className,
  ...props
}: React.ThHTMLAttributes<HTMLTableCellElement>) {
  return (
    <th
      className={clsx(
        "pb-3 pr-3 text-xs font-semibold text-text-muted whitespace-nowrap border-b border-border-subtle",
        className
      )}
      {...props}
    />
  );
}

export function Td({
  className,
  ...props
}: React.TdHTMLAttributes<HTMLTableCellElement>) {
  return <td className={clsx("py-3 pr-3 align-middle", className)} {...props} />;
}

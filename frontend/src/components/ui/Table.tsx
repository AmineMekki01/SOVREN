import type { HTMLAttributes, ReactNode, ThHTMLAttributes, TdHTMLAttributes } from "react";
import { cn } from "./cn";

export function Table({ children, className }: { children: ReactNode; className?: string }) {
  return <table className={cn("w-full border-collapse text-sm", className)}>{children}</table>;
}

export function THead({ children }: { children: ReactNode }) {
  return (
    <thead>
      <tr className="border-b border-line">{children}</tr>
    </thead>
  );
}

interface THProps extends ThHTMLAttributes<HTMLTableCellElement> {
  align?: "left" | "right";
}

export function TH({ children, align = "left", className, ...props }: THProps) {
  return (
    <th
      className={cn("eyebrow px-3 py-2.5 font-medium", align === "right" ? "text-right" : "text-left", className)}
      {...props}
    >
      {children}
    </th>
  );
}

export function TRow({ children, className, ...props }: HTMLAttributes<HTMLTableRowElement>) {
  return (
    <tr className={cn("border-b border-line last:border-0", className)} {...props}>
      {children}
    </tr>
  );
}

interface TCellProps extends TdHTMLAttributes<HTMLTableCellElement> {
  align?: "left" | "right";
  numeric?: boolean;
}

export function TCell({ children, align = "left", numeric = false, className, ...props }: TCellProps) {
  return (
    <td
      className={cn(
        "px-3 py-2.5 text-sm",
        numeric && "tabular-nums",
        align === "right" ? "text-right" : "text-left",
        className
      )}
      {...props}
    >
      {children}
    </td>
  );
}

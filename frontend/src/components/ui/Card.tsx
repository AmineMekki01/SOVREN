import type { ReactNode } from "react";
import { cn } from "./cn";

interface CardProps {
  title?: string;
  description?: string;
  icon?: ReactNode;
  children: ReactNode;
  className?: string;
  padding?: "sm" | "md" | "lg";
}

const padClasses: Record<NonNullable<CardProps["padding"]>, string> = {
  sm: "p-4",
  md: "p-5",
  lg: "p-6",
};

export default function Card({
  title,
  description,
  icon,
  children,
  className = "",
  padding = "md",
}: CardProps) {
  return (
    <div className={cn("min-w-0 rounded-xl border border-line bg-card shadow-sm transition hover:border-secondary/40", padClasses[padding], className)}>
      {(title || icon) && (
        <div className="mb-4 flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            {icon && <span className="text-tertiary">{icon}</span>}
            {title && <h2 className="text-sm font-semibold text-primary">{title}</h2>}
          </div>
          {description && <p className="text-xs text-tertiary">{description}</p>}
        </div>
      )}
      {children}
    </div>
  );
}

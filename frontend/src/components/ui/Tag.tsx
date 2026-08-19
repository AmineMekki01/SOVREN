import type { ReactNode } from "react";
import { cn } from "./cn";

type TagVariant = "neutral" | "accent" | "success" | "danger" | "warning";

interface TagProps {
  variant?: TagVariant;
  children: ReactNode;
  className?: string;
  dot?: boolean;
}

const variantClasses: Record<TagVariant, string> = {
  neutral: "border-transparent bg-soft text-secondary",
  accent: "border-transparent bg-brand-soft text-brand",
  success: "border-transparent bg-success-soft text-success",
  danger: "border-transparent bg-danger-soft text-danger",
  warning: "border-transparent bg-warning-soft text-warning",
};

const dotClasses: Record<TagVariant, string> = {
  neutral: "bg-tertiary",
  accent: "bg-brand-hover",
  success: "bg-[#10B981]",
  danger: "bg-[#F43F5E]",
  warning: "bg-[#F59E0B]",
};

export default function Tag({ variant = "neutral", children, className, dot = false }: TagProps) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[11px] font-medium leading-none",
        variantClasses[variant],
        className
      )}
    >
      {dot && <span className={`h-1.5 w-1.5 shrink-0 rounded-full ${dotClasses[variant]}`} aria-hidden="true" />}
      {children}
    </span>
  );
}

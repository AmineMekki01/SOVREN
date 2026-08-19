import type { ButtonHTMLAttributes } from "react";
import { cn } from "./cn";

type Variant = "primary" | "secondary" | "ghost" | "danger";
type Size = "sm" | "md";

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: Variant;
  size?: Size;
  /** Square icon-only button (no label). */
  icon?: boolean;
}

const variantClasses: Record<Variant, string> = {
  primary: "border border-ink bg-ink text-white hover:bg-ink/90",
  secondary: "border border-line bg-card text-primary hover:border-brand/40 hover:bg-hover",
  ghost: "border border-transparent bg-transparent text-secondary hover:bg-hover hover:text-primary",
  danger: "border border-danger/40 bg-transparent text-danger hover:bg-danger-soft",
};

const sizeClasses: Record<Size, string> = {
  sm: "h-7 gap-1.5 px-2.5 text-xs",
  md: "h-8 gap-2 px-3.5 text-[12.5px]",
};

const iconSizeClasses: Record<Size, string> = {
  sm: "h-8 w-8 p-0",
  md: "h-9 w-9 p-0",
};

export default function Button({
  variant = "secondary",
  size = "md",
  icon = false,
  className,
  ...props
}: ButtonProps) {
  return (
    <button
      className={cn(
        "focus-ring inline-flex items-center justify-center rounded-lg font-medium transition disabled:cursor-not-allowed disabled:opacity-50",
        variantClasses[variant],
        icon ? iconSizeClasses[size] : sizeClasses[size],
        className
      )}
      {...props}
    />
  );
}

import { forwardRef, type SelectHTMLAttributes } from "react";
import { cn } from "./cn";

const Select = forwardRef<HTMLSelectElement, SelectHTMLAttributes<HTMLSelectElement>>(
  ({ className, children, ...props }, ref) => (
    <select
      ref={ref}
      className={cn(
        "h-8 w-full rounded-lg border border-line bg-hover px-2.5 text-sm text-primary outline-none transition focus:border-brand/60 focus:bg-card focus:ring-2 focus:ring-brand/10",
        className
      )}
      {...props}
    >
      {children}
    </select>
  )
);
Select.displayName = "Select";

export default Select;

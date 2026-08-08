import { forwardRef, type SelectHTMLAttributes } from "react";
import { cn } from "./cn";

const Select = forwardRef<HTMLSelectElement, SelectHTMLAttributes<HTMLSelectElement>>(
  ({ className, children, ...props }, ref) => (
    <select
      ref={ref}
      className={cn(
        "h-9 w-full border border-line bg-card px-2.5 text-sm text-primary outline-none transition focus:border-brand/60",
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

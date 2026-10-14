import { forwardRef, type InputHTMLAttributes } from "react";
import { cn } from "./cn";

const Input = forwardRef<HTMLInputElement, InputHTMLAttributes<HTMLInputElement>>(
  ({ className, ...props }, ref) => (
    <input
      ref={ref}
      className={cn(
        "h-8 min-w-0 w-full rounded-lg border border-line bg-hover px-3 text-sm text-primary outline-none transition placeholder:text-tertiary focus:border-brand/60 focus:bg-card focus:ring-2 focus:ring-brand/10",
        className
      )}
      {...props}
    />
  )
);
Input.displayName = "Input";

export default Input;

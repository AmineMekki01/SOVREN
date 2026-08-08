import { forwardRef, type InputHTMLAttributes } from "react";
import { cn } from "./cn";

const Input = forwardRef<HTMLInputElement, InputHTMLAttributes<HTMLInputElement>>(
  ({ className, ...props }, ref) => (
    <input
      ref={ref}
      className={cn(
        "h-9 w-full border border-line bg-card px-3 text-sm text-primary outline-none transition placeholder:text-tertiary focus:border-brand/60",
        className
      )}
      {...props}
    />
  )
);
Input.displayName = "Input";

export default Input;

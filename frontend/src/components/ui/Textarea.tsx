import { forwardRef, type TextareaHTMLAttributes } from "react";
import { cn } from "./cn";

const Textarea = forwardRef<HTMLTextAreaElement, TextareaHTMLAttributes<HTMLTextAreaElement>>(
  ({ className, ...props }, ref) => (
    <textarea
      ref={ref}
      className={cn(
        "w-full border border-line bg-card px-3 py-2 text-sm text-primary outline-none transition placeholder:text-tertiary focus:border-brand/60",
        className
      )}
      {...props}
    />
  )
);
Textarea.displayName = "Textarea";

export default Textarea;

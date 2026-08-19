import { forwardRef, type TextareaHTMLAttributes } from "react";
import { cn } from "./cn";

const Textarea = forwardRef<HTMLTextAreaElement, TextareaHTMLAttributes<HTMLTextAreaElement>>(
  ({ className, ...props }, ref) => (
    <textarea
      ref={ref}
      className={cn(
        "w-full rounded-lg border border-line bg-hover px-3 py-2 text-sm text-primary outline-none transition placeholder:text-tertiary focus:border-brand/60 focus:bg-card focus:ring-2 focus:ring-brand/10",
        className
      )}
      {...props}
    />
  )
);
Textarea.displayName = "Textarea";

export default Textarea;

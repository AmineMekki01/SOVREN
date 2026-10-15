import { Children, cloneElement, isValidElement, useId, type ReactNode, type ReactElement } from "react";
import { cn } from "./cn";
import Input from "./Input";
import Select from "./Select";
import Textarea from "./Textarea";

interface FieldProps {
  label?: string;
  hint?: string;
  error?: string;
  htmlFor?: string;
  children: ReactNode;
  className?: string;
}

export default function Field({ label, hint, error, htmlFor, children, className }: FieldProps) {
  const generatedId = useId();
  const controls = Children.toArray(children);
  const control = controls.find((child) => isValidElement(child) && ["input", "select", "textarea", Input, Select, Textarea].includes(child.type as typeof Input));
  const id = htmlFor ?? (isValidElement(control) ? (control.props as { id?: string }).id : undefined) ?? generatedId;
  const descriptionId = `${id}-description`;
  return (
    <div className={cn("flex min-w-0 flex-col gap-1.5", className)}>
      {label && (
        <label htmlFor={id} className="eyebrow">
          {label}
        </label>
      )}
      {controls.map((child) => child === control && isValidElement<Record<string, unknown>>(child) ? cloneElement(child as ReactElement<Record<string, unknown>>, {
        id,
        "aria-describedby": [(child.props as Record<string, unknown>)["aria-describedby"], error || hint ? descriptionId : undefined].filter(Boolean).join(" ") || undefined,
        "aria-invalid": error ? true : (child.props as Record<string, unknown>)["aria-invalid"],
      }) : child)}
      {error ? (
        <p id={descriptionId} role="alert" className="text-xs text-danger">{error}</p>
      ) : hint ? (
        <p id={descriptionId} className="text-xs text-tertiary">{hint}</p>
      ) : null}
    </div>
  );
}

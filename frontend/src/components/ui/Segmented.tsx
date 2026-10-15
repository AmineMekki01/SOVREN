import { cn } from "./cn";
import { useEffect, useId, useRef, useState } from "react";
import { ChevronDown, Check } from "lucide-react";
import { useTranslation } from "react-i18next";
import ViewportPopover from "./ViewportPopover";

interface SegmentedOption {
  label: string;
  value: string;
}

interface SegmentedProps {
  options: SegmentedOption[];
  value: string;
  onChange: (value: string) => void;
  className?: string;
  "aria-label"?: string;
  activeStyle?: "ink" | "soft";
}

/** Segmented control on wide viewports; a bounded, keyboard-operable listbox below md. */
export default function Segmented({ options, value, onChange, className, activeStyle = "ink", ...rest }: SegmentedProps) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const anchor = useRef<HTMLButtonElement>(null);
  const listId = useId();
  const label = rest["aria-label"] ?? t("a11y.selection");
  useEffect(() => {
    const resize = () => { if (window.innerWidth >= 768) setOpen(false); };
    window.addEventListener("resize", resize);
    return () => window.removeEventListener("resize", resize);
  }, []);
  return (
    <>
      <div className={cn("hidden items-center rounded-lg border border-line bg-card p-0.5 md:flex", className)} role="group" {...rest}>
        {options.map((opt) => (
          <button
            key={opt.value}
            type="button"
            onClick={() => onChange(opt.value)}
            aria-pressed={opt.value === value}
            className={cn(
              "rounded-md px-3 py-1.5 text-xs font-medium transition",
              opt.value === value
                ? activeStyle === "soft" ? "bg-soft text-primary" : "bg-ink text-white"
                : "text-secondary hover:bg-hover hover:text-primary"
            )}
          >
            {opt.label}
          </button>
        ))}
      </div>
      <div className={cn("relative md:hidden", className)}>
        <button ref={anchor} type="button" aria-label={`${label}: ${options.find((option) => option.value === value)?.label ?? value}`}
          aria-haspopup="listbox" aria-expanded={open} aria-controls={open ? listId : undefined}
          className="flex h-10 items-center gap-2 rounded-lg border border-line bg-card px-3 text-sm text-primary"
          onClick={() => setOpen((current) => !current)}
          onKeyDown={(event) => { if (event.key === "ArrowDown" || event.key === "ArrowUp") { event.preventDefault(); setOpen(true); } }}>
          {options.find((option) => option.value === value)?.label ?? value}<ChevronDown className="h-3.5 w-3.5" />
        </button>
        {open && <ViewportPopover anchorRef={anchor} id={listId} width={160} align="start" role="listbox" aria-label={label} onClose={() => setOpen(false)} className="rounded-xl border border-line bg-popover py-1 shadow-lg">
          {options.map((option) => <button key={option.value} type="button" role="option" aria-selected={option.value === value} tabIndex={option.value === value ? 0 : -1}
            className="flex min-h-11 w-full items-center justify-between px-3 py-2 text-left text-sm text-primary hover:bg-hover focus:bg-hover"
            onClick={() => { onChange(option.value); setOpen(false); anchor.current?.focus(); }}>
            {option.label}{option.value === value && <Check className="h-4 w-4 text-brand" />}
          </button>)}
        </ViewportPopover>}
      </div>
    </>
  );
}

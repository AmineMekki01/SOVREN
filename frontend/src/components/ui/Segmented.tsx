import { cn } from "./cn";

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

/** Segmented control on wide viewports, collapses to a <select> below md. */
export default function Segmented({ options, value, onChange, className, activeStyle = "ink", ...rest }: SegmentedProps) {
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
      <select
        className={cn("h-9 border border-line bg-card px-2 text-sm text-primary outline-none md:hidden", className)}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        {...rest}
      >
        {options.map((opt) => (
          <option key={opt.value} value={opt.value}>
            {opt.label}
          </option>
        ))}
      </select>
    </>
  );
}

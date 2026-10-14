import { cn } from "./cn";

interface StatCardProps {
  label: string;
  value: string | number;
  hint?: string;
  accent?: boolean;
  className?: string;
}

export default function StatCard({ label, value, hint, accent = false, className }: StatCardProps) {
  return (
    <div className={cn("min-w-0 break-words px-4 py-3", className)}>
      <p className="eyebrow">{label}</p>
      <p className={cn("mt-1 text-2xl font-extrabold tracking-tight tabular-nums", accent ? "text-brand" : "text-primary")}>
        {value}
      </p>
      {hint && <p className="mt-0.5 text-[11px] text-tertiary">{hint}</p>}
    </div>
  );
}

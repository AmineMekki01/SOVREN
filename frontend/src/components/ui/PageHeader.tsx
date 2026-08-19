import type { LucideIcon } from "lucide-react";
import type { ReactNode } from "react";
import { cn } from "./cn";

interface PageHeaderProps {
  title: string;
  description?: string;
  icon?: LucideIcon;
  iconColor?: string;
  iconBg?: string;
  /** Uppercase micro-label above the title, e.g. "Agents / Finance agent". */
  eyebrow?: string;
  children?: ReactNode;
}

export default function PageHeader({
  title,
  description,
  icon: Icon,
  iconColor = "text-brand",
  iconBg = "bg-brand/10",
  eyebrow,
  children,
}: PageHeaderProps) {
  return (
    <div className="mb-6 flex items-start justify-between gap-4">
      <div className="flex items-start gap-3.5">
        {Icon && (
          <div className={cn("hidden h-10 w-10 shrink-0 items-center justify-center rounded-lg ring-1 ring-line", iconBg)}>
            <Icon className={cn("h-5 w-5", iconColor)} />
          </div>
        )}
        <div className="min-w-0 pt-0.5">
          {eyebrow && <p className="eyebrow mb-1">{eyebrow}</p>}
          <h1 className="text-[19px] font-semibold tracking-tight text-primary">{title}</h1>
          {description && <p className="mt-1 text-[12.5px] text-tertiary">{description}</p>}
        </div>
      </div>
      {children && <div className="flex shrink-0 items-center gap-2 pt-1">{children}</div>}
    </div>
  );
}

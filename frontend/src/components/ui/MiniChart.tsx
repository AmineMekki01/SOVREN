import { cn } from "./cn";
import { useTranslation } from "react-i18next";
import ChartDataTable from "./ChartDataTable";

interface MiniChartPoint {
  label: string;
  value: number;
}

interface MiniChartProps {
  data: MiniChartPoint[];
  height?: number;
  /** Paint the last bar (e.g. "today, part day") in the brand color. */
  highlightLast?: boolean;
  className?: string;
}

export default function MiniChart({ data, height = 132, highlightLast = false, className }: MiniChartProps) {
  const max = Math.max(...data.map((d) => d.value), 1);
  const { t } = useTranslation();

  return (
    <div><div className={cn("flex items-end gap-[3px] border-b-2 border-line pb-0.5", className)} style={{ height }}>
      {data.map((d, i) => {
        const isLast = highlightLast && i === data.length - 1;
        const pct = Math.max((d.value / max) * 100, 2);
        return (
          <div
            key={`${d.label}-${i}`}
            title={`${d.label}: ${d.value}`}
            tabIndex={0} role="img" aria-label={`${d.label}: ${d.value}`}
            className={cn("flex-1", isLast ? "bg-brand" : "bg-tertiary/60")}
            style={{ height: `${pct}%` }}
          />
        );
      })}
    </div>
      <ChartDataTable columns={[t("a11y.label"), t("a11y.value")]} rows={data.map((point) => [point.label, point.value])} />
    </div>
  );
}

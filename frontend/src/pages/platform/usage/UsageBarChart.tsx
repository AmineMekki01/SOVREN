import type { PlatformUsageTimeseriesPoint } from "./api";
import { useTranslation } from "react-i18next";
import ChartDataTable from "@/components/ui/ChartDataTable";

function formatTokens(n: number): string {
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(2)}M`;
  if (n >= 1_000) return `${(n / 1_000).toFixed(1)}K`;
  return String(n);
}

function formatCost(n: number): string {
  if (n >= 1) return `$${n.toFixed(2)}`;
  if (n >= 0.01) return `$${n.toFixed(4)}`;
  return `$${n.toFixed(6)}`;
}

/** Shared platform usage visual. Both the global dashboard and a tenant
 * workspace use this exact component so their axes, scale and hover values
 * always mean the same thing. */
export default function UsageBarChart({ data, metric }: {
  data: PlatformUsageTimeseriesPoint[];
  metric: "tokens" | "cost";
}) {
  const { t } = useTranslation();
  const values = data.map((d) => (metric === "tokens" ? Number(d.total_tokens) : Number(d.total_cost_usd)));
  const maxVal = values.length > 0 ? Math.max(...values) : 1;
  const gridCount = 5;
  const formatValue = (value: number) => metric === "tokens" ? formatTokens(value) : formatCost(value);
  const formatDate = (value: string) => {
    const date = new Date(value);
    return isNaN(date.getTime()) ? value : date.toLocaleDateString(undefined, { month: "short", day: "numeric" });
  };

  return (
    <div><div className="flex h-52 w-full">
      <div className="flex w-16 shrink-0 flex-col justify-between pr-3 text-right">
        {Array.from({ length: gridCount + 1 }).map((_, index) => {
          const value = maxVal * (1 - index / gridCount);
          return <span key={index} className="text-[10px] leading-none text-tertiary">{formatValue(value)}</span>;
        })}
      </div>
      <div className="flex min-w-0 flex-1 flex-col">
        <div className="relative flex-1">
          {Array.from({ length: gridCount + 1 }).map((_, index) => (
            <div key={index} className="absolute left-0 right-0 border-t border-line/60" style={{ top: `${(index / gridCount) * 100}%` }} />
          ))}
          <div className="absolute inset-0 flex items-end justify-around gap-1 px-2">
            {data.map((point) => {
              const value = metric === "tokens" ? Number(point.total_tokens) : Number(point.total_cost_usd);
              const percent = maxVal > 0 ? (value / maxVal) * 100 : 0;
              const date = formatDate(point.date);
              return (
                <div key={point.date} className="flex h-full min-w-0 flex-1 flex-col items-center justify-end">
                  <div tabIndex={0} role="img" aria-label={`${date}: ${formatValue(value)}`} className="group relative w-full max-w-[24px] rounded-t-sm bg-brand/80 transition-all hover:bg-brand-hover" style={{ height: `${Math.max(percent, 3)}%` }}>
                    <div aria-hidden="true" className="absolute -top-8 left-1/2 z-10 hidden -translate-x-1/2 whitespace-nowrap rounded border border-line bg-hover px-2 py-1 text-xs text-primary group-hover:block group-focus:block">
                      {date}: {formatValue(value)}
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        </div>
        <div className="mt-1 flex justify-around gap-1 border-t border-line/60 px-2 pt-2">
          {data.map((point) => <div key={point.date} className="min-w-0 flex-1 text-center"><span className="block truncate text-[10px] text-tertiary">{formatDate(point.date)}</span></div>)}
        </div>
      </div>
    </div>
    <ChartDataTable columns={[t("a11y.date"), t(metric === "tokens" ? "a11y.tokens" : "a11y.cost")]}
      rows={data.map((point) => [point.date, metric === "tokens" ? Number(point.total_tokens) : Number(point.total_cost_usd)])} />
    </div>
  );
}

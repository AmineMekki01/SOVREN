import { useMemo, useRef, useState, type MouseEvent } from "react";
import { useTranslation } from "react-i18next";
import ChartDataTable from "@/components/ui/ChartDataTable";

export interface ChartSeries {
  key: string;
  label: string;
  points: { x: string; y: number }[];
}

/** Fixed-order categorical palette (dataviz skill's validated 8-hue set,
 * checked against this app's actual light/dark card surfaces). Identity
 * follows slot order, never reassigned on filter -- see index.css. */
const SERIES_COLORS = [
  "var(--series-1)", "var(--series-2)", "var(--series-3)", "var(--series-4)",
  "var(--series-5)", "var(--series-6)", "var(--series-7)", "var(--series-8)",
];

function fmtX(s: string): string {
  const d = new Date(s);
  if (isNaN(d.getTime())) return s;
  return d.toLocaleDateString(undefined, { month: "short", day: "numeric" });
}

function formatValue(v: number, unit: "count" | "percent"): string {
  return unit === "percent" ? `${v}%` : String(Math.round(v * 10) / 10);
}

/** Clean, deduplicated axis ticks (round to 1/2/5x10^n, minimum step 1) --
 * a naive linear divide-then-round produces repeated labels whenever the
 * data's max is small (5 evenly-spaced fractions of "1" all round to 0 or
 * 1). Also used as the chart's scale top, so gridlines and drawn values
 * always agree. */
function niceTicks(maxValue: number, maxTickCount = 5): number[] {
  if (maxValue <= 0) return [0, 1];
  const rawStep = maxValue / maxTickCount;
  const magnitude = Math.max(1, Math.pow(10, Math.floor(Math.log10(rawStep))));
  const residual = rawStep / magnitude;
  const step = residual >= 5 ? 10 * magnitude : residual >= 2 ? 5 * magnitude : residual >= 1 ? 2 * magnitude : magnitude;
  const niceMax = Math.ceil(maxValue / step) * step;
  const ticks: number[] = [];
  for (let v = 0; v <= niceMax + 1e-9; v += step) ticks.push(Math.round(v));
  return ticks;
}

export default function MultiSeriesChart({
  series,
  height = 180,
  unit = "count",
}: {
  series: ChartSeries[];
  height?: number;
  /** "percent" appends % to ticks/labels/tooltip values; "count" (default) leaves them bare. */
  unit?: "count" | "percent";
}) {
  const [hoverIndex, setHoverIndex] = useState<number | null>(null);
  const { t } = useTranslation();
  const plotRef = useRef<HTMLDivElement>(null);

  const allDates = useMemo(
    () => Array.from(new Set(series.flatMap((s) => s.points.map((p) => p.x)))).sort(),
    [series]
  );
  const maxDataValue = useMemo(() => {
    const values = series.flatMap((s) => s.points.map((p) => p.y));
    return values.length > 0 ? Math.max(...values) : 0;
  }, [series]);
  const ticks = useMemo(() => niceTicks(maxDataValue), [maxDataValue]);
  const chartTop = ticks[ticks.length - 1] || 1;
  const width = 600;

  if (allDates.length === 0) {
    return null;
  }

  function xPct(i: number): number {
    return allDates.length > 1 ? (i / (allDates.length - 1)) * 100 : 50;
  }
  function xCoord(i: number): number {
    return (xPct(i) / 100) * width;
  }
  function yPct(value: number): number {
    return 100 - (value / chartTop) * 100;
  }

  function lineFor(points: { x: string; y: number }[]): { path: string; lastIdx: number; lastVal: number } | null {
    const byDate = new Map(points.map((p) => [p.x, p.y]));
    const parts: string[] = [];
    let lastIdx = -1;
    let lastVal = 0;
    allDates.forEach((d, i) => {
      if (!byDate.has(d)) return;
      const val = Number(byDate.get(d));
      parts.push(`${xCoord(i)},${yPct(val)}`);
      lastIdx = i;
      lastVal = val;
    });
    if (parts.length === 0) return null;
    return { path: parts.join(" "), lastIdx, lastVal };
  }

  function handleMove(e: MouseEvent<HTMLDivElement>) {
    const rect = e.currentTarget.getBoundingClientRect();
    if (rect.width === 0) return;
    const frac = (e.clientX - rect.left) / rect.width;
    const idx = Math.round(Math.min(1, Math.max(0, frac)) * (allDates.length - 1));
    setHoverIndex(idx);
  }

  const showLegend = series.length >= 2;
  const showEndLabels = false;
  const showArea = series.length === 1;

  return (
    <div>
      <div className="flex w-full" style={{ height }}>
        <div data-testid="y-axis" className="flex w-9 shrink-0 flex-col justify-between pr-2 text-right">
          {[...ticks].reverse().map((t) => (
            <span key={t} className="text-[10px] leading-none tabular-nums text-tertiary">
              {formatValue(t, unit)}
            </span>
          ))}
        </div>
        <div
          ref={plotRef}
          className="relative min-w-0 flex-1 cursor-crosshair"
          tabIndex={0}
          role="group"
          aria-label={t("a11y.chartKeyboard")}
          onFocus={() => setHoverIndex(0)}
          onBlur={() => setHoverIndex(null)}
          onKeyDown={(event) => {
            if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
            event.preventDefault();
            setHoverIndex((index) => event.key === "Home" ? 0 : event.key === "End" ? allDates.length - 1
              : Math.max(0, Math.min(allDates.length - 1, (index ?? 0) + (event.key === "ArrowRight" ? 1 : -1))));
          }}
          onMouseMove={handleMove}
          onMouseLeave={() => setHoverIndex(null)}
        >
          {ticks.map((t) => (
            <div
              key={t}
              className="absolute left-0 right-0 border-t border-chart-line"
              style={{ top: `${yPct(t)}%` }}
            />
          ))}

          <svg viewBox={`0 0 ${width} 100`} preserveAspectRatio="none" className="absolute inset-0 h-full w-full">
            {showArea &&
              series.map((s, i) => {
                const c = lineFor(s.points);
                if (!c) return null;
                const firstIdx = allDates.findIndex((d) => s.points.some((p) => p.x === d));
                return (
                  <polygon
                    key={`area-${s.key}`}
                    points={`${xCoord(firstIdx)},100 ${c.path} ${xCoord(c.lastIdx)},100`}
                    fill={SERIES_COLORS[i % SERIES_COLORS.length]}
                    fillOpacity={0.1}
                    stroke="none"
                  />
                );
              })}
            {series.map((s, i) => {
              const c = lineFor(s.points);
              if (!c) return null;
              return (
                <polyline
                  key={s.key}
                  points={c.path}
                  fill="none"
                  stroke={SERIES_COLORS[i % SERIES_COLORS.length]}
                  strokeWidth={2}
                  vectorEffect="non-scaling-stroke"
                />
              );
            })}
          </svg>

          {/* End-of-line marker + (sparingly) a direct label -- rendered as
              HTML, not SVG, so the dot stays circular under the SVG's
              non-uniform viewBox stretch. */}
          {series.map((s, i) => {
            const c = lineFor(s.points);
            if (!c) return null;
            return (
              <div
                key={`end-${s.key}`}
                className="pointer-events-none absolute hidden -translate-y-1/2 items-center gap-1.5"
                style={{ left: `${xPct(c.lastIdx)}%`, top: `${yPct(c.lastVal)}%` }}
              >
                <span
                  className="h-2.5 w-2.5 shrink-0 rounded-full ring-2 ring-card"
                  style={{ backgroundColor: SERIES_COLORS[i % SERIES_COLORS.length] }}
                />
                {showEndLabels && (
                  <span className="whitespace-nowrap text-[10px] font-medium tabular-nums text-secondary">
                    {formatValue(c.lastVal, unit)}
                  </span>
                )}
              </div>
            );
          })}

          {hoverIndex !== null && (
            <>
              <div
                className="pointer-events-none absolute top-0 bottom-0 border-l border-secondary/50"
                style={{ left: `${xPct(hoverIndex)}%` }}
              />
              <div
                data-testid="chart-tooltip"
                role="status"
                aria-live="polite"
                className="pointer-events-none absolute top-0 z-10 min-w-[9rem] border border-line bg-popover px-2.5 py-2 text-xs shadow-lg"
                style={{
                  left: `${xPct(hoverIndex)}%`,
                  transform: xPct(hoverIndex) > 60 ? "translateX(-100%)" : undefined,
                }}
              >
                <div className="mb-1.5 font-medium text-primary">{fmtX(allDates[hoverIndex])}</div>
                <div className="space-y-1">
                  {series.map((s, i) => {
                    const val = s.points.find((p) => p.x === allDates[hoverIndex])?.y;
                    if (val === undefined) return null;
                    return (
                      <div key={s.key} className="flex items-center justify-between gap-3">
                        <span className="flex items-center gap-1.5 text-secondary">
                          <span
                            className="h-2 w-2 shrink-0 rounded-full"
                            style={{ backgroundColor: SERIES_COLORS[i % SERIES_COLORS.length] }}
                          />
                          {s.label}
                        </span>
                        <span className="font-semibold tabular-nums text-primary">{formatValue(val, unit)}</span>
                      </div>
                    );
                  })}
                </div>
              </div>
            </>
          )}
        </div>
      </div>
      <div className="mt-1 flex justify-between border-t border-chart-line px-2 pl-9 pt-2">
        <span className="text-[10px] text-tertiary">{fmtX(allDates[0])}</span>
        {allDates.length > 1 && (
          <span className="text-[10px] text-tertiary">{fmtX(allDates[allDates.length - 1])}</span>
        )}
      </div>
      {showLegend && (
        <div className="mt-3 flex flex-wrap gap-3 pl-9">
          {series.map((s, i) => (
            <div key={s.key} className="flex items-center gap-1.5 text-[11.5px] text-secondary">
              <span className="h-2 w-2 rounded-full" style={{ backgroundColor: SERIES_COLORS[i % SERIES_COLORS.length] }} />
              {s.label}
            </div>
          ))}
        </div>
      )}
      <ChartDataTable columns={[t("a11y.date"), ...series.map((s) => s.label)]}
        rows={allDates.map((date) => [date, ...series.map((s) => s.points.find((point) => point.x === date)?.y)])} />
    </div>
  );
}

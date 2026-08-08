import { useEffect, useState, useCallback } from "react";
import { useTranslation } from "react-i18next";
import { BarChart3, Cpu, RefreshCw, AlertTriangle, ChevronLeft, ChevronRight } from "lucide-react";
import { api, type UsageSummary, type UsageTimeseriesPoint, type RecentUsageItem } from "@/lib/api";
import AdminPageHeader from "@/pages/admin/shared/AdminPageHeader";
import Button from "@/components/ui/Button";
import Card from "@/components/ui/Card";
import Select from "@/components/ui/Select";
import Segmented from "@/components/ui/Segmented";
import { Table, THead, TH, TRow, TCell } from "@/components/ui/Table";

type BreakdownTab = "agent" | "user" | "model";

const RECENT_PAGE_SIZE = 15;

function formatDate(s: string): string {
  const d = new Date(s);
  if (isNaN(d.getTime())) return s;
  return d.toLocaleString(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
}

function MiniBarChart({ data }: { data: UsageTimeseriesPoint[] }) {
  const values = data.map((d) => Number(d.request_count));
  const maxVal = values.length > 0 ? Math.max(...values) : 1;
  const gridCount = 5;

  function fmtDate(s: string): string {
    const d = new Date(s);
    if (isNaN(d.getTime())) return s;
    return d.toLocaleDateString(undefined, { month: "short", day: "numeric" });
  }

  return (
    <div className="flex h-52 w-full">
      {/* Y-axis labels */}
      <div className="flex w-16 shrink-0 flex-col justify-between pr-3 text-right">
        {Array.from({ length: gridCount + 1 }).map((_, i) => {
          const val = maxVal * (1 - i / gridCount);
          return (
            <span key={i} className="text-[10px] leading-none text-tertiary">
              {Math.round(val)}
            </span>
          );
        })}
      </div>

      {/* Chart area */}
      <div className="flex min-w-0 flex-1 flex-col">
        {/* Grid + bars */}
        <div className="relative flex-1">
          {/* Horizontal gridlines */}
          {Array.from({ length: gridCount + 1 }).map((_, i) => (
            <div
              key={i}
              className="absolute left-0 right-0 border-t border-line"
              style={{ top: `${(i / gridCount) * 100}%` }}
            />
          ))}

          {/* Bars */}
          <div className="absolute inset-0 flex items-end justify-around gap-1 px-2">
            {data.map((d, i) => {
              const val = Number(d.request_count);
              const pct = maxVal > 0 ? (val / maxVal) * 100 : 0;
              const dateLabel = fmtDate(d.date);
              return (
                <div key={i} className="flex h-full min-w-0 flex-1 flex-col items-center justify-end">
                  <div
                    className="group relative w-full max-w-[24px] bg-brand transition-all hover:bg-brand-hover"
                    style={{ height: `${Math.max(pct, 3)}%` }}
                  >
                    <div className="absolute -top-8 left-1/2 z-10 hidden -translate-x-1/2 whitespace-nowrap border border-line bg-popover px-2 py-1 text-xs text-primary group-hover:block">
                      {dateLabel}: {val}
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        </div>

        {/* X-axis labels */}
        <div className="mt-1 flex justify-around gap-1 border-t border-line px-2 pt-2">
          {data.map((d, i) => (
            <div key={i} className="min-w-0 flex-1 text-center">
              <span className="block truncate text-[10px] text-tertiary">{fmtDate(d.date)}</span>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

function BreakdownTable({ tab, summary }: { tab: BreakdownTab; summary: UsageSummary }) {
  const { t } = useTranslation("admin");
  const rows =
    tab === "agent"
      ? summary.by_agent.map((r) => ({ id: r.agent_slug, label: r.agent_slug, requests: r.requests }))
      : tab === "user"
      ? summary.by_user.map((r) => ({ id: r.user_id, label: r.user_email || r.user_id.slice(0, 8), requests: r.requests }))
      : summary.by_model.map((r) => ({ id: r.model, label: r.model, requests: r.requests }));

  if (rows.length === 0) {
    return <p className="py-8 text-center text-sm text-tertiary">{t("usage.noDataForPeriod")}</p>;
  }

  return (
    <div className="overflow-x-auto">
      <Table>
        <THead>
          <TH>{tab === "agent" ? t("usage.colAgent") : tab === "user" ? t("usage.colUser") : t("usage.colModel")}</TH>
          <TH align="right">{t("usage.colRequests")}</TH>
        </THead>
        <tbody>
          {rows.map((r) => (
            <TRow key={r.id} className="hover:bg-hover">
              <TCell className="font-medium text-primary">{r.label}</TCell>
              <TCell align="right" numeric className="text-secondary">
                {r.requests}
              </TCell>
            </TRow>
          ))}
        </tbody>
      </Table>
    </div>
  );
}

export default function AdminUsage() {
  const { t } = useTranslation("admin");
  const [summary, setSummary] = useState<UsageSummary | null>(null);
  const [timeseries, setTimeseries] = useState<UsageTimeseriesPoint[]>([]);
  const [recent, setRecent] = useState<RecentUsageItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [breakdownTab, setBreakdownTab] = useState<BreakdownTab>("agent");
  const [chartDays, setChartDays] = useState(30);
  const [recentPage, setRecentPage] = useState(0);

  const fetchAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [s, ts, r] = await Promise.all([
        api.getUsageSummary(),
        api.getUsageTimeseries({ days: chartDays }),
        api.getRecentUsage({ limit: RECENT_PAGE_SIZE, offset: recentPage * RECENT_PAGE_SIZE }),
      ]);
      setSummary(s);
      setTimeseries(ts);
      setRecent(r);
    } catch (e: any) {
      setError(e.message || t("usage.loadFailed"));
    } finally {
      setLoading(false);
    }
  }, [chartDays, recentPage]);

  useEffect(() => {
    fetchAll();
  }, [fetchAll]);

  if (loading && !summary) {
    return (
      <div className="flex items-center justify-center py-20">
        <RefreshCw className="h-5 w-5 animate-spin text-tertiary" />
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <AdminPageHeader
        title={t("usage.title")}
        description={t("usage.description")}
      >
        <Button variant="secondary" onClick={fetchAll}>
          <RefreshCw className="h-3.5 w-3.5" />
          {t("usage.refresh")}
        </Button>
      </AdminPageHeader>

      {error && (
        <div className="flex items-center gap-2 border border-danger/30 bg-danger-soft px-4 py-3 text-sm text-danger">
          <AlertTriangle className="h-4 w-4 shrink-0" />
          {error}
        </div>
      )}

      {/* Summary cards */}
      {summary && (
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <Card padding="sm">
            <div className="mb-2 flex items-center gap-2 text-tertiary">
              <Cpu className="h-4 w-4" />
              <span className="eyebrow">{t("usage.requests")}</span>
            </div>
            <p className="text-2xl font-extrabold tabular-nums tracking-tight text-primary">{summary.total_requests}</p>
            <p className="mt-1 text-xs text-tertiary">{t("usage.llmCalls")}</p>
          </Card>
          <Card padding="sm">
            <div className="mb-2 flex items-center gap-2 text-tertiary">
              <BarChart3 className="h-4 w-4" />
              <span className="eyebrow">{t("usage.activeAgents")}</span>
            </div>
            <p className="text-2xl font-extrabold tabular-nums tracking-tight text-primary">{summary.by_agent.length}</p>
            <p className="mt-1 text-xs text-tertiary">{t("usage.usersCount", { count: summary.by_user.length })}</p>
          </Card>
        </div>
      )}

      {/* Chart */}
      <Card padding="sm">
        <div className="mb-4 flex items-center justify-between">
          <h3 className="text-sm font-semibold text-primary">{t("usage.dailyUsage")}</h3>
          <Select value={chartDays} onChange={(e) => setChartDays(Number(e.target.value))} className="h-8 w-auto text-xs">
            <option value={7}>{t("usage.days7")}</option>
            <option value={14}>{t("usage.days14")}</option>
            <option value={30}>{t("usage.days30")}</option>
            <option value={90}>{t("usage.days90")}</option>
          </Select>
        </div>
        {timeseries.length > 0 ? (
          <MiniBarChart data={timeseries} />
        ) : (
          <p className="py-10 text-center text-sm text-tertiary">{t("usage.noUsageDataForPeriod")}</p>
        )}
      </Card>

      {/* Breakdown tabs */}
      {summary && (
        <Card padding="sm">
          <div className="mb-4">
            <Segmented
              options={[
                { value: "agent", label: t("usage.byAgent") },
                { value: "user", label: t("usage.byUser") },
                { value: "model", label: t("usage.byModel") },
              ]}
              value={breakdownTab}
              onChange={(v) => setBreakdownTab(v as BreakdownTab)}
            />
          </div>
          <BreakdownTable tab={breakdownTab} summary={summary} />
        </Card>
      )}

      {/* Recent requests */}
      <Card padding="sm">
        <h3 className="mb-4 text-sm font-semibold text-primary">{t("usage.recentRequests")}</h3>
        {recent.length === 0 ? (
          <p className="py-4 text-center text-sm text-tertiary">{t("usage.noRecentUsage")}</p>
        ) : (
          <div className="overflow-x-auto">
            <Table>
              <THead>
                <TH>{t("usage.colTime")}</TH>
                <TH>{t("usage.colUser")}</TH>
                <TH>{t("usage.colAgent")}</TH>
                <TH>{t("usage.colModel")}</TH>
              </THead>
              <tbody>
                {recent.map((r) => (
                  <TRow key={r.id} className="hover:bg-hover">
                    <TCell className="text-xs text-secondary">{formatDate(r.created_at)}</TCell>
                    <TCell className="text-xs text-secondary">{r.user_email || "—"}</TCell>
                    <TCell className="text-secondary">{r.agent_slug}</TCell>
                    <TCell className="font-mono text-xs text-secondary">{r.model}</TCell>
                  </TRow>
                ))}
              </tbody>
            </Table>
          </div>
        )}
        {(recentPage > 0 || recent.length === RECENT_PAGE_SIZE) && (
          <div className="mt-2 flex items-center justify-between border-t border-line pt-4">
            <span className="text-xs text-tertiary">{t("usage.pageLabel", { page: recentPage + 1 })}</span>
            <div className="flex items-center gap-2">
              <Button variant="secondary" size="sm" onClick={() => setRecentPage((p) => Math.max(0, p - 1))} disabled={recentPage === 0}>
                <ChevronLeft className="h-3.5 w-3.5" />
                {t("usage.prevPage")}
              </Button>
              <Button variant="secondary" size="sm" onClick={() => setRecentPage((p) => p + 1)} disabled={recent.length < RECENT_PAGE_SIZE}>
                {t("usage.nextPage")}
                <ChevronRight className="h-3.5 w-3.5" />
              </Button>
            </div>
          </div>
        )}
      </Card>
    </div>
  );
}

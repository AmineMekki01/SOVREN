import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { BarChart3, Coins, Cpu, Building2, RefreshCw, AlertTriangle, X } from "lucide-react";
import { api, type PlatformUsageSummary, type PlatformUsageTimeseriesPoint } from "@/lib/api";
import AdminPageHeader from "@/pages/admin/shared/AdminPageHeader";
import UsageBarChart from "./UsageBarChart";
import { Table } from "@/components/ui/Table";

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

function formatEur(n: number): string {
  return `€${n.toFixed(2)}`;
}

/** UTC midnight, `days` ago -- matches the backend's timeseries bucketing
 * (`usage.py`'s `datetime.now(UTC).replace(hour=0,...) - timedelta(days=days)`)
 * exactly, so the summary tiles and the chart always describe the same window. */
function periodStartISO(days: number): string {
  const d = new Date();
  d.setUTCHours(0, 0, 0, 0);
  d.setUTCDate(d.getUTCDate() - days);
  return d.toISOString();
}

function SummaryCard({ icon: Icon, label, value, sub }: { icon: typeof BarChart3; label: string; value: string; sub?: string }) {
  return (
    <div className="rounded-xl border border-line/60 bg-card p-5">
      <div className="flex items-center gap-2 text-tertiary mb-2">
        <Icon className="h-4 w-4" />
        <span className="text-xs font-medium uppercase tracking-wider">{label}</span>
      </div>
      <p className="text-2xl font-semibold text-primary">{value}</p>
      {sub && <p className="text-xs text-tertiary mt-1">{sub}</p>}
    </div>
  );
}

export default function PlatformUsage() {
  const { t } = useTranslation("platform");
  const [summary, setSummary] = useState<PlatformUsageSummary | null>(null);
  const [timeseries, setTimeseries] = useState<PlatformUsageTimeseriesPoint[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [chartMetric, setChartMetric] = useState<"tokens" | "cost">("tokens");
  const [chartDays, setChartDays] = useState(30);
  const [tenantFilter, setTenantFilter] = useState<{ id: string; name: string } | null>(null);

  const fetchAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const tenantParam = tenantFilter ? { tenant_id: tenantFilter.id } : {};
      const [s, ts] = await Promise.all([
        api.getPlatformUsageSummary({ start_date: periodStartISO(chartDays), ...tenantParam }),
        api.getPlatformUsageTimeseries({ days: chartDays, ...tenantParam }),
      ]);
      setSummary(s);
      setTimeseries(ts);
    } catch (e: any) {
      setError(e.message || t("usage.loadFailed"));
    } finally {
      setLoading(false);
    }
  }, [chartDays, tenantFilter, t]);

  const periodLabel = t(
    chartDays === 7 ? "usage.days7" : chartDays === 14 ? "usage.days14" : chartDays === 90 ? "usage.days90" : "usage.days30"
  );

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
        <select
          value={chartDays}
          onChange={(e) => setChartDays(Number(e.target.value))}
          className="rounded-lg border border-line bg-card px-2 py-1.5 text-xs text-secondary"
        >
          <option value={7}>{t("usage.days7")}</option>
          <option value={14}>{t("usage.days14")}</option>
          <option value={30}>{t("usage.days30")}</option>
          <option value={90}>{t("usage.days90")}</option>
        </select>
        <button
          onClick={fetchAll}
          className="flex items-center gap-2 rounded-lg border border-line px-3 py-1.5 text-sm text-secondary hover:bg-hover/70 transition"
        >
          <RefreshCw className="h-3.5 w-3.5" />
          {t("usage.refresh")}
        </button>
      </AdminPageHeader>

      <p className="-mt-4 text-xs text-tertiary">{t("usage.periodScopeNote", { period: periodLabel })}</p>

      {tenantFilter && (
        <div className="flex items-center gap-2 rounded-lg border border-brand-border bg-brand-soft px-4 py-2 text-sm text-brand">
          {t("usage.filteredToTenant", { name: tenantFilter.name })}
          <button
            onClick={() => setTenantFilter(null)}
            className="ml-auto flex items-center gap-1 rounded-md px-2 py-0.5 text-xs hover:bg-brand/10 transition"
          >
            <X className="h-3.5 w-3.5" />
            {t("usage.clearFilter")}
          </button>
        </div>
      )}

      {error && (
        <div className="flex items-center gap-2 rounded-lg border border-danger/30 bg-danger-soft px-4 py-3 text-sm text-danger">
          <AlertTriangle className="h-4 w-4 shrink-0" />
          {error}
        </div>
      )}

      {summary && (
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
          <SummaryCard
            icon={BarChart3}
            label={t("usage.totalTokens")}
            value={formatTokens(summary.total_tokens)}
            sub={t("usage.inOut", { in: formatTokens(summary.input_tokens), out: formatTokens(summary.output_tokens) })}
          />
          <SummaryCard
            icon={Coins}
            label={t("usage.realCostCard")}
            value={formatCost(summary.total_cost_usd)}
            sub={t("usage.creditsEquivalentSub", { count: summary.credits_used, amount: formatEur(summary.credits_value_eur) })}
          />
          <SummaryCard icon={Cpu} label={t("usage.requests")} value={String(summary.total_requests)} sub={t("usage.llmCalls")} />
          <SummaryCard icon={Building2} label={t("usage.tenantsWithUsage")} value={String(summary.by_tenant.length)} sub={periodLabel} />
        </div>
      )}
      {summary?.cache_usage && <section aria-label={t("usage.cacheTitle")} className="rounded-xl border border-line/60 bg-card p-5">
        <h3 className="text-sm font-semibold text-primary">{t("usage.cacheTitle")}</h3>
        <div className="mt-3 flex flex-wrap items-baseline gap-x-6 gap-y-2">
          <p className="text-2xl font-semibold tabular-nums text-primary">
            {summary.cache_usage.hit_rate_pct == null ? t("usage.cacheUnknown") : `${summary.cache_usage.hit_rate_pct.toLocaleString()}%`}
          </p>
          <p className="text-sm text-secondary">{t("usage.cacheTokens", {
            read: formatTokens(summary.cache_usage.cache_read_tokens),
            write: formatTokens(summary.cache_usage.cache_write_tokens),
          })}</p>
        </div>
        <p className="mt-2 text-xs text-tertiary">{t("usage.cacheCoverage", {
          reported: summary.cache_usage.reported_calls, unknown: summary.cache_usage.unreported_calls,
        })}</p>
        <p className="mt-1 text-xs text-tertiary">{t("usage.cacheHint")}</p>
      </section>}
      {summary && summary.unpriced_records > 0 && (
        <div role="alert" className="flex items-center gap-2 rounded-lg border border-warning/30 bg-warning-soft px-4 py-3 text-sm text-warning">
          <AlertTriangle className="h-4 w-4 shrink-0" />
          {t("usage.unpricedCostsWarning", { count: summary.unpriced_records })}
        </div>
      )}

      <div className="rounded-xl border border-line/60 bg-card p-5">
        <div className="flex items-center justify-between mb-4">
          <h3 className="text-sm font-semibold text-primary">{t("usage.dailyUsage")}</h3>
          <div className="flex items-center gap-2">
            <div className="flex rounded-lg border border-line overflow-hidden">
              <button
                onClick={() => setChartMetric("tokens")}
                className={`px-3 py-1 text-xs transition ${chartMetric === "tokens" ? "bg-action text-white" : "bg-hover text-secondary hover:text-primary"}`}
              >
                {t("usage.tokensToggle")}
              </button>
              <button
                onClick={() => setChartMetric("cost")}
                className={`px-3 py-1 text-xs transition ${chartMetric === "cost" ? "bg-action text-white" : "bg-hover text-secondary hover:text-primary"}`}
              >
                {t("usage.costToggle")}
              </button>
            </div>
          </div>
        </div>
        {timeseries.length > 0 ? (
          <UsageBarChart data={timeseries} metric={chartMetric} />
        ) : (
          <p className="text-sm text-tertiary py-10 text-center">{t("usage.noUsageDataForPeriod")}</p>
        )}
      </div>

      <div className="rounded-xl border border-line/60 bg-card p-5">
        <div className="mb-4 flex items-baseline gap-2">
          <h3 className="text-sm font-semibold text-primary">{t("usage.byTenant")}</h3>
          <span className="text-xs text-tertiary">{periodLabel}</span>
        </div>
        {summary && summary.by_tenant.length > 0 ? (
          <div className="overflow-x-auto">
            <Table>
              <thead>
                <tr className="text-left text-xs text-tertiary border-b border-line/60">
                  <th className="pb-2 pr-4 font-medium">{t("usage.colTenant")}</th>
                  <th className="pb-2 pr-4 font-medium text-right">{t("usage.colTokens")}</th>
                  <th className="pb-2 pr-4 font-medium text-right">{t("usage.colCost")}</th>
                  <th className="pb-2 font-medium text-right">{t("usage.colRequests")}</th>
                </tr>
              </thead>
              <tbody>
                {summary.by_tenant.map((row) => (
                  <tr key={row.tenant_id} className="border-b border-line/60 hover:bg-hover">
                    <td className="py-2 pr-4">
                      <button
                        onClick={() => setTenantFilter({ id: row.tenant_id, name: row.tenant_name })}
                        className="text-left font-medium text-primary hover:text-brand transition"
                      >
                        {row.tenant_name}
                        <span className="ml-1.5 text-xs font-normal text-tertiary">{row.tenant_slug}</span>
                      </button>
                    </td>
                    <td className="py-2 pr-4 text-right text-secondary">{formatTokens(row.tokens)}</td>
                    <td className="py-2 pr-4 text-right text-secondary">
                      {formatCost(row.cost)}
                      <span className="ml-1 text-tertiary">
                        {t("usage.creditsEquivalentInline", { count: row.credits, amount: formatEur(row.credits_value_eur) })}
                      </span>
                    </td>
                    <td className="py-2 text-right text-secondary">{row.requests}</td>
                  </tr>
                ))}
              </tbody>
            </Table>
          </div>
        ) : (
          <p className="text-sm text-tertiary py-8 text-center">{t("usage.noDataForPeriod")}</p>
        )}
      </div>

      <div className="rounded-xl border border-line/60 bg-card p-5">
        <div className="mb-4 flex items-baseline justify-between gap-2">
          <h3 className="text-sm font-semibold text-primary">{t("usage.byProvider")}</h3>
          <span className="text-xs text-tertiary">{periodLabel}</span>
        </div>
        {summary && summary.by_provider.length > 0 ? (
          <div className="overflow-x-auto">
            <Table>
              <thead>
                <tr className="text-left text-xs text-tertiary border-b border-line/60">
                  <th className="pb-2 pr-4 font-medium">{t("usage.colProviderOperation")}</th>
                  <th className="pb-2 pr-4 font-medium text-right">{t("usage.colRequests")}</th>
                  <th className="pb-2 pr-4 font-medium text-right">{t("usage.colProviderCostUsd")}</th>
                  <th className="pb-2 pr-4 font-medium text-right">{t("usage.colProviderCostEur")}</th>
                  <th className="pb-2 font-medium text-right">{t("usage.colCredits")}</th>
                </tr>
              </thead>
              <tbody>
                {summary.by_provider.map((row) => (
                  <tr key={`${row.provider}:${row.operation}:${row.billing_class}:${row.cost_status}`} className="border-b border-line/60 hover:bg-hover">
                    <td className="py-2 pr-4">
                      <span className="font-medium text-primary">{row.provider} / {row.operation}</span>
                      <span className="ml-2 text-xs text-tertiary">{row.billing_class}</span>
                      {row.cost_status === "unpriced" && <span className="ml-2 text-xs text-warning">{t("usage.unpricedStatus")}</span>}
                    </td>
                    <td className="py-2 pr-4 text-right text-secondary">{row.requests}</td>
                    <td className="py-2 pr-4 text-right text-secondary">{formatCost(row.provider_cost_usd)}</td>
                    <td className="py-2 pr-4 text-right text-secondary">{formatEur(row.provider_cost_eur)}</td>
                    <td className="py-2 text-right text-secondary">{row.credits}</td>
                  </tr>
                ))}
              </tbody>
            </Table>
          </div>
        ) : (
          <p className="text-sm text-tertiary py-8 text-center">{t("usage.noDataForPeriod")}</p>
        )}
      </div>
    </div>
  );
}

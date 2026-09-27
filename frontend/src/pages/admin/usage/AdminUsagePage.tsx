import { useEffect, useState, useCallback, useRef } from "react";
import { useTranslation } from "react-i18next";
import { BarChart3, RefreshCw, AlertTriangle, ChevronLeft, ChevronRight, Wallet } from "lucide-react";
import { api, type UsageSummary, type UsageTimeseriesPoint, type RecentUsageItem, type CreditPlan } from "@/lib/api";
import { useAuth } from "@/stores/auth";
import AdminPageHeader from "@/pages/admin/shared/AdminPageHeader";
import Button from "@/components/ui/Button";
import Card from "@/components/ui/Card";
import Select from "@/components/ui/Select";
import Segmented from "@/components/ui/Segmented";
import Input from "@/components/ui/Input";
import Tag from "@/components/ui/Tag";
import { Table, THead, TH, TRow, TCell } from "@/components/ui/Table";

type BreakdownTab = "agent" | "user" | "model" | "provider" | "credits";

const RECENT_PAGE_SIZE = 15;

function formatDate(s: string): string {
  const d = new Date(s);
  if (isNaN(d.getTime())) return s;
  return d.toLocaleString(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
}

function formatUsageCredits(credits: number): string {
  return new Intl.NumberFormat(undefined, {
    maximumFractionDigits: 3,
  }).format(credits);
}

function MiniBarChart({ data }: { data: UsageTimeseriesPoint[] }) {
  const values = data.map((d) => Number(d.credits));
  const maxVal = values.length > 0 ? Math.max(...values) : 1;
  const gridCount = 5;

  function fmtDate(s: string): string {
    const d = new Date(s);
    if (isNaN(d.getTime())) return s;
    return d.toLocaleDateString(undefined, { month: "short", day: "numeric" });
  }

  return (
    <div data-testid="daily-usage-chart" className="flex h-36 w-full">
      {/* Y-axis labels */}
      <div className="hidden w-16 shrink-0 flex-col justify-between pr-3 text-right">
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
              className="hidden absolute left-0 right-0 border-t border-line"
              style={{ top: `${(i / gridCount) * 100}%` }}
            />
          ))}

          {/* Bars */}
          <div className="absolute inset-0 flex items-end justify-around gap-1 px-2">
            {data.map((d, i) => {
              const val = Number(d.credits);
              const pct = maxVal > 0 ? (val / maxVal) * 100 : 0;
              const dateLabel = fmtDate(d.date);
              return (
                <div key={i} className="flex h-full min-w-0 flex-1 flex-col items-center justify-end">
                  <div
                    className="group relative w-full max-w-[64px] bg-ink transition-all hover:bg-ink/90"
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
        <div className="hidden mt-1 flex justify-around gap-1 border-t border-line px-2 pt-2">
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

function BreakdownTable({ tab, summary }: { tab: Exclude<BreakdownTab, "credits">; summary: UsageSummary }) {
  const { t } = useTranslation("admin");
  const rows: {
    id: string;
    label: string;
    requests: number;
    credits: number;
    providerCostUsd?: number;
    billingClass?: string;
    costStatus?: string;
    unpricedRecords?: number;
  }[] = tab === "agent"
    ? summary.by_agent.map((r) => ({ id: r.agent_slug, label: r.agent_slug, requests: r.requests, credits: r.credits }))
    : tab === "user"
    ? summary.by_user.map((r) => ({
        id: `${r.actor_type}:${r.actor_id ?? r.user_id ?? "service"}`,
        label: r.user_email || `${r.actor_type}${r.actor_id ? ` (${r.actor_id.slice(0, 8)})` : ""}`,
        requests: r.requests,
        credits: r.credits,
      }))
    : tab === "model"
    ? summary.by_model.map((r) => ({
        id: `${r.model}:${r.billing_class}:${r.cost_status}`,
        label: r.display_name ?? r.model,
        requests: r.requests,
        credits: r.credits,
        providerCostUsd: r.provider_cost_usd,
        billingClass: r.billing_class,
        costStatus: r.cost_status,
        unpricedRecords: r.unpriced_records,
      }))
    : summary.by_provider.map((r) => ({
        id: `${r.provider}:${r.operation}:${r.billing_class}:${r.cost_status}`,
        label: `${r.provider} / ${r.operation}`,
        requests: r.requests,
        credits: r.credits,
        providerCostUsd: r.provider_cost_usd,
        billingClass: r.billing_class,
        costStatus: r.cost_status,
        unpricedRecords: r.unpriced_records,
      }));

  if (rows.length === 0) {
    return <p className="py-8 text-center text-sm text-tertiary">{t("usage.noDataForPeriod")}</p>;
  }

  const label = tab === "agent" ? t("usage.colAgent")
    : tab === "user" ? t("usage.colUser")
    : tab === "model" ? t("usage.colModel")
    : t("usage.colProvider");

  return (
    <div className="overflow-x-auto">
      <Table>
        <THead>
          <TH>{label}</TH>
          <TH align="right">{t("usage.colCalls")}</TH>
          {(tab === "model" || tab === "provider") && <TH align="right">{t("usage.colProviderCost")}</TH>}
          <TH align="right">{t("usage.colCredits")}</TH>
        </THead>
        <tbody>
          {rows.map((r) => (
            <TRow key={r.id} className="hover:bg-hover">
              <TCell className="font-medium text-primary">
                {r.label}
                {r.billingClass === "customer_hosted" && <span className="ml-2 text-xs font-normal text-tertiary">{t("usage.customerHostedExcluded")}</span>}
                {r.billingClass === "unpriced" && <span className="ml-2 text-xs font-normal text-warning">{t("usage.unpricedExcluded", { count: r.unpricedRecords ?? 0 })}</span>}
                {r.costStatus === "free_tier" && <span className="ml-2 text-xs font-normal text-tertiary">{t("usage.freeTier")}</span>}
              </TCell>
              <TCell align="right" numeric className="text-secondary">{r.requests}</TCell>
              {(tab === "model" || tab === "provider") && (
                <TCell align="right" numeric className="text-secondary">${Number(r.providerCostUsd || 0).toFixed(6)}</TCell>
              )}
              <TCell align="right" numeric className="text-secondary">{formatUsageCredits(r.credits)}</TCell>
            </TRow>
          ))}
        </tbody>
      </Table>
    </div>
  );
}

/** Always visible (not tab-gated) -- credit status is the single most
 * consequential number on this page, since it can block the whole team's
 * access. Tinted by urgency so it reads at a glance without opening anything. */
function CreditStatusBanner({ summary, plan }: { summary: UsageSummary; plan: CreditPlan | null }) {
  const { t } = useTranslation("admin");
  const pct = summary.used_pct;
  const remaining = Math.max(summary.credits_included - summary.credits_used, 0);
  const threshold = plan?.alert_threshold_pct ?? 80;
  const urgency = pct >= 100 ? "danger" : pct >= threshold ? "warning" : "success";
  const tone = {
    danger: { border: "border-danger/40", bg: "bg-danger-soft", bar: "bg-danger" },
    warning: { border: "border-warning/40", bg: "bg-warning-soft", bar: "bg-warning" },
    success: { border: "border-line", bg: "bg-card", bar: "bg-success" },
  }[urgency];

  return (
    <div className={`rounded-xl border p-4 ${tone.border} ${tone.bg}`}>
      <div className="flex items-center gap-2 text-tertiary">
        <Wallet className="h-4 w-4" />
        <span className="eyebrow">{t("usage.creditStatusTitle")}</span>
      </div>
      <div className="mt-2 flex flex-wrap items-baseline justify-between gap-2">
        <span className="text-2xl font-extrabold tabular-nums tracking-tight text-primary">
          {summary.credits_used} / {summary.credits_included}
        </span>
        <span className="text-sm font-medium text-secondary">{pct}%</span>
      </div>
      <div className="mt-2 h-2 w-full bg-line">
        <div className={`h-2 ${tone.bar}`} style={{ width: `${Math.min(pct, 100)}%` }} />
      </div>
      <div className="mt-2 flex flex-wrap items-center gap-2">
        <span className="text-xs font-medium text-secondary">{t("usage.creditsRemaining", { count: remaining })}</span>
        <Tag variant="neutral">{t("usage.includedCapOnly")}</Tag>
      </div>
    </div>
  );
}

/** The settings form only -- status display lives in CreditStatusBanner now,
 * always visible above, so this tab is purely for configuring the plan. */
function CreditPlanSettings({
  plan, onSaved, setError,
}: {
  plan: CreditPlan | null;
  onSaved: (p: CreditPlan) => void;
  setError: (message: string | null) => void;
}) {
  const { t } = useTranslation("admin");
  const [draft, setDraft] = useState<CreditPlan>(plan ?? { monthly_credits: 0, alert_threshold_pct: 80, overage_enabled: false });
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (plan) setDraft(plan);
  }, [plan]);

  async function save() {
    setSaving(true);
    setError(null);
    try {
      onSaved(await api.updateCreditPlan(draft));
    } catch (e: any) {
      setError(e.message || t("usage.planSaveFailed"));
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="flex flex-wrap items-end gap-3">
      <label className="block">
        <span className="eyebrow">{t("usage.monthlyCreditsLabel")}</span>
        <Input
          type="number"
          min={0}
          value={draft.monthly_credits}
          onChange={(e) => setDraft({ ...draft, monthly_credits: Number(e.target.value) })}
          className="mt-1 w-32"
        />
      </label>
      <label className="block">
        <span className="eyebrow">{t("usage.alertThresholdLabel")}</span>
        <Input
          type="number"
          min={1}
          max={100}
          value={draft.alert_threshold_pct}
          onChange={(e) => setDraft({ ...draft, alert_threshold_pct: Number(e.target.value) })}
          className="mt-1 w-24"
        />
      </label>
      <p className="max-w-xs pb-1 text-xs text-tertiary">
        Overage billing is unavailable. Usage stops at the included credit cap.
      </p>
      <Button variant="primary" size="sm" onClick={save} disabled={saving} className="ml-auto">
        {saving ? t("usage.saving") : t("usage.save")}
      </Button>
    </div>
  );
}

export default function AdminUsage() {
  const { t } = useTranslation("admin");
  const auth = useAuth();
  const [summary, setSummary] = useState<UsageSummary | null>(null);
  const [timeseries, setTimeseries] = useState<UsageTimeseriesPoint[]>([]);
  const [recent, setRecent] = useState<RecentUsageItem[]>([]);
  const [plan, setPlan] = useState<CreditPlan | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [breakdownTab, setBreakdownTab] = useState<BreakdownTab>("agent");
  const [chartDays, setChartDays] = useState(30);
  const [recentPage, setRecentPage] = useState(0);
  const [agentFilter, setAgentFilter] = useState("");
  const [userFilter, setUserFilter] = useState("");
  const [modelFilter, setModelFilter] = useState("");
  const fetchIdRef = useRef(0);

  const fetchAll = useCallback(async () => {
    // Filter/page changes can fire overlapping requests; if an older one
    // resolves after a newer one, it must not clobber the newer result with
    // stale data -- only apply the response if this is still the latest call.
    const requestId = ++fetchIdRef.current;
    setLoading(true);
    setError(null);
    try {
      const [s, ts, r, p] = await Promise.all([
        api.getUsageSummary(),
        api.getUsageTimeseries({ days: chartDays }),
        api.getRecentUsage({
          limit: RECENT_PAGE_SIZE,
          offset: recentPage * RECENT_PAGE_SIZE,
          agent_slug: agentFilter || undefined,
          user_id: userFilter || undefined,
          model: modelFilter || undefined,
        }),
        api.getCreditPlan().catch(() => null),
      ]);
      if (requestId !== fetchIdRef.current) return;
      setSummary(s);
      setTimeseries(ts);
      setRecent(r);
      setPlan(p);
    } catch (e: any) {
      if (requestId !== fetchIdRef.current) return;
      setError(e.message || t("usage.loadFailed"));
    } finally {
      if (requestId === fetchIdRef.current) setLoading(false);
    }
  }, [chartDays, recentPage, agentFilter, userFilter, modelFilter]);

  function updateFilter(setter: (v: string) => void, value: string) {
    setter(value);
    setRecentPage(0);
  }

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

      {/* Credit status - always visible, the most consequential number on this page */}
      {summary && <CreditStatusBanner summary={summary} plan={plan} />}
      {summary && summary.unpriced_records > 0 && (
        <div role="alert" className="flex items-center gap-2 border border-warning/30 bg-warning-soft px-4 py-3 text-sm text-warning">
          <AlertTriangle className="h-4 w-4 shrink-0" />
          {t("usage.unpricedCostWarning", { count: summary.unpriced_records })}
        </div>
      )}

      {/* Secondary stats */}
      {summary && (
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <Card padding="sm">
            <div className="mb-2 flex items-center gap-2 text-tertiary">
              <BarChart3 className="h-4 w-4" />
              <span className="eyebrow">{t("usage.activeAgents")}</span>
            </div>
            <p className="text-2xl font-extrabold tabular-nums tracking-tight text-primary">{summary.by_agent.length}</p>
            <p className="mt-1 text-xs text-tertiary">{t("usage.usersCount", { count: summary.by_user.filter((row) => row.user_id !== null).length })}</p>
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
                { value: "provider", label: t("usage.byProvider") },
                ...(auth.isAdmin() || auth.isAIAdmin()
                  ? [{ value: "credits", label: t("usage.planSettingsTab") }]
                  : []),
              ]}
              value={breakdownTab}
              onChange={(v) => setBreakdownTab(v as BreakdownTab)}
            />
          </div>
          {breakdownTab === "credits" ? (
            <CreditPlanSettings plan={plan} onSaved={setPlan} setError={setError} />
          ) : (
            <BreakdownTable tab={breakdownTab} summary={summary} />
          )}
        </Card>
      )}

      {/* Recent activity */}
      <Card padding="sm">
        <h3 className="mb-1 text-sm font-semibold text-primary">{t("usage.recentRequests")}</h3>
        <p className="mb-4 text-xs text-tertiary">{t("usage.recentRequestsHint")}</p>

        {summary && (summary.by_agent.length > 0 || summary.by_user.length > 0 || summary.by_model.length > 0) && (
          <div className="mb-4 flex flex-wrap items-center gap-2">
            <Select
              value={agentFilter}
              onChange={(e) => updateFilter(setAgentFilter, e.target.value)}
              className="h-8 w-auto text-xs"
            >
              <option value="">{t("usage.allAgents")}</option>
              {summary.by_agent.map((a) => (
                <option key={a.agent_slug} value={a.agent_slug}>{a.agent_slug}</option>
              ))}
            </Select>
            <Select
              value={userFilter}
              onChange={(e) => updateFilter(setUserFilter, e.target.value)}
              className="h-8 w-auto text-xs"
            >
              <option value="">{t("usage.allUsers")}</option>
              {summary.by_user.filter((row) => row.user_id !== null).map((row) => (
                <option key={row.user_id!} value={row.user_id!}>{row.user_email || row.user_id!.slice(0, 8)}</option>
              ))}
            </Select>
            <Select
              value={modelFilter}
              onChange={(e) => updateFilter(setModelFilter, e.target.value)}
              className="h-8 w-auto text-xs"
            >
              <option value="">{t("usage.allModels")}</option>
              {summary.by_model.map((m) => (
                <option key={m.model} value={m.model}>{m.display_name ?? m.model}</option>
              ))}
            </Select>
            {(agentFilter || userFilter || modelFilter) && (
              <button
                onClick={() => { updateFilter(setAgentFilter, ""); setUserFilter(""); setModelFilter(""); }}
                className="text-xs text-tertiary hover:text-secondary"
              >
                {t("usage.clearFilters")}
              </button>
            )}
          </div>
        )}

        {recent.length === 0 ? (
          <p className="py-4 text-center text-sm text-tertiary">
            {agentFilter || userFilter || modelFilter ? t("usage.noRecentUsageForFilters") : t("usage.noRecentUsage")}
          </p>
        ) : (
          <div className="overflow-x-auto">
            <Table>
              <THead>
                <TH>{t("usage.colTime")}</TH>
                <TH>{t("usage.colUser")}</TH>
                <TH>{t("usage.colAgent")}</TH>
                <TH>{t("usage.colModel")}</TH>
                <TH align="right">{t("usage.colCalls")}</TH>
                <TH align="right">{t("usage.colCreditsShort")}</TH>
              </THead>
              <tbody>
                {recent.map((r) => (
                  <TRow key={r.id} className="hover:bg-hover">
                    <TCell className="text-xs text-secondary">{formatDate(r.created_at)}</TCell>
                    <TCell className="text-xs text-secondary">{r.user_email || `${r.actor_type}${r.actor_id ? ` (${r.actor_id.slice(0, 8)})` : ""}`}</TCell>
                    <TCell className="text-secondary">{r.agent_slug}</TCell>
                    <TCell className="text-xs text-secondary">
                      {r.models.length > 1 ? (
                        <div className="flex max-w-sm flex-wrap gap-1">
                          {r.models.map((modelName) => (
                            <span key={modelName} className="rounded border border-line bg-hover px-1.5 py-0.5">{modelName}</span>
                          ))}
                        </div>
                      ) : r.models.length === 1 ? (
                        r.display_name ?? r.models[0]
                      ) : (
                        t("usage.noModelCalls")
                      )}
                    </TCell>
                    <TCell align="right" numeric className="text-xs text-secondary">{r.call_count}</TCell>
                    <TCell align="right" numeric className="text-xs text-secondary">{formatUsageCredits(r.credits)}</TCell>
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

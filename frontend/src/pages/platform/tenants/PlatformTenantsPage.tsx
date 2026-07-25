import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import type { TFunction } from "i18next";
import {
  Building2,
  ChevronDown,
  ChevronUp,
  Euro,
  FileText,
  Loader2,
  MessageSquare,
  Pause,
  Play,
  RefreshCw,
  Trash2,
  Users,
} from "lucide-react";

import AdminPageHeader from "@/pages/admin/shared/AdminPageHeader";
import { api, type TenantOut, type TenantStatus } from "@/lib/api";

const eur = (n: number) =>
  new Intl.NumberFormat(undefined, { style: "currency", currency: "EUR", maximumFractionDigits: 2 }).format(n);

function profileBadge(t: TFunction, profile: string): { label: string; level: string; className: string } | undefined {
  const badges: Record<string, { label: string; level: string; className: string }> = {
    eu_sovereign: {
      label: t("tenants.euSovereignBadgeLabel"),
      level: "L3",
      className: "border-emerald-500/30 bg-emerald-500/10 text-emerald-500",
    },
    frontier_eu_resident: {
      label: t("tenants.frontierBadgeLabel"),
      level: "L2",
      className: "border-amber-500/30 bg-amber-500/10 text-amber-500",
    },
  };
  return badges[profile];
}

function compact(n: number) {
  return new Intl.NumberFormat(undefined, { notation: "compact" }).format(n);
}

function relativeDate(t: TFunction, iso: string | null) {
  if (!iso) return t("tenants.never");
  const days = Math.floor((Date.now() - new Date(iso).getTime()) / 86_400_000);
  if (days === 0) return t("tenants.today");
  if (days === 1) return t("tenants.yesterday");
  if (days < 30) return t("tenants.daysAgo", { count: days });
  return new Date(iso).toLocaleDateString(undefined, { day: "2-digit", month: "short" });
}

function Metric({ icon: Icon, value, label }: { icon: typeof Users; value: string; label: string }) {
  return (
    <div className="flex items-center gap-1.5" title={label}>
      <Icon className="h-3.5 w-3.5 text-tertiary" />
      <span className="text-xs tabular-nums text-secondary">{value}</span>
    </div>
  );
}

export default function PlatformTenants() {
  const { t } = useTranslation("platform");
  const [rows, setRows] = useState<TenantOut[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [savingId, setSavingId] = useState<string | null>(null);
  const [editing, setEditing] = useState<string | null>(null);
  const [draft, setDraft] = useState({
    platform_fee_eur: 0,
    seat_price_eur: 0,
    plus_allowance_eur_per_seat: 6,
    pro_allowance_eur_per_seat: 3,
  });
  const [purgeTarget, setPurgeTarget] = useState<TenantOut | null>(null);
  const [purgeConfirmText, setPurgeConfirmText] = useState("");
  const [purging, setPurging] = useState(false);
  const [purgeError, setPurgeError] = useState("");
  const [queuedPurgeIds, setQueuedPurgeIds] = useState<Set<string>>(new Set());
  const [expandedIds, setExpandedIds] = useState<Set<string>>(new Set());

  function toggleExpanded(id: string) {
    setExpandedIds((ids) => {
      const next = new Set(ids);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }

  const totals = rows.reduce(
    (a, tenant) => ({
      mrr: a.mrr + tenant.billing.mrr_eur,
      cogs: a.cogs + tenant.billing.cogs_30d_eur,
      margin: a.margin + tenant.billing.margin_eur,
    }),
    { mrr: 0, cogs: 0, margin: 0 },
  );

  async function load() {
    setLoading(true);
    setError("");
    try {
      setRows(await api.listTenants());
    } catch (err) {
      setError((err as Error).message || t("tenants.loadFailed"));
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    load();
  }, []);

  async function saveBilling(id: string) {
    setSavingId(id);
    try {
      await api.updateTenantBilling(id, draft);
      setEditing(null);
      await load();
    } catch (err) {
      setError((err as Error).message || t("tenants.updatePricingFailed"));
    } finally {
      setSavingId(null);
    }
  }

  async function confirmPurge() {
    if (!purgeTarget || purgeConfirmText !== purgeTarget.slug) return;
    setPurging(true);
    setPurgeError("");
    try {
      await api.purgeTenant(purgeTarget.id, purgeConfirmText);
      setQueuedPurgeIds((ids) => new Set(ids).add(purgeTarget.id));
      setPurgeTarget(null);
      setPurgeConfirmText("");
    } catch (err) {
      setPurgeError((err as Error).message || t("tenants.deleteFailed"));
    } finally {
      setPurging(false);
    }
  }

  async function setStatus(id: string, status: TenantStatus) {
    setSavingId(id);
    try {
      const updated = await api.updateTenantStatus(id, status);
      setRows((rs) =>
        rs.map((r) => (r.id === id ? { ...r, status: updated.status } : r)),
      );
    } catch (err) {
      setError((err as Error).message || t("tenants.updateTenantFailed"));
    } finally {
      setSavingId(null);
    }
  }

  return (
    <div className="mx-auto max-w-5xl">
      <AdminPageHeader
        title={t("tenants.title")}
        description={t("tenants.description")}
        icon={Building2}
        iconColor="text-amber-500"
        iconBg="bg-amber-500/10"
      />

      {rows.length > 0 && (
        <div className="mb-5 grid grid-cols-3 gap-3">
          {[
            { label: t("tenants.mrr"), value: eur(totals.mrr), hint: t("tenants.mrrHint") },
            { label: t("tenants.providerCost"), value: eur(totals.cogs), hint: t("tenants.providerCostHint") },
            { label: t("tenants.grossMargin"), value: eur(totals.margin), hint: t("tenants.grossMarginHint") },
          ].map((c) => (
            <div key={c.label} className="rounded-xl border border-line/60 bg-card px-4 py-3" title={c.hint}>
              <p className="text-[10px] font-medium uppercase tracking-wide text-tertiary">{c.label}</p>
              <p className="mt-1 text-lg font-semibold tabular-nums text-primary">{c.value}</p>
            </div>
          ))}
        </div>
      )}

      <div className="mb-4 flex items-center justify-between">
        <p className="text-xs text-tertiary">
          {t("tenants.tenantCount", { count: rows.length })}
        </p>
        <button
          onClick={load}
          disabled={loading}
          className="inline-flex items-center gap-1.5 rounded-lg border border-line/60 px-2.5 py-1.5 text-xs text-secondary transition hover:bg-hover hover:text-primary disabled:opacity-50"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
          {t("tenants.refresh")}
        </button>
      </div>

      {error && (
        <div className="mb-4 rounded-lg border border-danger/30 bg-danger-soft px-4 py-3 text-sm text-danger">
          {error}
        </div>
      )}

      {loading ? (
        <div className="flex items-center justify-center py-16 text-secondary">
          <Loader2 className="mr-2 h-4 w-4 animate-spin" />
          {t("tenants.loading")}
        </div>
      ) : rows.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-line/60 py-16 text-center">
          <Building2 className="mx-auto mb-3 h-6 w-6 text-tertiary" />
          <p className="text-sm text-secondary">{t("tenants.noTenantsYet")}</p>
          <p className="mt-1 text-xs text-tertiary">
            {t("tenants.noTenantsHint")}
          </p>
        </div>
      ) : (
        <div className="space-y-2">
          {rows.map((tenant) => {
            const suspended = tenant.status === "suspended";
            const badge = profileBadge(t, tenant.sovereignty_profile);
            return (
              <div
                key={tenant.id}
                className={`rounded-xl border border-line/60 bg-card px-4 py-3 transition ${
                  suspended ? "opacity-60" : ""
                }`}
              >
                <div className="flex items-center justify-between gap-4">
                  <div className="flex min-w-0 items-center gap-2">
                    <span className="truncate text-sm font-medium text-primary">{tenant.name}</span>
                    <code className="rounded bg-soft px-1.5 py-0.5 font-mono text-[10px] text-tertiary">
                      {tenant.slug}
                    </code>
                    {suspended && (
                      <span className="rounded-full border border-line bg-soft px-2 py-0.5 text-[10px] uppercase tracking-wide text-tertiary">
                        {t("tenants.suspended")}
                      </span>
                    )}
                    {queuedPurgeIds.has(tenant.id) && (
                      <span className="rounded-full border border-danger/30 bg-danger-soft px-2 py-0.5 text-[10px] uppercase tracking-wide text-danger">
                        {t("tenants.deleteQueued")}
                      </span>
                    )}
                    {badge && (
                      <span
                        className={`rounded-full border px-2 py-0.5 text-[10px] font-medium ${badge.className}`}
                        title={
                          badge.level === "L3"
                            ? t("tenants.euSovereignTooltip")
                            : t("tenants.frontierTooltip")
                        }
                      >
                        {badge.level} · {badge.label}
                      </span>
                    )}
                    <span className="ml-1 shrink-0 text-xs font-semibold tabular-nums text-primary">
                      {tenant.billing.mrr_eur > 0
                        ? `${eur(tenant.billing.mrr_eur)}${t("tenants.perMonth")}`
                        : t("tenants.noContractShort")}
                    </span>
                  </div>

                  <div className="flex shrink-0 items-center gap-2">
                  <button
                    onClick={() => {
                      setEditing(editing === tenant.id ? null : tenant.id);
                      setDraft({
                        platform_fee_eur: tenant.billing.platform_fee_eur,
                        seat_price_eur: tenant.billing.seat_price_eur,
                        plus_allowance_eur_per_seat: tenant.billing.plus_allowance_eur_per_seat,
                        pro_allowance_eur_per_seat: tenant.billing.pro_allowance_eur_per_seat,
                      });
                      setExpandedIds((ids) => new Set(ids).add(tenant.id));
                    }}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-line/60 px-2.5 py-1.5 text-xs text-secondary transition hover:bg-hover hover:text-primary"
                  >
                    <Euro className="h-3.5 w-3.5" />
                    {t("tenants.pricing")}
                  </button>
                  <button
                    onClick={() => setStatus(tenant.id, suspended ? "active" : "suspended")}
                    disabled={savingId === tenant.id || queuedPurgeIds.has(tenant.id)}
                    className={`inline-flex shrink-0 items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs transition disabled:opacity-50 ${
                      suspended
                        ? "border-success/30 text-success hover:bg-success-soft"
                        : "border-line/60 text-secondary hover:bg-hover hover:text-primary"
                    }`}
                  >
                    {savingId === tenant.id ? (
                      <Loader2 className="h-3.5 w-3.5 animate-spin" />
                    ) : suspended ? (
                      <Play className="h-3.5 w-3.5" />
                    ) : (
                      <Pause className="h-3.5 w-3.5" />
                    )}
                    {suspended ? t("tenants.reactivate") : t("tenants.suspend")}
                  </button>
                  <button
                    onClick={() => {
                      setPurgeTarget(tenant);
                      setPurgeConfirmText("");
                      setPurgeError("");
                    }}
                    disabled={queuedPurgeIds.has(tenant.id)}
                    className="inline-flex shrink-0 items-center gap-1.5 rounded-lg border border-danger/30 px-2.5 py-1.5 text-xs text-danger transition hover:bg-danger-soft disabled:opacity-50"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                    {t("tenants.delete")}
                  </button>
                  <button
                    onClick={() => toggleExpanded(tenant.id)}
                    aria-label={t("tenants.detailsToggle")}
                    aria-expanded={expandedIds.has(tenant.id)}
                    className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-lg text-tertiary transition hover:bg-hover hover:text-primary"
                  >
                    {expandedIds.has(tenant.id) ? (
                      <ChevronUp className="h-4 w-4" />
                    ) : (
                      <ChevronDown className="h-4 w-4" />
                    )}
                  </button>
                  </div>
                </div>

                {expandedIds.has(tenant.id) && (
                  <>
                    <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1.5 border-t border-line/40 pt-2">
                      <Metric icon={Users} value={compact(tenant.metrics.users)} label={t("tenants.usersLabel")} />
                      <Metric
                        icon={MessageSquare}
                        value={compact(tenant.metrics.conversations)}
                        label={t("tenants.conversationsLabel")}
                      />
                      <Metric
                        icon={FileText}
                        value={compact(tenant.metrics.documents)}
                        label={t("tenants.knowledgeSourcesLabel")}
                      />
                      <span className="text-xs tabular-nums text-secondary" title={t("tenants.tokensTooltip")}>
                        {t("tenants.tokensLabel", { value: compact(tenant.metrics.tokens_30d) })}
                      </span>
                      <span className="text-xs tabular-nums text-secondary" title={t("tenants.costTooltip")}>
                        ${tenant.metrics.cost_30d_usd.toFixed(2)}
                      </span>
                      <span className="text-[11px] text-tertiary">
                        {t("tenants.activeLabel", { when: relativeDate(t, tenant.metrics.last_activity_at) })}
                      </span>
                    </div>

                    {/* Revenue line: what they pay, against what they cost. */}
                    <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 border-t border-line/40 pt-2 text-xs">
                      {tenant.billing.mrr_eur > 0 ? (
                        <>
                          <span className="text-tertiary">
                            {eur(tenant.billing.platform_fee_eur)} + {tenant.billing.seats} ×{" "}
                            {eur(tenant.billing.seat_price_eur)}
                          </span>
                          <span className="text-tertiary">{t("tenants.costSuffix", { amount: eur(tenant.billing.cogs_30d_eur) })}</span>
                          {tenant.billing.min_margin_pct !== null && (
                            <span
                              className="text-tertiary"
                              title={t("tenants.marginFloorTooltip", { amount: eur(tenant.billing.max_cogs_eur) })}
                            >
                              {t("tenants.marginFloor", { pct: tenant.billing.min_margin_pct })}
                            </span>
                          )}
                          <span
                            className={`font-medium tabular-nums ${
                              tenant.billing.margin_eur >= 0 ? "text-success" : "text-danger"
                            }`}
                          >
                            {eur(tenant.billing.margin_eur)}
                            {tenant.billing.margin_pct !== null && t("tenants.marginPct", { pct: tenant.billing.margin_pct })}
                          </span>
                        </>
                      ) : (
                        <span className="text-tertiary">
                          {t("tenants.noContractSet", { amount: eur(tenant.billing.cogs_30d_eur) })}
                        </span>
                      )}
                    </div>
                  </>
                )}

                {editing === tenant.id && (
                  <div className="mt-2 flex flex-wrap items-end gap-3 rounded-lg border border-line/60 bg-canvas px-3 py-2.5">
                    <label className="block">
                      <span className="text-[10px] uppercase tracking-wide text-tertiary">
                        {t("tenants.platformFeeLabel")}
                      </span>
                      <input
                        type="number"
                        min={0}
                        step={10}
                        value={draft.platform_fee_eur}
                        onChange={(e) =>
                          setDraft({ ...draft, platform_fee_eur: Number(e.target.value) })
                        }
                        className="mt-0.5 w-28 rounded-lg border border-line bg-card px-2 py-1 text-sm tabular-nums text-primary outline-none focus:border-brand/50"
                      />
                    </label>
                    <label className="block">
                      <span className="text-[10px] uppercase tracking-wide text-tertiary">
                        {t("tenants.perSeatLabel")}
                      </span>
                      <input
                        type="number"
                        min={0}
                        step={5}
                        value={draft.seat_price_eur}
                        onChange={(e) =>
                          setDraft({ ...draft, seat_price_eur: Number(e.target.value) })
                        }
                        className="mt-0.5 w-28 rounded-lg border border-line bg-card px-2 py-1 text-sm tabular-nums text-primary outline-none focus:border-brand/50"
                      />
                    </label>
                    <label className="block">
                      <span className="text-[10px] uppercase tracking-wide text-tertiary">
                        {t("tenants.plusPerSeatLabel")}
                      </span>
                      <input
                        type="number"
                        min={0}
                        step={1}
                        value={draft.plus_allowance_eur_per_seat}
                        onChange={(e) =>
                          setDraft({
                            ...draft,
                            plus_allowance_eur_per_seat: Number(e.target.value),
                          })
                        }
                        className="mt-0.5 w-24 rounded-lg border border-line bg-card px-2 py-1 text-sm tabular-nums text-primary outline-none focus:border-brand/50"
                        title={t("tenants.plusPerSeatTooltip")}
                      />
                    </label>
                    <label className="block">
                      <span className="text-[10px] uppercase tracking-wide text-tertiary">
                        {t("tenants.proPerSeatLabel")}
                      </span>
                      <input
                        type="number"
                        min={0}
                        step={1}
                        value={draft.pro_allowance_eur_per_seat}
                        onChange={(e) =>
                          setDraft({
                            ...draft,
                            pro_allowance_eur_per_seat: Number(e.target.value),
                          })
                        }
                        className="mt-0.5 w-24 rounded-lg border border-line bg-card px-2 py-1 text-sm tabular-nums text-primary outline-none focus:border-brand/50"
                        title={t("tenants.proPerSeatTooltip")}
                      />
                    </label>
                    {/* Worst case, not expected case: this is the number that
                        makes the seat price safe to quote. */}
                    {(() => {
                      const mrr =
                        draft.platform_fee_eur + tenant.billing.seats * draft.seat_price_eur;
                      const worst =
                        tenant.billing.seats *
                        (draft.plus_allowance_eur_per_seat + draft.pro_allowance_eur_per_seat);
                      return (
                        <span className="pb-1 text-xs text-tertiary">
                          {t("tenants.worstCaseSummary", { mrr: eur(mrr), worst: eur(worst) })}
                          {mrr > 0 && t("tenants.worstCaseMargin", { pct: Math.round((100 * (mrr - worst)) / mrr) })}
                        </span>
                      );
                    })()}
                    <button
                      onClick={() => saveBilling(tenant.id)}
                      disabled={savingId === tenant.id}
                      className="ml-auto rounded-lg bg-brand px-3 py-1.5 text-xs font-medium text-white transition hover:bg-brand-hover disabled:opacity-50"
                    >
                      {savingId === tenant.id ? t("tenants.saving") : t("tenants.save")}
                    </button>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}

      <p className="mt-6 text-[11px] leading-relaxed text-tertiary">
        {t("tenants.footerNote")}
      </p>

      {purgeTarget && (
        <div className="animate-fade-in fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 backdrop-blur-sm">
          <div className="animate-scale-in w-full max-w-sm space-y-4 rounded-2xl border border-line bg-canvas p-6 shadow-2xl">
            <div className="flex items-center gap-3">
              <div className="flex h-10 w-10 items-center justify-center rounded-full bg-danger-soft">
                <Trash2 className="h-5 w-5 text-danger" />
              </div>
              <h2 className="text-lg font-semibold">
                {t("tenants.deleteModalTitle", { name: purgeTarget.name })}
              </h2>
            </div>
            <p className="text-sm text-secondary">{t("tenants.deleteModalDescription")}</p>

            {purgeError && (
              <div className="rounded-lg border border-danger/30 bg-danger-soft px-3 py-2 text-xs text-danger">
                {purgeError}
              </div>
            )}

            <label className="block">
              <span className="text-xs text-secondary">
                {t("tenants.deleteModalConfirmLabel", { slug: purgeTarget.slug })}
              </span>
              <input
                type="text"
                value={purgeConfirmText}
                onChange={(e) => setPurgeConfirmText(e.target.value)}
                placeholder={purgeTarget.slug}
                autoFocus
                className="mt-1 w-full rounded-lg border border-line bg-card px-3 py-2 font-mono text-sm text-primary outline-none focus:border-danger/50"
              />
            </label>

            <div className="flex justify-end gap-2 pt-2">
              <button
                onClick={() => {
                  setPurgeTarget(null);
                  setPurgeConfirmText("");
                  setPurgeError("");
                }}
                className="rounded-lg border border-line/60 bg-card px-4 py-2 text-sm transition hover:bg-hover"
              >
                {t("tenants.deleteModalCancel")}
              </button>
              <button
                onClick={confirmPurge}
                disabled={purging || purgeConfirmText !== purgeTarget.slug}
                className="inline-flex items-center gap-1.5 rounded-lg bg-danger px-4 py-2 text-sm font-medium text-white shadow-lg shadow-danger/15 transition hover:bg-danger-hover disabled:opacity-50"
              >
                {purging && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                {purging ? t("tenants.deleteModalDeleting") : t("tenants.deleteModalConfirmButton")}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

import { Fragment, useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import type { TFunction } from "i18next";
import {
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

import { api, type TenantOut, type TenantStatus } from "@/lib/api";
import Button from "@/components/ui/Button";
import Input from "@/components/ui/Input";
import Tag from "@/components/ui/Tag";
import StatCard from "@/components/ui/StatCard";
import Modal from "@/components/ui/Modal";
import { Table, THead, TH, TRow, TCell } from "@/components/ui/Table";

const eur = (n: number) =>
  new Intl.NumberFormat(undefined, { style: "currency", currency: "EUR", maximumFractionDigits: 2 }).format(n);

function profileBadge(t: TFunction, profile: string): { label: string; level: string } | undefined {
  const badges: Record<string, { label: string; level: string }> = {
    eu_sovereign: { label: t("tenants.euSovereignBadgeLabel"), level: "L3" },
    frontier_eu_resident: { label: t("tenants.frontierBadgeLabel"), level: "L2" },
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
  const [filter, setFilter] = useState("");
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

  const filteredRows = useMemo(() => {
    const q = filter.trim().toLowerCase();
    if (!q) return rows;
    return rows.filter((r) => r.name.toLowerCase().includes(q) || r.slug.toLowerCase().includes(q));
  }, [rows, filter]);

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
    <div>
      <div className="mb-4 flex items-end gap-4">
        <div>
          <p className="eyebrow">{t("tenants.eyebrow")}</p>
          <h1 className="mt-0.5 text-3xl font-extrabold tracking-tight text-primary">{t("tenants.title")}</h1>
        </div>
        <div className="ml-auto flex items-center gap-2">
          <Input
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
            placeholder={t("tenants.filterPlaceholder")}
            className="w-56"
          />
          <Button variant="secondary" onClick={load} disabled={loading}>
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            {t("tenants.refresh")}
          </Button>
        </div>
      </div>

      {rows.length > 0 && (
        <div className="mb-6 grid grid-cols-3 divide-x divide-line border border-line">
          <StatCard label={t("tenants.mrr")} value={eur(totals.mrr)} hint={t("tenants.mrrHint")} />
          <StatCard label={t("tenants.providerCost")} value={eur(totals.cogs)} hint={t("tenants.providerCostHint")} />
          <StatCard label={t("tenants.grossMargin")} value={eur(totals.margin)} hint={t("tenants.grossMarginHint")} accent />
        </div>
      )}

      <p className="mb-3 text-xs text-tertiary">{t("tenants.tenantCount", { count: rows.length })}</p>

      {error && (
        <div className="mb-4 border border-danger/30 bg-danger-soft px-4 py-3 text-sm text-danger">{error}</div>
      )}

      {loading ? (
        <div className="flex items-center justify-center py-16 text-secondary">
          <Loader2 className="mr-2 h-4 w-4 animate-spin" />
          {t("tenants.loading")}
        </div>
      ) : rows.length === 0 ? (
        <div className="border border-dashed border-line py-16 text-center">
          <p className="text-sm text-secondary">{t("tenants.noTenantsYet")}</p>
          <p className="mt-1 text-xs text-tertiary">{t("tenants.noTenantsHint")}</p>
        </div>
      ) : (
        <Table>
          <THead>
            <TH>{t("tenants.colTenant")}</TH>
            <TH>{t("tenants.colPlan")}</TH>
            <TH align="right">{t("tenants.colUsers")}</TH>
            <TH align="right">{t("tenants.colConversations")}</TH>
            <TH align="right">{t("tenants.colMrr")}</TH>
            <TH>{t("tenants.colStatus")}</TH>
            <TH></TH>
          </THead>
          <tbody>
            {filteredRows.map((tenant) => {
              const suspended = tenant.status === "suspended";
              const queued = queuedPurgeIds.has(tenant.id);
              const badge = profileBadge(t, tenant.sovereignty_profile);
              const expanded = expandedIds.has(tenant.id);
              return (
                <Fragment key={tenant.id}>
                  <TRow className={suspended ? "opacity-60" : undefined}>
                    <TCell>
                      <span className="font-medium text-primary">{tenant.name}</span>{" "}
                      <code className="bg-soft px-1.5 py-0.5 font-mono text-[10px] text-tertiary">{tenant.slug}</code>
                    </TCell>
                    <TCell>
                      {badge ? (
                        <span className="text-xs text-secondary">{badge.level} · {badge.label}</span>
                      ) : (
                        <span className="text-xs text-tertiary">—</span>
                      )}
                    </TCell>
                    <TCell align="right" numeric>{compact(tenant.metrics.users)}</TCell>
                    <TCell align="right" numeric>{compact(tenant.metrics.conversations)}</TCell>
                    <TCell align="right" numeric>
                      {tenant.billing.mrr_eur > 0 ? `${eur(tenant.billing.mrr_eur)}${t("tenants.perMonth")}` : t("tenants.noContractShort")}
                    </TCell>
                    <TCell>
                      {queued ? (
                        <Tag variant="danger">{t("tenants.deleteQueued")}</Tag>
                      ) : suspended ? (
                        <Tag variant="neutral">{t("tenants.suspended")}</Tag>
                      ) : (
                        <Tag variant="success">{t("tenants.today")}</Tag>
                      )}
                    </TCell>
                    <TCell align="right">
                      <div className="flex items-center justify-end gap-1.5">
                        <Button
                          variant="secondary"
                          size="sm"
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
                        >
                          <Euro className="h-3.5 w-3.5" />
                          {t("tenants.pricing")}
                        </Button>
                        <Button
                          variant="secondary"
                          size="sm"
                          onClick={() => setStatus(tenant.id, suspended ? "active" : "suspended")}
                          disabled={savingId === tenant.id || queued}
                        >
                          {savingId === tenant.id ? (
                            <Loader2 className="h-3.5 w-3.5 animate-spin" />
                          ) : suspended ? (
                            <Play className="h-3.5 w-3.5" />
                          ) : (
                            <Pause className="h-3.5 w-3.5" />
                          )}
                          {suspended ? t("tenants.reactivate") : t("tenants.suspend")}
                        </Button>
                        <Button
                          variant="danger"
                          size="sm"
                          onClick={() => {
                            setPurgeTarget(tenant);
                            setPurgeConfirmText("");
                            setPurgeError("");
                          }}
                          disabled={queued}
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                          {t("tenants.delete")}
                        </Button>
                        <button
                          onClick={() => toggleExpanded(tenant.id)}
                          aria-label={t("tenants.detailsToggle")}
                          aria-expanded={expanded}
                          className="p-1.5 text-tertiary transition hover:bg-hover hover:text-primary"
                        >
                          {expanded ? <ChevronUp className="h-4 w-4" /> : <ChevronDown className="h-4 w-4" />}
                        </button>
                      </div>
                    </TCell>
                  </TRow>

                  {expanded && (
                    <TRow>
                      <TCell colSpan={7} className="bg-soft">
                        <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5">
                          <Metric icon={Users} value={compact(tenant.metrics.users)} label={t("tenants.usersLabel")} />
                          <Metric icon={MessageSquare} value={compact(tenant.metrics.conversations)} label={t("tenants.conversationsLabel")} />
                          <Metric icon={FileText} value={compact(tenant.metrics.documents)} label={t("tenants.knowledgeSourcesLabel")} />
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

                        <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 border-t border-line pt-2 text-xs">
                          {tenant.billing.mrr_eur > 0 ? (
                            <>
                              <span className="text-tertiary">
                                {eur(tenant.billing.platform_fee_eur)} + {tenant.billing.seats} × {eur(tenant.billing.seat_price_eur)}
                              </span>
                              <span className="text-tertiary">{t("tenants.costSuffix", { amount: eur(tenant.billing.cogs_30d_eur) })}</span>
                              {tenant.billing.min_margin_pct !== null && (
                                <span className="text-tertiary" title={t("tenants.marginFloorTooltip", { amount: eur(tenant.billing.max_cogs_eur) })}>
                                  {t("tenants.marginFloor", { pct: tenant.billing.min_margin_pct })}
                                </span>
                              )}
                              <span className={`font-medium tabular-nums ${tenant.billing.margin_eur >= 0 ? "text-success" : "text-danger"}`}>
                                {eur(tenant.billing.margin_eur)}
                                {tenant.billing.margin_pct !== null && t("tenants.marginPct", { pct: tenant.billing.margin_pct })}
                              </span>
                            </>
                          ) : (
                            <span className="text-tertiary">{t("tenants.noContractSet", { amount: eur(tenant.billing.cogs_30d_eur) })}</span>
                          )}
                        </div>

                        {editing === tenant.id && (
                          <div className="mt-3 flex flex-wrap items-end gap-3 border border-line bg-card px-3 py-2.5">
                            <label className="block">
                              <span className="eyebrow">{t("tenants.platformFeeLabel")}</span>
                              <Input
                                type="number"
                                min={0}
                                step={10}
                                value={draft.platform_fee_eur}
                                onChange={(e) => setDraft({ ...draft, platform_fee_eur: Number(e.target.value) })}
                                className="mt-1 w-28"
                              />
                            </label>
                            <label className="block">
                              <span className="eyebrow">{t("tenants.perSeatLabel")}</span>
                              <Input
                                type="number"
                                min={0}
                                step={5}
                                value={draft.seat_price_eur}
                                onChange={(e) => setDraft({ ...draft, seat_price_eur: Number(e.target.value) })}
                                className="mt-1 w-28"
                              />
                            </label>
                            <label className="block">
                              <span className="eyebrow">{t("tenants.plusPerSeatLabel")}</span>
                              <Input
                                type="number"
                                min={0}
                                step={1}
                                value={draft.plus_allowance_eur_per_seat}
                                onChange={(e) => setDraft({ ...draft, plus_allowance_eur_per_seat: Number(e.target.value) })}
                                className="mt-1 w-24"
                                title={t("tenants.plusPerSeatTooltip")}
                              />
                            </label>
                            <label className="block">
                              <span className="eyebrow">{t("tenants.proPerSeatLabel")}</span>
                              <Input
                                type="number"
                                min={0}
                                step={1}
                                value={draft.pro_allowance_eur_per_seat}
                                onChange={(e) => setDraft({ ...draft, pro_allowance_eur_per_seat: Number(e.target.value) })}
                                className="mt-1 w-24"
                                title={t("tenants.proPerSeatTooltip")}
                              />
                            </label>
                            {(() => {
                              const mrr = draft.platform_fee_eur + tenant.billing.seats * draft.seat_price_eur;
                              const worst = tenant.billing.seats * (draft.plus_allowance_eur_per_seat + draft.pro_allowance_eur_per_seat);
                              return (
                                <span className="pb-2 text-xs text-tertiary">
                                  {t("tenants.worstCaseSummary", { mrr: eur(mrr), worst: eur(worst) })}
                                  {mrr > 0 && t("tenants.worstCaseMargin", { pct: Math.round((100 * (mrr - worst)) / mrr) })}
                                </span>
                              );
                            })()}
                            <Button variant="primary" size="sm" onClick={() => saveBilling(tenant.id)} disabled={savingId === tenant.id} className="ml-auto">
                              {savingId === tenant.id ? t("tenants.saving") : t("tenants.save")}
                            </Button>
                          </div>
                        )}
                      </TCell>
                    </TRow>
                  )}
                </Fragment>
              );
            })}
          </tbody>
        </Table>
      )}

      <p className="mt-6 text-[11px] leading-relaxed text-tertiary">{t("tenants.footerNote")}</p>

      <Modal
        open={!!purgeTarget}
        onClose={() => {
          setPurgeTarget(null);
          setPurgeConfirmText("");
          setPurgeError("");
        }}
        title={purgeTarget ? t("tenants.deleteModalTitle", { name: purgeTarget.name }) : undefined}
        className="w-full max-w-sm"
      >
        {purgeTarget && (
          <div className="space-y-4 p-5">
            <p className="text-sm text-secondary">{t("tenants.deleteModalDescription")}</p>

            {purgeError && (
              <div className="border border-danger/30 bg-danger-soft px-3 py-2 text-xs text-danger">{purgeError}</div>
            )}

            <label className="block">
              <span className="text-xs text-secondary">{t("tenants.deleteModalConfirmLabel", { slug: purgeTarget.slug })}</span>
              <Input
                type="text"
                value={purgeConfirmText}
                onChange={(e) => setPurgeConfirmText(e.target.value)}
                placeholder={purgeTarget.slug}
                autoFocus
                className="mt-1 font-mono"
              />
            </label>

            <div className="flex justify-end gap-2 pt-2">
              <Button
                variant="secondary"
                onClick={() => {
                  setPurgeTarget(null);
                  setPurgeConfirmText("");
                  setPurgeError("");
                }}
              >
                {t("tenants.deleteModalCancel")}
              </Button>
              <Button variant="danger" onClick={confirmPurge} disabled={purging || purgeConfirmText !== purgeTarget.slug}>
                {purging && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                {purging ? t("tenants.deleteModalDeleting") : t("tenants.deleteModalConfirmButton")}
              </Button>
            </div>
          </div>
        )}
      </Modal>
    </div>
  );
}

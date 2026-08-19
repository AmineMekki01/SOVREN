import { Fragment, useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import type { TFunction } from "i18next";
import {
  AlertTriangle,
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

import { api, type TenantCreditPreview, type TenantOut, type TenantStatus } from "@/lib/api";
import Button from "@/components/ui/Button";
import Input from "@/components/ui/Input";
import Tag from "@/components/ui/Tag";
import StatCard from "@/components/ui/StatCard";
import Modal from "@/components/ui/Modal";
import { Table, THead, TH, TRow, TCell } from "@/components/ui/Table";

const eur = (n: number) =>
  new Intl.NumberFormat(undefined, { style: "currency", currency: "EUR", maximumFractionDigits: 2 }).format(n);

// Must match CREDIT_VALUE_EUR in backend/app/core/pricing.py -- fixed
// platform-wide, so a client-side preview of "this price buys N credits" is
// safe to mirror here rather than round-tripping to the server on every
// keystroke. The backend is still the source of truth: this is a preview,
// the actual credits get set server-side when the price is saved. Credits
// are EUR-native, so no fx conversion is needed here -- only converting a
// USD provider cost into credits goes through the fx rate.
const CREDIT_VALUE_EUR = 0.01;

function previewCredits(contractPriceEur: number): number {
  return Math.round(contractPriceEur / CREDIT_VALUE_EUR);
}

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
    contract_price_eur: 0,
  });
  const [purgeTarget, setPurgeTarget] = useState<TenantOut | null>(null);
  const [purgeConfirmText, setPurgeConfirmText] = useState("");
  const [purging, setPurging] = useState(false);
  const [purgeError, setPurgeError] = useState("");
  const [queuedPurgeIds, setQueuedPurgeIds] = useState<Set<string>>(new Set());
  const [suspendTarget, setSuspendTarget] = useState<TenantOut | null>(null);
  const [suspendError, setSuspendError] = useState("");
  const [expandedIds, setExpandedIds] = useState<Set<string>>(new Set());
  const [previewTarget, setPreviewTarget] = useState<TenantOut | null>(null);
  const [preview, setPreview] = useState<TenantCreditPreview | null>(null);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [previewError, setPreviewError] = useState("");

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

  async function openBillingPreview(tenant: TenantOut) {
    setPreviewTarget(tenant);
    setPreview(null);
    setPreviewError("");
    setPreviewLoading(true);
    try {
      setPreview(await api.getTenantCreditPreview(tenant.id, draft.contract_price_eur));
    } catch (err) {
      setPreviewError((err as Error).message || t("tenants.previewFailed"));
    } finally {
      setPreviewLoading(false);
    }
  }

  async function confirmBilling() {
    if (!previewTarget) return;
    setSavingId(previewTarget.id);
    try {
      await api.updateTenantBilling(previewTarget.id, draft);
      setEditing(null);
      setPreviewTarget(null);
      await load();
    } catch (err) {
      setPreviewError((err as Error).message || t("tenants.updatePricingFailed"));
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

  async function confirmSuspend() {
    if (!suspendTarget) return;
    setSavingId(suspendTarget.id);
    setSuspendError("");
    try {
      const updated = await api.updateTenantStatus(suspendTarget.id, "suspended");
      setRows((rs) =>
        rs.map((r) => (r.id === suspendTarget.id ? { ...r, status: updated.status } : r)),
      );
      setSuspendTarget(null);
    } catch (err) {
      setSuspendError((err as Error).message || t("tenants.suspendFailed"));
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
                      {tenant.billing.mrr_eur > 0 ? (
                        <span className="inline-flex items-center gap-1.5">
                          <span
                            className={`h-1.5 w-1.5 shrink-0 rounded-full ${tenant.billing.margin_eur >= 0 ? "bg-success" : "bg-danger"}`}
                            title={tenant.billing.margin_eur >= 0 ? t("tenants.profitable") : t("tenants.losingMoney")}
                          />
                          {eur(tenant.billing.mrr_eur)}{t("tenants.perMonth")}
                        </span>
                      ) : (
                        t("tenants.noContractShort")
                      )}
                    </TCell>
                    <TCell>
                      {queued ? (
                        <Tag variant="danger" dot>{t("tenants.deleteQueued")}</Tag>
                      ) : suspended ? (
                        <Tag variant="neutral">{t("tenants.suspended")}</Tag>
                      ) : (
                        <Tag variant="success" dot>{t("tenants.active")}</Tag>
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
                              contract_price_eur: tenant.billing.contract_price_eur,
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
                          onClick={() =>
                            suspended
                              ? setStatus(tenant.id, "active")
                              : setSuspendTarget(tenant)
                          }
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
                        <div className="grid gap-y-3 sm:grid-cols-2 sm:gap-x-6">
                          <div>
                            <p className="eyebrow mb-1.5">{t("tenants.usageSectionLabel")}</p>
                            <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5">
                              <Metric icon={Users} value={compact(tenant.metrics.users)} label={t("tenants.usersLabel")} />
                              <Metric icon={MessageSquare} value={compact(tenant.metrics.conversations)} label={t("tenants.conversationsLabel")} />
                              <Metric icon={FileText} value={compact(tenant.metrics.documents)} label={t("tenants.knowledgeSourcesLabel")} />
                              <span className="text-xs tabular-nums text-secondary" title={t("tenants.tokensTooltip")}>
                                {t("tenants.tokensLabel", { value: compact(tenant.metrics.tokens_30d) })}
                              </span>
                              <span className="text-[11px] text-tertiary">
                                {t("tenants.activeLabel", { when: relativeDate(t, tenant.metrics.last_activity_at) })}
                              </span>
                            </div>
                          </div>

                          <div className="sm:border-l sm:border-line sm:pl-6">
                            <p className="eyebrow mb-1.5">{t("tenants.economicsSectionLabel")}</p>
                            {tenant.billing.mrr_eur > 0 ? (
                              <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs">
                                <span className="text-tertiary">
                                  {eur(tenant.billing.contract_price_eur)}/mo · {tenant.billing.seats} {t("tenants.seatsLabel")}
                                </span>
                                <span className="text-tertiary" title={t("tenants.costTooltip")}>
                                  {t("tenants.realCostLabel", { usd: `$${tenant.metrics.cost_30d_usd.toFixed(2)}`, eur: eur(tenant.billing.cogs_30d_eur) })}
                                </span>
                                <span className="text-tertiary" title={t("tenants.creditsUsedTooltip")}>
                                  {t("tenants.creditsUsedLabel", { count: tenant.metrics.credits_used_30d, amount: eur(tenant.metrics.credits_value_eur_30d) })}
                                </span>
                                <span
                                  className={`inline-flex items-center gap-1.5 font-medium tabular-nums ${tenant.billing.margin_eur >= 0 ? "text-success" : "text-danger"}`}
                                >
                                  <span className={`h-1.5 w-1.5 shrink-0 rounded-full ${tenant.billing.margin_eur >= 0 ? "bg-success" : "bg-danger"}`} />
                                  {eur(tenant.billing.margin_eur)}
                                  {tenant.billing.margin_pct !== null && t("tenants.marginPct", { pct: tenant.billing.margin_pct })}
                                </span>
                              </div>
                            ) : (
                              <span className="text-xs text-tertiary">{t("tenants.noContractSet", { amount: eur(tenant.billing.cogs_30d_eur) })}</span>
                            )}
                          </div>
                        </div>

                        {editing === tenant.id && (
                          <div className="mt-3 flex flex-wrap items-end gap-3 border border-line bg-card px-3 py-2.5">
                            <label className="block">
                              <span className="eyebrow">{t("tenants.contractPriceLabel")}</span>
                              <Input
                                type="number"
                                min={0}
                                step={10}
                                value={draft.contract_price_eur}
                                onChange={(e) => setDraft({ ...draft, contract_price_eur: Number(e.target.value) })}
                                className="mt-1 w-28"
                              />
                            </label>
                            {draft.contract_price_eur > 0 && (
                              <span className="pb-2 text-xs text-tertiary">
                                {t("tenants.creditsEquivalent", { count: previewCredits(draft.contract_price_eur) })}
                              </span>
                            )}
                            <Button
                              variant="primary"
                              size="sm"
                              onClick={() => openBillingPreview(tenant)}
                              disabled={savingId === tenant.id || draft.contract_price_eur === tenant.billing.contract_price_eur}
                              className="ml-auto"
                            >
                              {t("tenants.reviewChange")}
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

      <Modal
        open={!!suspendTarget}
        onClose={() => {
          setSuspendTarget(null);
          setSuspendError("");
        }}
        title={suspendTarget ? t("tenants.suspendModalTitle", { name: suspendTarget.name }) : undefined}
        className="w-full max-w-sm"
      >
        {suspendTarget && (
          <div className="space-y-4 p-5">
            <p className="text-sm text-secondary">{t("tenants.suspendModalDescription")}</p>

            {suspendError && (
              <div className="border border-danger/30 bg-danger-soft px-3 py-2 text-xs text-danger">{suspendError}</div>
            )}

            <div className="flex justify-end gap-2 pt-2">
              <Button
                variant="secondary"
                onClick={() => {
                  setSuspendTarget(null);
                  setSuspendError("");
                }}
              >
                {t("tenants.suspendModalCancel")}
              </Button>
              <Button variant="danger" onClick={confirmSuspend} disabled={savingId === suspendTarget.id}>
                {savingId === suspendTarget.id && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                {savingId === suspendTarget.id ? t("tenants.suspendModalSuspending") : t("tenants.suspendModalConfirmButton")}
              </Button>
            </div>
          </div>
        )}
      </Modal>

      <Modal
        open={!!previewTarget}
        onClose={() => {
          setPreviewTarget(null);
          setPreviewError("");
        }}
        title={previewTarget ? t("tenants.creditPreviewModalTitle", { name: previewTarget.name }) : undefined}
        className="w-full max-w-sm"
      >
        {previewTarget && (
          <div className="space-y-4 p-5">
            {previewLoading ? (
              <div className="flex items-center justify-center py-6 text-secondary">
                <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                {t("tenants.creditPreviewLoading")}
              </div>
            ) : preview ? (
              <>
                <div className="space-y-1.5 text-sm">
                  <div className="flex justify-between text-secondary">
                    <span>{t("tenants.creditPreviewUsedThisMonth")}</span>
                    <span className="font-medium tabular-nums text-primary">{eur(preview.used_eur)}</span>
                  </div>
                  <div className="flex justify-between text-secondary">
                    <span>{t("tenants.creditPreviewCurrentCap")}</span>
                    <span className="tabular-nums">{eur(preview.current_cap_eur)}</span>
                  </div>
                  <div className="flex justify-between text-secondary">
                    <span>{t("tenants.creditPreviewNewCap")}</span>
                    <span className="font-medium tabular-nums text-primary">
                      {eur(preview.new_cap_eur)} · {t("tenants.creditsEquivalent", { count: preview.new_monthly_credits })}
                    </span>
                  </div>
                </div>

                {preview.would_exceed_cap && (
                  <p className="flex items-start gap-2 border border-warning/30 bg-warning-soft px-3 py-2 text-xs text-warning">
                    <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                    {preview.overage_enabled
                      ? t("tenants.creditPreviewOverageWarning")
                      : t("tenants.creditPreviewCutoffWarning")}
                  </p>
                )}
              </>
            ) : null}

            {previewError && (
              <div className="border border-danger/30 bg-danger-soft px-3 py-2 text-xs text-danger">{previewError}</div>
            )}

            <div className="flex justify-end gap-2 pt-2">
              <Button
                variant="secondary"
                onClick={() => {
                  setPreviewTarget(null);
                  setPreviewError("");
                }}
              >
                {t("tenants.creditPreviewCancel")}
              </Button>
              <Button variant="primary" onClick={confirmBilling} disabled={!preview || savingId === previewTarget.id}>
                {savingId === previewTarget.id && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                {savingId === previewTarget.id ? t("tenants.saving") : t("tenants.creditPreviewConfirmButton")}
              </Button>
            </div>
          </div>
        )}
      </Modal>
    </div>
  );
}

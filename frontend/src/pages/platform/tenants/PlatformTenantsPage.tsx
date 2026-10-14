import { useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import type { TFunction } from "i18next";
import { Loader2, RefreshCw } from "lucide-react";

import { api, type TenantOut } from "@/lib/api";
import Button from "@/components/ui/Button";
import Input from "@/components/ui/Input";
import Tag from "@/components/ui/Tag";
import StatCard from "@/components/ui/StatCard";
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

/**
 * A read-only tenant directory. Configuration belongs to a tenant workspace,
 * which prevents high-impact controls from being applied accidentally while
 * scanning the whole platform.
 */
export default function PlatformTenants() {
  const { t } = useTranslation("platform");
  const [rows, setRows] = useState<TenantOut[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [filter, setFilter] = useState("");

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
    void load();
  }, []);

  return (
    <div>
      <div className="mb-4 flex flex-col gap-4 sm:flex-row sm:flex-wrap sm:items-end">
        <div>
          <p className="eyebrow">{t("tenants.eyebrow")}</p>
          <h1 className="mt-0.5 text-3xl font-extrabold tracking-tight text-primary">{t("tenants.title")}</h1>
        </div>
        <div className="flex min-w-0 max-w-full flex-wrap items-center gap-2 sm:ml-auto">
          <Input value={filter} onChange={(e) => setFilter(e.target.value)} placeholder={t("tenants.filterPlaceholder")} className="min-w-0 w-full sm:w-56" />
          <Button variant="secondary" onClick={load} disabled={loading}>
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            {t("tenants.refresh")}
          </Button>
        </div>
      </div>

      {rows.length > 0 && (
        <div className="mb-6 grid grid-cols-1 divide-y divide-line border border-line md:grid-cols-3 md:divide-x md:divide-y-0">
          <StatCard label={t("tenants.mrr")} value={eur(totals.mrr)} hint={t("tenants.mrrHint")} />
          <StatCard label={t("tenants.providerCost")} value={eur(totals.cogs)} hint={t("tenants.providerCostHint")} />
          <StatCard label={t("tenants.grossMargin")} value={eur(totals.margin)} hint={t("tenants.grossMarginHint")} accent />
        </div>
      )}

      <p className="mb-3 text-xs text-tertiary">{t("tenants.tenantCount", { count: rows.length })}</p>
      {error && <div className="mb-4 border border-danger/30 bg-danger-soft px-4 py-3 text-sm text-danger">{error}</div>}

      {loading ? (
        <div className="flex items-center justify-center py-16 text-secondary"><Loader2 className="mr-2 h-4 w-4 animate-spin" />{t("tenants.loading")}</div>
      ) : rows.length === 0 ? (
        <div className="border border-dashed border-line py-16 text-center">
          <p className="text-sm text-secondary">{t("tenants.noTenantsYet")}</p>
          <p className="mt-1 text-xs text-tertiary">{t("tenants.noTenantsHint")}</p>
        </div>
      ) : (
        <Table minWidth="56rem">
          <THead>
            <TH>{t("tenants.colTenant")}</TH><TH>{t("tenants.colPlan")}</TH><TH align="right">{t("tenants.colUsers")}</TH>
            <TH align="right">{t("tenants.colConversations")}</TH><TH align="right">{t("tenants.colMrr")}</TH><TH>{t("tenants.colStatus")}</TH><TH />
          </THead>
          <tbody>
            {filteredRows.map((tenant) => {
              const badge = profileBadge(t, tenant.sovereignty_profile);
              const queued = tenant.status === "purging";
              return (
                <TRow key={tenant.id} className={tenant.status === "suspended" ? "opacity-60" : undefined}>
                  <TCell><span className="font-medium text-primary">{tenant.name}</span>{" "}<code className="bg-soft px-1.5 py-0.5 font-mono text-[10px] text-tertiary">{tenant.slug}</code></TCell>
                  <TCell>{badge ? <span className="text-xs text-secondary">{badge.level} · {badge.label}</span> : <span className="text-xs text-tertiary">—</span>}</TCell>
                  <TCell align="right" numeric>{compact(tenant.metrics.users)}</TCell>
                  <TCell align="right" numeric>{compact(tenant.metrics.conversations)}</TCell>
                  <TCell align="right" numeric>{tenant.billing.mrr_eur > 0 ? eur(tenant.billing.mrr_eur) : t("tenants.noContractShort")}</TCell>
                  <TCell>{queued ? <Tag variant="danger" dot>{t("tenants.deleteQueued")}</Tag> : tenant.status === "suspended" ? <Tag variant="neutral">{t("tenants.suspended")}</Tag> : <Tag variant="success" dot>{t("tenants.active")}</Tag>}</TCell>
                  <TCell align="right"><a href={`/platform/tenants/${tenant.id}`} className="rounded-md border border-line px-2.5 py-1.5 text-xs font-medium text-secondary hover:bg-hover hover:text-primary">Open workspace</a></TCell>
                </TRow>
              );
            })}
          </tbody>
        </Table>
      )}

      <p className="mt-6 text-[11px] leading-relaxed text-tertiary">These are aggregate counts only. Select a tenant to view or change its platform settings.</p>
    </div>
  );
}

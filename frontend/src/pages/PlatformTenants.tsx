import { useEffect, useState } from "react";
import {
  Building2,
  Euro,
  FileText,
  Loader2,
  MessageSquare,
  Pause,
  Play,
  RefreshCw,
  Users,
} from "lucide-react";

import AdminPageHeader from "@/components/admin/AdminPageHeader";
import { api, type TenantOut, type TenantStatus } from "@/lib/api";

const eur = (n: number) =>
  new Intl.NumberFormat(undefined, { style: "currency", currency: "EUR", maximumFractionDigits: 2 }).format(n);

const PROFILE_BADGE: Record<string, { label: string; level: string; className: string }> = {
  eu_sovereign: {
    label: "EU Sovereign",
    level: "L3",
    className: "border-emerald-500/30 bg-emerald-500/10 text-emerald-500",
  },
  frontier_eu_resident: {
    label: "Frontier",
    level: "L2",
    className: "border-amber-500/30 bg-amber-500/10 text-amber-500",
  },
};

function compact(n: number) {
  return new Intl.NumberFormat(undefined, { notation: "compact" }).format(n);
}

function relativeDate(iso: string | null) {
  if (!iso) return "never";
  const days = Math.floor((Date.now() - new Date(iso).getTime()) / 86_400_000);
  if (days === 0) return "today";
  if (days === 1) return "yesterday";
  if (days < 30) return `${days}d ago`;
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

  const totals = rows.reduce(
    (a, t) => ({
      mrr: a.mrr + t.billing.mrr_eur,
      cogs: a.cogs + t.billing.cogs_30d_eur,
      margin: a.margin + t.billing.margin_eur,
    }),
    { mrr: 0, cogs: 0, margin: 0 },
  );

  async function load() {
    setLoading(true);
    setError("");
    try {
      setRows(await api.listTenants());
    } catch (err) {
      setError((err as Error).message || "Failed to load tenants");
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
      setError((err as Error).message || "Failed to update pricing");
    } finally {
      setSavingId(null);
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
      setError((err as Error).message || "Failed to update tenant");
    } finally {
      setSavingId(null);
    }
  }

  return (
    <div className="mx-auto max-w-5xl">
      <AdminPageHeader
        title="Tenants"
        description="Customer organisations on this deployment"
        icon={Building2}
        iconColor="text-amber-500"
        iconBg="bg-amber-500/10"
      />

      {rows.length > 0 && (
        <div className="mb-5 grid grid-cols-3 gap-3">
          {[
            { label: "MRR", value: eur(totals.mrr), hint: "Recurring revenue across all tenants" },
            { label: "Provider cost (30d)", value: eur(totals.cogs), hint: "What inference actually cost you" },
            { label: "Gross margin", value: eur(totals.margin), hint: "MRR minus provider cost" },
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
          {rows.length} tenant{rows.length === 1 ? "" : "s"} · usage over the last 30 days
        </p>
        <button
          onClick={load}
          disabled={loading}
          className="inline-flex items-center gap-1.5 rounded-lg border border-line/60 px-2.5 py-1.5 text-xs text-secondary transition hover:bg-hover hover:text-primary disabled:opacity-50"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
          Refresh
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
          Loading…
        </div>
      ) : rows.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-line/60 py-16 text-center">
          <Building2 className="mx-auto mb-3 h-6 w-6 text-tertiary" />
          <p className="text-sm text-secondary">No tenants yet</p>
          <p className="mt-1 text-xs text-tertiary">
            Provisioned customers will appear here.
          </p>
        </div>
      ) : (
        <div className="space-y-2">
          {rows.map((t) => {
            const suspended = t.status === "suspended";
            const badge = PROFILE_BADGE[t.sovereignty_profile];
            return (
              <div
                key={t.id}
                className={`rounded-xl border border-line/60 bg-card px-4 py-3 transition ${
                  suspended ? "opacity-60" : ""
                }`}
              >
                <div className="flex items-start justify-between gap-4">
                  <div className="min-w-0">
                    <div className="flex items-center gap-2">
                      <span className="truncate text-sm font-medium text-primary">{t.name}</span>
                      <code className="rounded bg-soft px-1.5 py-0.5 font-mono text-[10px] text-tertiary">
                        {t.slug}
                      </code>
                      {suspended && (
                        <span className="rounded-full border border-line bg-soft px-2 py-0.5 text-[10px] uppercase tracking-wide text-tertiary">
                          suspended
                        </span>
                      )}
                      {badge && (
                        <span
                          className={`rounded-full border px-2 py-0.5 text-[10px] font-medium ${badge.className}`}
                          title={
                            badge.level === "L3"
                              ? "EU jurisdiction — CLOUD Act immune"
                              : "EU data residency, US jurisdiction"
                          }
                        >
                          {badge.level} · {badge.label}
                        </span>
                      )}
                    </div>

                    <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1.5">
                      <Metric icon={Users} value={compact(t.metrics.users)} label="Users" />
                      <Metric
                        icon={MessageSquare}
                        value={compact(t.metrics.conversations)}
                        label="Conversations"
                      />
                      <Metric
                        icon={FileText}
                        value={compact(t.metrics.documents)}
                        label="Knowledge sources"
                      />
                      <span className="text-xs tabular-nums text-secondary" title="Tokens, last 30 days">
                        {compact(t.metrics.tokens_30d)} tok
                      </span>
                      <span className="text-xs tabular-nums text-secondary" title="Estimated spend, last 30 days">
                        ${t.metrics.cost_30d_usd.toFixed(2)}
                      </span>
                      <span className="text-[11px] text-tertiary">
                        active {relativeDate(t.metrics.last_activity_at)}
                      </span>
                    </div>
                  </div>

                  <div className="flex shrink-0 items-center gap-2">
                  <button
                    onClick={() => {
                      setEditing(editing === t.id ? null : t.id);
                      setDraft({
                        platform_fee_eur: t.billing.platform_fee_eur,
                        seat_price_eur: t.billing.seat_price_eur,
                        plus_allowance_eur_per_seat: t.billing.plus_allowance_eur_per_seat,
                        pro_allowance_eur_per_seat: t.billing.pro_allowance_eur_per_seat,
                      });
                    }}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-line/60 px-2.5 py-1.5 text-xs text-secondary transition hover:bg-hover hover:text-primary"
                  >
                    <Euro className="h-3.5 w-3.5" />
                    Pricing
                  </button>
                  <button
                    onClick={() => setStatus(t.id, suspended ? "active" : "suspended")}
                    disabled={savingId === t.id}
                    className={`inline-flex shrink-0 items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs transition disabled:opacity-50 ${
                      suspended
                        ? "border-success/30 text-success hover:bg-success-soft"
                        : "border-line/60 text-secondary hover:bg-hover hover:text-primary"
                    }`}
                  >
                    {savingId === t.id ? (
                      <Loader2 className="h-3.5 w-3.5 animate-spin" />
                    ) : suspended ? (
                      <Play className="h-3.5 w-3.5" />
                    ) : (
                      <Pause className="h-3.5 w-3.5" />
                    )}
                    {suspended ? "Reactivate" : "Suspend"}
                  </button>
                  </div>
                </div>

                {/* Revenue line: what they pay, against what they cost. */}
                <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 border-t border-line/40 pt-2 text-xs">
                  {t.billing.mrr_eur > 0 ? (
                    <>
                      <span className="font-medium tabular-nums text-primary">
                        {eur(t.billing.mrr_eur)}/mo
                      </span>
                      <span className="text-tertiary">
                        {eur(t.billing.platform_fee_eur)} + {t.billing.seats} ×{" "}
                        {eur(t.billing.seat_price_eur)}
                      </span>
                      <span className="text-tertiary">−{eur(t.billing.cogs_30d_eur)} cost</span>
                      {t.billing.min_margin_pct !== null && (
                        <span
                          className="text-tertiary"
                          title={`If every seat spent its full Plus + Pro allowance, cost would be ${eur(t.billing.max_cogs_eur)}`}
                        >
                          floor ≥{t.billing.min_margin_pct}%
                        </span>
                      )}
                      <span
                        className={`font-medium tabular-nums ${
                          t.billing.margin_eur >= 0 ? "text-success" : "text-danger"
                        }`}
                      >
                        {eur(t.billing.margin_eur)}
                        {t.billing.margin_pct !== null && ` (${t.billing.margin_pct}%)`}
                      </span>
                    </>
                  ) : (
                    <span className="text-tertiary">
                      No contract set · costs {eur(t.billing.cogs_30d_eur)} to serve
                    </span>
                  )}
                </div>

                {editing === t.id && (
                  <div className="mt-2 flex flex-wrap items-end gap-3 rounded-lg border border-line/60 bg-canvas px-3 py-2.5">
                    <label className="block">
                      <span className="text-[10px] uppercase tracking-wide text-tertiary">
                        Platform fee €/mo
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
                        Per seat €/mo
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
                        Plus €/seat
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
                        title="Moderately-priced models (haiku, luna, glm-5.2, medium, sonnet). 0 = unlimited."
                      />
                    </label>
                    <label className="block">
                      <span className="text-[10px] uppercase tracking-wide text-tertiary">
                        Pro €/seat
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
                        title="The most expensive models (terra, opus, gpt-sol, fable-5). 0 = unlimited."
                      />
                    </label>
                    {/* Worst case, not expected case: this is the number that
                        makes the seat price safe to quote. */}
                    {(() => {
                      const mrr =
                        draft.platform_fee_eur + t.billing.seats * draft.seat_price_eur;
                      const worst =
                        t.billing.seats *
                        (draft.plus_allowance_eur_per_seat + draft.pro_allowance_eur_per_seat);
                      return (
                        <span className="pb-1 text-xs text-tertiary">
                          {eur(mrr)}/mo · worst case {eur(worst)} cost
                          {mrr > 0 && ` · ≥${Math.round((100 * (mrr - worst)) / mrr)}% margin`}
                        </span>
                      );
                    })()}
                    <button
                      onClick={() => saveBilling(t.id)}
                      disabled={savingId === t.id}
                      className="ml-auto rounded-lg bg-brand px-3 py-1.5 text-xs font-medium text-white transition hover:bg-brand-hover disabled:opacity-50"
                    >
                      {savingId === t.id ? "Saving…" : "Save"}
                    </button>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}

      <p className="mt-6 text-[11px] leading-relaxed text-tertiary">
        These are aggregate counts only. The platform console cannot read customer
        content — messages, documents, memories and user emails never leave a
        tenant's boundary.
      </p>
    </div>
  );
}

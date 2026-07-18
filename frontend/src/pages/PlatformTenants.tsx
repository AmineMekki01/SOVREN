import { useEffect, useState } from "react";
import {
  Building2,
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

/** Sovereignty profile shown as the jurisdiction it means, not the raw enum.
 *  L2 vs L3 is the distinction the product is sold on, so the console states
 *  it the same way the customer-facing settings page does. */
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

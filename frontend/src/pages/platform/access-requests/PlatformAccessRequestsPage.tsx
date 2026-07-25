import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import type { TFunction } from "i18next";
import { Inbox, Loader2, Mail, RefreshCw } from "lucide-react";

import AdminPageHeader from "@/pages/admin/shared/AdminPageHeader";
import {
  api,
  type AccessRequestOut,
  type AccessRequestStatus,
} from "@/lib/api";

const STATUSES: AccessRequestStatus[] = ["new", "contacted", "provisioned", "declined"];

const STATUS_STYLE: Record<AccessRequestStatus, string> = {
  new: "border-brand/30 bg-brand-soft text-brand",
  contacted: "border-warning/30 bg-warning-soft text-warning",
  provisioned: "border-success/30 bg-success-soft text-success",
  declined: "border-line bg-soft text-tertiary",
};

function statusLabel(t: TFunction, status: AccessRequestStatus | "all"): string {
  const labels: Record<AccessRequestStatus | "all", string> = {
    all: t("accessRequests.statusAll"),
    new: t("accessRequests.statusNew"),
    contacted: t("accessRequests.statusContacted"),
    provisioned: t("accessRequests.statusProvisioned"),
    declined: t("accessRequests.statusDeclined"),
  };
  return labels[status];
}

function formatDate(iso: string) {
  return new Date(iso).toLocaleString(undefined, {
    day: "2-digit",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export default function PlatformAccessRequests() {
  const { t } = useTranslation("platform");
  const [rows, setRows] = useState<AccessRequestOut[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [filter, setFilter] = useState<AccessRequestStatus | "all">("all");
  const [savingId, setSavingId] = useState<string | null>(null);

  async function load() {
    setLoading(true);
    setError("");
    try {
      setRows(await api.listAccessRequests(filter === "all" ? undefined : filter));
    } catch (err) {
      setError((err as Error).message || t("accessRequests.loadFailed"));
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [filter]);

  async function setStatus(id: string, status: AccessRequestStatus) {
    setSavingId(id);
    try {
      const updated = await api.updateAccessRequestStatus(id, status);
      setRows((rs) =>
        filter === "all" || updated.status === filter
          ? rs.map((r) => (r.id === id ? updated : r))
          : rs.filter((r) => r.id !== id)
      );
    } catch (err) {
      setError((err as Error).message || t("accessRequests.updateStatusFailed"));
    } finally {
      setSavingId(null);
    }
  }

  const newCount = rows.filter((r) => r.status === "new").length;

  return (
    <div className="mx-auto max-w-5xl">
      <AdminPageHeader
        title={t("accessRequests.title")}
        description={t("accessRequests.description")}
        icon={Inbox}
        iconColor="text-brand"
        iconBg="bg-brand/10"
      />

      {error && (
        <div className="mb-4 rounded-lg border border-danger/30 bg-danger-soft px-4 py-3 text-sm text-danger">
          {error}
        </div>
      )}

      <div className="mb-5 flex flex-wrap items-center gap-2">
        {(["all", ...STATUSES] as const).map((s) => (
          <button
            key={s}
            onClick={() => setFilter(s)}
            className={`rounded-full border px-3 py-1.5 text-xs capitalize transition-colors ${
              filter === s
                ? "border-brand-border bg-brand-soft text-brand"
                : "border-line/60 text-secondary hover:text-primary"
            }`}
          >
            {statusLabel(t, s)}
            {s === "new" && newCount > 0 && filter === "all" ? ` (${newCount})` : ""}
          </button>
        ))}
        <button
          onClick={load}
          className="ml-auto inline-flex items-center gap-1.5 rounded-full border border-line/60 px-3 py-1.5 text-xs text-secondary transition-colors hover:text-primary"
        >
          <RefreshCw className={`h-3 w-3 ${loading ? "animate-spin" : ""}`} />
          {t("accessRequests.refresh")}
        </button>
      </div>

      {loading ? (
        <div className="flex items-center justify-center py-16 text-secondary">
          <Loader2 className="mr-2 h-4 w-4 animate-spin" />
          {t("accessRequests.loading")}
        </div>
      ) : rows.length === 0 ? (
        <div className="rounded-2xl border border-line/60 bg-card px-6 py-16 text-center">
          <Inbox className="mx-auto h-8 w-8 text-tertiary" />
          <p className="mt-4 text-sm text-secondary">
            {filter === "all"
              ? t("accessRequests.noRequestsYet")
              : t("accessRequests.noRequestsWithStatus", { status: statusLabel(t, filter) })}
          </p>
          <p className="mt-1 text-xs text-tertiary">
            {t("accessRequests.requestsLandHint")}
          </p>
        </div>
      ) : (
        <div className="space-y-3">
          {rows.map((r) => (
            <article
              key={r.id}
              className="rounded-2xl border border-line/60 bg-card p-5 shadow-sm"
            >
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <h2 className="text-sm font-semibold text-primary">{r.company}</h2>
                    <span
                      className={`rounded-full border px-2 py-0.5 text-[10px] uppercase tracking-wide ${STATUS_STYLE[r.status]}`}
                    >
                      {statusLabel(t, r.status)}
                    </span>
                    <span className="rounded-full border border-line/60 px-2 py-0.5 text-[10px] uppercase tracking-wide text-tertiary">
                      {r.locale}
                    </span>
                  </div>
                  <p className="mt-1 text-sm text-secondary">
                    {r.full_name}
                    {r.job_title ? ` · ${r.job_title}` : ""}
                  </p>
                  <a
                    href={`mailto:${r.email}?subject=${encodeURIComponent(
                      `Sovren — ${r.company}`
                    )}`}
                    className="mt-1 inline-flex items-center gap-1.5 text-sm text-brand hover:underline"
                  >
                    <Mail className="h-3.5 w-3.5" />
                    {r.email}
                  </a>
                </div>
                <span className="text-xs text-tertiary">{formatDate(r.created_at)}</span>
              </div>

              {r.message && (
                <p className="mt-4 whitespace-pre-wrap rounded-xl border border-line/50 bg-canvas px-4 py-3 text-sm text-secondary">
                  {r.message}
                </p>
              )}

              <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-line/50 pt-4">
                <span className="text-xs text-tertiary">{t("accessRequests.markAs")}</span>
                {STATUSES.filter((s) => s !== r.status).map((s) => (
                  <button
                    key={s}
                    disabled={savingId === r.id}
                    onClick={() => setStatus(r.id, s)}
                    className="rounded-full border border-line/60 px-3 py-1 text-xs capitalize text-secondary transition-colors hover:border-brand-border hover:text-brand disabled:opacity-50"
                  >
                    {statusLabel(t, s)}
                  </button>
                ))}
                {savingId === r.id && (
                  <Loader2 className="h-3.5 w-3.5 animate-spin text-tertiary" />
                )}
              </div>
            </article>
          ))}
        </div>
      )}
    </div>
  );
}

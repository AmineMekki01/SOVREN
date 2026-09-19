import { useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import type { TFunction } from "i18next";
import { Check, Copy, Eye, EyeOff, Flag, Loader2, RefreshCw } from "lucide-react";

import AdminPageHeader from "@/pages/admin/shared/AdminPageHeader";
import {
  api,
  type IssueReportStatus,
  type PlatformIssueReportOut,
} from "@/lib/api";

const STATUSES: IssueReportStatus[] = ["open", "investigating", "resolved", "closed"];

const STATUS_STYLE: Record<IssueReportStatus, string> = {
  open: "border-brand/30 bg-brand-soft text-brand",
  investigating: "border-warning/30 bg-warning-soft text-warning",
  resolved: "border-success/30 bg-success-soft text-success",
  closed: "border-line bg-soft text-tertiary",
};

function statusLabel(t: TFunction, status: IssueReportStatus | "all"): string {
  const labels: Record<IssueReportStatus | "all", string> = {
    all: t("issueReports.statusAll"),
    open: t("issueReports.statusOpen"),
    investigating: t("issueReports.statusInvestigating"),
    resolved: t("issueReports.statusResolved"),
    closed: t("issueReports.statusClosed"),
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

export default function PlatformIssueReports() {
  const { t } = useTranslation("platform");
  const [rows, setRows] = useState<PlatformIssueReportOut[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [filter, setFilter] = useState<IssueReportStatus | "all">("all");
  const [savingId, setSavingId] = useState<string | null>(null);
  const [tenantQuery, setTenantQuery] = useState("");
  const [copiedId, setCopiedId] = useState<string | null>(null);

  async function load() {
    setLoading(true);
    setError("");
    try {
      setRows(await api.listPlatformIssueReports(filter === "all" ? undefined : filter));
    } catch (err) {
      setError((err as Error).message || t("issueReports.loadFailed"));
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [filter]);

  async function setStatus(id: string, status: IssueReportStatus) {
    setSavingId(id);
    try {
      const updated = await api.updatePlatformIssueReportStatus(id, status);
      setRows((rs) =>
        filter === "all" || updated.status === filter
          ? rs.map((r) => (r.id === id ? updated : r))
          : rs.filter((r) => r.id !== id)
      );
    } catch (err) {
      setError((err as Error).message || t("issueReports.updateStatusFailed"));
    } finally {
      setSavingId(null);
    }
  }

  async function toggleVisibility(id: string, isPublic: boolean) {
    setSavingId(id);
    try {
      const updated = await api.updatePlatformIssueReportVisibility(id, isPublic);
      setRows((rs) => rs.map((r) => (r.id === id ? updated : r)));
    } catch (err) {
      setError((err as Error).message || t("issueReports.updateVisibilityFailed"));
    } finally {
      setSavingId(null);
    }
  }

  const filteredRows = useMemo(() => {
    const q = tenantQuery.trim().toLowerCase();
    if (!q) return rows;
    return rows.filter((r) => r.tenant_name.toLowerCase().includes(q));
  }, [rows, tenantQuery]);

  const openCount = filteredRows.filter((r) => r.status === "open").length;

  async function copyConversationId(id: string) {
    await navigator.clipboard.writeText(id);
    setCopiedId(id);
    setTimeout(() => setCopiedId((current) => (current === id ? null : current)), 1500);
  }

  return (
    <div className="mx-auto max-w-5xl">
      <AdminPageHeader
        title={t("issueReports.title")}
        description={t("issueReports.description")}
        icon={Flag}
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
            {s === "open" && openCount > 0 && filter === "all" ? ` (${openCount})` : ""}
          </button>
        ))}
        <input
          value={tenantQuery}
          onChange={(e) => setTenantQuery(e.target.value)}
          placeholder={t("issueReports.tenantFilterPlaceholder")}
          className="ml-auto w-56 rounded-lg border border-line/60 bg-canvas px-3 py-1.5 text-xs text-primary placeholder:text-tertiary focus:outline-none focus:ring-2 focus:ring-brand/30"
        />
        <button
          onClick={load}
          className="inline-flex items-center gap-1.5 rounded-full border border-line/60 px-3 py-1.5 text-xs text-secondary transition-colors hover:text-primary"
        >
          <RefreshCw className={`h-3 w-3 ${loading ? "animate-spin" : ""}`} />
          {t("issueReports.refresh")}
        </button>
      </div>

      {loading ? (
        <div className="flex items-center justify-center py-16 text-secondary">
          <Loader2 className="mr-2 h-4 w-4 animate-spin" />
          {t("issueReports.loading")}
        </div>
      ) : filteredRows.length === 0 ? (
        <div className="rounded-2xl border border-line/60 bg-card px-6 py-16 text-center">
          <Flag className="mx-auto h-8 w-8 text-tertiary" />
          <p className="mt-4 text-sm text-secondary">
            {tenantQuery.trim()
              ? t("issueReports.noIssuesForTenantFilter")
              : filter === "all"
              ? t("issueReports.noIssuesYet")
              : t("issueReports.noIssuesWithStatus", { status: statusLabel(t, filter) })}
          </p>
          {!tenantQuery.trim() && (
            <p className="mt-1 text-xs text-tertiary">
              {t("issueReports.issuesLandHint")}
            </p>
          )}
        </div>
      ) : (
        <div className="space-y-3">
          {filteredRows.map((r) => (
            <article
              key={r.id}
              className="rounded-2xl border border-line/60 bg-card p-5 shadow-sm"
            >
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <h2 className="text-sm font-semibold text-primary">{r.subject}</h2>
                    <span
                      className={`rounded-full border px-2 py-0.5 text-[10px] uppercase tracking-wide ${STATUS_STYLE[r.status]}`}
                    >
                      {statusLabel(t, r.status)}
                    </span>
                    {r.is_public && (
                      <span className="flex items-center gap-1 rounded-full border border-brand/30 bg-brand-soft px-2 py-0.5 text-[10px] uppercase tracking-wide text-brand">
                        <Eye className="h-2.5 w-2.5" />
                        {t("issueReports.knownIssue")}
                      </span>
                    )}
                  </div>
                  <p className="mt-1 text-sm text-secondary">
                    {r.tenant_name} · {r.reported_by_email}
                  </p>
                  <a href={`/platform/tenants/${r.tenant_id}`} className="mt-1 inline-block text-xs font-medium text-brand hover:underline">Open tenant settings</a>
                  {r.conversation_id && (
                    <button
                      onClick={() => copyConversationId(r.conversation_id!)}
                      title={t("issueReports.copyConversationIdHint")}
                      className="mt-1.5 inline-flex items-center gap-1.5 rounded-md border border-line/60 bg-canvas px-2 py-0.5 font-mono text-[10px] text-tertiary transition-colors hover:text-secondary"
                    >
                      {copiedId === r.conversation_id ? (
                        <Check className="h-2.5 w-2.5 text-success" />
                      ) : (
                        <Copy className="h-2.5 w-2.5" />
                      )}
                      {t("issueReports.conversationIdLabel")} {r.conversation_id.slice(0, 8)}
                    </button>
                  )}
                </div>
                <span className="text-xs text-tertiary">{formatDate(r.created_at)}</span>
              </div>

              <p className="mt-4 whitespace-pre-wrap rounded-xl border border-line/50 bg-canvas px-4 py-3 text-sm text-secondary">
                {r.description}
              </p>

              <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-line/50 pt-4">
                <span className="text-xs text-tertiary">{t("issueReports.markAs")}</span>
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
                <span className="mx-1 h-4 w-px bg-line/60" />
                <button
                  disabled={savingId === r.id}
                  onClick={() => toggleVisibility(r.id, !r.is_public)}
                  className="inline-flex items-center gap-1.5 rounded-full border border-line/60 px-3 py-1 text-xs text-secondary transition-colors hover:border-brand-border hover:text-brand disabled:opacity-50"
                >
                  {r.is_public ? (
                    <>
                      <EyeOff className="h-3 w-3" />
                      {t("issueReports.unpublishAsKnownIssue")}
                    </>
                  ) : (
                    <>
                      <Eye className="h-3 w-3" />
                      {t("issueReports.publishAsKnownIssue")}
                    </>
                  )}
                </button>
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

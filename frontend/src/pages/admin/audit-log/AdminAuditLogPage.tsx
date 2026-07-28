import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { History, RefreshCw, ChevronLeft, ChevronRight } from "lucide-react";
import { api, type AuditLogEntry, type DbUser } from "@/lib/api";
import { formatUserLabel } from "@/pages/admin/agents/agentUtils";
import AdminPageHeader from "@/pages/admin/shared/AdminPageHeader";

const KNOWN_ACTIONS = [
  "secret.create",
  "secret.rotate",
  "secret.delete",
  "connector.create",
  "connector.delete",
  "agent.publish",
];

const PAGE_SIZE = 20;

function timeAgo(nowLabel: string, iso: string): string {
  const diff = Date.now() - new Date(iso).getTime();
  const mins = Math.floor(diff / 60000);
  if (mins < 1) return nowLabel;
  if (mins < 60) return `${mins}m ago`;
  const hours = Math.floor(mins / 60);
  if (hours < 24) return `${hours}h ago`;
  const days = Math.floor(hours / 24);
  return `${days}d ago`;
}

export default function AdminAuditLog() {
  const { t } = useTranslation("admin");
  const [entries, setEntries] = useState<AuditLogEntry[]>([]);
  const [loading, setLoading] = useState(true);
  const [pageLoading, setPageLoading] = useState(false);
  const [hasMore, setHasMore] = useState(false);
  const [page, setPage] = useState(0);
  const [error, setError] = useState("");
  const [actionFilter, setActionFilter] = useState<string>("");
  const [actorFilter, setActorFilter] = useState<string>("");
  const [users, setUsers] = useState<DbUser[]>([]);

  const refresh = useCallback(async (action: string, actorEmail: string, pageNum: number) => {
    setPageLoading(true);
    try {
      const params: { action?: string; actor_email?: string; skip: number; limit: number } = {
        skip: pageNum * PAGE_SIZE, limit: PAGE_SIZE,
      };
      if (action) params.action = action;
      if (actorEmail) params.actor_email = actorEmail;
      const result = await api.getAuditLog(params);
      setEntries(result);
      setHasMore(result.length === PAGE_SIZE);
      setError("");
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : t("auditLog.loadFailed"));
    } finally {
      setLoading(false);
      setPageLoading(false);
    }
  }, [t]);

  const setFilters = (action: string, actorEmail: string) => {
    setActionFilter(action);
    setActorFilter(actorEmail);
    setPage(0);
  };

  useEffect(() => {
    api.listUsers().then(setUsers).catch(() => {});
  }, []);

  useEffect(() => {
    refresh(actionFilter, actorFilter, page);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [actionFilter, actorFilter, page]);

  return (
    <div>
      <AdminPageHeader
        title={t("auditLog.title")}
        description={t("auditLog.description")}
        icon={History}
        iconColor="text-brand"
        iconBg="bg-brand/10"
      >
        <button
          onClick={() => refresh(actionFilter, actorFilter, page)}
          className="flex items-center gap-2 rounded-xl border border-line/60 bg-card px-3 py-2 text-sm text-secondary transition hover:bg-hover hover:text-primary"
        >
          <RefreshCw className="h-4 w-4" />
          {t("auditLog.refresh")}
        </button>
      </AdminPageHeader>

      <div className="mb-3 flex flex-wrap items-center gap-3">
        <select
          value={actorFilter}
          onChange={(e) => setFilters(actionFilter, e.target.value)}
          className="rounded-lg border border-line/60 bg-card px-3 py-1.5 text-xs text-secondary focus:outline-none focus:ring-2 focus:ring-brand/30"
        >
          <option value="">{t("auditLog.allActors")}</option>
          {users.map((u) => (
            <option key={u.id} value={u.email}>
              {formatUserLabel(u)}
            </option>
          ))}
        </select>

        <div className="flex flex-wrap items-center gap-2">
          <button
            onClick={() => setFilters("", actorFilter)}
            className={`rounded-full border px-3 py-1 text-xs transition-colors ${
              actionFilter === ""
                ? "border-brand-border bg-brand-soft text-brand"
                : "border-line/60 text-secondary hover:text-primary"
            }`}
          >
            {t("auditLog.allActions")}
          </button>
          {KNOWN_ACTIONS.map((action) => (
            <button
              key={action}
              onClick={() => setFilters(action, actorFilter)}
              className={`rounded-full border px-3 py-1 text-xs font-mono transition-colors ${
                actionFilter === action
                  ? "border-brand-border bg-brand-soft text-brand"
                  : "border-line/60 text-secondary hover:text-primary"
              }`}
            >
              {action}
            </button>
          ))}
        </div>
      </div>

      {error && (
        <div className="mb-4 rounded-lg border border-danger/30 bg-danger-soft px-4 py-3 text-sm text-danger">
          {error}
        </div>
      )}

      {loading ? (
        <div className="flex items-center justify-center py-8 text-secondary">
          <RefreshCw className="mr-2 h-4 w-4 animate-spin" />
          {t("auditLog.loading")}
        </div>
      ) : entries.length > 0 ? (
        <div className="overflow-x-auto rounded-2xl border border-line/60 bg-card shadow-sm">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-line/60 text-left text-[10px] font-semibold uppercase tracking-wide text-tertiary">
                <th className="px-4 py-2.5">{t("auditLog.columnWhen")}</th>
                <th className="px-4 py-2.5">{t("auditLog.columnActor")}</th>
                <th className="px-4 py-2.5">{t("auditLog.columnAction")}</th>
                <th className="px-4 py-2.5">{t("auditLog.columnTarget")}</th>
              </tr>
            </thead>
            <tbody>
              {entries.map((entry) => (
                <tr key={entry.id} className="border-b border-line/40 last:border-0">
                  <td className="whitespace-nowrap px-4 py-2.5 text-xs text-tertiary" title={entry.created_at}>
                    {timeAgo(t("support.justNow"), entry.created_at)}
                  </td>
                  <td className="px-4 py-2.5 text-secondary">{entry.actor_email}</td>
                  <td className="px-4 py-2.5 font-mono text-xs text-primary">{entry.action}</td>
                  <td className="px-4 py-2.5 text-secondary">
                    <span className="text-tertiary">{entry.target_type}</span>
                    {entry.target_id && <span className="ml-1 font-mono text-xs">{entry.target_id}</span>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}

      {!loading && (entries.length > 0 || page > 0) && (
        <div className="mt-3 flex items-center justify-between">
          <span className="text-xs text-tertiary">{t("auditLog.pageLabel", { page: page + 1 })}</span>
          <div className="flex items-center gap-2">
            <button
              onClick={() => setPage((p) => Math.max(0, p - 1))}
              disabled={page === 0 || pageLoading}
              className="flex items-center gap-1 rounded-lg border border-line px-2.5 py-1.5 text-xs text-secondary hover:bg-hover/70 transition disabled:opacity-40 disabled:hover:bg-transparent disabled:cursor-not-allowed"
            >
              <ChevronLeft className="h-3.5 w-3.5" />
              {t("auditLog.prevPage")}
            </button>
            <button
              onClick={() => setPage((p) => p + 1)}
              disabled={!hasMore || pageLoading}
              className="flex items-center gap-1 rounded-lg border border-line px-2.5 py-1.5 text-xs text-secondary hover:bg-hover/70 transition disabled:opacity-40 disabled:hover:bg-transparent disabled:cursor-not-allowed"
            >
              {t("auditLog.nextPage")}
              <ChevronRight className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>
      )}

      {!loading && entries.length === 0 && (
        <div className="rounded-2xl border border-line/60 bg-card p-8 text-center text-sm text-tertiary">
          {t("auditLog.empty")}
        </div>
      )}
    </div>
  );
}

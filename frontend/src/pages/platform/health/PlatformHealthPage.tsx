import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import type { TFunction } from "i18next";
import {
  Activity,
  Database,
  RefreshCw,
  AlertTriangle,
  CheckCircle2,
  XCircle,
  Layers,
} from "lucide-react";
import { api, type PlatformStatus } from "@/lib/api";
import AdminPageHeader from "@/pages/admin/shared/AdminPageHeader";

function ServiceCard({
  name,
  icon: Icon,
  health,
  t,
}: {
  name: string;
  icon: typeof Database;
  health: { status: string; detail?: string; collections?: number };
  t: TFunction;
}) {
  const ok = health.status === "ok";
  return (
    <div className="rounded-2xl border border-line/60 bg-card p-5 shadow-sm backdrop-blur-sm transition hover:border-line">
      <div className="flex items-center justify-between mb-3">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-hover ring-1 ring-line/60">
            <Icon className="h-5 w-5 text-secondary" />
          </div>
          <div>
            <p className="text-sm font-medium text-primary capitalize">{name}</p>
            {health.collections !== undefined && (
              <p className="text-[11px] text-tertiary">{t("health.collectionsCount", { count: health.collections })}</p>
            )}
          </div>
        </div>
        {ok ? (
          <CheckCircle2 className="h-5 w-5 text-success" />
        ) : (
          <XCircle className="h-5 w-5 text-danger" />
        )}
      </div>
      <div className="flex items-center gap-2">
        <span
          className={`text-xs font-semibold uppercase tracking-wide ${
            ok ? "text-success" : "text-danger"
          }`}
        >
          {ok ? t("health.operational") : t("health.down")}
        </span>
        {!ok && health.detail && (
          <span className="text-[11px] text-tertiary truncate" title={health.detail}>
            — {health.detail}
          </span>
        )}
      </div>
    </div>
  );
}

function timeAgo(t: TFunction, date: Date | null): string {
  if (!date) return "";
  const diff = Date.now() - date.getTime();
  const mins = Math.floor(diff / 60000);
  if (mins < 1) return t("health.justNow");
  if (mins < 60) return t("health.minutesAgo", { count: mins });
  const hours = Math.floor(mins / 60);
  return t("health.hoursAgo", { count: hours });
}

export default function PlatformHealth() {
  const { t } = useTranslation("platform");
  const [status, setStatus] = useState<PlatformStatus | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [lastUpdated, setLastUpdated] = useState<Date | null>(null);
  const [autoRefresh, setAutoRefresh] = useState(true);

  const refresh = useCallback(async () => {
    try {
      const data = await api.getPlatformStatus();
      setStatus(data);
      setError("");
      setLastUpdated(new Date());
    } catch (err: unknown) {
      const detail = err instanceof Error ? err.message : t("health.loadFailed");
      setError(detail);
    } finally {
      setLoading(false);
    }
  }, [t]);

  useEffect(() => {
    refresh();
  }, [refresh]);

  useEffect(() => {
    if (!autoRefresh) return;
    const interval = setInterval(refresh, 300000);
    return () => clearInterval(interval);
  }, [autoRefresh, refresh]);

  const overallOk = status?.status === "ok";

  return (
    <div>
      <AdminPageHeader
        title={t("health.title")}
        description={t("health.description")}
        icon={Activity}
        iconColor="text-brand"
        iconBg="bg-brand/10"
      >
        <button
          onClick={() => setAutoRefresh((s) => !s)}
          className={`flex items-center gap-1.5 text-sm px-3 py-2 rounded-lg border transition ${
            autoRefresh
              ? "bg-brand/10 border-brand/20 text-brand"
              : "bg-card border-line/60 text-secondary hover:bg-hover"
          }`}
        >
          <RefreshCw className={`h-3.5 w-3.5 ${autoRefresh ? "animate-spin" : ""}`} />
          {autoRefresh ? t("health.live") : t("health.paused")}
        </button>
        <button
          onClick={refresh}
          className="flex items-center gap-1.5 text-sm bg-card hover:bg-hover border border-line/60 px-3 py-2 rounded-lg transition"
        >
          <RefreshCw className="h-3.5 w-3.5" />
          {t("health.refresh")}
        </button>
      </AdminPageHeader>

      {error && (
        <div className="mb-6 rounded-lg border border-danger/30 bg-danger-soft px-4 py-3 text-sm text-danger">
          {error}
        </div>
      )}

      {loading && !status ? (
        <div className="flex items-center justify-center py-20 text-secondary">
          <RefreshCw className="mr-2 h-4 w-4 animate-spin" />
          {t("health.loadingStatus")}
        </div>
      ) : status ? (
        <>
          <div
            className={`mb-6 flex items-center gap-3 rounded-2xl border px-5 py-4 ${
              overallOk
                ? "border-success/20 bg-success-soft"
                : "border-warning/20 bg-warning-soft"
            }`}
          >
            {overallOk ? (
              <CheckCircle2 className="h-6 w-6 text-success" />
            ) : (
              <AlertTriangle className="h-6 w-6 text-warning" />
            )}
            <div className="flex-1">
              <p
                className={`text-sm font-semibold ${
                  overallOk ? "text-success" : "text-warning"
                }`}
              >
                {overallOk ? t("health.allOperational") : t("health.someDegraded")}
              </p>
              <p className="text-xs text-tertiary">
                {status.service} · {status.environment}
                {lastUpdated && t("health.updated", { time: timeAgo(t, lastUpdated) })}
              </p>
            </div>
          </div>

          <h2 className="mb-3 text-xs font-semibold uppercase tracking-wider text-tertiary">
            {t("health.infraServicesTitle")}
          </h2>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
            <ServiceCard name="PostgreSQL" icon={Database} health={status.services.database} t={t} />
            <ServiceCard name="Qdrant" icon={Layers} health={status.services.qdrant} t={t} />
            <ServiceCard name="Redis" icon={Activity} health={status.services.redis} t={t} />
          </div>
        </>
      ) : null}
    </div>
  );
}

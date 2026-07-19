import { useCallback, useEffect, useState } from "react";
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
import AdminPageHeader from "@/components/admin/AdminPageHeader";

function ServiceCard({
  name,
  icon: Icon,
  health,
}: {
  name: string;
  icon: typeof Database;
  health: { status: string; detail?: string; collections?: number };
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
              <p className="text-[11px] text-tertiary">{health.collections} collections</p>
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
          {ok ? "Operational" : "Down"}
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

function timeAgo(date: Date | null): string {
  if (!date) return "";
  const diff = Date.now() - date.getTime();
  const mins = Math.floor(diff / 60000);
  if (mins < 1) return "Just now";
  if (mins < 60) return `${mins}m ago`;
  const hours = Math.floor(mins / 60);
  return `${hours}h ago`;
}

export default function PlatformHealth() {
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
      const detail = err instanceof Error ? err.message : "Failed to fetch status";
      setError(detail);
    } finally {
      setLoading(false);
    }
  }, []);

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
        title="Infrastructure Health"
        description="Real-time status of the shared services every tenant runs on"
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
          {autoRefresh ? "Live" : "Paused"}
        </button>
        <button
          onClick={refresh}
          className="flex items-center gap-1.5 text-sm bg-card hover:bg-hover border border-line/60 px-3 py-2 rounded-lg transition"
        >
          <RefreshCw className="h-3.5 w-3.5" />
          Refresh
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
          Loading status…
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
                {overallOk ? "All systems operational" : "Some services are degraded"}
              </p>
              <p className="text-xs text-tertiary">
                {status.service} · {status.environment}
                {lastUpdated && ` · Updated ${timeAgo(lastUpdated)}`}
              </p>
            </div>
          </div>

          <h2 className="mb-3 text-xs font-semibold uppercase tracking-wider text-tertiary">
            Infrastructure Services
          </h2>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
            <ServiceCard name="PostgreSQL" icon={Database} health={status.services.database} />
            <ServiceCard name="Qdrant" icon={Layers} health={status.services.qdrant} />
            <ServiceCard name="Redis" icon={Activity} health={status.services.redis} />
          </div>
        </>
      ) : null}
    </div>
  );
}

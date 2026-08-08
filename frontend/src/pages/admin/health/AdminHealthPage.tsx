import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import type { TFunction } from "i18next";
import {
  Activity,
  RefreshCw,
  AlertTriangle,
  CheckCircle2,
  Clock,
  Plug,
} from "lucide-react";
import { api, type SystemStatus } from "@/lib/api";
import AdminPageHeader from "@/pages/admin/shared/AdminPageHeader";
import Button from "@/components/ui/Button";
import Card from "@/components/ui/Card";
import Tag from "@/components/ui/Tag";
import { Table, THead, TH, TRow, TCell } from "@/components/ui/Table";

const KS_STATUS_VARIANT: Record<string, "success" | "accent" | "neutral" | "danger"> = {
  ready: "success",
  syncing: "accent",
  pending: "neutral",
  error: "danger",
};

function statusLabel(t: TFunction, status: string): string {
  const labels: Record<string, string> = {
    ready: t("health.statusReady"),
    syncing: t("health.statusSyncing"),
    pending: t("health.statusPending"),
    error: t("health.statusError"),
  };
  return labels[status] || status;
}

function timeAgo(t: TFunction, iso: string | null): string {
  if (!iso) return t("health.never");
  const diff = Date.now() - new Date(iso).getTime();
  const mins = Math.floor(diff / 60000);
  if (mins < 1) return t("health.justNow");
  if (mins < 60) return t("health.minutesAgo", { count: mins });
  const hours = Math.floor(mins / 60);
  if (hours < 24) return t("health.hoursAgo", { count: hours });
  const days = Math.floor(hours / 24);
  return t("health.daysAgo", { count: days });
}

export default function AdminHealth() {
  const { t } = useTranslation("admin");
  const [status, setStatus] = useState<SystemStatus | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [lastUpdated, setLastUpdated] = useState<Date | null>(null);
  const [autoRefresh, setAutoRefresh] = useState(true);

  const refresh = useCallback(async () => {
    try {
      const data = await api.getSystemStatus();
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
    const interval = setInterval(refresh, 300000); // 5 minutes, we can change this and addapt, for the moment i will use 5 min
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
        <Button
          variant={autoRefresh ? "primary" : "secondary"}
          onClick={() => setAutoRefresh((s) => !s)}
        >
          <RefreshCw className={`h-3.5 w-3.5 ${autoRefresh ? "animate-spin" : ""}`} />
          {autoRefresh ? t("health.live") : t("health.paused")}
        </Button>
        <Button variant="secondary" onClick={refresh}>
          <RefreshCw className="h-3.5 w-3.5" />
          {t("health.refresh")}
        </Button>
      </AdminPageHeader>

      {error && (
        <div className="mb-6 border border-danger/30 bg-danger-soft px-4 py-3 text-sm text-danger">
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
          {/* Overall banner */}
          <div
            className={`mb-6 flex items-center gap-3 border px-5 py-4 ${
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
                {lastUpdated && t("health.updated", { time: timeAgo(t, lastUpdated.toISOString()) })}
              </p>
            </div>
          </div>

          {/* Knowledge Sources */}
          <p className="eyebrow mb-3">{t("health.knowledgeSourcesTitle")}</p>
          {status.knowledge_sources.length === 0 ? (
            <div className="mb-8 border border-line bg-card p-8 text-center text-sm text-tertiary">
              {t("health.noKnowledgeSources")}
            </div>
          ) : (
            <div className="mb-8 overflow-hidden border border-line bg-card">
              <Table>
                <THead>
                  <TH>{t("health.colName")}</TH>
                  <TH>{t("health.colType")}</TH>
                  <TH>{t("health.colStatus")}</TH>
                  <TH align="right">{t("health.colChunks")}</TH>
                  <TH>{t("health.colConnector")}</TH>
                  <TH>{t("health.colLastSync")}</TH>
                </THead>
                <tbody>
                  {status.knowledge_sources.map((ks) => (
                    <TRow key={ks.id} className="hover:bg-hover">
                      <TCell>
                        <p className="font-medium text-primary">{ks.name}</p>
                        <p className="text-[11px] text-tertiary">{ks.slug}</p>
                      </TCell>
                      <TCell className="capitalize text-secondary">{ks.source_type}</TCell>
                      <TCell>
                        <Tag variant={KS_STATUS_VARIANT[ks.status] || "neutral"}>{statusLabel(t, ks.status)}</Tag>
                      </TCell>
                      <TCell align="right" numeric className="text-secondary">
                        {ks.chunk_count.toLocaleString()}
                      </TCell>
                      <TCell className="text-secondary">
                        {ks.connector_name || <span className="text-tertiary">—</span>}
                      </TCell>
                      <TCell className="text-tertiary">
                        <span className="flex items-center gap-1">
                          <Clock className="h-3 w-3" />
                          {timeAgo(t, ks.last_sync_at)}
                        </span>
                      </TCell>
                    </TRow>
                  ))}
                </tbody>
              </Table>
            </div>
          )}

          {/* Connectors */}
          <p className="eyebrow mb-3">{t("health.connectorsTitle")}</p>
          {status.connectors.length === 0 ? (
            <div className="border border-line bg-card p-8 text-center text-sm text-tertiary">
              {t("health.noConnectorsConfigured")}
            </div>
          ) : (
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
              {status.connectors.map((c) => (
                <Card key={c.id} padding="sm" className="flex items-center gap-3">
                  <div className="flex h-9 w-9 shrink-0 items-center justify-center bg-hover">
                    <Plug className="h-4 w-4 text-secondary" />
                  </div>
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-sm font-medium text-primary">{c.name}</p>
                    <p className="text-[11px] text-tertiary">
                      {c.connector_type} · {c.slug}
                    </p>
                  </div>
                  <CheckCircle2 className="h-4 w-4 shrink-0 text-success" />
                </Card>
              ))}
            </div>
          )}
        </>
      ) : null}
    </div>
  );
}

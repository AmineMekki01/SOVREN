import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate } from "react-router-dom";
import { ChevronLeft, ChevronRight, RefreshCw } from "lucide-react";
import { api, type Notification } from "@/lib/api";
import { getNotificationTarget } from "@/lib/notificationNav";
import Button from "@/components/ui/Button";
import Card from "@/components/ui/Card";
import RichTextBody from "@/components/RichTextBody";

const PAGE_SIZE = 20;

function formatTimestamp(iso: string): string {
  const d = new Date(iso);
  if (isNaN(d.getTime())) return iso;
  return d.toLocaleString(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
}

interface NotificationsListProps {
  category: "admin" | "user";
}

export default function NotificationsList({ category }: NotificationsListProps) {
  const { t } = useTranslation("admin");
  const navigate = useNavigate();
  const [notifications, setNotifications] = useState<Notification[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [page, setPage] = useState(0);
  const [markingAll, setMarkingAll] = useState(false);

  const fetchAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setNotifications(await api.listNotifications({ limit: PAGE_SIZE, offset: page * PAGE_SIZE, category }));
    } catch (e: any) {
      setError(e.message || t("notificationsPage.loadFailed"));
    } finally {
      setLoading(false);
    }
  }, [page, category]);

  useEffect(() => {
    fetchAll();
  }, [fetchAll]);

  async function markRead(id: string) {
    setError(null);
    try {
      await api.markNotificationRead(id);
      setNotifications((ns) => ns.map((n) => (n.id === id ? { ...n, read_at: new Date().toISOString() } : n)));
    } catch (e: any) {
      setError(e.message || t("notificationsPage.markReadFailed"));
    }
  }

  async function markAllRead() {
    setMarkingAll(true);
    setError(null);
    try {
      await api.markAllNotificationsRead({ category });
      await fetchAll();
    } catch (e: any) {
      setError(e.message || t("notificationsPage.markAllReadFailed"));
    } finally {
      setMarkingAll(false);
    }
  }

  if (loading && notifications.length === 0) {
    return (
      <div className="flex items-center justify-center py-20">
        <RefreshCw className="h-5 w-5 animate-spin text-tertiary" />
      </div>
    );
  }

  return (
    <div className="space-y-3">
      <div className="flex items-center justify-end gap-2">
        <Button variant="secondary" onClick={fetchAll}>
          <RefreshCw className="h-3.5 w-3.5" />
          {t("notificationsPage.refresh")}
        </Button>
        <Button variant="secondary" onClick={markAllRead} disabled={markingAll}>
          {t("notificationsPage.markAllRead")}
        </Button>
      </div>

      {error && (
        <div className="flex items-center gap-3 border border-danger/30 bg-danger-soft px-4 py-2.5 text-sm text-danger">
          <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-danger" />
          <span className="flex-1">{error}</span>
          <Button variant="secondary" size="sm" onClick={fetchAll}>
            {t("notificationsPage.retry")}
          </Button>
        </div>
      )}

      <Card padding="sm">
        {!loading && !error && notifications.length === 0 ? (
          <p className="py-8 text-center text-sm text-tertiary">{t("notificationsPage.empty")}</p>
        ) : (
          <div className="divide-y divide-line">
            {notifications.map((n) => (
              <button
                key={n.id}
                onClick={() => {
                  markRead(n.id);
                  const target = getNotificationTarget(n);
                  if (target) navigate(target.pathname, target.state ? { state: target.state } : undefined);
                }}
                className="flex w-full items-start gap-3 py-3 text-left transition hover:bg-hover"
              >
                {n.read_at === null && <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-brand" />}
                <div className="min-w-0 flex-1">
                  <p className="text-sm font-medium text-primary">{n.title}</p>
                  <div className="mt-0.5 text-secondary"><RichTextBody>{n.body}</RichTextBody></div>
                  <p className="mt-1 text-xs text-tertiary">{formatTimestamp(n.created_at)}</p>
                </div>
              </button>
            ))}
          </div>
        )}

        {(page > 0 || notifications.length === PAGE_SIZE) && (
          <div className="mt-2 flex items-center justify-between border-t border-line pt-4">
            <span className="text-xs text-tertiary">{t("notificationsPage.pageLabel", { page: page + 1 })}</span>
            <div className="flex items-center gap-2">
              <Button variant="secondary" size="sm" onClick={() => setPage((p) => Math.max(0, p - 1))} disabled={page === 0}>
                <ChevronLeft className="h-3.5 w-3.5" />
                {t("notificationsPage.prevPage")}
              </Button>
              <Button variant="secondary" size="sm" onClick={() => setPage((p) => p + 1)} disabled={notifications.length < PAGE_SIZE}>
                {t("notificationsPage.nextPage")}
                <ChevronRight className="h-3.5 w-3.5" />
              </Button>
            </div>
          </div>
        )}
      </Card>
    </div>
  );
}

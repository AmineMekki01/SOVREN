import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { ChevronLeft, ChevronRight, RefreshCw } from "lucide-react";
import { api, type Notification } from "@/lib/api";
import AdminPageHeader from "@/pages/admin/shared/AdminPageHeader";
import Button from "@/components/ui/Button";
import Card from "@/components/ui/Card";

const PAGE_SIZE = 20;

function formatTimestamp(iso: string): string {
  const d = new Date(iso);
  if (isNaN(d.getTime())) return iso;
  return d.toLocaleString(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
}

export default function NotificationsPage() {
  const { t } = useTranslation("admin");
  const [notifications, setNotifications] = useState<Notification[]>([]);
  const [loading, setLoading] = useState(true);
  const [page, setPage] = useState(0);
  const [markingAll, setMarkingAll] = useState(false);

  const fetchAll = useCallback(async () => {
    setLoading(true);
    try {
      setNotifications(await api.listNotifications({ limit: PAGE_SIZE, offset: page * PAGE_SIZE }));
    } finally {
      setLoading(false);
    }
  }, [page]);

  useEffect(() => {
    fetchAll();
  }, [fetchAll]);

  async function markRead(id: string) {
    await api.markNotificationRead(id);
    setNotifications((ns) => ns.map((n) => (n.id === id ? { ...n, read_at: new Date().toISOString() } : n)));
  }

  async function markAllRead() {
    setMarkingAll(true);
    try {
      await api.markAllNotificationsRead();
      await fetchAll();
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
    <div className="space-y-6">
      <AdminPageHeader title={t("notificationsPage.title")} description={t("notificationsPage.description")}>
        <Button variant="secondary" onClick={fetchAll}>
          <RefreshCw className="h-3.5 w-3.5" />
          {t("notificationsPage.refresh")}
        </Button>
        <Button variant="secondary" onClick={markAllRead} disabled={markingAll}>
          {t("notificationsPage.markAllRead")}
        </Button>
      </AdminPageHeader>

      <Card padding="sm">
        {notifications.length === 0 ? (
          <p className="py-8 text-center text-sm text-tertiary">{t("notificationsPage.empty")}</p>
        ) : (
          <div className="divide-y divide-line">
            {notifications.map((n) => (
              <button
                key={n.id}
                onClick={() => markRead(n.id)}
                className="flex w-full items-start gap-3 py-3 text-left transition hover:bg-hover"
              >
                {n.read_at === null && <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-brand" />}
                <div className="min-w-0 flex-1">
                  <p className="text-sm font-medium text-primary">{n.title}</p>
                  <p className="mt-0.5 text-sm text-secondary">{n.body}</p>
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

import { useCallback, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate, useSearchParams } from "react-router-dom";
import { Check, RefreshCw, Settings2 } from "lucide-react";

import { api, type Notification, type NotificationPreferences } from "@/lib/api";
import { getNotificationTarget } from "@/lib/notificationNav";
import Button from "@/components/ui/Button";
import Card from "@/components/ui/Card";
import RichTextBody from "@/components/RichTextBody";

const PAGE_SIZE = 20;

function formatTimestamp(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return date.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

interface NotificationsListProps {
  category: "admin" | "user" | "platform";
}

export default function NotificationsList({ category }: NotificationsListProps) {
  const { t } = useTranslation("admin");
  const translate = useRef(t);
  translate.current = t;
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const [notifications, setNotifications] = useState<Notification[]>([]);
  const [nextCursor, setNextCursor] = useState<string | null>(null);
  const [unreadCount, setUnreadCount] = useState(0);
  const [unreadOnly, setUnreadOnly] = useState(false);
  const [selected, setSelected] = useState<Notification | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [markingAll, setMarkingAll] = useState(false);
  const [showPreferences, setShowPreferences] = useState(false);
  const [preferences, setPreferences] = useState<NotificationPreferences | null>(null);
  const [savingPreferences, setSavingPreferences] = useState(false);
  const fetchingOpen = useRef<string | null>(null);

  const fetchFirst = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const inbox = await api.getNotificationInbox({ category, unread_only: unreadOnly, limit: PAGE_SIZE });
      setNotifications(inbox.items);
      setUnreadCount(inbox.unread_count);
      setNextCursor(inbox.next_cursor);
    } catch (cause: unknown) {
      setError(cause instanceof Error ? cause.message : translate.current("notificationsPage.loadFailed"));
    } finally {
      setLoading(false);
    }
  }, [category, unreadOnly]);

  useEffect(() => { void fetchFirst(); }, [fetchFirst]);
  useEffect(() => {
    const onFocus = () => { if (!document.hidden) void fetchFirst(); };
    window.addEventListener("focus", onFocus);
    document.addEventListener("visibilitychange", onFocus);
    return () => {
      window.removeEventListener("focus", onFocus);
      document.removeEventListener("visibilitychange", onFocus);
    };
  }, [fetchFirst]);
  useEffect(() => {
    const openId = searchParams.get("open");
    if (openId) {
      const match = notifications.find((item) => item.id === openId);
      if (match) {
        setSelected(match);
      } else if (!loading && fetchingOpen.current !== openId) {
        fetchingOpen.current = openId;
        void api.getNotification(openId).then((item) => {
          if (item.category === category) setSelected(item);
        }).catch(() => setError(translate.current("notificationsPage.loadFailed")));
      }
    } else {
      fetchingOpen.current = null;
    }
  }, [notifications, searchParams, loading, category]);

  async function loadMore() {
    if (!nextCursor || loadingMore) return;
    setLoadingMore(true);
    try {
      const inbox = await api.getNotificationInbox({ category, unread_only: unreadOnly, limit: PAGE_SIZE, cursor: nextCursor });
      setNotifications((previous) => [...previous, ...inbox.items.filter((item) => !previous.some((old) => old.id === item.id))]);
      setUnreadCount(inbox.unread_count);
      setNextCursor(inbox.next_cursor);
    } catch (cause: unknown) {
      setError(cause instanceof Error ? cause.message : t("notificationsPage.loadFailed"));
    } finally {
      setLoadingMore(false);
    }
  }

  async function openNotification(notification: Notification) {
    setSelected(notification);
    setSearchParams({ open: notification.id });
    if (notification.read_at !== null) return;
    try {
      await api.markNotificationRead(notification.id);
      const readAt = new Date().toISOString();
      setSelected({ ...notification, read_at: readAt });
      setNotifications((items) => unreadOnly
        ? items.filter((item) => item.id !== notification.id)
        : items.map((item) => item.id === notification.id ? { ...item, read_at: readAt } : item));
      if (!notification.resolved_at) setUnreadCount((count) => Math.max(0, count - 1));
      window.dispatchEvent(new Event("notifications:changed"));
    } catch (cause: unknown) {
      setError(cause instanceof Error ? cause.message : t("notificationsPage.markReadFailed"));
    }
  }

  async function markAllRead() {
    setMarkingAll(true);
    setError(null);
    try {
      await api.markAllNotificationsRead({ category });
      window.dispatchEvent(new Event("notifications:changed"));
      await fetchFirst();
    } catch (cause: unknown) {
      setError(cause instanceof Error ? cause.message : t("notificationsPage.markAllReadFailed"));
    } finally {
      setMarkingAll(false);
    }
  }

  async function togglePreferences() {
    const next = !showPreferences;
    setShowPreferences(next);
    if (next && !preferences) {
      try {
        setPreferences(await api.getNotificationPreferences());
      } catch (cause: unknown) {
        setError(cause instanceof Error ? cause.message : t("notificationsPage.loadFailed"));
      }
    }
  }

  async function savePreferences() {
    if (!preferences) return;
    setSavingPreferences(true);
    try {
      setPreferences(await api.updateNotificationPreferences(preferences));
      setShowPreferences(false);
      await fetchFirst();
    } catch (cause: unknown) {
      setError(cause instanceof Error ? cause.message : t("notificationsPage.preferencesSaveFailed"));
    } finally {
      setSavingPreferences(false);
    }
  }

  const target = selected ? getNotificationTarget(selected) : null;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div role="group" aria-label={t("notificationsPage.filterLabel")} className="inline-flex rounded-lg border border-line bg-card p-1">
          <button onClick={() => setUnreadOnly(false)} aria-pressed={!unreadOnly} className={`rounded-md px-3 py-1.5 text-xs ${!unreadOnly ? "bg-ink text-white" : "text-secondary hover:bg-hover"}`}>
            {t("notificationsPage.all")}
          </button>
          <button onClick={() => setUnreadOnly(true)} aria-pressed={unreadOnly} className={`rounded-md px-3 py-1.5 text-xs ${unreadOnly ? "bg-ink text-white" : "text-secondary hover:bg-hover"}`}>
            {t("notificationsPage.unread", { count: unreadCount })}
          </button>
        </div>
        <div className="flex items-center gap-2">
          {category !== "platform" && <Button variant="secondary" size="sm" onClick={() => void togglePreferences()}>
            <Settings2 className="h-3.5 w-3.5" />{t("notificationsPage.preferences")}
          </Button>}
          <Button variant="secondary" size="sm" onClick={() => void fetchFirst()}>
            <RefreshCw className="h-3.5 w-3.5" />{t("notificationsPage.refresh")}
          </Button>
          <Button variant="secondary" size="sm" onClick={() => void markAllRead()} disabled={markingAll || unreadCount === 0}>
            <Check className="h-3.5 w-3.5" />{t("notificationsPage.markAllRead")}
          </Button>
        </div>
      </div>

      {showPreferences && preferences && (
        <Card padding="sm" className="space-y-3">
          <h3 className="text-sm font-semibold text-primary">{t("notificationsPage.preferences")}</h3>
          {([
            ["in_app_announcements", "inAppAnnouncements"],
            ["email_announcements", "emailAnnouncements"],
            ...(category === "admin" ? [["email_credit_alerts", "emailCreditAlerts"]] as const : []),
          ] as const).map(([field, key]) => (
            <label key={field} className="flex items-center gap-2 text-sm text-secondary">
              <input type="checkbox" checked={preferences[field]} onChange={(event) => setPreferences({ ...preferences, [field]: event.target.checked })} />
              {t(`notificationsPage.${key}`)}
            </label>
          ))}
          <p className="text-xs text-tertiary">{t("notificationsPage.essentialNoticeHint")}</p>
          <Button size="sm" onClick={() => void savePreferences()} disabled={savingPreferences}>{t("notificationsPage.savePreferences")}</Button>
        </Card>
      )}

      {error && <div role="alert" className="rounded-lg border border-danger/30 bg-danger-soft px-4 py-2 text-sm text-danger">{error}</div>}

      <Card padding="sm">
        {loading && notifications.length === 0 ? (
          <div className="flex justify-center py-16"><RefreshCw className="h-5 w-5 animate-spin text-tertiary" /></div>
        ) : notifications.length === 0 ? (
          <p className="py-12 text-center text-sm text-tertiary">{t(unreadOnly ? "notificationsPage.noUnread" : "notificationsPage.empty")}</p>
        ) : (
          <div className="divide-y divide-line">
            {notifications.map((notification) => (
              <button
                key={notification.id}
                onClick={() => void openNotification(notification)}
                className="flex w-full items-start gap-3 rounded-md px-2 py-3 text-left transition hover:bg-hover"
              >
                <span className={`mt-1.5 h-2 w-2 shrink-0 rounded-full ${notification.read_at === null && !notification.resolved_at ? "bg-brand" : "bg-transparent"}`} />
                <span className="min-w-0 flex-1">
                  <span className="flex items-center gap-2">
                    <span className="text-sm font-medium text-primary">{notification.title}</span>
                    {notification.priority !== "normal" && <span className="rounded bg-warning-soft px-1.5 py-0.5 text-[10px] text-warning">{t("notificationsPage.important")}</span>}
                    {notification.resolved_at && <span className="rounded bg-hover px-1.5 py-0.5 text-[10px] text-tertiary">{t("notificationsPage.resolved")}</span>}
                  </span>
                  <span className="mt-1 block text-xs text-tertiary">{formatTimestamp(notification.created_at)}</span>
                </span>
              </button>
            ))}
          </div>
        )}
        {nextCursor && (
          <div className="border-t border-line pt-3 text-center">
            <Button variant="secondary" size="sm" onClick={() => void loadMore()} disabled={loadingMore}>{t("notificationsPage.loadMore")}</Button>
          </div>
        )}
      </Card>

      {selected && (
        <Card padding="sm" className="space-y-3" data-testid="notification-detail">
          <div className="flex items-start justify-between gap-3">
            <div>
              <h3 className="text-base font-semibold text-primary">{selected.title}</h3>
              <p className="mt-1 text-xs text-tertiary">{formatTimestamp(selected.created_at)}</p>
            </div>
            <button onClick={() => { setSelected(null); setSearchParams({}); }} className="text-xs text-secondary hover:text-primary">{t("notificationsPage.close")}</button>
          </div>
          <RichTextBody>{selected.body}</RichTextBody>
          {target && (
            <Button size="sm" onClick={() => navigate(target.pathname, target.state ? { state: target.state } : undefined)}>
              {t("notificationsPage.openRelated")}
            </Button>
          )}
        </Card>
      )}
    </div>
  );
}

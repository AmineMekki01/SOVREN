import ViewportPopover from "./ui/ViewportPopover";
import { useCallback, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useNavigate } from "react-router-dom";
import { Bell, RefreshCw } from "lucide-react";

import { api, type Notification } from "@/lib/api";
import { getNotificationTarget } from "@/lib/notificationNav";

const POLL_INTERVAL_MS = 60_000;

function formatTimestamp(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return date.toLocaleString(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
}

interface NotificationBellProps {
  category: "admin" | "user" | "platform";
  viewAllPath: string;
  compact?: boolean;
}

export default function NotificationBell({ category, viewAllPath, compact = false }: NotificationBellProps) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const [notifications, setNotifications] = useState<Notification[]>([]);
  const [unreadCount, setUnreadCount] = useState(0);
  const [error, setError] = useState(false);
  const [open, setOpen] = useState(false);
  const [pendingId, setPendingId] = useState<string | null>(null);
  const ref = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);

  const load = useCallback(async () => {
    try {
      const inbox = await api.getNotificationInbox({ category, unread_only: true, limit: 5 });
      setNotifications(inbox.items);
      setUnreadCount(inbox.unread_count);
      setError(false);
    } catch {
      setError(true);
    }
  }, [category]);

  useEffect(() => {
    void load();
    const interval = setInterval(() => { if (!document.hidden) void load(); }, POLL_INTERVAL_MS);
    const onFocus = () => { if (!document.hidden) void load(); };
    window.addEventListener("focus", onFocus);
    window.addEventListener("notifications:changed", onFocus);
    document.addEventListener("visibilitychange", onFocus);
    return () => {
      clearInterval(interval);
      window.removeEventListener("focus", onFocus);
      window.removeEventListener("notifications:changed", onFocus);
      document.removeEventListener("visibilitychange", onFocus);
    };
  }, [load]);

  useEffect(() => {
    function handleClick(event: MouseEvent) {
      if (ref.current && !ref.current.contains(event.target as Node)) setOpen(false);
    }
    function handleEscape(event: KeyboardEvent) {
      if (event.key === "Escape") setOpen(false);
    }
    document.addEventListener("mousedown", handleClick);
    document.addEventListener("keydown", handleEscape);
    return () => {
      document.removeEventListener("mousedown", handleClick);
      document.removeEventListener("keydown", handleEscape);
    };
  }, []);

  async function openNotification(notification: Notification) {
    if (pendingId) return;
    setPendingId(notification.id);
    try {
      if (notification.read_at === null) await api.markNotificationRead(notification.id);
      const target = getNotificationTarget(notification);
      setOpen(false);
      window.dispatchEvent(new Event("notifications:changed"));
      if (target) navigate(target.pathname, target.state ? { state: target.state } : undefined);
      else navigate(`${viewAllPath}?open=${notification.id}`);
    } catch {
      setError(true);
    } finally {
      setPendingId(null);
    }
  }

  return (
    <div ref={ref} className={compact ? "absolute bottom-2 right-3 z-10" : "relative border-t border-line px-3 py-2"}>
      <button
        ref={triggerRef}
        onClick={() => { setOpen((value) => !value); if (!open) void load(); }}
        aria-label={t("notifications.bellLabel")}
        aria-expanded={open}
        aria-haspopup="dialog"
        title={compact ? t("notifications.bellLabel") : undefined}
        className={compact
          ? "relative flex h-8 w-8 items-center justify-center rounded-lg text-tertiary transition hover:bg-hover hover:text-primary"
          : "relative flex w-full items-center gap-3 rounded-xl px-2.5 py-2 text-sm text-secondary transition hover:bg-hover hover:text-primary"}
      >
        <Bell className="h-4 w-4 text-tertiary" />
        {!compact && <span>{t("notifications.bellLabel")}</span>}
        {unreadCount > 0 && (
          <span
            data-testid="notification-unread-badge"
            className={compact
              ? "absolute -right-1 -top-1 flex h-4 min-w-4 items-center justify-center rounded-full bg-danger px-1 text-[10px] font-medium text-white"
              : "ml-auto flex h-4 min-w-4 items-center justify-center rounded-full bg-danger px-1 text-[10px] font-medium text-white"}
          >
            {unreadCount > 99 ? "99+" : unreadCount}
          </span>
        )}
      </button>

      {open && (
        <ViewportPopover anchorRef={triggerRef} width={320} preferAbove role="dialog" aria-label={t("notifications.bellLabel")} className="rounded-xl border border-line bg-popover shadow-lg">
          <div className="flex items-center justify-between border-b border-line px-3 py-2">
            <p className="text-xs font-semibold text-primary">{t("notifications.bellLabel")}</p>
            <button onClick={() => void load()} aria-label={t("actions.refresh")} className="rounded p-1 text-tertiary hover:bg-hover hover:text-primary">
              <RefreshCw className="h-3.5 w-3.5" />
            </button>
          </div>
          {error && <p role="alert" className="px-3 py-2 text-xs text-danger">{t("notifications.loadFailed")}</p>}
          <div className="max-h-80 overflow-y-auto">
            {notifications.length === 0 && !error ? (
              <p className="px-3 py-5 text-center text-xs text-tertiary">{t("notifications.empty")}</p>
            ) : notifications.map((notification) => (
              <button
                key={notification.id}
                onClick={() => void openNotification(notification)}
                disabled={pendingId !== null}
                className="flex w-full items-start gap-2 border-b border-line px-3 py-3 text-left transition hover:bg-hover disabled:opacity-60"
              >
                <span className={`mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full ${notification.read_at === null && !notification.resolved_at ? "bg-brand" : "bg-transparent"}`} />
                <span className="min-w-0">
                  <span className="block truncate text-xs font-medium text-primary">{notification.title}</span>
                  <span className="mt-0.5 block text-[11px] text-tertiary">{formatTimestamp(notification.created_at)}</span>
                </span>
              </button>
            ))}
          </div>
          <Link to={viewAllPath} onClick={() => setOpen(false)} className="block px-3 py-2.5 text-center text-xs font-medium text-brand transition hover:bg-hover">
            {t("notifications.viewAll")}
          </Link>
        </ViewportPopover>
      )}
    </div>
  );
}

import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useNavigate } from "react-router-dom";
import { Bell } from "lucide-react";

import { api, type Notification } from "@/lib/api";
import { getNotificationTarget } from "@/lib/notificationNav";

const POLL_INTERVAL_MS = 60_000;

function formatTimestamp(iso: string): string {
  const d = new Date(iso);
  if (isNaN(d.getTime())) return iso;
  return d.toLocaleString(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
}

interface NotificationBellProps {
  category: "admin" | "user";
  viewAllPath: string;
  compact?: boolean;
}

export default function NotificationBell({ category, viewAllPath, compact = false }: NotificationBellProps) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const [notifications, setNotifications] = useState<Notification[]>([]);
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);

  async function load() {
    try {
      setNotifications(await api.listNotifications({ category }));
    } catch {
      // best-effort; the bell simply stays at its last known state
    }
  }

  useEffect(() => {
    load();
    const interval = setInterval(load, POLL_INTERVAL_MS);
    return () => clearInterval(interval);
  }, [category]);

  useEffect(() => {
    function handleClick(e: MouseEvent) {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    }
    document.addEventListener("mousedown", handleClick);
    return () => document.removeEventListener("mousedown", handleClick);
  }, []);

  const unreadCount = notifications.filter((n) => n.read_at === null).length;

  async function markRead(id: string) {
    await api.markNotificationRead(id);
    setNotifications((ns) => ns.map((n) => (n.id === id ? { ...n, read_at: new Date().toISOString() } : n)));
  }

  return (
    <div ref={ref} className={compact ? "absolute bottom-2 right-3 z-10" : "relative border-t border-line px-3 py-2"}>
      <button
        onClick={() => setOpen((v) => !v)}
        aria-label={t("notifications.bellLabel")}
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
            {unreadCount}
          </span>
        )}
      </button>

      {open && (
        <div className="absolute bottom-full left-0 z-20 mb-1 max-h-80 w-80 overflow-y-auto rounded-xl border border-line bg-popover shadow-lg">
          {notifications.length === 0 ? (
            <p className="px-3 py-4 text-center text-xs text-tertiary">{t("notifications.empty")}</p>
          ) : (
            notifications.map((n) => (
              <button
                key={n.id}
                onClick={() => {
                  markRead(n.id);
                  setOpen(false);
                  const target = getNotificationTarget(n);
                  if (target) navigate(target.pathname, target.state ? { state: target.state } : undefined);
                }}
                className="flex w-full items-start gap-2 border-b border-line px-3 py-2.5 text-left transition hover:bg-hover"
              >
                {n.read_at === null && <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-brand" />}
                <div className="min-w-0">
                  <p className="truncate text-xs font-medium text-primary">{n.title}</p>
                  <p className="mt-0.5 text-[11px] text-tertiary">{formatTimestamp(n.created_at)}</p>
                </div>
              </button>
            ))
          )}
          <Link
            to={viewAllPath}
            onClick={() => setOpen(false)}
            className="block px-3 py-2 text-center text-xs font-medium text-brand transition hover:bg-hover"
          >
            {t("notifications.viewAll")}
          </Link>
        </div>
      )}
    </div>
  );
}

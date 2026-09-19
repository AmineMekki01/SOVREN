import { Link, Navigate, Outlet, useLocation } from "react-router-dom";
import { useTranslation } from "react-i18next";
import {
  Activity,
  BarChart3,
  Building2,
  Cpu,
  HardDrive,
  Flag,
  Inbox,
  MessageSquare,
  Receipt,
  Settings,
} from "lucide-react";

import AccountMenu from "@/components/AccountMenu";
import ErrorBoundary from "@/components/ErrorBoundary";
import NotificationBell from "@/components/NotificationBell";
import SovrenMark from "@/components/SovrenMark";
import Tag from "@/components/ui/Tag";
import { cn } from "@/components/ui/cn";
import { useAuth } from "@/stores/auth";

/**
 * The Sovren operator console - the *platform* plane.
 */
const navItems = [
  { to: "/platform/tenants", labelKey: "platformNav.tenants", icon: Building2, ready: true },
  { to: "/platform/access-requests", labelKey: "platformNav.accessRequests", icon: Inbox, ready: true },
  { to: "/platform/health", labelKey: "platformNav.health", icon: Activity, ready: true },
  { to: "/platform/usage", labelKey: "platformNav.usage", icon: BarChart3, ready: true },
  { to: "/platform/issue-reports", labelKey: "platformNav.issueReports", icon: Flag, ready: true },
  { to: "/platform/llm-settings", labelKey: "platformNav.llmSettings", icon: Cpu, ready: true },
  { to: "/platform/attachment-retention", labelKey: "Attachment retention", icon: HardDrive, ready: true },
  { to: "/platform/billing", labelKey: "platformNav.billing", icon: Receipt, ready: false },
];

export default function PlatformLayout() {
  const auth = useAuth();
  const location = useLocation();
  const { t } = useTranslation();

  if (!auth.user?.is_platform_staff) {
    return <Navigate to="/" replace />;
  }

  return (
    <div className="flex h-screen overflow-hidden bg-canvas text-primary">
      <aside className="flex w-60 shrink-0 flex-col border-r border-line bg-card">
        <div className="border-b border-line p-2">
          <div className="flex items-center gap-2.5 rounded-lg border border-line px-3 py-3">
            <SovrenMark className="h-6 w-6 shrink-0" />
            <div className="min-w-0">
              <span className="block truncate text-sm font-semibold tracking-tight text-primary">
                {t("platformNav.consoleTitle")}
              </span>
              <Tag variant="neutral" className="mt-1">{t("platformNav.staffBadge")}</Tag>
            </div>
          </div>
        </div>

        <nav className="flex-1 overflow-y-auto px-3 py-4">
          <p className="px-2 pb-1.5 text-[10px] font-semibold uppercase tracking-[0.06em] text-tertiary">
            {t("platformNav.consoleTitle")}
          </p>
          <div className="space-y-0.5">
            {navItems.map((item) => {
              const Icon = item.icon;
              const active = location.pathname.startsWith(item.to);
              if (!item.ready) {
                return (
                  <span
                    key={item.to}
                    className="flex cursor-not-allowed items-center gap-2.5 rounded-lg px-2.5 py-2 text-sm text-tertiary/60"
                    title={t("platformNav.notBuiltYet")}
                  >
                    <Icon className="h-4 w-4" />
                    {t(item.labelKey)}
                  </span>
                );
              }
              return (
                <Link
                  key={item.to}
                  to={item.to}
                  className={cn(
                    "flex items-center gap-2.5 rounded-lg py-2 pl-2.5 pr-2 text-[12.5px] transition",
                    active ? "border-brand border-l-0 bg-brand-soft font-medium text-brand" : "border-transparent text-secondary hover:bg-hover hover:text-primary"
                  )}
                >
                  <Icon className={cn("h-4 w-4", active ? "text-brand" : "text-tertiary")} />
                  {t(item.labelKey)}
                </Link>
              );
            })}
          </div>
        </nav>

        <div className="border-t border-line px-3 py-2">
          <Link to="/admin" className="flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-sm text-secondary transition hover:bg-hover hover:text-primary">
            <Settings className="h-4 w-4 text-tertiary" />
            {t("platformNav.myWorkspaceAdmin")}
          </Link>
          <Link to="/" className="flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-sm text-secondary transition hover:bg-hover hover:text-primary">
            <MessageSquare className="h-4 w-4 text-tertiary" />
            {t("platformNav.chat")}
          </Link>
        </div>
        <div className="relative">
          <NotificationBell category="admin" viewAllPath="/admin/notifications" compact />
          <AccountMenu />
        </div>
      </aside>

      <main className="min-w-0 flex-1 overflow-auto bg-canvas p-3 sm:p-4">
        <div className="min-h-full w-full bg-app-surface p-5 sm:p-7">
          <ErrorBoundary resetKey={location.pathname}>
            <Outlet />
          </ErrorBoundary>
        </div>
      </main>
    </div>
  );
}

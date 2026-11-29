import { Suspense } from "react";
import ResponsiveNavigation, { NavigationTrigger, useNavigationDrawer } from "@/components/ui/ResponsiveNavigation";
import { useWorkspaceViewport } from "@/hooks/useWorkspaceViewport";
import { Link, Navigate, Outlet, useLocation } from "react-router-dom";
import { useTranslation } from "react-i18next";
import {
  Activity,
  BarChart3,
  Building2,
  Cpu,
  Flag,
  Inbox,
  Bell,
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
  { to: "/platform/notifications", labelKey: "platformNav.notifications", icon: Bell, ready: true },
  { to: "/platform/health", labelKey: "platformNav.health", icon: Activity, ready: true },
  { to: "/platform/usage", labelKey: "platformNav.usage", icon: BarChart3, ready: true },
  { to: "/platform/issue-reports", labelKey: "platformNav.issueReports", icon: Flag, ready: true },
  { to: "/platform/llm-settings", labelKey: "platformNav.llmSettings", icon: Cpu, ready: true },
  { to: "/platform/extensions", labelKey: "platformNav.extensions", icon: Cpu, ready: true },
  { to: "/platform/billing", labelKey: "platformNav.billing", icon: Receipt, ready: false },
];

export default function PlatformLayout() {
  const auth = useAuth();
  const location = useLocation();
  const { t } = useTranslation();
  const navigation = useNavigationDrawer(location.pathname);
  const viewportRef = useWorkspaceViewport();

  if (!auth.user?.is_platform_staff) {
    return <Navigate to="/" replace />;
  }

  return (
    <div ref={viewportRef} className="workspace-viewport flex overflow-hidden bg-canvas text-primary">
      <ResponsiveNavigation id="platform-navigation" label={t("navigation.platform")} open={navigation.open} desktop={navigation.desktop} onClose={() => navigation.setOpen(false)} className="lg:w-60">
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
          <NotificationBell category="platform" viewAllPath="/platform/notifications" compact />
          <AccountMenu />
        </div>
      </ResponsiveNavigation>

      <div className="flex min-h-0 min-w-0 flex-1 flex-col">
        <header className="flex shrink-0 items-center gap-2 border-b border-line bg-card px-2 pt-[env(safe-area-inset-top)] lg:hidden">
          <NavigationTrigger id="platform-navigation" open={navigation.open} onClick={() => navigation.setOpen(true)} />
          <span className="min-w-0 truncate text-sm font-semibold">{t("navigation.platform")}</span>
        </header>
      <main className="min-h-0 min-w-0 flex-1 overflow-x-hidden overflow-y-auto bg-canvas p-2 sm:p-4">
        <div className="min-h-full min-w-0 w-full bg-app-surface p-3 sm:p-7">
          <ErrorBoundary resetKey={location.pathname}>
            <Suspense fallback={null}><Outlet /></Suspense>
          </ErrorBoundary>
        </div>
      </main>
      </div>
    </div>
  );
}

import { Link, Navigate, Outlet, useLocation } from "react-router-dom";
import { useTranslation } from "react-i18next";
import {
  Activity,
  BarChart3,
  Building2,
  Cpu,
  Flag,
  Inbox,
  Receipt,
} from "lucide-react";

import AccountMenu from "@/components/AccountMenu";
import ErrorBoundary from "@/components/ErrorBoundary";
import ThemeToggle from "@/pages/public/ThemeToggle";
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
    <div className="flex h-screen flex-col bg-canvas text-primary">
      <header className="flex items-center gap-3 border-b-2 border-line px-6 py-3">
        <div className="flex items-center gap-2">
          <div className="h-5 w-5 shrink-0 bg-brand" />
          <span className="text-base font-extrabold tracking-tight">{t("platformNav.consoleTitle")}</span>
        </div>
        <Tag variant="neutral">{t("platformNav.staffBadge")}</Tag>
        <div className="ml-auto flex items-center gap-2">
          <Link
            to="/admin"
            className="px-2.5 py-1.5 text-xs text-secondary transition hover:text-primary"
          >
            {t("platformNav.myWorkspaceAdmin")}
          </Link>
          <Link
            to="/"
            className="px-2.5 py-1.5 text-xs text-secondary transition hover:text-primary"
          >
            {t("platformNav.chat")}
          </Link>
          <ThemeToggle />
          <AccountMenu variant="platform" compact />
        </div>
      </header>

      <nav className="flex items-center gap-5 border-b-2 border-line px-6">
        {navItems.map((item) => {
          const active = location.pathname.startsWith(item.to);
          if (!item.ready) {
            return (
              <span
                key={item.to}
                className="cursor-not-allowed border-b-2 border-transparent py-2.5 text-sm text-tertiary/60"
                title={t("platformNav.notBuiltYet")}
              >
                {t(item.labelKey)}
              </span>
            );
          }
          return (
            <Link
              key={item.to}
              to={item.to}
              className={cn(
                "border-b-2 py-2.5 text-sm transition",
                active ? "border-brand font-semibold text-primary" : "border-transparent text-secondary hover:text-primary"
              )}
            >
              {t(item.labelKey)}
            </Link>
          );
        })}
      </nav>

      <main className="flex-1 overflow-y-auto px-8 py-6">
        <ErrorBoundary resetKey={location.pathname}>
          <Outlet />
        </ErrorBoundary>
      </main>
    </div>
  );
}

import { Link, Navigate, Outlet, useLocation } from "react-router-dom";
import { useTranslation } from "react-i18next";
import {
  Activity,
  BarChart3,
  Building2,
  ChevronRight,
  Cpu,
  Flag,
  Inbox,
  LayoutGrid,
  MessageSquare,
  Receipt,
  ShieldCheck,
} from "lucide-react";

import AccountMenu from "@/components/AccountMenu";
import ErrorBoundary from "@/components/ErrorBoundary";
import { useAuth } from "@/stores/auth";

/**
 * The Sovren operator console - the *platform* plane.
 */
const navItems = [
  { to: "/platform/access-requests", labelKey: "platformNav.accessRequests", icon: Inbox, ready: true },
  { to: "/platform/tenants", labelKey: "platformNav.tenants", icon: Building2, ready: true },
  { to: "/platform/usage", labelKey: "platformNav.usage", icon: BarChart3, ready: true },
  { to: "/platform/billing", labelKey: "platformNav.billing", icon: Receipt, ready: false },
  { to: "/platform/health", labelKey: "platformNav.health", icon: Activity, ready: true },
  { to: "/platform/issue-reports", labelKey: "platformNav.issueReports", icon: Flag, ready: true },
  { to: "/platform/llm-settings", labelKey: "platformNav.llmSettings", icon: Cpu, ready: true },
];

function Breadcrumbs() {
  const { t } = useTranslation();
  const location = useLocation();
  const segments = location.pathname.split("/").filter(Boolean);
  if (segments.length <= 1) return null;

  return (
    <div className="flex items-center gap-1.5 text-xs text-tertiary">
      <span className="text-tertiary">{t("platformNav.rootLabel")}</span>
      {segments.slice(1).map((seg, i) => (
        <span key={i} className="flex items-center gap-1.5">
          <ChevronRight className="h-3 w-3 text-tertiary" />
          <span className="capitalize text-secondary">{seg.replace(/-/g, " ")}</span>
        </span>
      ))}
    </div>
  );
}

export default function PlatformLayout() {
  const auth = useAuth();
  const location = useLocation();
  const { t } = useTranslation();

  if (!auth.user?.is_platform_staff) {
    return <Navigate to="/" replace />;
  }

  return (
    <div className="flex h-screen bg-canvas text-primary">
      <aside className="flex w-64 flex-col border-r border-line/60 bg-card">
        <div className="flex items-center gap-3 border-b border-line/60 px-5 py-5">
          <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-amber-500 to-orange-600 shadow-lg shadow-amber-500/20 ring-1 ring-white/10">
            <ShieldCheck className="h-4 w-4 text-white" />
          </div>
          <div>
            <span className="text-sm font-semibold tracking-tight text-primary">
              {t("platformNav.consoleTitle")}
            </span>
            <p className="mt-0.5 text-[10px] leading-none text-tertiary">{t("platformNav.consoleSubtitle")}</p>
          </div>
        </div>

        <nav className="flex-1 overflow-y-auto px-3 py-4">
          <p className="mb-1.5 px-3 text-[10px] font-semibold uppercase tracking-wider text-tertiary">
            {t("platformNav.groupOperations")}
          </p>
          <div className="space-y-0.5">
            {navItems.map((l) => {
              const Icon = l.icon;
              const active = location.pathname === l.to;

              if (!l.ready) {
                return (
                  <div
                    key={l.to}
                    className="flex cursor-not-allowed items-center gap-3 rounded-xl px-3 py-2.5 text-sm text-tertiary/60"
                    title={t("platformNav.notBuiltYet")}
                  >
                    <Icon className="h-[18px] w-[18px]" />
                    <span className="leading-tight">{t(l.labelKey)}</span>
                    <span className="ml-auto text-[9px] uppercase tracking-wide">{t("platformNav.soon")}</span>
                  </div>
                );
              }

              return (
                <Link
                  key={l.to}
                  to={l.to}
                  className={
                    "group relative flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm transition-all duration-200 " +
                    (active
                      ? "bg-amber-500/10 font-medium text-primary"
                      : "text-secondary hover:bg-hover hover:text-primary")
                  }
                >
                  {active && (
                    <span className="absolute left-0 top-1/2 h-5 w-[3px] -translate-y-1/2 rounded-r-full bg-gradient-to-b from-amber-400 to-orange-400" />
                  )}
                  <Icon
                    className={`h-[18px] w-[18px] transition-colors ${
                      active ? "text-amber-500" : "text-tertiary group-hover:text-secondary"
                    }`}
                  />
                  <span className="leading-tight">{t(l.labelKey)}</span>
                </Link>
              );
            })}
          </div>
        </nav>

        {/* Leaving the platform plane: back to your own workspace. */}
        <div className="border-t border-line/60 px-3 pb-3 pt-3">
          <Link
            to="/admin"
            className="flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm text-secondary transition-colors hover:bg-hover hover:text-primary"
          >
            <LayoutGrid className="h-[18px] w-[18px] text-tertiary" />
            {t("platformNav.myWorkspaceAdmin")}
          </Link>
          <Link
            to="/"
            className="flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm text-secondary transition-colors hover:bg-hover hover:text-primary"
          >
            <MessageSquare className="h-[18px] w-[18px] text-tertiary" />
            {t("platformNav.chat")}
          </Link>
        </div>

        <AccountMenu variant="platform" />
      </aside>

      <div className="flex flex-1 flex-col overflow-hidden">
        <header className="flex items-center justify-between border-b border-line/60 bg-card/50 px-6 py-3">
          <Breadcrumbs />
          <div className="flex items-center gap-3">
            <span className="rounded-full border border-amber-500/30 bg-amber-500/10 px-2.5 py-1 text-[10px] uppercase tracking-wide text-amber-500">
              {t("platformNav.staffBadge")}
            </span>
          </div>
        </header>

        <main className="flex-1 overflow-y-auto px-6 py-8">
          <ErrorBoundary resetKey={location.pathname}>
            <Outlet />
          </ErrorBoundary>
        </main>
      </div>
    </div>
  );
}

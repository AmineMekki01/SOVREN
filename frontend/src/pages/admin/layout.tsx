import { Suspense } from "react";
import ResponsiveNavigation, { NavigationTrigger, useNavigationDrawer } from "@/components/ui/ResponsiveNavigation";
import { useWorkspaceViewport } from "@/hooks/useWorkspaceViewport";
import { Link, Navigate, Outlet, useLocation } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { Bell, Bot, BookOpen, ChevronRight, Cpu, Flag, HardDrive, HelpCircle, History, KeyRound, Lock, MessageSquare, Plug, ShieldCheck, Store, Wrench, GitBranch, BarChart3, Activity, Sparkles, TrendingUp, Users, Webhook } from "lucide-react";
import AccountMenu from "@/components/AccountMenu";
import ErrorBoundary from "@/components/ErrorBoundary";
import NotificationBell from "@/components/NotificationBell";
import SovrenMark from "@/components/SovrenMark";
import { useAuth } from "@/stores/auth";

const navGroups = [
  {
    labelKey: "adminNav.groupTeam",
    items: [
      { to: "/admin/users", labelKey: "adminNav.users", icon: Users },
      { to: "/admin/sso", labelKey: "adminNav.sso", icon: Lock },
    ],
  },
  {
    labelKey: "adminNav.groupAgentStudio",
    items: [
      { to: "/admin/agents", labelKey: "adminNav.agents", icon: Bot },
      { to: "/admin/agent-templates", labelKey: "adminNav.agentTemplates", icon: Store },
      { to: "/admin/skills", labelKey: "adminNav.skills", icon: Sparkles },
      { to: "/admin/extensions", labelKey: "adminNav.extensions", icon: Wrench },
      { to: "/admin/tools", labelKey: "adminNav.tools", icon: Wrench },
      { to: "/admin/workflows", labelKey: "adminNav.workflows", icon: GitBranch },
      { to: "/admin/llm-models", labelKey: "adminNav.llmModels", icon: Cpu },
    ],
  },
  {
    labelKey: "adminNav.groupIntegrations",
    items: [
      { to: "/admin/secrets", labelKey: "adminNav.secrets", icon: KeyRound },
      { to: "/admin/api-keys", labelKey: "adminNav.apiKeys", icon: Webhook },
      { to: "/admin/connectors", labelKey: "adminNav.connectors", icon: Plug },
      { to: "/admin/knowledge-sources", labelKey: "adminNav.knowledgeSources", icon: BookOpen },
      { to: "/admin/upload-settings", labelKey: "adminNav.uploadSettings", icon: HardDrive },
    ],
  },
  {
    labelKey: "adminNav.groupMonitoring",
    items: [
      { to: "/admin/usage", labelKey: "adminNav.usage", icon: BarChart3 },
      { to: "/admin/analytics", labelKey: "adminNav.analytics", icon: TrendingUp },
      { to: "/admin/notifications", labelKey: "adminNav.notifications", icon: Bell },
      { to: "/admin/system-status", labelKey: "adminNav.systemStatus", icon: Activity },
      { to: "/docs/admin/getting-started", labelKey: "adminNav.docs", icon: HelpCircle },
      { to: "/admin/support", labelKey: "adminNav.support", icon: Flag },
      { to: "/admin/audit-log", labelKey: "adminNav.auditLog", icon: History },
    ],
  },
];

function Breadcrumbs() {
  const { t } = useTranslation();
  const location = useLocation();
  const segments = location.pathname.split("/").filter(Boolean);
  if (segments.length <= 1) return null;

  const crumbs = segments.map((seg, i) => {
    const path = "/" + segments.slice(0, i + 1).join("/");
    const isLast = i === segments.length - 1;
    const label = seg.replace(/-/g, " ").replace(/_/g, " ");
    return (
      <span key={path} className="flex items-center gap-1.5">
        <ChevronRight className="h-3 w-3 text-tertiary" />
        {isLast ? (
          <span className="text-secondary font-medium capitalize">{label}</span>
        ) : (
          <Link to={path} className="text-tertiary hover:text-secondary transition capitalize">
            {label}
          </Link>
        )}
      </span>
    );
  });

  return (
    <nav className="mb-4 flex min-w-0 flex-wrap items-center gap-0.5 break-all text-xs sm:mb-6">
      <Link to="/admin" className="text-tertiary hover:text-secondary transition">{t("adminNav.rootLabel")}</Link>
      {crumbs.slice(1)}
    </nav>
  );
}

export default function AdminLayout() {
  const auth = useAuth();
  const location = useLocation();
  const { t } = useTranslation();
  const navigation = useNavigationDrawer(location.pathname);
  const viewportRef = useWorkspaceViewport();

  if (!auth.isAdmin() && !auth.isAIAdmin() && !auth.isAnalyst()) {
    return <Navigate to="/" replace />;
  }

  const visibleNavGroups = auth.isAdmin()
    ? navGroups
    : auth.isAnalyst()
      ? navGroups
          .filter((g) => g.labelKey === "adminNav.groupMonitoring")
          .map((g) => ({
            ...g,
            items: g.items.filter((i) => i.to === "/admin/usage" || i.to === "/admin/analytics"),
          }))
      : navGroups.filter((g) => g.labelKey !== "adminNav.groupTeam");

  return (
    <div ref={viewportRef} className="workspace-viewport flex overflow-hidden bg-canvas text-primary">
      {/* Sidebar */}
      <ResponsiveNavigation id="admin-navigation" label={t("navigation.admin")} open={navigation.open} desktop={navigation.desktop} onClose={() => navigation.setOpen(false)} className="lg:w-60">
        {/* Brand header */}
        <div className="border-b border-line p-2">
          <div className="flex items-center gap-2.5 rounded-lg border border-line px-3 py-3">
            <SovrenMark className="h-6 w-6 shrink-0" />
            <div className="min-w-0 flex-1">
              <span className="block truncate text-sm font-semibold tracking-tight text-primary">
                {auth.user?.tenant_name ?? t("adminNav.panelTitle")}
              </span>
              <span className="hidden text-[10px] text-tertiary">{t("adminNav.panelSubtitle")}</span>
            </div>
          </div>
        </div>

        {/* Navigation */}
        <nav className="flex-1 overflow-y-auto px-3 py-4">
          {visibleNavGroups.map((group) => (
            <div key={group.labelKey} className="mb-5">
              <p className="px-2 pb-1.5 text-[10px] font-semibold uppercase tracking-[0.06em] text-tertiary">
                {t(group.labelKey)}
              </p>
              <div className="space-y-0.5">
                {group.items.map((l) => {
                  const Icon = l.icon;
                  const active = location.pathname === l.to ||
                    (l.to === "/admin/agents" && location.pathname.startsWith("/admin/agents/")) ||
                    (l.to === "/docs/admin/getting-started" && location.pathname.startsWith("/docs/"));
                  return (
                    <Link
                      key={l.to}
                      to={l.to}
                      className={
                        "group flex items-center gap-2.5 rounded-lg py-2 pl-2.5 pr-2 text-[12.5px] transition " +
                        (active
                          ? "border-brand border-l-0 bg-brand-soft font-medium text-brand"
                          : "border-transparent text-secondary hover:bg-hover hover:text-primary")
                      }
                    >
                      <Icon className={`h-4 w-4 transition-colors ${active ? "text-brand" : "text-tertiary group-hover:text-secondary"}`} />
                      <span className="leading-tight">{t(l.labelKey)}</span>
                    </Link>
                  );
                })}
              </div>
            </div>
          ))}
        </nav>

        {/* Sovren staff only: cross over to the platform plane. Customers never
            see this, and PlatformLayout + the API both re-check. */}
        {auth.user?.is_platform_staff && (
          <div className="border-t border-line px-3 pt-2">
            <Link
              to="/platform"
              className="group flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-sm text-secondary transition hover:bg-warning-soft hover:text-primary"
            >
              <ShieldCheck className="h-4 w-4 text-warning" />
              <span className="leading-tight">{t("adminNav.sovrenConsole")}</span>
            </Link>
          </div>
        )}

        {/* Back to chat */}
        <div className="border-t border-line px-3 py-2">
          <Link
            to="/"
            className="group flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-sm text-secondary transition hover:bg-hover hover:text-primary"
          >
            <MessageSquare className="h-4 w-4 text-tertiary group-hover:text-secondary" />
            <span className="leading-tight">{t("adminNav.backToChat")}</span>
          </Link>
        </div>

        <div className="relative">
          <NotificationBell category="admin" viewAllPath="/admin/notifications" compact />
          <AccountMenu />
        </div>
      </ResponsiveNavigation>

      {/* Main content */}
      <div className="flex min-h-0 min-w-0 flex-1 flex-col">
        <header className="flex shrink-0 items-center gap-2 border-b border-line bg-card px-2 pt-[env(safe-area-inset-top)] lg:hidden">
          <NavigationTrigger id="admin-navigation" open={navigation.open} onClick={() => navigation.setOpen(true)} />
          <span className="min-w-0 truncate text-sm font-semibold">{t("navigation.admin")}</span>
        </header>
      <main className="min-h-0 min-w-0 flex-1 overflow-x-hidden overflow-y-auto bg-canvas p-2 sm:p-4">
        <div className="min-h-full w-full bg-app-surface">
          <div className="min-w-0 p-3 sm:p-7">
            <Breadcrumbs />
            <ErrorBoundary resetKey={location.pathname}>
              <Suspense fallback={null}><Outlet /></Suspense>
            </ErrorBoundary>
          </div>
        </div>
      </main>
      </div>
    </div>
  );
}

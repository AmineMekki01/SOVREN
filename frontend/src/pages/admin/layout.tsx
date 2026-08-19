import { Link, Navigate, Outlet, useLocation } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { Bell, Bot, BookOpen, ChevronRight, Cpu, Flag, HardDrive, History, KeyRound, Lock, MessageSquare, Plug, ShieldCheck, Store, BarChart3, Activity, Sparkles, TrendingUp, Users } from "lucide-react";
import AccountMenu from "@/components/AccountMenu";
import ErrorBoundary from "@/components/ErrorBoundary";
import NotificationBell from "@/components/NotificationBell";
import { useAuth } from "@/stores/auth";
import SovrenMark from "@/components/SovrenMark";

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
      { to: "/admin/llm-models", labelKey: "adminNav.llmModels", icon: Cpu },
    ],
  },
  {
    labelKey: "adminNav.groupIntegrations",
    items: [
      { to: "/admin/secrets", labelKey: "adminNav.secrets", icon: KeyRound },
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
    <nav className="flex items-center gap-0.5 text-xs mb-6">
      <Link to="/admin" className="text-tertiary hover:text-secondary transition">{t("adminNav.rootLabel")}</Link>
      {crumbs.slice(1)}
    </nav>
  );
}

export default function AdminLayout() {
  const auth = useAuth();
  const location = useLocation();
  const { t } = useTranslation();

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
    <div className="flex h-screen bg-canvas text-primary">
      {/* Sidebar */}
      <aside className="w-64 border-r-2 border-line bg-canvas flex flex-col">
        {/* Brand header */}
        <div className="flex items-center gap-3 px-5 py-5 border-b-2 border-line">
          <SovrenMark className="h-8 w-8 shrink-0" />
          <div>
            <span className="font-semibold text-sm text-primary tracking-tight">{t("adminNav.panelTitle")}</span>
            <p className="eyebrow mt-0.5">{t("adminNav.panelSubtitle")}</p>
          </div>
        </div>

        {/* Navigation */}
        <nav className="flex-1 px-3 py-4 overflow-y-auto">
          {visibleNavGroups.map((group) => (
            <div key={group.labelKey} className="mb-5">
              <p className="eyebrow px-3 mb-1.5">
                {t(group.labelKey)}
              </p>
              <div className="space-y-0.5">
                {group.items.map((l) => {
                  const Icon = l.icon;
                  const active = location.pathname === l.to ||
                    (l.to === "/admin/agents" && location.pathname.startsWith("/admin/agents/"));
                  return (
                    <Link
                      key={l.to}
                      to={l.to}
                      className={
                        "group flex items-center gap-3 border-l-2 py-2.5 pl-2.5 pr-3 text-sm transition " +
                        (active
                          ? "border-brand bg-hover font-medium text-primary"
                          : "border-transparent text-secondary hover:bg-hover hover:text-primary")
                      }
                    >
                      <Icon className={`h-[18px] w-[18px] transition-colors ${active ? "text-brand" : "text-tertiary group-hover:text-secondary"}`} />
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
          <div className="px-3 pt-3 border-t border-line">
            <Link
              to="/platform"
              className="group flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm text-secondary transition-all duration-200 hover:bg-amber-500/10 hover:text-primary"
            >
              <ShieldCheck className="h-[18px] w-[18px] text-amber-500" />
              <span className="leading-tight">{t("adminNav.sovrenConsole")}</span>
            </Link>
          </div>
        )}

        {/* Back to chat */}
        <div className="flex items-center gap-2 px-3 pb-2 border-t border-line pt-3">
          <Link
            to="/"
            className="group flex flex-1 items-center gap-3 rounded-xl px-3 py-2.5 text-sm text-secondary hover:bg-hover hover:text-primary transition-all duration-200"
          >
            <MessageSquare className="h-[18px] w-[18px] text-tertiary group-hover:text-secondary transition-colors" />
            <span className="leading-tight">{t("adminNav.backToChat")}</span>
          </Link>
        </div>

        <NotificationBell category="admin" viewAllPath="/admin/notifications" />
        <AccountMenu />
      </aside>

      {/* Main content */}
      <main className="flex-1 overflow-auto bg-card">
        <div className="mx-auto w-full p-8">
          <Breadcrumbs />
          <ErrorBoundary resetKey={location.pathname}>
            <Outlet />
          </ErrorBoundary>
        </div>
      </main>
    </div>
  );
}

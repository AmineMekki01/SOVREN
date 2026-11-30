import { Suspense, lazy, useEffect } from "react";
import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import { useTranslation } from "react-i18next";


import AdminLayout from "@/pages/admin/layout";
import SovrenMark from "@/components/SovrenMark";
import PlatformLayout from "@/pages/platform/layout";
import AboutPage from "@/pages/public/AboutPage";
import PricingPage from "@/pages/public/PricingPage";
import ChatPage from "@/pages/chat/ChatPage";
import UserNotificationsPage from "@/pages/chat/notifications/UserNotificationsPage";
import HomePage from "@/pages/public/HomePage";
import LoginPage from "@/pages/public/LoginPage";
import AcceptInvitePage from "@/pages/public/AcceptInvitePage";
import SSOCallbackPage from "@/pages/public/SSOCallbackPage";
import RequestAccessPage from "@/pages/public/RequestAccessPage";
import { useAuth } from "@/stores/auth";
import ErrorBoundary from "@/components/ErrorBoundary";

// Admin, platform and docs pages load on demand so chat users do not download them.
const AdminAgentTemplates = lazy(() => import("@/pages/admin/agent-templates/AdminAgentTemplatesPage"));
const PlatformTenants = lazy(() => import("@/pages/platform/tenants/PlatformTenantsPage"));
const PlatformTenantWorkspace = lazy(() => import("@/pages/platform/tenants/PlatformTenantWorkspacePage"));
const PlatformAccessRequests = lazy(() => import("@/pages/platform/access-requests/PlatformAccessRequestsPage"));
const PlatformHealth = lazy(() => import("@/pages/platform/health/PlatformHealthPage"));
const PlatformIssueReports = lazy(() => import("@/pages/platform/issue-reports/PlatformIssueReportsPage"));
const PlatformUsage = lazy(() => import("@/pages/platform/usage/PlatformUsagePage"));
const PlatformLlmSettings = lazy(() => import("@/pages/platform/llm-settings/PlatformLlmSettingsPage"));
const PlatformAttachmentRetention = lazy(() => import("@/pages/platform/attachment-retention/PlatformAttachmentRetentionPage"));
const PlatformNotificationsPage = lazy(() => import("@/pages/platform/PlatformNotificationsPage"));
const AdminAgents = lazy(() => import("@/pages/admin/agents/AdminAgentsPage"));
const AdminSkills = lazy(() => import("@/pages/admin/skills/AdminSkillsPage"));
const ExtensionsPage = lazy(() => import('@/pages/admin/skills/ExtensionsPage'));
const AdminConnectors = lazy(() => import("@/pages/admin/connectors/AdminConnectorsPage"));
const AdminHealth = lazy(() => import("@/pages/admin/health/AdminHealthPage"));
const AdminSupport = lazy(() => import("@/pages/admin/support/AdminSupportPage"));
const AdminAuditLog = lazy(() => import("@/pages/admin/audit-log/AdminAuditLogPage"));
const AdminUsers = lazy(() => import("@/pages/admin/users/AdminUsersPage"));
const AdminSso = lazy(() => import("@/pages/admin/sso/AdminSsoPage"));
const AdminKnowledgeSources = lazy(() => import("@/pages/admin/knowledge-sources/AdminKnowledgeSourcesPage"));
const AdminLLMModels = lazy(() => import("@/pages/admin/llm-models/AdminLLMModelsPage"));
const AdminSecrets = lazy(() => import("@/pages/admin/secrets/AdminSecretsPage"));
const AdminApiKeys = lazy(() => import("@/pages/admin/api-keys/AdminApiKeysPage"));
const AdminTools = lazy(() => import("@/pages/admin/tools/AdminToolsPage"));
const AdminWorkflows = lazy(() => import("@/pages/admin/workflows/AdminWorkflowsPage"));
const AdminWorkflowEditor = lazy(() => import("@/pages/admin/workflows/AdminWorkflowEditorPage"));
const AdminUploadSettings = lazy(() => import("@/pages/admin/upload-settings/AdminUploadSettingsPage"));
const AdminUsage = lazy(() => import("@/pages/admin/usage/AdminUsagePage"));
const AdminAnalytics = lazy(() => import("@/pages/admin/analytics/AdminAnalyticsPage"));
const NotificationsPage = lazy(() => import("@/pages/admin/notifications/NotificationsPage"));
const AdminTraceView = lazy(() => import("@/pages/admin/traces/AdminTraceViewPage"));
const DocsPage = lazy(() => import("@/pages/docs/DocsPage"));

function AdminIndexRedirect() {
  // Analysts can't see /admin/agents (403) -- send them to the one section
  // they actually have access to instead of the default admin landing page.
  const { isAnalyst } = useAuth();
  return <Navigate to={isAnalyst() ? "/admin/usage" : "/admin/agents"} replace />;
}

function FullScreenSpinner() {
  const { t } = useTranslation();
  return (
    <div className="flex min-h-screen items-center justify-center bg-canvas">
      <div className="flex flex-col items-center gap-4">
        <div className="relative flex h-14 w-14 items-center justify-center">
          <span className="absolute inset-0 animate-ping rounded-2xl bg-brand/20" />
          <SovrenMark className="relative h-12 w-12" />
        </div>
        <p className="text-sm text-tertiary">{t("app.loadingWorkspace")}</p>
      </div>
    </div>
  );
}

export default function App() {
  const { user, loading, restore } = useAuth();
  const location = useLocation();

  useEffect(() => {
    // The SSO callback redeems a one-time code for its own session, so
    // restoring alongside it races two logins: restore sends the previous
    // session's cookie, and whichever finishes last wins the auth state.
    if (location.pathname === "/sso-callback") {
      useAuth.setState({ loading: false });
      return;
    }
    restore();
  }, [restore]);

  if (loading) return <FullScreenSpinner />;

  return (
    <ErrorBoundary resetKey={location.pathname}>
    <Suspense fallback={null}>
    <Routes>
      <Route
        path="/login"
        element={user ? <Navigate to={(location.state as { from?: { pathname?: string } } | null)?.from?.pathname ?? "/"} replace /> : <LoginPage />}
      />
      <Route path="/" element={user ? <ErrorBoundary resetKey={location.pathname}><ChatPage /></ErrorBoundary> : <HomePage />} />
      <Route path="/home" element={<HomePage />} />
      <Route path="/about" element={<AboutPage />} />
      <Route path="/pricing" element={<PricingPage />} />
      <Route path="/request-access" element={<RequestAccessPage />} />
      <Route
        path="/accept-invite"
        element={user ? <Navigate to="/" replace /> : <AcceptInvitePage />}
      />
      <Route path="/sso-callback" element={<SSOCallbackPage />} />
      <Route
        path="/:conversationId"
        element={user ? <ErrorBoundary resetKey={location.pathname}><ChatPage /></ErrorBoundary> : <Navigate to="/login" state={{ from: location }} replace />}
      />
      <Route
        path="/notifications"
        element={user ? <ErrorBoundary resetKey={location.pathname}><UserNotificationsPage /></ErrorBoundary> : <Navigate to="/login" state={{ from: location }} replace />}
      />
      <Route
        path="/docs"
        element={user ? <Navigate to="/docs/admin/getting-started" replace /> : <Navigate to="/login" replace />}
      />
      <Route
        path="/docs/:section/:slug"
        element={user ? <ErrorBoundary resetKey={location.pathname}><Suspense fallback={null}><DocsPage /></Suspense></ErrorBoundary> : <Navigate to="/login" state={{ from: location }} replace />}
      />
      {/* Platform plane — Sovren staff only. */}
      <Route path="/platform" element={<PlatformLayout />}>
        <Route index element={<Navigate to="/platform/access-requests" replace />} />
        <Route path="access-requests" element={<PlatformAccessRequests />} />
        <Route path="notifications" element={<PlatformNotificationsPage />} />
        <Route path="tenants" element={<PlatformTenants />} />
        <Route path="tenants/:tenantId" element={<PlatformTenantWorkspace />} />
        <Route path="usage" element={<PlatformUsage />} />
        <Route path="health" element={<PlatformHealth />} />
        <Route path="issue-reports" element={<PlatformIssueReports />} />
        <Route path="llm-settings" element={<PlatformLlmSettings />} />
        <Route path="extensions" element={<ExtensionsPage staff />} />
        <Route path="attachment-retention" element={<PlatformAttachmentRetention />} />
      </Route>
      <Route path="/admin" element={<AdminLayout />}>
        <Route index element={<AdminIndexRedirect />} />
        <Route path="agents" element={<AdminAgents />} />
        <Route path="agents/:agentSlug" element={<AdminAgents />} />
        <Route path="agents/:agentSlug/:tab" element={<AdminAgents />} />
        <Route path="agent-templates" element={<AdminAgentTemplates />} />
        <Route path="users" element={<AdminUsers />} />
        <Route path="sso" element={<AdminSso />} />
        <Route path="skills" element={<AdminSkills />} />
        <Route path="extensions" element={<ExtensionsPage />} />
        <Route path="tools" element={<AdminTools />} />
        <Route path="workflows" element={<AdminWorkflows />} />
        <Route path="workflows/:workflowSlug" element={<AdminWorkflowEditor />} />
        <Route path="knowledge-sources" element={<AdminKnowledgeSources />} />
        <Route path="llm-models" element={<AdminLLMModels />} />
        <Route path="secrets" element={<AdminSecrets />} />
        <Route path="api-keys" element={<AdminApiKeys />} />
        <Route path="connectors" element={<AdminConnectors />} />
        <Route path="system-status" element={<AdminHealth />} />
        <Route path="support" element={<AdminSupport />} />
        <Route path="audit-log" element={<AdminAuditLog />} />
        <Route path="upload-settings" element={<AdminUploadSettings />} />
        <Route path="usage" element={<AdminUsage />} />
        <Route path="analytics" element={<AdminAnalytics />} />
        <Route path="notifications" element={<NotificationsPage />} />
        <Route path="traces/:messageId" element={<AdminTraceView />} />
        <Route path="traces/eval/:agentSlug/:runId/:resultId" element={<AdminTraceView />} />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
    </Suspense>
    </ErrorBoundary>
  );
}

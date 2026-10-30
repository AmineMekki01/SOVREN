import { useEffect } from "react";
import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import { useTranslation } from "react-i18next";


import AdminLayout from "@/pages/admin/layout";
import SovrenMark from "@/components/SovrenMark";
import AdminAgentTemplates from "@/pages/admin/agent-templates/AdminAgentTemplatesPage";
import PlatformLayout from "@/pages/platform/layout";
import PlatformTenants from "@/pages/platform/tenants/PlatformTenantsPage";
import PlatformTenantWorkspace from "@/pages/platform/tenants/PlatformTenantWorkspacePage";
import PlatformAccessRequests from "@/pages/platform/access-requests/PlatformAccessRequestsPage";
import PlatformHealth from "@/pages/platform/health/PlatformHealthPage";
import PlatformIssueReports from "@/pages/platform/issue-reports/PlatformIssueReportsPage";
import PlatformUsage from "@/pages/platform/usage/PlatformUsagePage";
import PlatformLlmSettings from "@/pages/platform/llm-settings/PlatformLlmSettingsPage";
import PlatformAttachmentRetention from "@/pages/platform/attachment-retention/PlatformAttachmentRetentionPage";
import PlatformNotificationsPage from "@/pages/platform/PlatformNotificationsPage";
import AdminAgents from "@/pages/admin/agents/AdminAgentsPage";
import AdminSkills from "@/pages/admin/skills/AdminSkillsPage";
import ExtensionsPage from '@/pages/admin/skills/ExtensionsPage';
import AdminConnectors from "@/pages/admin/connectors/AdminConnectorsPage";
import AdminHealth from "@/pages/admin/health/AdminHealthPage";
import AdminSupport from "@/pages/admin/support/AdminSupportPage";
import AdminAuditLog from "@/pages/admin/audit-log/AdminAuditLogPage";
import AdminUsers from "@/pages/admin/users/AdminUsersPage";
import AdminSso from "@/pages/admin/sso/AdminSsoPage";
import AdminKnowledgeSources from "@/pages/admin/knowledge-sources/AdminKnowledgeSourcesPage";
import AdminLLMModels from "@/pages/admin/llm-models/AdminLLMModelsPage";
import AdminSecrets from "@/pages/admin/secrets/AdminSecretsPage";
import AdminApiKeys from "@/pages/admin/api-keys/AdminApiKeysPage";
import AdminTools from "@/pages/admin/tools/AdminToolsPage";
import AdminWorkflows from "@/pages/admin/workflows/AdminWorkflowsPage";
import AdminWorkflowEditor from "@/pages/admin/workflows/AdminWorkflowEditorPage"
import AdminUploadSettings from "@/pages/admin/upload-settings/AdminUploadSettingsPage";
import AdminUsage from "@/pages/admin/usage/AdminUsagePage";
import AdminAnalytics from "@/pages/admin/analytics/AdminAnalyticsPage";
import NotificationsPage from "@/pages/admin/notifications/NotificationsPage";
import AdminTraceView from "@/pages/admin/traces/AdminTraceViewPage";
import AboutPage from "@/pages/public/AboutPage";
import PricingPage from "@/pages/public/PricingPage";
import ChatPage from "@/pages/chat/ChatPage";
import UserNotificationsPage from "@/pages/chat/notifications/UserNotificationsPage";
import DocsPage from "@/pages/docs/DocsPage";
import HomePage from "@/pages/public/HomePage";
import LoginPage from "@/pages/public/LoginPage";
import AcceptInvitePage from "@/pages/public/AcceptInvitePage";
import SSOCallbackPage from "@/pages/public/SSOCallbackPage";
import RequestAccessPage from "@/pages/public/RequestAccessPage";
import { useAuth } from "@/stores/auth";
import ErrorBoundary from "@/components/ErrorBoundary";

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
        element={user ? <ErrorBoundary resetKey={location.pathname}><DocsPage /></ErrorBoundary> : <Navigate to="/login" state={{ from: location }} replace />}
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
    </ErrorBoundary>
  );
}

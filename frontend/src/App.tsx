import { useEffect } from "react";
import { Navigate, Route, Routes } from "react-router-dom";
import { useTranslation } from "react-i18next";


import AdminLayout from "@/components/AdminLayout";
import SovrenMark from "@/components/SovrenMark";
import AdminAgentTemplates from "@/pages/AdminAgentTemplates";
import PlatformLayout from "@/components/PlatformLayout";
import PlatformTenants from "@/pages/PlatformTenants";
import PlatformAccessRequests from "@/pages/PlatformAccessRequests";
import PlatformHealth from "@/pages/PlatformHealth";
import PlatformIssueReports from "@/pages/PlatformIssueReports";
import AdminAgents from "@/pages/AdminAgents";
import AdminSkills from "@/pages/AdminSkills";
import AdminConnectors from "@/pages/AdminConnectors";
import AdminHealth from "@/pages/AdminHealth";
import AdminSupport from "@/pages/AdminSupport";
import AdminAuditLog from "@/pages/AdminAuditLog";
import AdminUsers from "@/pages/AdminUsers";
import AdminSso from "@/pages/AdminSso";
import AdminKnowledgeSources from "@/pages/AdminKnowledgeSources";
import AdminLLMModels from "@/pages/AdminLLMModels";
import AdminSecrets from "@/pages/AdminSecrets";
import AdminUploadSettings from "@/pages/AdminUploadSettings";
import AdminUsage from "@/pages/AdminUsage";
import AdminTraceView from "@/pages/AdminTraceView";
import AboutPage from "@/pages/AboutPage";
import ChatPage from "@/pages/ChatPage";
import HomePage from "@/pages/HomePage";
import LoginPage from "@/pages/LoginPage";
import AcceptInvitePage from "@/pages/AcceptInvitePage";
import SSOCallbackPage from "@/pages/SSOCallbackPage";
import RequestAccessPage from "@/pages/RequestAccessPage";
import { useAuth } from "@/stores/auth";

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

  useEffect(() => {
    restore();
  }, [restore]);

  if (loading) return <FullScreenSpinner />;

  return (
    <Routes>
      <Route
        path="/login"
        element={user ? <Navigate to="/" replace /> : <LoginPage />}
      />
      <Route path="/" element={user ? <ChatPage /> : <HomePage />} />
      <Route path="/about" element={<AboutPage />} />
      <Route path="/request-access" element={<RequestAccessPage />} />
      <Route
        path="/accept-invite"
        element={user ? <Navigate to="/" replace /> : <AcceptInvitePage />}
      />
      <Route path="/sso-callback" element={<SSOCallbackPage />} />
      <Route
        path="/:conversationId"
        element={user ? <ChatPage /> : <Navigate to="/login" replace />}
      />
      {/* Platform plane — Sovren staff only. */}
      <Route path="/platform" element={<PlatformLayout />}>
        <Route index element={<Navigate to="/platform/access-requests" replace />} />
        <Route path="access-requests" element={<PlatformAccessRequests />} />
        <Route path="tenants" element={<PlatformTenants />} />
        <Route path="health" element={<PlatformHealth />} />
        <Route path="issue-reports" element={<PlatformIssueReports />} />
      </Route>
      <Route path="/admin" element={<AdminLayout />}>
        <Route index element={<Navigate to="/admin/agents" replace />} />
        <Route path="agents" element={<AdminAgents />} />
        <Route path="agents/:agentSlug" element={<AdminAgents />} />
        <Route path="agents/:agentSlug/:tab" element={<AdminAgents />} />
        <Route path="agent-templates" element={<AdminAgentTemplates />} />
        <Route path="users" element={<AdminUsers />} />
        <Route path="sso" element={<AdminSso />} />
        <Route path="skills" element={<AdminSkills />} />
        <Route path="knowledge-sources" element={<AdminKnowledgeSources />} />
        <Route path="llm-models" element={<AdminLLMModels />} />
        <Route path="secrets" element={<AdminSecrets />} />
        <Route path="connectors" element={<AdminConnectors />} />
        <Route path="system-status" element={<AdminHealth />} />
        <Route path="support" element={<AdminSupport />} />
        <Route path="audit-log" element={<AdminAuditLog />} />
        <Route path="upload-settings" element={<AdminUploadSettings />} />
        <Route path="usage" element={<AdminUsage />} />
        <Route path="traces/:messageId" element={<AdminTraceView />} />
        <Route path="traces/eval/:agentSlug/:runId/:resultId" element={<AdminTraceView />} />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}

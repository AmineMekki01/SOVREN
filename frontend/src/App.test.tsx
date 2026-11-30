import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Outlet } from "react-router-dom";
import App from "./App";
import { useAuth } from "@/stores/auth";
import type { User } from "@/lib/api";

vi.mock("@/pages/admin/layout", () => ({
  default: () => (
    <div>
      STUB:AdminLayout
      <Outlet />
    </div>
  ),
}));
vi.mock("@/pages/platform/layout", () => ({
  default: () => (
    <div>
      STUB:PlatformLayout
      <Outlet />
    </div>
  ),
}));
vi.mock("@/pages/admin/agent-templates/AdminAgentTemplatesPage", () => ({ default: () => <div>STUB:AdminAgentTemplates</div> }));
vi.mock("@/pages/platform/tenants/PlatformTenantsPage", () => ({ default: () => <div>STUB:PlatformTenants</div> }));
vi.mock("@/pages/platform/access-requests/PlatformAccessRequestsPage", () => ({ default: () => <div>STUB:PlatformAccessRequests</div> }));
vi.mock("@/pages/platform/health/PlatformHealthPage", () => ({ default: () => <div>STUB:PlatformHealth</div> }));
vi.mock("@/pages/platform/issue-reports/PlatformIssueReportsPage", () => ({ default: () => <div>STUB:PlatformIssueReports</div> }));
vi.mock("@/pages/platform/usage/PlatformUsagePage", () => ({ default: () => <div>STUB:PlatformUsage</div> }));
vi.mock("@/pages/admin/agents/AdminAgentsPage", () => ({ default: () => <div>STUB:AdminAgents</div> }));
vi.mock("@/pages/admin/skills/AdminSkillsPage", () => ({ default: () => <div>STUB:AdminSkills</div> }));
vi.mock("@/pages/admin/connectors/AdminConnectorsPage", () => ({ default: () => <div>STUB:AdminConnectors</div> }));
vi.mock("@/pages/admin/health/AdminHealthPage", () => ({ default: () => <div>STUB:AdminHealth</div> }));
vi.mock("@/pages/admin/support/AdminSupportPage", () => ({ default: () => <div>STUB:AdminSupport</div> }));
vi.mock("@/pages/admin/audit-log/AdminAuditLogPage", () => ({ default: () => <div>STUB:AdminAuditLog</div> }));
vi.mock("@/pages/admin/users/AdminUsersPage", () => ({ default: () => <div>STUB:AdminUsers</div> }));
vi.mock("@/pages/admin/sso/AdminSsoPage", () => ({ default: () => <div>STUB:AdminSso</div> }));
vi.mock("@/pages/admin/knowledge-sources/AdminKnowledgeSourcesPage", () => ({ default: () => <div>STUB:AdminKnowledgeSources</div> }));
vi.mock("@/pages/admin/llm-models/AdminLLMModelsPage", () => ({ default: () => <div>STUB:AdminLLMModels</div> }));
vi.mock("@/pages/admin/secrets/AdminSecretsPage", () => ({ default: () => <div>STUB:AdminSecrets</div> }));
vi.mock("@/pages/admin/upload-settings/AdminUploadSettingsPage", () => ({ default: () => <div>STUB:AdminUploadSettings</div> }));
vi.mock("@/pages/admin/usage/AdminUsagePage", () => ({ default: () => <div>STUB:AdminUsage</div> }));
vi.mock("@/pages/admin/traces/AdminTraceViewPage", () => ({ default: () => <div>STUB:AdminTraceView</div> }));
vi.mock("@/pages/public/AboutPage", () => ({ default: () => <div>STUB:AboutPage</div> }));
vi.mock("@/pages/chat/ChatPage", () => ({ default: () => <div>STUB:ChatPage</div> }));
vi.mock("@/pages/public/HomePage", () => ({ default: () => <div>STUB:HomePage</div> }));
vi.mock("@/pages/public/LoginPage", () => ({ default: () => <div>STUB:LoginPage</div> }));
vi.mock("@/pages/public/AcceptInvitePage", () => ({ default: () => <div>STUB:AcceptInvitePage</div> }));
vi.mock("@/pages/public/SSOCallbackPage", () => ({ default: () => <div>STUB:SSOCallbackPage</div> }));
vi.mock("@/pages/public/RequestAccessPage", () => ({ default: () => <div>STUB:RequestAccessPage</div> }));

function makeUser(overrides: Partial<User> = {}): User {
  return {
    id: "user-1",
    email: "jane@example.com",
    role: "user",
    is_active: true,
    created_at: "2026-01-01T00:00:00Z",
    ...overrides,
  };
}

function renderAt(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>
  );
}

describe("App", () => {
  beforeEach(() => {
    localStorage.clear();
    useAuth.setState({ user: null, token: null, loading: false, restore: vi.fn().mockResolvedValue(undefined) });
  });

  afterEach(() => {
    cleanup();
  });

  it("shows the full-screen spinner while auth is loading", () => {
    useAuth.setState({ loading: true });
    renderAt("/");

    expect(screen.getByText("app.loadingWorkspace")).toBeInTheDocument();
  });

  it("does not restore on the SSO callback route", async () => {
    // restore() would send the previous session's cookie while the callback
    // redeems its code, and the slower of the two wins the auth state.
    const restoreSpy = vi.fn().mockResolvedValue(undefined);
    useAuth.setState({ restore: restoreSpy, loading: true });

    renderAt("/sso-callback?code=abc");

    await waitFor(() => expect(useAuth.getState().loading).toBe(false));
    expect(restoreSpy).not.toHaveBeenCalled();
  });

  it("calls restore() on mount", async () => {
    const restoreSpy = vi.fn().mockResolvedValue(undefined);
    useAuth.setState({ restore: restoreSpy });
    renderAt("/");

    await waitFor(() => expect(restoreSpy).toHaveBeenCalled());
  });

  it("redirects /login to / when authenticated", () => {
    useAuth.setState({ user: makeUser() });
    renderAt("/login");

    expect(screen.getByText("STUB:ChatPage")).toBeInTheDocument();
  });

  it("shows LoginPage at /login when not authenticated", () => {
    useAuth.setState({ user: null });
    renderAt("/login");

    expect(screen.getByText("STUB:LoginPage")).toBeInTheDocument();
  });

  it("shows ChatPage at / when authenticated", () => {
    useAuth.setState({ user: makeUser() });
    renderAt("/");

    expect(screen.getByText("STUB:ChatPage")).toBeInTheDocument();
  });

  it("shows HomePage at / when not authenticated", () => {
    useAuth.setState({ user: null });
    renderAt("/");

    expect(screen.getByText("STUB:HomePage")).toBeInTheDocument();
  });

  it("shows HomePage at /home when authenticated", () => {
    useAuth.setState({ user: makeUser() });
    renderAt("/home");

    expect(screen.getByText("STUB:HomePage")).toBeInTheDocument();
  });

  it("shows HomePage at /home when not authenticated", () => {
    useAuth.setState({ user: null });
    renderAt("/home");

    expect(screen.getByText("STUB:HomePage")).toBeInTheDocument();
  });

  it("redirects /accept-invite to / when authenticated", () => {
    useAuth.setState({ user: makeUser() });
    renderAt("/accept-invite");

    expect(screen.getByText("STUB:ChatPage")).toBeInTheDocument();
  });

  it("shows AcceptInvitePage at /accept-invite when not authenticated", () => {
    useAuth.setState({ user: null });
    renderAt("/accept-invite");

    expect(screen.getByText("STUB:AcceptInvitePage")).toBeInTheDocument();
  });

  it("shows ChatPage at a conversation path when authenticated", () => {
    useAuth.setState({ user: makeUser() });
    renderAt("/some-conversation-id");

    expect(screen.getByText("STUB:ChatPage")).toBeInTheDocument();
  });

  it("redirects a conversation path to /login when not authenticated", () => {
    useAuth.setState({ user: null });
    renderAt("/some-conversation-id");

    expect(screen.getByText("STUB:LoginPage")).toBeInTheDocument();
  });

  it("redirects an unmatched multi-segment path to /", () => {
    useAuth.setState({ user: null });
    renderAt("/this/does/not/exist");

    expect(screen.getByText("STUB:HomePage")).toBeInTheDocument();
  });

  it.each([
    ["/about", "STUB:AboutPage"],
    ["/request-access", "STUB:RequestAccessPage"],
    ["/sso-callback", "STUB:SSOCallbackPage"],
  ])("shows the right page at the public path %s", async (path, expected) => {
    renderAt(path);
    expect(await screen.findByText(expected)).toBeInTheDocument();
  });

  it.each([
    ["/platform/access-requests", "STUB:PlatformAccessRequests"],
    ["/platform/tenants", "STUB:PlatformTenants"],
    ["/platform/usage", "STUB:PlatformUsage"],
    ["/platform/health", "STUB:PlatformHealth"],
    ["/platform/issue-reports", "STUB:PlatformIssueReports"],
  ])("renders the platform layout with the right page at %s", async (path, expected) => {
    renderAt(path);
    expect(await screen.findByText(expected)).toBeInTheDocument();
    expect(screen.getByText("STUB:PlatformLayout")).toBeInTheDocument();
  });

  it("redirects the platform index route to /platform/access-requests", async () => {
    renderAt("/platform");

    expect(await screen.findByText("STUB:PlatformAccessRequests")).toBeInTheDocument();
  });

  it.each([
    ["/admin/agents", "STUB:AdminAgents"],
    ["/admin/agents/hr", "STUB:AdminAgents"],
    ["/admin/agents/hr/overview", "STUB:AdminAgents"],
    ["/admin/agent-templates", "STUB:AdminAgentTemplates"],
    ["/admin/users", "STUB:AdminUsers"],
    ["/admin/sso", "STUB:AdminSso"],
    ["/admin/skills", "STUB:AdminSkills"],
    ["/admin/knowledge-sources", "STUB:AdminKnowledgeSources"],
    ["/admin/llm-models", "STUB:AdminLLMModels"],
    ["/admin/secrets", "STUB:AdminSecrets"],
    ["/admin/connectors", "STUB:AdminConnectors"],
    ["/admin/system-status", "STUB:AdminHealth"],
    ["/admin/support", "STUB:AdminSupport"],
    ["/admin/audit-log", "STUB:AdminAuditLog"],
    ["/admin/upload-settings", "STUB:AdminUploadSettings"],
    ["/admin/usage", "STUB:AdminUsage"],
    ["/admin/traces/msg-1", "STUB:AdminTraceView"],
    ["/admin/traces/eval/hr/run-1/result-1", "STUB:AdminTraceView"],
  ])("renders the admin layout with the right page at %s", async (path, expected) => {
    renderAt(path);
    expect(await screen.findByText(expected)).toBeInTheDocument();
    expect(screen.getByText("STUB:AdminLayout")).toBeInTheDocument();
  });

  it("redirects the admin index route to /admin/agents", async () => {
    renderAt("/admin");

    expect(await screen.findByText("STUB:AdminAgents")).toBeInTheDocument();
  });

  it("redirects the admin index route to /admin/usage for an analyst, who can't see /admin/agents", async () => {
    useAuth.setState({ user: makeUser({ role: "analyst" }) });
    renderAt("/admin");

    expect(await screen.findByText("STUB:AdminUsage")).toBeInTheDocument();
  });
});

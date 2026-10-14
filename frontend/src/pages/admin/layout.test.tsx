import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import AdminLayout from "./layout";
import { useAuth } from "@/stores/auth";
import type { User } from "@/lib/api";

vi.mock("@/components/AccountMenu", () => ({ default: () => <div data-testid="account-menu" /> }));

function makeUser(overrides: Partial<User> = {}): User {
  return {
    id: "user-1",
    email: "admin@example.com",
    role: "admin",
    is_active: true,
    created_at: "2026-01-01T00:00:00Z",
    ...overrides,
  };
}

function renderLayout(initialPath: string) {
  return render(
    <MemoryRouter initialEntries={[initialPath]}>
      <Routes>
        <Route path="/" element={<div>Home Page</div>} />
        <Route path="/admin" element={<AdminLayout />}>
          <Route index element={<div>Dashboard Content</div>} />
          <Route path="users" element={<div>Users Content</div>} />
          <Route path="knowledge-sources" element={<div>Knowledge Content</div>} />
          <Route path="agents/:agentSlug/:tab" element={<div>Agent Detail Content</div>} />
        </Route>
      </Routes>
    </MemoryRouter>
  );
}

describe("AdminLayout", () => {
  beforeEach(() => {
    window.innerWidth = 1024;
    useAuth.setState({ user: makeUser(), token: "t", loading: false });
  });
  afterEach(() => { window.innerWidth = 1024; });

  it("navigates from the mobile drawer at 320 pixels and dismisses it after selecting a page", async () => {
    window.innerWidth = 320;
    const user = userEvent.setup();
    renderLayout("/admin/agents/hr/overview");
    expect(screen.getByText("Agent Detail Content")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "adminNav.users" })).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "navigation.openMenu" }));
    expect(screen.getByRole("dialog", { name: "navigation.admin" })).toBeInTheDocument();
    await user.click(screen.getByRole("link", { name: "adminNav.users" }));
    expect(screen.getByText("Users Content")).toBeInTheDocument();
    expect(screen.queryByRole("dialog", { name: "navigation.admin" })).not.toBeInTheDocument();
  });

  it("redirects to / when the user is neither admin nor ai_admin", () => {
    useAuth.setState({ user: makeUser({ role: "user" }) });
    renderLayout("/admin");

    expect(screen.getByText("Home Page")).toBeInTheDocument();
    expect(screen.queryByTestId("account-menu")).not.toBeInTheDocument();
  });

  it("shows all nav groups, including Team, for an admin user", () => {
    useAuth.setState({ user: makeUser({ role: "admin" }) });
    renderLayout("/admin");

    expect(screen.getByText("adminNav.groupTeam")).toBeInTheDocument();
    expect(screen.getByText("adminNav.groupAgentStudio")).toBeInTheDocument();
    expect(screen.getByText("adminNav.groupIntegrations")).toBeInTheDocument();
    expect(screen.getByText("adminNav.groupMonitoring")).toBeInTheDocument();
  });

  it("hides the Team nav group for an ai_admin user", () => {
    useAuth.setState({ user: makeUser({ role: "ai_admin" }) });
    renderLayout("/admin");

    expect(screen.queryByText("adminNav.groupTeam")).not.toBeInTheDocument();
    expect(screen.getByText("adminNav.groupAgentStudio")).toBeInTheDocument();
  });

  it("does not redirect an analyst away from /admin", () => {
    useAuth.setState({ user: makeUser({ role: "analyst" }) });
    renderLayout("/admin");

    expect(screen.getByTestId("account-menu")).toBeInTheDocument();
  });

  it("shows only Usage and Analytics for an analyst, hiding every other nav group", () => {
    useAuth.setState({ user: makeUser({ role: "analyst" }) });
    renderLayout("/admin");

    expect(screen.queryByText("adminNav.groupTeam")).not.toBeInTheDocument();
    expect(screen.queryByText("adminNav.groupAgentStudio")).not.toBeInTheDocument();
    expect(screen.queryByText("adminNav.groupIntegrations")).not.toBeInTheDocument();
    expect(screen.getByText("adminNav.groupMonitoring")).toBeInTheDocument();
    expect(screen.getByText("adminNav.usage")).toBeInTheDocument();
    expect(screen.getByText("adminNav.analytics")).toBeInTheDocument();
    expect(screen.queryByText("adminNav.notifications")).not.toBeInTheDocument();
    expect(screen.queryByText("adminNav.systemStatus")).not.toBeInTheDocument();
    expect(screen.queryByText("adminNav.support")).not.toBeInTheDocument();
    expect(screen.queryByText("adminNav.auditLog")).not.toBeInTheDocument();
  });

  it("highlights the agents nav link for any /admin/agents/* sub-route", () => {
    renderLayout("/admin/agents/hr/overview");

    const link = screen.getByText("adminNav.agents").closest("a")!;
    expect(link.className).toContain("border-brand");
  });

  it("shows the Sovren Console link for platform staff", () => {
    useAuth.setState({ user: makeUser({ is_platform_staff: true }) });
    renderLayout("/admin");

    expect(screen.getByText("adminNav.sovrenConsole")).toBeInTheDocument();
  });

  it("hides the Sovren Console link for non-platform-staff users", () => {
    useAuth.setState({ user: makeUser({ is_platform_staff: false }) });
    renderLayout("/admin");

    expect(screen.queryByText("adminNav.sovrenConsole")).not.toBeInTheDocument();
  });

  it("renders the routed page content via the Outlet", () => {
    renderLayout("/admin/users");

    expect(screen.getByText("Users Content")).toBeInTheDocument();
  });

  it("hides the breadcrumbs on the root /admin path", () => {
    renderLayout("/admin");

    expect(screen.queryByText("adminNav.rootLabel")).not.toBeInTheDocument();
  });

  it("shows breadcrumbs with a hyphen-free last segment that is not a link", () => {
    renderLayout("/admin/knowledge-sources");

    expect(screen.getByText("adminNav.rootLabel")).toBeInTheDocument();
    const crumb = screen.getByText("knowledge sources");
    expect(crumb.tagName).toBe("SPAN");
  });
});

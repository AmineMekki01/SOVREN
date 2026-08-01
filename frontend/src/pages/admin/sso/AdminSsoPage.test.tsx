import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import AdminSso from "./AdminSsoPage";
import { useAuth } from "@/stores/auth";
import type { SSOSettingsOut, User } from "@/lib/api";

vi.mock("@/lib/api", () => ({
  api: {
    getSsoSettings: vi.fn(),
    updateSsoSettings: vi.fn(),
    testSsoConnection: vi.fn(),
  },
}));

import { api } from "@/lib/api";

function makeSettings(overrides: Partial<SSOSettingsOut> = {}): SSOSettingsOut {
  return {
    provider_name: "Okta",
    client_id: "client-123",
    client_secret_set: true,
    issuer_url: "https://tenant.okta.com",
    enabled: true,
    ...overrides,
  };
}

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

function renderPage() {
  return render(
    <MemoryRouter initialEntries={["/admin/sso"]}>
      <Routes>
        <Route path="/admin" element={<div>Admin Root</div>} />
        <Route path="/admin/sso" element={<AdminSso />} />
      </Routes>
    </MemoryRouter>
  );
}

describe("AdminSsoPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useAuth.setState({ user: makeUser(), token: "t", loading: false });
    vi.mocked(api.getSsoSettings).mockResolvedValue(makeSettings());
  });

  it("redirects to /admin for a non-admin user", async () => {
    useAuth.setState({ user: makeUser({ role: "ai_admin" }) });
    renderPage();

    expect(await screen.findByText("Admin Root")).toBeInTheDocument();
  });

  it("loads and displays the existing SSO settings", async () => {
    renderPage();

    expect(await screen.findByDisplayValue("Okta")).toBeInTheDocument();
    expect(screen.getByDisplayValue("client-123")).toBeInTheDocument();
    expect(screen.getByText("sso.clientSecretAlreadySet")).toBeInTheDocument();
  });

  it("shows an error when loading settings fails", async () => {
    vi.mocked(api.getSsoSettings).mockRejectedValue(new Error("boom"));
    renderPage();

    expect(await screen.findByText("sso.loadFailed")).toBeInTheDocument();
  });

  it("saving calls updateSsoSettings with the form fields and shows a success message", async () => {
    const user = userEvent.setup();
    vi.mocked(api.updateSsoSettings).mockResolvedValue(makeSettings({ client_secret_set: true }));
    renderPage();

    await screen.findByDisplayValue("Okta");
    await user.click(screen.getByText("sso.save"));

    await waitFor(() =>
      expect(api.updateSsoSettings).toHaveBeenCalledWith({
        provider_name: "Okta",
        client_id: "client-123",
        client_secret: null,
        issuer_url: "https://tenant.okta.com",
        enabled: true,
      })
    );
    expect(await screen.findByText("sso.saveSuccess")).toBeInTheDocument();
  });

  it("shows an error message when saving fails", async () => {
    const user = userEvent.setup();
    vi.mocked(api.updateSsoSettings).mockRejectedValue(new Error("nope"));
    renderPage();

    await screen.findByDisplayValue("Okta");
    await user.click(screen.getByText("sso.save"));

    expect(await screen.findByText("sso.saveFailed")).toBeInTheDocument();
  });

  it("disables the test-connection button when there is no issuer URL", async () => {
    vi.mocked(api.getSsoSettings).mockResolvedValue(makeSettings({ issuer_url: "" }));
    renderPage();

    await screen.findByDisplayValue("Okta");

    expect(screen.getByText("sso.testConnection").closest("button")).toBeDisabled();
  });

  it("clicking test connection shows success or failure based on the result", async () => {
    const user = userEvent.setup();
    vi.mocked(api.getSsoSettings).mockResolvedValue(makeSettings({ issuer_url: "https://x.okta.com" }));
    vi.mocked(api.testSsoConnection).mockResolvedValue({ ok: false });
    renderPage();

    await screen.findByDisplayValue("Okta");
    expect(screen.getByText("sso.testConnection").closest("button")).not.toBeDisabled();

    await user.click(screen.getByText("sso.testConnection"));

    expect(await screen.findByText("sso.testFailure")).toBeInTheDocument();
  });
});

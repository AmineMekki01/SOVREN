import { expectAccessible } from "@/test/axe";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import AdminUsers from "./AdminUsersPage";
import { useAuth } from "@/stores/auth";
import type { DbUser, User } from "@/lib/api";

vi.mock("@/lib/api", () => ({
  api: {
    listUsers: vi.fn(),
    inviteUser: vi.fn(),
    updateUser: vi.fn(),
    resendInvite: vi.fn(),
    cancelInvite: vi.fn(),
  },
}));

import { api } from "@/lib/api";

function makeDbUser(overrides: Partial<DbUser> = {}): DbUser {
  return {
    id: "user-2",
    email: "jane@example.com",
    first_name: "Jane",
    last_name: "Doe",
    occupation: null,
    role: "user",
    is_active: true,
    invite_status: null,
    created_at: "2026-01-01T00:00:00Z",
    ...overrides,
  };
}

function makeCurrentUser(overrides: Partial<User> = {}): User {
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
    <MemoryRouter initialEntries={["/admin/users"]}>
      <Routes>
        <Route path="/admin" element={<div>Admin Root</div>} />
        <Route path="/admin/users" element={<AdminUsers />} />
      </Routes>
    </MemoryRouter>
  );
}

describe("AdminUsersPage", () => {
  it("has no automated accessibility violations in the loaded page", async () => {
    const { container } = renderPage();
    await screen.findByText("jane@example.com");
    await expectAccessible(container);
  });
  beforeEach(() => {
    vi.clearAllMocks();
    vi.spyOn(window, "confirm").mockReturnValue(true);
    useAuth.setState({ user: makeCurrentUser(), token: "t", loading: false });
    vi.mocked(api.listUsers).mockResolvedValue([makeDbUser()]);
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("redirects to /admin for a non-admin user", async () => {
    useAuth.setState({ user: makeCurrentUser({ role: "ai_admin" }) });
    renderPage();

    expect(await screen.findByText("Admin Root")).toBeInTheDocument();
  });

  it("offers Analyst as a role option in the invite form and the per-user role select", async () => {
    renderPage();
    await screen.findByText("jane@example.com");

    const analystOptions = screen.getAllByRole("option", { name: "users.roleAnalyst" });
    expect(analystOptions.length).toBeGreaterThan(0);
  });

  it("loads and renders the users table", async () => {
    renderPage();

    expect(await screen.findByText("jane@example.com")).toBeInTheDocument();
  });

  it("the invite button is disabled until an email is entered, and submitting calls inviteUser", async () => {
    const user = userEvent.setup();
    // The suite's react-i18next mock returns a new `t` reference every render,
    // so AdminUsersPage's `refresh` (deps: [t]) refires on every re-render and
    // re-fetches listUsers -- a real backend would include the newly invited
    // user in that refetch, so mirror that here instead of using a static mock.
    const usersDb = [makeDbUser()];
    vi.mocked(api.listUsers).mockImplementation(() => Promise.resolve([...usersDb]));
    vi.mocked(api.inviteUser).mockImplementation(async (body) => {
      const created = makeDbUser({ id: "user-3", email: body.email, invite_status: "pending" });
      usersDb.push(created);
      return created;
    });
    renderPage();

    await screen.findByText("jane@example.com");
    expect(screen.getByText("users.invite").closest("button")).toBeDisabled();

    await user.type(screen.getByPlaceholderText("teammate@company.com"), "new@example.com");
    await user.click(screen.getByText("users.invite"));

    await waitFor(() =>
      expect(api.inviteUser).toHaveBeenCalledWith({ email: "new@example.com", role: "user" })
    );
    expect(await screen.findByText("new@example.com")).toBeInTheDocument();
  });

  it("shows an error message when inviting fails", async () => {
    const user = userEvent.setup();
    vi.mocked(api.inviteUser).mockRejectedValue(new Error("Already invited"));
    renderPage();

    await screen.findByText("jane@example.com");
    await user.type(screen.getByPlaceholderText("teammate@company.com"), "dup@example.com");
    await user.click(screen.getByText("users.invite"));

    expect(await screen.findByText("Already invited")).toBeInTheDocument();
  });

  it("changing a user's role calls updateUser with the new role", async () => {
    const user = userEvent.setup();
    vi.mocked(api.updateUser).mockResolvedValue(makeDbUser({ role: "admin" }));
    renderPage();

    const row = (await screen.findByText("jane@example.com")).closest("tr")!;
    await user.selectOptions(within(row).getByDisplayValue("users.roleUser"), "admin");

    await waitFor(() => expect(api.updateUser).toHaveBeenCalledWith("user-2", { role: "admin" }));
  });

  it("deactivating an active user calls updateUser with is_active false", async () => {
    const user = userEvent.setup();
    vi.mocked(api.updateUser).mockResolvedValue(makeDbUser({ is_active: false }));
    renderPage();

    await screen.findByText("jane@example.com");
    await user.click(screen.getByText("users.deactivate"));

    await waitFor(() => expect(api.updateUser).toHaveBeenCalledWith("user-2", { is_active: false }));
  });

  it("resending a pending invite calls resendInvite", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listUsers).mockResolvedValue([makeDbUser({ invite_status: "pending" })]);
    vi.mocked(api.resendInvite).mockResolvedValue(makeDbUser({ invite_status: "pending" }));
    renderPage();

    await screen.findByText("jane@example.com");
    await user.click(screen.getByText("users.resendInvite"));

    await waitFor(() => expect(api.resendInvite).toHaveBeenCalledWith("user-2"));
  });

  it("canceling a pending invite confirms and calls cancelInvite, removing the row", async () => {
    const user = userEvent.setup();
    // Keep listUsers consistent with a mutable "backend" so any extra refetch
    // triggered by the non-memoized `t` mock (see the invite test above)
    // doesn't race the row's removal out from under the click.
    const usersDb = [makeDbUser({ invite_status: "pending" })];
    vi.mocked(api.listUsers).mockImplementation(() => Promise.resolve([...usersDb]));
    vi.mocked(api.cancelInvite).mockImplementation(async (id) => {
      const idx = usersDb.findIndex((u) => u.id === id);
      if (idx !== -1) usersDb.splice(idx, 1);
    });
    renderPage();

    await screen.findByText("jane@example.com");
    await user.click(screen.getByText("users.cancelInvite"));

    expect(window.confirm).toHaveBeenCalled();
    await waitFor(() => expect(api.cancelInvite).toHaveBeenCalledWith("user-2"));
    await waitFor(() => expect(screen.queryByText("jane@example.com")).not.toBeInTheDocument());
  });

  it("disables the deactivate button while the request is in flight, preventing a second click from firing it again", async () => {
    // Re-query the button at each step rather than holding one DOM reference:
    // the suite's non-memoized `t` mock (see the invite test's comment above)
    // makes `refresh` refire on every render, and each refire's `setLoading(true)`
    // unmounts the table behind a spinner and remounts a fresh one -- a held
    // reference from before that would go stale (detached) across the remount.
    const user = userEvent.setup();
    let resolveUpdate: (u: DbUser) => void;
    vi.mocked(api.updateUser).mockImplementation(
      () => new Promise((resolve) => { resolveUpdate = resolve; })
    );
    const getToggleButton = () => screen.getByRole("button", { name: /^users\.(de)?activate$/ });
    renderPage();

    await screen.findByText("jane@example.com");
    await user.click(getToggleButton());

    await waitFor(() => expect(getToggleButton()).toBeDisabled());
    await user.click(getToggleButton());
    expect(api.updateUser).toHaveBeenCalledTimes(1);

    resolveUpdate!(makeDbUser({ is_active: false }));
    await waitFor(() => expect(getToggleButton()).not.toBeDisabled());
  });

  it("disables the role select and deactivate button for the current user's own row", async () => {
    vi.mocked(api.listUsers).mockResolvedValue([makeDbUser({ id: "user-1", email: "admin@example.com" })]);
    renderPage();

    const row = (await screen.findByText("admin@example.com")).closest("tr")!;

    expect(within(row).getByDisplayValue("users.roleUser")).toBeDisabled();
    expect(within(row).getByText("users.deactivate").closest("button")).toBeDisabled();
  });
});

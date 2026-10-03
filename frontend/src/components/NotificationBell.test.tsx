import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import NotificationBell from "./NotificationBell";
import { api } from "@/lib/api";
import type { Notification } from "@/lib/api";

function renderBell(props: Partial<{ category: "admin" | "user"; viewAllPath: string }> = {}) {
  return render(
    <MemoryRouter>
      <NotificationBell category={props.category ?? "admin"} viewAllPath={props.viewAllPath ?? "/admin/notifications"} />
    </MemoryRouter>
  );
}

const mockNavigate = vi.hoisted(() => vi.fn());
vi.mock("react-router-dom", async (importOriginal) => {
  const actual = await importOriginal<typeof import("react-router-dom")>();
  return { ...actual, useNavigate: () => mockNavigate };
});

vi.mock("@/lib/api", () => ({
  api: {
    getNotificationInbox: vi.fn(),
    markNotificationRead: vi.fn(),
  },
}));

function makeNotification(overrides: Partial<Notification> = {}): Notification {
  return {
    id: "notif-1",
    category: "admin",
    type: "credit_threshold",
    priority: "important",
    action: "usage",
    title: "80% of credits used",
    body: "Your organization has used 80% of its monthly Sovren credits.",
    agent_slug: null,
    read_at: null,
    resolved_at: null,
    expires_at: null,
    created_at: "2026-08-12T10:00:00Z",
    ...overrides,
  };
}

describe("NotificationBell", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("shows no badge when there are no unread notifications", async () => {
    vi.mocked(api.getNotificationInbox).mockResolvedValue({ items: [makeNotification({ read_at: "2026-08-12T10:05:00Z" })], unread_count: 0, next_cursor: null });
    renderBell();

    await screen.findByRole("button", { name: /notifications/i });
    expect(screen.queryByTestId("notification-unread-badge")).not.toBeInTheDocument();
  });

  it("shows the unread count badge", async () => {
    vi.mocked(api.getNotificationInbox).mockResolvedValue({ items: [makeNotification(), makeNotification({ id: "notif-2" })], unread_count: 2, next_cursor: null });
    renderBell();

    expect(await screen.findByTestId("notification-unread-badge")).toHaveTextContent("2");
  });

  it("opens the dropdown and marks a notification read on click", async () => {
    const user = userEvent.setup();
    vi.mocked(api.getNotificationInbox).mockResolvedValue({ items: [makeNotification()], unread_count: 1, next_cursor: null });
    vi.mocked(api.markNotificationRead).mockResolvedValue({ status: "ok" });
    renderBell();

    await screen.findByTestId("notification-unread-badge");
    await user.click(screen.getByRole("button", { name: /notifications/i }));
    await user.click(await screen.findByText("80% of credits used"));

    expect(api.markNotificationRead).toHaveBeenCalledWith("notif-1");
  });

  it("requests notifications scoped to the given category", async () => {
    vi.mocked(api.getNotificationInbox).mockResolvedValue({ items: [], unread_count: 0, next_cursor: null });
    renderBell({ category: "user" });

    await screen.findByRole("button", { name: /notifications/i });
    expect(api.getNotificationInbox).toHaveBeenCalledWith({ category: "user", unread_only: true, limit: 5 });
  });

  it("links \"view all\" to the given path", async () => {
    const user = userEvent.setup();
    vi.mocked(api.getNotificationInbox).mockResolvedValue({ items: [], unread_count: 0, next_cursor: null });
    renderBell({ viewAllPath: "/notifications" });

    await user.click(screen.getByRole("button", { name: /notifications/i }));
    expect(await screen.findByRole("link", { name: "notifications.viewAll" })).toHaveAttribute("href", "/notifications");
  });

  it("clicking a user-lane notification with an agent_slug navigates to chat with that agent preset", async () => {
    const user = userEvent.setup();
    vi.mocked(api.getNotificationInbox).mockResolvedValue({ items: [
      makeNotification({ category: "user", type: "announcement", action: "agent", agent_slug: "legal_contract" }),
    ], unread_count: 1, next_cursor: null });
    vi.mocked(api.markNotificationRead).mockResolvedValue({ status: "ok" });
    renderBell({ category: "user" });

    await user.click(screen.getByRole("button", { name: /notifications/i }));
    await user.click(await screen.findByText("80% of credits used"));

    expect(mockNavigate).toHaveBeenCalledWith("/", { state: { presetAgentSlug: "legal_contract" } });
  });

  it("clicking an admin notification navigates to its target page and closes the dropdown", async () => {
    const user = userEvent.setup();
    vi.mocked(api.getNotificationInbox).mockResolvedValue({ items: [makeNotification({ type: "sovereignty_drift", action: "agents" })], unread_count: 1, next_cursor: null });
    vi.mocked(api.markNotificationRead).mockResolvedValue({ status: "ok" });
    renderBell();

    await user.click(screen.getByRole("button", { name: /notifications/i }));
    await user.click(await screen.findByText("80% of credits used"));

    expect(mockNavigate).toHaveBeenCalledWith("/admin/agents", undefined);
    expect(screen.queryByRole("link", { name: "notifications.viewAll" })).not.toBeInTheDocument();
  });
});

import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import NotificationsList from "./NotificationsList";
import { api, type Notification } from "@/lib/api";

const mockNavigate = vi.hoisted(() => vi.fn());
vi.mock("react-router-dom", async (importOriginal) => {
  const actual = await importOriginal<typeof import("react-router-dom")>();
  return { ...actual, useNavigate: () => mockNavigate };
});
vi.mock("@/lib/api", () => ({ api: {
  getNotificationInbox: vi.fn(), markNotificationRead: vi.fn(), markAllNotificationsRead: vi.fn(),
  getNotification: vi.fn(),
  getNotificationPreferences: vi.fn(), updateNotificationPreferences: vi.fn(),
} }));

function notice(overrides: Partial<Notification> = {}): Notification {
  return {
    id: "notice-1", category: "admin", type: "credit_threshold", priority: "important", action: "usage",
    title: "Credits running low", body: "Check your usage.", agent_slug: null, read_at: null,
    resolved_at: null, expires_at: null, created_at: "2026-09-19T10:00:00Z", ...overrides,
  };
}
function inbox(items: Notification[] = [], next_cursor: string | null = null) {
  return { items, unread_count: items.filter((item) => !item.read_at && !item.resolved_at).length, next_cursor };
}
function renderList(category: "admin" | "user" | "platform" = "admin", entry = "/admin/notifications") {
  return render(<MemoryRouter initialEntries={[entry]}><NotificationsList category={category} /></MemoryRouter>);
}

describe("NotificationsList", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(api.getNotificationInbox).mockResolvedValue(inbox());
  });

  it("shows the empty state and loads the requested lane", async () => {
    renderList("user");
    expect(await screen.findByText("notificationsPage.empty")).toBeInTheDocument();
    expect(api.getNotificationInbox).toHaveBeenCalledWith({ category: "user", unread_only: false, limit: 20 });
  });

  it("opens details and marks only that notification read", async () => {
    const user = userEvent.setup();
    vi.mocked(api.getNotificationInbox).mockResolvedValue(inbox([notice()]));
    vi.mocked(api.markNotificationRead).mockResolvedValue({ status: "ok" });
    renderList();
    await user.click(await screen.findByText("Credits running low"));
    expect(await screen.findByText("Check your usage.")).toBeInTheDocument();
    expect(api.markNotificationRead).toHaveBeenCalledWith("notice-1");
    expect(mockNavigate).not.toHaveBeenCalled();
    await user.click(screen.getByRole("button", { name: "notificationsPage.openRelated" }));
    expect(mockNavigate).toHaveBeenCalledWith("/admin/usage", undefined);
  });

  it("uses the server cursor and exact unread count", async () => {
    const user = userEvent.setup();
    vi.mocked(api.getNotificationInbox).mockResolvedValue({ items: [notice()], unread_count: 120, next_cursor: "cursor-1" });
    renderList();
    expect(await screen.findByText("Credits running low")).toBeInTheDocument();
    expect(screen.getByText("notificationsPage.unread")).toBeInTheDocument();
    vi.mocked(api.getNotificationInbox).mockResolvedValueOnce({ items: [notice({ id: "notice-2", title: "Second" })], unread_count: 120, next_cursor: null });
    await user.click(screen.getByRole("button", { name: "notificationsPage.loadMore" }));
    expect(await screen.findByText("Second")).toBeInTheDocument();
    expect(api.getNotificationInbox).toHaveBeenLastCalledWith({ category: "admin", unread_only: false, limit: 20, cursor: "cursor-1" });
  });

  it("filters unread and marks the current lane read", async () => {
    const user = userEvent.setup();
    vi.mocked(api.getNotificationInbox).mockResolvedValue(inbox([notice()]));
    vi.mocked(api.markAllNotificationsRead).mockResolvedValue({ status: "ok" });
    renderList();
    await screen.findByText("Credits running low");
    await user.click(screen.getByRole("button", { name: "notificationsPage.unread" }));
    await waitFor(() => expect(api.getNotificationInbox).toHaveBeenCalledWith({ category: "admin", unread_only: true, limit: 20 }));
    await user.click(screen.getByRole("button", { name: "notificationsPage.markAllRead" }));
    expect(api.markAllNotificationsRead).toHaveBeenCalledWith({ category: "admin" });
  });

  it("saves announcement and email preferences", async () => {
    const user = userEvent.setup();
    vi.mocked(api.getNotificationPreferences).mockResolvedValue({ in_app_announcements: true, email_announcements: false, email_credit_alerts: true });
    vi.mocked(api.updateNotificationPreferences).mockResolvedValue({ in_app_announcements: true, email_announcements: true, email_credit_alerts: true });
    renderList();
    await user.click(screen.getByRole("button", { name: "notificationsPage.preferences" }));
    await user.click(await screen.findByLabelText("notificationsPage.emailAnnouncements"));
    await user.click(screen.getByRole("button", { name: "notificationsPage.savePreferences" }));
    expect(api.updateNotificationPreferences).toHaveBeenCalledWith({ in_app_announcements: true, email_announcements: true, email_credit_alerts: true });
  });

  it("shows credit-email preferences only in the tenant-admin inbox", async () => {
    const user = userEvent.setup();
    vi.mocked(api.getNotificationPreferences).mockResolvedValue({ in_app_announcements: true, email_announcements: false, email_credit_alerts: true });
    renderList("user");
    await user.click(screen.getByRole("button", { name: "notificationsPage.preferences" }));
    expect(await screen.findByLabelText("notificationsPage.emailAnnouncements")).toBeInTheDocument();
    expect(screen.queryByLabelText("notificationsPage.emailCreditAlerts")).not.toBeInTheDocument();
  });

  it("shows load errors and offers refresh", async () => {
    const user = userEvent.setup();
    vi.mocked(api.getNotificationInbox).mockResolvedValue(inbox([notice()])).mockRejectedValueOnce(new Error("Network down"));
    renderList();
    expect(await screen.findByText("Network down")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "notificationsPage.refresh" }));
    expect(await screen.findByText("Credits running low")).toBeInTheDocument();
  });

  it("loads a linked notification outside the first page", async () => {
    vi.mocked(api.getNotification).mockResolvedValue(notice({ id: "older", title: "Older notice", action: "none" }));
    renderList("admin", "/admin/notifications?open=older");
    expect(await screen.findByText("Older notice")).toBeInTheDocument();
    expect(api.getNotification).toHaveBeenCalledWith("older");
  });
});

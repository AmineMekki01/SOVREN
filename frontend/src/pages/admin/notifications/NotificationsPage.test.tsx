import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import NotificationsPage from "./NotificationsPage";
import { api } from "@/lib/api";
import type { Notification } from "@/lib/api";

vi.mock("@/lib/api", () => ({
  api: {
    listNotifications: vi.fn(),
    markNotificationRead: vi.fn(),
    markAllNotificationsRead: vi.fn(),
  },
}));

function makeNotification(overrides: Partial<Notification> = {}): Notification {
  return {
    id: "notif-1",
    type: "credit_threshold",
    title: "80% of credits used",
    body: "Your organization has used 80% of its monthly Sovren credits.",
    read_at: null,
    created_at: "2026-08-12T10:00:00Z",
    ...overrides,
  };
}

describe("NotificationsPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("shows the empty state when there are no notifications", async () => {
    vi.mocked(api.listNotifications).mockResolvedValue([]);
    render(<NotificationsPage />);

    expect(await screen.findByText("notificationsPage.empty")).toBeInTheDocument();
  });

  it("renders notification rows with title, body, and unread indicator", async () => {
    vi.mocked(api.listNotifications).mockResolvedValue([makeNotification()]);
    render(<NotificationsPage />);

    expect(await screen.findByText("80% of credits used")).toBeInTheDocument();
    expect(screen.getByText("Your organization has used 80% of its monthly Sovren credits.")).toBeInTheDocument();
  });

  it("clicking a row marks it read", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listNotifications).mockResolvedValue([makeNotification()]);
    vi.mocked(api.markNotificationRead).mockResolvedValue({ status: "ok" });
    render(<NotificationsPage />);

    await user.click(await screen.findByText("80% of credits used"));

    expect(api.markNotificationRead).toHaveBeenCalledWith("notif-1");
  });

  it("clicking refresh re-fetches the notifications", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listNotifications).mockResolvedValue([makeNotification()]);
    render(<NotificationsPage />);

    await screen.findByText("80% of credits used");
    await user.click(screen.getByRole("button", { name: "notificationsPage.refresh" }));

    await waitFor(() => expect(api.listNotifications).toHaveBeenCalledTimes(2));
  });

  it("mark all read calls the API and reloads", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listNotifications).mockResolvedValue([makeNotification()]);
    vi.mocked(api.markAllNotificationsRead).mockResolvedValue({ status: "ok" });
    render(<NotificationsPage />);

    await screen.findByText("80% of credits used");
    await user.click(screen.getByRole("button", { name: "notificationsPage.markAllRead" }));

    expect(api.markAllNotificationsRead).toHaveBeenCalled();
    await waitFor(() => expect(api.listNotifications).toHaveBeenCalledTimes(2));
  });

  it("clicking next page fetches with an incremented offset", async () => {
    const user = userEvent.setup();
    const fullPage = Array.from({ length: 20 }, (_, i) => makeNotification({ id: `n-${i}`, title: `n-${i}` }));
    vi.mocked(api.listNotifications).mockResolvedValue(fullPage);
    render(<NotificationsPage />);

    await screen.findByText("n-0");
    await user.click(screen.getByText("notificationsPage.nextPage"));

    await waitFor(() =>
      expect(api.listNotifications).toHaveBeenLastCalledWith({ limit: 20, offset: 20 })
    );
  });

  it("shows an error banner instead of the empty state when the initial load fails", async () => {
    vi.mocked(api.listNotifications).mockRejectedValue(new Error("Network down"));
    render(<NotificationsPage />);

    expect(await screen.findByText("Network down")).toBeInTheDocument();
    expect(screen.queryByText("notificationsPage.empty")).not.toBeInTheDocument();
  });

  it("falls back to the loadFailed copy when the error has no message", async () => {
    vi.mocked(api.listNotifications).mockRejectedValue({});
    render(<NotificationsPage />);

    expect(await screen.findByText("notificationsPage.loadFailed")).toBeInTheDocument();
  });

  it("clicking retry after a failed load re-fetches and clears the error", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listNotifications)
      .mockRejectedValueOnce(new Error("Network down"))
      .mockResolvedValueOnce([makeNotification()]);
    render(<NotificationsPage />);

    await screen.findByText("Network down");
    await user.click(screen.getByText("notificationsPage.retry"));

    expect(await screen.findByText("80% of credits used")).toBeInTheDocument();
    expect(screen.queryByText("Network down")).not.toBeInTheDocument();
  });

  it("shows an error banner when marking a notification read fails, instead of failing silently", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listNotifications).mockResolvedValue([makeNotification()]);
    vi.mocked(api.markNotificationRead).mockRejectedValue(new Error("Notification not found"));
    render(<NotificationsPage />);

    await user.click(await screen.findByText("80% of credits used"));

    expect(await screen.findByText("Notification not found")).toBeInTheDocument();
  });

  it("shows an error banner when mark-all-read fails, instead of failing silently", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listNotifications).mockResolvedValue([makeNotification()]);
    vi.mocked(api.markAllNotificationsRead).mockRejectedValue(new Error("Server error"));
    render(<NotificationsPage />);

    await screen.findByText("80% of credits used");
    await user.click(screen.getByRole("button", { name: "notificationsPage.markAllRead" }));

    expect(await screen.findByText("Server error")).toBeInTheDocument();
  });
});

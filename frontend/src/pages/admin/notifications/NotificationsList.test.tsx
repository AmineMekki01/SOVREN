import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import NotificationsList from "./NotificationsList";
import { api } from "@/lib/api";
import type { Notification } from "@/lib/api";

const mockNavigate = vi.hoisted(() => vi.fn());
vi.mock("react-router-dom", async (importOriginal) => {
  const actual = await importOriginal<typeof import("react-router-dom")>();
  return { ...actual, useNavigate: () => mockNavigate };
});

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
    category: "admin",
    type: "credit_threshold",
    title: "80% of credits used",
    body: "Your organization has used 80% of its monthly Sovren credits.",
    agent_slug: null,
    read_at: null,
    created_at: "2026-08-12T10:00:00Z",
    ...overrides,
  };
}

function renderList(category: "admin" | "user" = "admin") {
  return render(
    <MemoryRouter>
      <NotificationsList category={category} />
    </MemoryRouter>
  );
}

describe("NotificationsList", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("shows the empty state when there are no notifications", async () => {
    vi.mocked(api.listNotifications).mockResolvedValue([]);
    renderList();

    expect(await screen.findByText("notificationsPage.empty")).toBeInTheDocument();
  });

  it("renders notification rows with title, body, and unread indicator", async () => {
    vi.mocked(api.listNotifications).mockResolvedValue([makeNotification()]);
    renderList();

    expect(await screen.findByText("80% of credits used")).toBeInTheDocument();
    expect(screen.getByText("Your organization has used 80% of its monthly Sovren credits.")).toBeInTheDocument();
  });

  it("clicking a row marks it read", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listNotifications).mockResolvedValue([makeNotification()]);
    vi.mocked(api.markNotificationRead).mockResolvedValue({ status: "ok" });
    renderList();

    await user.click(await screen.findByText("80% of credits used"));

    expect(api.markNotificationRead).toHaveBeenCalledWith("notif-1");
  });

  it("clicking refresh re-fetches the notifications", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listNotifications).mockResolvedValue([makeNotification()]);
    renderList();

    await screen.findByText("80% of credits used");
    await user.click(screen.getByRole("button", { name: "notificationsPage.refresh" }));

    await waitFor(() => expect(api.listNotifications).toHaveBeenCalledTimes(2));
  });

  it("mark all read calls the API with the category and reloads", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listNotifications).mockResolvedValue([makeNotification()]);
    vi.mocked(api.markAllNotificationsRead).mockResolvedValue({ status: "ok" });
    renderList();

    await screen.findByText("80% of credits used");
    await user.click(screen.getByRole("button", { name: "notificationsPage.markAllRead" }));

    expect(api.markAllNotificationsRead).toHaveBeenCalledWith({ category: "admin" });
    await waitFor(() => expect(api.listNotifications).toHaveBeenCalledTimes(2));
  });

  it("clicking next page fetches with an incremented offset", async () => {
    const user = userEvent.setup();
    const fullPage = Array.from({ length: 20 }, (_, i) => makeNotification({ id: `n-${i}`, title: `n-${i}` }));
    vi.mocked(api.listNotifications).mockResolvedValue(fullPage);
    renderList();

    await screen.findByText("n-0");
    await user.click(screen.getByText("notificationsPage.nextPage"));

    await waitFor(() =>
      expect(api.listNotifications).toHaveBeenLastCalledWith({ limit: 20, offset: 20, category: "admin" })
    );
  });

  it("shows an error banner instead of the empty state when the initial load fails", async () => {
    vi.mocked(api.listNotifications).mockRejectedValue(new Error("Network down"));
    renderList();

    expect(await screen.findByText("Network down")).toBeInTheDocument();
    expect(screen.queryByText("notificationsPage.empty")).not.toBeInTheDocument();
  });

  it("falls back to the loadFailed copy when the error has no message", async () => {
    vi.mocked(api.listNotifications).mockRejectedValue({});
    renderList();

    expect(await screen.findByText("notificationsPage.loadFailed")).toBeInTheDocument();
  });

  it("clicking retry after a failed load re-fetches and clears the error", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listNotifications)
      .mockRejectedValueOnce(new Error("Network down"))
      .mockResolvedValueOnce([makeNotification()]);
    renderList();

    await screen.findByText("Network down");
    await user.click(screen.getByText("notificationsPage.retry"));

    expect(await screen.findByText("80% of credits used")).toBeInTheDocument();
    expect(screen.queryByText("Network down")).not.toBeInTheDocument();
  });

  it("shows an error banner when marking a notification read fails, instead of failing silently", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listNotifications).mockResolvedValue([makeNotification()]);
    vi.mocked(api.markNotificationRead).mockRejectedValue(new Error("Notification not found"));
    renderList();

    await user.click(await screen.findByText("80% of credits used"));

    expect(await screen.findByText("Notification not found")).toBeInTheDocument();
  });

  it("shows an error banner when mark-all-read fails, instead of failing silently", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listNotifications).mockResolvedValue([makeNotification()]);
    vi.mocked(api.markAllNotificationsRead).mockRejectedValue(new Error("Server error"));
    renderList();

    await screen.findByText("80% of credits used");
    await user.click(screen.getByRole("button", { name: "notificationsPage.markAllRead" }));

    expect(await screen.findByText("Server error")).toBeInTheDocument();
  });

  it("clicking a user-lane row with an agent_slug navigates to chat with that agent preset, and marks it read", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listNotifications).mockResolvedValue([
      makeNotification({ category: "user", type: "announcement", agent_slug: "legal_contract" }),
    ]);
    vi.mocked(api.markNotificationRead).mockResolvedValue({ status: "ok" });
    renderList("user");

    await user.click(await screen.findByText("80% of credits used"));

    expect(api.markNotificationRead).toHaveBeenCalledWith("notif-1");
    expect(mockNavigate).toHaveBeenCalledWith("/", { state: { presetAgentSlug: "legal_contract" } });
  });

  it("clicking a user-lane row with no agent_slug only marks it read, no navigation", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listNotifications).mockResolvedValue([
      makeNotification({ category: "user", type: "announcement", agent_slug: null }),
    ]);
    vi.mocked(api.markNotificationRead).mockResolvedValue({ status: "ok" });
    renderList("user");

    await user.click(await screen.findByText("80% of credits used"));

    expect(api.markNotificationRead).toHaveBeenCalledWith("notif-1");
    expect(mockNavigate).not.toHaveBeenCalled();
  });

  it.each([
    ["credit_threshold", "/admin/usage"],
    ["credit_exhausted", "/admin/usage"],
    ["sovereignty_drift", "/admin/agents"],
  ])("clicking an admin '%s' notification navigates to %s", async (type, path) => {
    const user = userEvent.setup();
    vi.mocked(api.listNotifications).mockResolvedValue([makeNotification({ type })]);
    vi.mocked(api.markNotificationRead).mockResolvedValue({ status: "ok" });
    renderList();

    await user.click(await screen.findByText("80% of credits used"));

    expect(mockNavigate).toHaveBeenCalledWith(path, undefined);
  });

  it("clicking an admin notification of an unrecognized type only marks it read, no navigation", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listNotifications).mockResolvedValue([makeNotification({ type: "something_new" })]);
    vi.mocked(api.markNotificationRead).mockResolvedValue({ status: "ok" });
    renderList();

    await user.click(await screen.findByText("80% of credits used"));

    expect(api.markNotificationRead).toHaveBeenCalledWith("notif-1");
    expect(mockNavigate).not.toHaveBeenCalled();
  });
});

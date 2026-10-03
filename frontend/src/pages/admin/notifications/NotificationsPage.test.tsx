import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import NotificationsPage from "./NotificationsPage";
import { api } from "@/lib/api";

vi.mock("@/lib/api", () => ({
  api: {
    getNotificationInbox: vi.fn().mockResolvedValue({ items: [], unread_count: 0, next_cursor: null }),
    previewBroadcast: vi.fn().mockResolvedValue({ recipients: 1 }),
    markNotificationRead: vi.fn(),
    markAllNotificationsRead: vi.fn(),
    broadcastNotification: vi.fn(),
  },
}));

function renderPage() {
  return render(
    <MemoryRouter>
      <NotificationsPage />
    </MemoryRouter>
  );
}

describe("NotificationsPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(api.getNotificationInbox).mockResolvedValue({ items: [], unread_count: 0, next_cursor: null });
  });

  it("renders the page header and the admin-category list", async () => {
    renderPage();

    expect(await screen.findByText("notificationsPage.title")).toBeInTheDocument();
    expect(api.getNotificationInbox).toHaveBeenCalledWith({ limit: 20, unread_only: false, category: "admin" });
  });

  it("sending an announcement confirms, calls the API, and clears the form", async () => {
    const user = userEvent.setup();
    vi.spyOn(window, "confirm").mockReturnValue(true);
    vi.mocked(api.broadcastNotification).mockResolvedValue({ status: "ok", recipients: 12 });
    renderPage();

    await user.type(screen.getByLabelText("notificationsPage.announceTitleLabel"), "New agent live");
    await user.type(screen.getByLabelText("notificationsPage.announceBodyLabel"), "Check out the new Legal Agent.");
    await user.click(screen.getByRole("button", { name: "notificationsPage.announceSend" }));

    expect(window.confirm).toHaveBeenCalledWith("notificationsPage.announceConfirm");
    await waitFor(() =>
      expect(api.broadcastNotification).toHaveBeenCalledWith({ title: "New agent live", body: "<p>Check out the new Legal Agent.</p>" }, expect.any(String))
    );
    expect(await screen.findByText("notificationsPage.announceSuccess")).toBeInTheDocument();
    expect(screen.getByLabelText("notificationsPage.announceTitleLabel")).toHaveValue("");
  });

  it("declining the confirm dialog does not send", async () => {
    const user = userEvent.setup();
    vi.spyOn(window, "confirm").mockReturnValue(false);
    renderPage();

    await user.type(screen.getByLabelText("notificationsPage.announceTitleLabel"), "New agent live");
    await user.type(screen.getByLabelText("notificationsPage.announceBodyLabel"), "Body");
    await user.click(screen.getByRole("button", { name: "notificationsPage.announceSend" }));

    expect(api.broadcastNotification).not.toHaveBeenCalled();
  });

  it("shows an error and keeps the form filled in when sending fails", async () => {
    const user = userEvent.setup();
    vi.spyOn(window, "confirm").mockReturnValue(true);
    vi.mocked(api.broadcastNotification).mockRejectedValue(new Error("Server error"));
    renderPage();

    await user.type(screen.getByLabelText("notificationsPage.announceTitleLabel"), "New agent live");
    await user.type(screen.getByLabelText("notificationsPage.announceBodyLabel"), "Body");
    await user.click(screen.getByRole("button", { name: "notificationsPage.announceSend" }));

    expect(await screen.findByText("Server error")).toBeInTheDocument();
    expect(screen.getByLabelText("notificationsPage.announceTitleLabel")).toHaveValue("New agent live");
  });
});

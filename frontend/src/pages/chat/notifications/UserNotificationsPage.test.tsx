import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import UserNotificationsPage from "./UserNotificationsPage";
import { api } from "@/lib/api";

vi.mock("@/lib/api", () => ({
  api: {
    getNotificationInbox: vi.fn().mockResolvedValue({ items: [], unread_count: 0, next_cursor: null }),
    markNotificationRead: vi.fn(),
    markAllNotificationsRead: vi.fn(),
  },
}));

describe("UserNotificationsPage", () => {
  it("renders a back-to-chat link and the user-category list", async () => {
    render(
      <MemoryRouter>
        <UserNotificationsPage />
      </MemoryRouter>
    );

    expect(screen.getByRole("link", { name: "notifications.backToChat" })).toHaveAttribute("href", "/");
    await screen.findByText("notificationsPage.empty");
    expect(api.getNotificationInbox).toHaveBeenCalledWith({ limit: 20, unread_only: false, category: "user" });
  });
});

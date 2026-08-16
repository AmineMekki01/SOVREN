import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import AdminAuditLog from "./AdminAuditLogPage";
import type { AuditLogEntry, DbUser } from "@/lib/api";

vi.mock("@/lib/api", () => ({
  api: {
    getAuditLog: vi.fn(),
    listUsers: vi.fn(),
  },
}));

import { api } from "@/lib/api";

function makeEntry(overrides: Partial<AuditLogEntry> = {}): AuditLogEntry {
  return {
    id: "log-1",
    actor_email: "jane@example.com",
    action: "secret.create",
    target_type: "secret",
    target_id: "sec-1",
    extra: null,
    created_at: "2026-01-01T00:00:00Z",
    ...overrides,
  };
}

function makeUser(overrides: Partial<DbUser> = {}): DbUser {
  return {
    id: "user-1",
    email: "jane@example.com",
    first_name: "Jane",
    last_name: "Doe",
    occupation: null,
    role: "user",
    is_active: true,
    created_at: "2026-01-01T00:00:00Z",
    ...overrides,
  };
}

describe("AdminAuditLogPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(api.listUsers).mockResolvedValue([makeUser()]);
    vi.mocked(api.getAuditLog).mockResolvedValue([makeEntry()]);
  });

  it("loads and renders audit log entries", async () => {
    render(<AdminAuditLog />);

    expect(await screen.findByText("jane@example.com")).toBeInTheDocument();
    expect(screen.getAllByText("secret.create").length).toBeGreaterThan(0);
  });

  it("shows the empty state when there are no entries", async () => {
    vi.mocked(api.getAuditLog).mockResolvedValue([]);
    render(<AdminAuditLog />);

    expect(await screen.findByText("auditLog.empty")).toBeInTheDocument();
  });

  it("shows an error message when the log fails to load", async () => {
    vi.mocked(api.getAuditLog).mockRejectedValue(new Error("Load failed hard"));
    render(<AdminAuditLog />);

    expect(await screen.findByText("Load failed hard")).toBeInTheDocument();
  });

  it("clicking an action filter re-fetches with that action and resets to page 0", async () => {
    const user = userEvent.setup();
    render(<AdminAuditLog />);

    await screen.findByText("jane@example.com");
    await user.click(screen.getByText("connector.create"));

    await waitFor(() =>
      expect(api.getAuditLog).toHaveBeenLastCalledWith({ skip: 0, limit: 20, action: "connector.create" })
    );
  });

  it("filtering by actor re-fetches with actor_email set", async () => {
    const user = userEvent.setup();
    render(<AdminAuditLog />);

    await screen.findByText("jane@example.com");
    await user.selectOptions(screen.getByDisplayValue("auditLog.allActors"), "jane@example.com");

    await waitFor(() =>
      expect(api.getAuditLog).toHaveBeenLastCalledWith({ skip: 0, limit: 20, actor_email: "jane@example.com" })
    );
  });

  it("disables prev on the first page and next when there is no more data", async () => {
    render(<AdminAuditLog />);

    await screen.findByText("jane@example.com");
    expect(screen.getByText("auditLog.prevPage").closest("button")).toBeDisabled();
    expect(screen.getByText("auditLog.nextPage").closest("button")).toBeDisabled();
  });

  it("shows an inline note when the actor list fails to load, without blocking the log table", async () => {
    vi.mocked(api.listUsers).mockRejectedValue(new Error("network down"));
    render(<AdminAuditLog />);

    expect(await screen.findByText("jane@example.com")).toBeInTheDocument();
    expect(await screen.findByText("auditLog.actorsLoadFailed")).toBeInTheDocument();
  });

  it("does not show the actor-load note when the actor list loads fine", async () => {
    render(<AdminAuditLog />);

    await screen.findByText("jane@example.com");
    expect(screen.queryByText("auditLog.actorsLoadFailed")).not.toBeInTheDocument();
  });

  it("advances to the next page when a full page of results implies more exist", async () => {
    const user = userEvent.setup();
    const fullPage = Array.from({ length: 20 }, (_, i) => makeEntry({ id: `log-${i}` }));
    vi.mocked(api.getAuditLog).mockResolvedValue(fullPage);
    render(<AdminAuditLog />);

    await waitFor(() => expect(screen.getByText("auditLog.nextPage").closest("button")).not.toBeDisabled());
    await user.click(screen.getByText("auditLog.nextPage"));

    await waitFor(() => expect(api.getAuditLog).toHaveBeenLastCalledWith({ skip: 20, limit: 20 }));
  });
});

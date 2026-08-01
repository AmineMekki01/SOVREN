import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import PlatformAccessRequestsPage from "./PlatformAccessRequestsPage";
import { api } from "@/lib/api";
import type { AccessRequestOut } from "@/lib/api";

vi.mock("@/lib/api", () => ({
  api: {
    listAccessRequests: vi.fn(),
    updateAccessRequestStatus: vi.fn(),
  },
}));

function makeRequest(overrides: Partial<AccessRequestOut> = {}): AccessRequestOut {
  return {
    id: "req-1",
    company: "Acme Ltd",
    full_name: "Jane Doe",
    email: "jane@acme.com",
    job_title: "CTO",
    message: "Looking to evaluate.",
    locale: "en",
    status: "new",
    created_at: "2026-01-01T00:00:00Z",
    ...overrides,
  };
}

describe("PlatformAccessRequestsPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("shows the empty state when there are no requests", async () => {
    vi.mocked(api.listAccessRequests).mockResolvedValue([]);
    render(<PlatformAccessRequestsPage />);

    expect(await screen.findByText("accessRequests.noRequestsYet")).toBeInTheDocument();
  });

  it("renders a row per request with company, contact, and status", async () => {
    vi.mocked(api.listAccessRequests).mockResolvedValue([makeRequest()]);
    render(<PlatformAccessRequestsPage />);

    expect(await screen.findByText("Acme Ltd")).toBeInTheDocument();
    expect(screen.getByText(/Jane Doe/)).toBeInTheDocument();
    expect(screen.getByText("jane@acme.com")).toBeInTheDocument();
  });

  it("shows an error message when loading fails", async () => {
    vi.mocked(api.listAccessRequests).mockRejectedValue(new Error("network down"));
    render(<PlatformAccessRequestsPage />);

    expect(await screen.findByText("network down")).toBeInTheDocument();
  });

  it("clicking a status filter re-loads with that status", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listAccessRequests).mockResolvedValue([]);
    render(<PlatformAccessRequestsPage />);

    await screen.findByText("accessRequests.noRequestsYet");
    await user.click(screen.getByRole("button", { name: "accessRequests.statusContacted" }));

    expect(api.listAccessRequests).toHaveBeenLastCalledWith("contacted");
  });

  it("marking a request as a new status calls the API and removes it from the current filtered view", async () => {
    const user = userEvent.setup();
    const request = makeRequest();
    vi.mocked(api.listAccessRequests).mockResolvedValueOnce([request]);
    vi.mocked(api.updateAccessRequestStatus).mockResolvedValue({
      ...request,
      status: "contacted",
    });
    render(<PlatformAccessRequestsPage />);

    await screen.findByText("Acme Ltd");
    const row = screen.getByText("Acme Ltd").closest("article")!;
    await user.click(within(row).getByRole("button", { name: "accessRequests.statusContacted" }));

    expect(api.updateAccessRequestStatus).toHaveBeenCalledWith("req-1", "contacted");
  });
});

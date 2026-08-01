import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import AdminHealth from "./AdminHealthPage";
import type { SystemStatus } from "@/lib/api";

vi.mock("@/lib/api", () => ({
  api: {
    getSystemStatus: vi.fn(),
  },
}));

import { api } from "@/lib/api";

function makeStatus(overrides: Partial<SystemStatus> = {}): SystemStatus {
  return {
    status: "ok",
    knowledge_sources: [
      {
        id: "ks-1",
        slug: "handbook",
        name: "Employee Handbook",
        source_type: "s3",
        status: "ready",
        chunk_count: 42,
        last_sync_at: "2026-01-01T00:00:00Z",
        connector_name: "S3 Prod",
      },
    ],
    connectors: [
      { id: "c-1", slug: "notion-main", name: "Notion Main", connector_type: "notion", created_at: "2026-01-01T00:00:00Z" },
    ],
    ...overrides,
  };
}

describe("AdminHealthPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(api.getSystemStatus).mockResolvedValue(makeStatus());
  });

  it("shows a loading state before the status resolves", () => {
    vi.mocked(api.getSystemStatus).mockReturnValue(new Promise(() => {}));
    render(<AdminHealth />);

    expect(screen.getByText("health.loadingStatus")).toBeInTheDocument();
  });

  it("shows the all-operational banner when status is ok", async () => {
    render(<AdminHealth />);

    expect(await screen.findByText("health.allOperational")).toBeInTheDocument();
  });

  it("shows the degraded banner when status is degraded", async () => {
    vi.mocked(api.getSystemStatus).mockResolvedValue(makeStatus({ status: "degraded" }));
    render(<AdminHealth />);

    expect(await screen.findByText("health.someDegraded")).toBeInTheDocument();
  });

  it("renders knowledge source rows, and the empty state when there are none", async () => {
    render(<AdminHealth />);

    expect(await screen.findByText("Employee Handbook")).toBeInTheDocument();
    expect(screen.getByText("42")).toBeInTheDocument();
  });

  it("shows the knowledge-sources empty state when there are none", async () => {
    vi.mocked(api.getSystemStatus).mockResolvedValue(makeStatus({ knowledge_sources: [] }));
    render(<AdminHealth />);

    expect(await screen.findByText("health.noKnowledgeSources")).toBeInTheDocument();
  });

  it("renders connector cards, and the empty state when there are none", async () => {
    vi.mocked(api.getSystemStatus).mockResolvedValue(makeStatus({ connectors: [] }));
    render(<AdminHealth />);

    expect(await screen.findByText("health.noConnectorsConfigured")).toBeInTheDocument();
  });

  it("clicking refresh calls getSystemStatus again", async () => {
    const user = userEvent.setup();
    render(<AdminHealth />);

    await screen.findByText("health.allOperational");
    const callsBefore = vi.mocked(api.getSystemStatus).mock.calls.length;
    await user.click(screen.getByText("health.refresh"));

    await waitFor(() =>
      expect(vi.mocked(api.getSystemStatus).mock.calls.length).toBeGreaterThan(callsBefore)
    );
  });

  it("toggling auto-refresh flips the label between live and paused", async () => {
    const user = userEvent.setup();
    render(<AdminHealth />);

    await screen.findByText("health.allOperational");
    expect(screen.getByText("health.live")).toBeInTheDocument();

    await user.click(screen.getByText("health.live"));

    expect(screen.getByText("health.paused")).toBeInTheDocument();
  });

  it("shows an error banner when loading fails", async () => {
    vi.mocked(api.getSystemStatus).mockRejectedValue(new Error("Status unavailable"));
    render(<AdminHealth />);

    expect(await screen.findByText("Status unavailable")).toBeInTheDocument();
  });
});

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import PlatformHealthPage from "./PlatformHealthPage";
import { api } from "@/lib/api";
import type { PlatformStatus } from "@/lib/api";

vi.mock("@/lib/api", () => ({
  api: {
    getPlatformStatus: vi.fn(),
  },
}));

function makeStatus(overrides: Partial<PlatformStatus> = {}): PlatformStatus {
  return {
    status: "ok",
    service: "sovren-api",
    environment: "production",
    services: {
      database: { status: "ok" },
      qdrant: { status: "ok", collections: 4 },
      redis: { status: "ok" },
    },
    ...overrides,
  };
}

describe("PlatformHealthPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("shows a loading state before the status resolves", () => {
    vi.mocked(api.getPlatformStatus).mockReturnValue(new Promise(() => {}));
    render(<PlatformHealthPage />);

    expect(screen.getByText("health.loadingStatus")).toBeInTheDocument();
  });

  it("renders the overall status and per-service cards on success", async () => {
    vi.mocked(api.getPlatformStatus).mockResolvedValue(makeStatus());
    render(<PlatformHealthPage />);

    expect(await screen.findByText("health.allOperational")).toBeInTheDocument();
    expect(screen.getByText("PostgreSQL")).toBeInTheDocument();
    expect(screen.getByText("Qdrant")).toBeInTheDocument();
    expect(screen.getByText("Redis")).toBeInTheDocument();
    expect(screen.getAllByText("health.operational")).toHaveLength(3);
  });

  it("renders a degraded banner and a down service's detail when a service is unhealthy", async () => {
    vi.mocked(api.getPlatformStatus).mockResolvedValue(
      makeStatus({
        status: "degraded",
        services: {
          database: { status: "ok" },
          qdrant: { status: "error", detail: "connection refused" },
          redis: { status: "ok" },
        },
      })
    );
    render(<PlatformHealthPage />);

    expect(await screen.findByText("health.someDegraded")).toBeInTheDocument();
    expect(screen.getByText("health.down")).toBeInTheDocument();
    expect(screen.getByText("— connection refused")).toBeInTheDocument();
  });

  it("shows an error message when the status request fails", async () => {
    vi.mocked(api.getPlatformStatus).mockRejectedValue(new Error("service unreachable"));
    render(<PlatformHealthPage />);

    expect(await screen.findByText("service unreachable")).toBeInTheDocument();
  });

  it("clicking refresh re-fetches the status", async () => {
    const user = userEvent.setup();
    vi.mocked(api.getPlatformStatus).mockResolvedValue(makeStatus());
    render(<PlatformHealthPage />);

    await screen.findByText("health.allOperational");
    const callsBeforeClick = vi.mocked(api.getPlatformStatus).mock.calls.length;

    await user.click(screen.getByRole("button", { name: /health.refresh/ }));

    expect(vi.mocked(api.getPlatformStatus).mock.calls.length).toBeGreaterThan(callsBeforeClick);
  });

  it("clicking the live/paused toggle flips its label", async () => {
    const user = userEvent.setup();
    vi.mocked(api.getPlatformStatus).mockResolvedValue(makeStatus());
    render(<PlatformHealthPage />);

    await screen.findByText("health.allOperational");
    expect(screen.getByRole("button", { name: /health.live/ })).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /health.live/ }));

    expect(screen.getByRole("button", { name: /health.paused/ })).toBeInTheDocument();
  });
});

import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import PlatformUsagePage from "./PlatformUsagePage";
import { api } from "@/lib/api";
import type { PlatformUsageSummary, PlatformUsageTimeseriesPoint } from "@/lib/api";

vi.mock("@/lib/api", () => ({
  api: {
    getPlatformUsageSummary: vi.fn(),
    getPlatformUsageTimeseries: vi.fn(),
  },
}));

function makeSummary(overrides: Partial<PlatformUsageSummary> = {}): PlatformUsageSummary {
  return {
    total_tokens: 1_500_000,
    total_cost_usd: 42.5,
    total_billed_cost_eur: 39.1,
    total_requests: 320,
    input_tokens: 1_000_000,
    output_tokens: 500_000,
    credits_used: 4250,
    credits_value_eur: 39.1,
    unpriced_records: 0,
    by_provider: [{
      provider: "openai", operation: "agent_completion", billing_class: "managed", cost_status: "priced",
      requests: 300, provider_cost_usd: 42.5, provider_cost_eur: 39.1,
      billed_cost_eur: 78.2, credits: 7820, unpriced_records: 0,
    }],
    by_tenant: [
      {
        tenant_id: "tenant-1", tenant_slug: "acme", tenant_name: "Acme Ltd",
        tokens: 900_000, cost: 20, provider_cost_eur: 18.4, billed_cost_eur: 36.8, requests: 150, credits: 2000, credits_value_eur: 18.4,
      },
    ],
    ...overrides,
  };
}

function makeTimeseries(): PlatformUsageTimeseriesPoint[] {
  return [
    { date: "2026-01-01", total_tokens: 1000, total_cost_usd: 1.2, request_count: 10 },
    { date: "2026-01-02", total_tokens: 2000, total_cost_usd: 2.4, request_count: 20 },
  ];
}

describe("PlatformUsagePage", () => {
  it("shows cache reuse with coverage, without calling unknown historical data a miss", async () => {
    vi.mocked(api.getPlatformUsageSummary).mockResolvedValue(makeSummary({cache_usage: {
      reported_calls: 2, unreported_calls: 3, reported_input_tokens: 10000,
      cache_read_tokens: 9000, cache_write_tokens: 500, reasoning_tokens: 100, hit_rate_pct: 90,
    }}));
    vi.mocked(api.getPlatformUsageTimeseries).mockResolvedValue([]);
    render(<PlatformUsagePage />);
    expect(await screen.findByText("90%")).toBeInTheDocument();
    expect(screen.getByRole("region", {name: "usage.cacheTitle"})).toHaveTextContent("usage.cacheCoverage");
  });

  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("shows a loading state before the summary resolves", () => {
    vi.mocked(api.getPlatformUsageSummary).mockReturnValue(new Promise(() => {}));
    vi.mocked(api.getPlatformUsageTimeseries).mockReturnValue(new Promise(() => {}));
    const { container } = render(<PlatformUsagePage />);

    expect(container.querySelector(".animate-spin")).toBeInTheDocument();
  });

  it("renders the summary cards and the by-tenant table on success", async () => {
    vi.mocked(api.getPlatformUsageSummary).mockResolvedValue(makeSummary());
    vi.mocked(api.getPlatformUsageTimeseries).mockResolvedValue(makeTimeseries());
    render(<PlatformUsagePage />);

    expect(await screen.findByText("1.50M")).toBeInTheDocument();
    expect(screen.getAllByText("$42.50").length).toBeGreaterThan(0);
    expect(screen.getByText("320")).toBeInTheDocument();
    expect(screen.getByText("Acme Ltd")).toBeInTheDocument();
    expect(screen.getByText("openai / agent_completion")).toBeInTheDocument();
  });

  it("shows the Sovren-credit equivalent paired with the real cost, overall and per tenant", async () => {
    vi.mocked(api.getPlatformUsageSummary).mockResolvedValue(makeSummary());
    vi.mocked(api.getPlatformUsageTimeseries).mockResolvedValue(makeTimeseries());
    render(<PlatformUsagePage />);

    expect(await screen.findByText("usage.creditsEquivalentSub")).toBeInTheDocument();
    expect(screen.getByText("usage.creditsEquivalentInline")).toBeInTheDocument();
  });

  it("shows an error message when loading fails", async () => {
    vi.mocked(api.getPlatformUsageSummary).mockRejectedValue(new Error("usage service down"));
    vi.mocked(api.getPlatformUsageTimeseries).mockRejectedValue(new Error("usage service down"));
    render(<PlatformUsagePage />);

    expect(await screen.findByText("usage service down")).toBeInTheDocument();
  });

  it("clicking a tenant row in the table filters usage to that tenant", async () => {
    const user = userEvent.setup();
    vi.mocked(api.getPlatformUsageSummary).mockResolvedValue(makeSummary());
    vi.mocked(api.getPlatformUsageTimeseries).mockResolvedValue(makeTimeseries());
    render(<PlatformUsagePage />);

    await screen.findByText("Acme Ltd");
    await user.click(screen.getByRole("button", { name: /Acme Ltd/ }));

    expect(await screen.findByText("usage.filteredToTenant")).toBeInTheDocument();
    expect(vi.mocked(api.getPlatformUsageSummary).mock.calls.at(-1)?.[0]).toEqual(
      expect.objectContaining({ tenant_id: "tenant-1" })
    );
  });

  it("clicking clear filter removes the tenant filter", async () => {
    const user = userEvent.setup();
    vi.mocked(api.getPlatformUsageSummary).mockResolvedValue(makeSummary());
    vi.mocked(api.getPlatformUsageTimeseries).mockResolvedValue(makeTimeseries());
    render(<PlatformUsagePage />);

    await screen.findByText("Acme Ltd");
    await user.click(screen.getByRole("button", { name: /Acme Ltd/ }));
    await screen.findByText("usage.filteredToTenant");

    await user.click(screen.getByRole("button", { name: /usage.clearFilter/ }));

    expect(screen.queryByText("usage.filteredToTenant")).not.toBeInTheDocument();
  });

  it("scopes the summary/by-tenant call to the same window as the chart, not calendar-month-to-date", async () => {
    /* Regression: the summary call used to omit start_date entirely, so it
     * silently defaulted server-side to the start of the calendar month
     * while the chart used a completely different, independently-selected
     * rolling window -- the KPI tiles and the chart could (and did) show
     * numbers from two unrelated periods with no indication they differed. */
    const user = userEvent.setup();
    vi.mocked(api.getPlatformUsageSummary).mockResolvedValue(makeSummary());
    vi.mocked(api.getPlatformUsageTimeseries).mockResolvedValue(makeTimeseries());
    render(<PlatformUsagePage />);

    await screen.findByText("Acme Ltd");
    const initialCall = vi.mocked(api.getPlatformUsageSummary).mock.calls.at(-1)?.[0];
    expect(initialCall?.start_date).toBeTruthy();

    const select = screen.getByDisplayValue("usage.days30");
    await user.selectOptions(select, "90");

    await waitFor(() => {
      const latestCall = vi.mocked(api.getPlatformUsageSummary).mock.calls.at(-1)?.[0];
      expect(latestCall?.start_date).not.toEqual(initialCall?.start_date);
    });
    const latestTimeseriesCall = vi.mocked(api.getPlatformUsageTimeseries).mock.calls.at(-1)?.[0];
    expect(latestTimeseriesCall?.days).toBe(90);
  });

  it("renders a no-data message when the timeseries is empty", async () => {
    vi.mocked(api.getPlatformUsageSummary).mockResolvedValue(makeSummary({ by_tenant: [] }));
    vi.mocked(api.getPlatformUsageTimeseries).mockResolvedValue([]);
    render(<PlatformUsagePage />);

    expect(await screen.findByText("usage.noUsageDataForPeriod")).toBeInTheDocument();
    expect(screen.getByText("usage.noDataForPeriod")).toBeInTheDocument();
  });
});

import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import AdminUsage from "./AdminUsagePage";
import type { CreditPlan, RecentUsageItem, UsageSummary, UsageTimeseriesPoint } from "@/lib/api";

vi.mock("@/lib/api", () => ({
  api: {
    getUsageSummary: vi.fn(),
    getUsageTimeseries: vi.fn(),
    getRecentUsage: vi.fn(),
    getCreditPlan: vi.fn(),
    updateCreditPlan: vi.fn(),
  },
}));

import { api } from "@/lib/api";

function makeSummary(overrides: Partial<UsageSummary> = {}): UsageSummary {
  return {
    total_requests: 120,
    by_agent: [{ agent_slug: "hr", requests: 80, credits: 40 }],
    by_user: [{ user_id: "user-1", user_email: "jane@example.com", requests: 60, credits: 30 }],
    by_model: [{ model: "gpt-mini", requests: 100, credits: 50 }],
    credits_used: 250,
    credits_included: 1000,
    used_pct: 25,
    overage_enabled: false,
    ...overrides,
  };
}

function makeCreditPlan(overrides: Partial<CreditPlan> = {}): CreditPlan {
  return { monthly_credits: 1000, alert_threshold_pct: 80, overage_enabled: false, ...overrides };
}

function makeTimeseries(): UsageTimeseriesPoint[] {
  return [
    { date: "2026-01-01", request_count: 10, credits: 5 },
    { date: "2026-01-02", request_count: 20, credits: 12 },
  ];
}

function makeRecentItem(overrides: Partial<RecentUsageItem> = {}): RecentUsageItem {
  return {
    id: "req-1",
    user_email: "jane@example.com",
    agent_slug: "hr",
    model: "gpt-mini",
    created_at: "2026-01-01T00:00:00Z",
    call_count: 1,
    credits: 3,
    ...overrides,
  };
}

describe("AdminUsagePage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(api.getUsageSummary).mockResolvedValue(makeSummary());
    vi.mocked(api.getUsageTimeseries).mockResolvedValue(makeTimeseries());
    vi.mocked(api.getRecentUsage).mockResolvedValue([makeRecentItem()]);
    vi.mocked(api.getCreditPlan).mockResolvedValue(makeCreditPlan());
  });

  it("shows a loading state before data resolves", () => {
    vi.mocked(api.getUsageSummary).mockReturnValue(new Promise(() => {}));
    const { container } = render(<AdminUsage />);

    expect(container.querySelector(".animate-spin")).toBeInTheDocument();
  });

  it("shows the credit status banner always, without needing a tab click", async () => {
    render(<AdminUsage />);

    expect(await screen.findByText("250 / 1000")).toBeInTheDocument();
    expect(screen.getByText("usage.creditsRemaining")).toBeInTheDocument();
  });

  it("loads and renders the agent breakdown by default", async () => {
    render(<AdminUsage />);

    await screen.findByText("250 / 1000");
    expect(screen.getAllByText("hr").length).toBeGreaterThan(0);
  });

  it("shows the no-data message when the timeseries is empty", async () => {
    vi.mocked(api.getUsageTimeseries).mockResolvedValue([]);
    render(<AdminUsage />);

    expect(await screen.findByText("usage.noUsageDataForPeriod")).toBeInTheDocument();
  });

  it("switching the breakdown tab shows the corresponding rows", async () => {
    const user = userEvent.setup();
    render(<AdminUsage />);

    await screen.findByText("250 / 1000");
    await user.click(screen.getByRole("button", { name: "usage.byUser" }));

    expect(screen.getAllByText("jane@example.com").length).toBeGreaterThan(0);
  });

  it("changing the chart-days select refetches the timeseries with the new value", async () => {
    const user = userEvent.setup();
    render(<AdminUsage />);

    await screen.findByText("250 / 1000");
    await user.selectOptions(screen.getByDisplayValue("usage.days30"), "7");

    await waitFor(() =>
      expect(api.getUsageTimeseries).toHaveBeenLastCalledWith({ days: 7 })
    );
  });

  it("renders recent request rows, and the empty state when there are none", async () => {
    render(<AdminUsage />);

    expect(await screen.findByText("gpt-mini")).toBeInTheDocument();
  });

  it("shows the call count and credits for a conversation that triggered several real LLM calls", async () => {
    vi.mocked(api.getRecentUsage).mockResolvedValue([
      makeRecentItem({ agent_slug: "hr_specialist-1", model: "gpt-5.6-luna", call_count: 11, credits: 6 }),
    ]);
    render(<AdminUsage />);

    await screen.findByText("gpt-5.6-luna");
    expect(screen.getByText("11")).toBeInTheDocument();
    expect(screen.getByText("6")).toBeInTheDocument();
  });

  it("shows the recent-usage empty state when there are none", async () => {
    vi.mocked(api.getRecentUsage).mockResolvedValue([]);
    render(<AdminUsage />);

    expect(await screen.findByText("usage.noRecentUsage")).toBeInTheDocument();
  });

  it("clicking next page fetches recent usage with an incremented offset", async () => {
    const user = userEvent.setup();
    const fullPage = Array.from({ length: 15 }, (_, i) => makeRecentItem({ id: `req-${i}` }));
    vi.mocked(api.getRecentUsage).mockResolvedValue(fullPage);
    render(<AdminUsage />);

    await screen.findByText("250 / 1000");
    await user.click(screen.getByText("usage.nextPage"));

    await waitFor(() =>
      expect(api.getRecentUsage).toHaveBeenLastCalledWith({ limit: 15, offset: 15 })
    );
  });

  it("clicking refresh re-fetches all usage data", async () => {
    const user = userEvent.setup();
    render(<AdminUsage />);

    await screen.findByText("250 / 1000");
    await user.click(screen.getByText("usage.refresh"));

    await waitFor(() => expect(api.getUsageSummary).toHaveBeenCalledTimes(2));
  });

  it("shows an error banner when loading fails", async () => {
    vi.mocked(api.getUsageSummary).mockRejectedValue(new Error("Usage unavailable"));
    render(<AdminUsage />);

    expect(await screen.findByText("Usage unavailable")).toBeInTheDocument();
  });

  it("the plan settings tab shows the form, seeded with the current plan", async () => {
    const user = userEvent.setup();
    render(<AdminUsage />);

    await screen.findByText("250 / 1000");
    await user.click(screen.getByRole("button", { name: "usage.planSettingsTab" }));

    expect(await screen.findByDisplayValue("1000")).toBeInTheDocument();
    expect(screen.getByDisplayValue("80")).toBeInTheDocument();
  });

  it("saving the credit plan form calls updateCreditPlan", async () => {
    const user = userEvent.setup();
    vi.mocked(api.updateCreditPlan).mockResolvedValue(makeCreditPlan({ monthly_credits: 2000 }));
    render(<AdminUsage />);

    await screen.findByText("250 / 1000");
    await user.click(screen.getByRole("button", { name: "usage.planSettingsTab" }));
    await screen.findByDisplayValue("1000");

    await user.clear(screen.getByLabelText("usage.monthlyCreditsLabel"));
    await user.type(screen.getByLabelText("usage.monthlyCreditsLabel"), "2000");
    await user.click(screen.getByRole("button", { name: "usage.save" }));

    expect(api.updateCreditPlan).toHaveBeenCalledWith({
      monthly_credits: 2000,
      alert_threshold_pct: 80,
      overage_enabled: false,
    });
  });

  it("shows an error banner instead of failing silently when saving the credit plan fails", async () => {
    const user = userEvent.setup();
    vi.mocked(api.updateCreditPlan).mockRejectedValue(new Error("Plan is locked by billing"));
    render(<AdminUsage />);

    await screen.findByText("250 / 1000");
    await user.click(screen.getByRole("button", { name: "usage.planSettingsTab" }));
    await screen.findByDisplayValue("1000");

    await user.click(screen.getByRole("button", { name: "usage.save" }));

    expect(await screen.findByText("Plan is locked by billing")).toBeInTheDocument();
  });
});

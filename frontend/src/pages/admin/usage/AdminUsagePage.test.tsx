import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import AdminUsage from "./AdminUsagePage";
import { useAuth } from "@/stores/auth";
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
    by_user: [{ user_id: "user-1", user_email: "jane@example.com", actor_type: "user", actor_id: "user-1", requests: 60, credits: 30 }],
    by_model: [{ model: "gpt-mini", provider: "openai", requests: 100, credits: 50, provider_cost_usd: 0.25, provider_cost_eur: 0.23, unpriced_records: 0, cost_status: "priced", billing_class: "managed" }],
    by_provider: [{ provider: "linkup", operation: "web_search", billing_class: "managed", cost_status: "priced", requests: 12, provider_cost_usd: 0.06, provider_cost_eur: 0.055, billed_cost_eur: 0.11, credits: 11, unpriced_records: 0 }],
    unpriced_records: 0,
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
  const item = {
    id: "req-1",
    user_email: "jane@example.com",
    actor_type: "user",
    actor_id: "user-1",
    agent_slug: "hr",
    model: "gpt-mini",
    created_at: "2026-01-01T00:00:00Z",
    call_count: 1,
    credits: 3,
    ...overrides,
  };
  return { ...item, models: overrides.models ?? [item.display_name ?? item.model] };
}

describe("AdminUsagePage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useAuth.setState({ user: { id: "u1", email: "admin@example.com", role: "admin", is_active: true, created_at: "2026-01-01T00:00:00Z" } });
    vi.mocked(api.getUsageSummary).mockResolvedValue(makeSummary());
    vi.mocked(api.getUsageTimeseries).mockResolvedValue(makeTimeseries());
    vi.mocked(api.getRecentUsage).mockResolvedValue([makeRecentItem()]);
    vi.mocked(api.getCreditPlan).mockResolvedValue(makeCreditPlan());
  });

  afterEach(() => {
    useAuth.setState({ user: null });
  });

  it("hides the plan settings tab for an analyst", async () => {
    useAuth.setState({ user: { id: "u2", email: "analyst@example.com", role: "analyst", is_active: true, created_at: "2026-01-01T00:00:00Z" } });
    render(<AdminUsage />);

    await screen.findByText("250 / 1000");
    expect(screen.queryByRole("button", { name: "usage.planSettingsTab" })).not.toBeInTheDocument();
  });

  it("shows a loading state before data resolves", () => {
    vi.mocked(api.getUsageSummary).mockReturnValue(new Promise(() => {}));
    const { container } = render(<AdminUsage />);

    expect(container.querySelector(".animate-spin")).toBeInTheDocument();
  });

  it("renders the daily usage bars when fake timeseries data is available", async () => {
    render(<AdminUsage />);

    await screen.findByText("250 / 1000");
    expect(screen.getByTestId("daily-usage-chart")).toBeInTheDocument();
    expect(screen.getByTestId("daily-usage-chart").querySelectorAll(".bg-ink").length).toBe(2);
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

  it("labels customer-hosted model usage as excluded from Sovren COGS", async () => {
    const user = userEvent.setup();
    vi.mocked(api.getUsageSummary).mockResolvedValue(makeSummary({
      by_model: [{
        model: "local:fb947e87-dddc-4e3d-b4f3-aec20863c013", display_name: "Qwen3 32B (Private)",
        requests: 1, credits: 0, provider: "customer_hosted", billing_class: "customer_hosted",
        cost_status: "customer_hosted", provider_cost_usd: 0, provider_cost_eur: 0, unpriced_records: 0,
      }],
    }));
    render(<AdminUsage />);

    await screen.findByText("250 / 1000");
    await user.click(screen.getByRole("button", { name: "usage.byModel" }));

    expect(screen.getAllByText("Qwen3 32B (Private)").length).toBeGreaterThanOrEqual(2);
    expect(screen.queryByText("local:fb947e87-dddc-4e3d-b4f3-aec20863c013")).not.toBeInTheDocument();
    expect(screen.getByText("usage.customerHostedExcluded")).toBeInTheDocument();
  });

  it("shows provider costs and warns when an operation is unpriced", async () => {
    const user = userEvent.setup();
    vi.mocked(api.getUsageSummary).mockResolvedValue(makeSummary({
      unpriced_records: 1,
      by_provider: [{
        provider: "sandbox_runner", operation: "sandbox_execution", billing_class: "unpriced",
        cost_status: "unpriced", requests: 1, provider_cost_usd: 0, provider_cost_eur: 0,
        billed_cost_eur: 0, credits: 0, unpriced_records: 1,
      }],
    }));
    render(<AdminUsage />);

    expect(await screen.findByRole("alert")).toHaveTextContent("usage.unpricedCostWarning");
    await user.click(screen.getByRole("button", { name: "usage.byProvider" }));
    expect(screen.getByText("sandbox_runner / sandbox_execution")).toBeInTheDocument();
    expect(screen.getByText("usage.colProviderCost")).toBeInTheDocument();
    expect(screen.getByText("usage.unpricedExcluded")).toBeInTheDocument();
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

    expect(await screen.findByRole("cell", { name: "gpt-mini" })).toBeInTheDocument();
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

  it("shows every model used in a grouped request", async () => {
    vi.mocked(api.getRecentUsage).mockResolvedValue([
      makeRecentItem({
        model: "2 models",
        models: ["gpt-5.6-luna", "mistral-large-2512"],
        call_count: 5,
      }),
    ]);
    render(<AdminUsage />);

    expect(await screen.findByText("gpt-5.6-luna")).toBeInTheDocument();
    expect(screen.getByText("mistral-large-2512")).toBeInTheDocument();
    expect(screen.queryByText("2 models")).not.toBeInTheDocument();
  });

  it("selecting an agent filter refetches recent usage scoped to that agent and resets to page 1", async () => {
    const user = userEvent.setup();
    render(<AdminUsage />);

    await screen.findByText("250 / 1000");
    await user.selectOptions(screen.getByDisplayValue("usage.allAgents"), "hr");

    await waitFor(() =>
      expect(api.getRecentUsage).toHaveBeenLastCalledWith({
        limit: 15, offset: 0, agent_slug: "hr", user_id: undefined, model: undefined,
      })
    );
  });

  it("selecting a user filter refetches recent usage scoped to that user", async () => {
    const user = userEvent.setup();
    render(<AdminUsage />);

    await screen.findByText("250 / 1000");
    await user.selectOptions(screen.getByDisplayValue("usage.allUsers"), "user-1");

    await waitFor(() =>
      expect(api.getRecentUsage).toHaveBeenLastCalledWith({
        limit: 15, offset: 0, agent_slug: undefined, user_id: "user-1", model: undefined,
      })
    );
  });

  it("selecting a model filter refetches recent usage scoped to that model", async () => {
    const user = userEvent.setup();
    render(<AdminUsage />);

    await screen.findByText("250 / 1000");
    await user.selectOptions(screen.getByDisplayValue("usage.allModels"), "gpt-mini");

    await waitFor(() =>
      expect(api.getRecentUsage).toHaveBeenLastCalledWith({
        limit: 15, offset: 0, agent_slug: undefined, user_id: undefined, model: "gpt-mini",
      })
    );
  });

  it("clearing filters resets all three and refetches unfiltered", async () => {
    const user = userEvent.setup();
    render(<AdminUsage />);

    await screen.findByText("250 / 1000");
    await user.selectOptions(screen.getByDisplayValue("usage.allAgents"), "hr");
    await screen.findByText("usage.clearFilters");
    await user.click(screen.getByText("usage.clearFilters"));

    await waitFor(() =>
      expect(api.getRecentUsage).toHaveBeenLastCalledWith({
        limit: 15, offset: 0, agent_slug: undefined, user_id: undefined, model: undefined,
      })
    );
    expect(screen.queryByText("usage.clearFilters")).not.toBeInTheDocument();
  });

  it("an earlier in-flight fetch resolving after a newer one does not clobber the newer result", async () => {
    const user = userEvent.setup();
    let resolveSecond!: (v: RecentUsageItem[]) => void;
    vi.mocked(api.getRecentUsage)
      .mockResolvedValueOnce([makeRecentItem()]) // initial mount
      .mockImplementationOnce(() => new Promise((resolve) => { resolveSecond = resolve; })) // 1st filter change (slow)
      .mockResolvedValueOnce([makeRecentItem({ id: "req-final", model: "final-model" })]); // 2nd filter change (fast)
    render(<AdminUsage />);

    await screen.findByText("250 / 1000");
    await user.selectOptions(screen.getByDisplayValue("usage.allAgents"), "hr");
    // A second, later filter change fires and resolves before the first one does.
    await user.selectOptions(screen.getByDisplayValue("usage.allUsers"), "user-1");
    await screen.findByRole("cell", { name: "final-model" });

    // The earlier (slower) fetch finally resolves -- must not overwrite the
    // already-displayed, newer result.
    resolveSecond([makeRecentItem({ id: "req-stale", model: "stale-model" })]);
    await new Promise((r) => setTimeout(r, 0));

    expect(screen.queryByRole("cell", { name: "stale-model" })).not.toBeInTheDocument();
    expect(screen.getByRole("cell", { name: "final-model" })).toBeInTheDocument();
  });

  it("shows a filter-specific empty state when a filter is active and nothing matches", async () => {
    const user = userEvent.setup();
    render(<AdminUsage />);

    await screen.findByText("250 / 1000");
    vi.mocked(api.getRecentUsage).mockResolvedValue([]);
    await user.selectOptions(screen.getByDisplayValue("usage.allAgents"), "hr");

    expect(await screen.findByText("usage.noRecentUsageForFilters")).toBeInTheDocument();
    expect(screen.queryByText("usage.noRecentUsage")).not.toBeInTheDocument();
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

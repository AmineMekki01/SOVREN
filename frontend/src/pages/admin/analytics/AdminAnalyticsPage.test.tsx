import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import AdminAnalytics, { buildLeaderboard, computeAdoptionScore, scoreTier } from "./AdminAnalyticsPage";
import type { AgentSetting } from "@/pages/admin/agents/api";
import type {
  AdoptionSummaryPoint,
  AgentModelBreakdown,
  ErrorRatePoint,
  FeedbackTrendPoint,
  RetentionPoint,
} from "./api";

vi.mock("@/lib/api", () => ({
  api: {
    listAgentSettings: vi.fn(),
    getAdoption: vi.fn(),
    getAdoptionSummary: vi.fn(),
    getModelBreakdownByAgent: vi.fn(),
    getFeedbackTrend: vi.fn(),
    getErrorRate: vi.fn(),
    getRetention: vi.fn(),
  },
}));

import { api } from "@/lib/api";

function makeAgent(overrides: Partial<AgentSetting> = {}): AgentSetting {
  return { slug: "hr", name: "HR Assistant", ...overrides } as AgentSetting;
}

describe("computeAdoptionScore", () => {
  it("weights reach 60% and retention 40% when both are known", () => {
    // reach = 5/10 = 50%, retention = 80% -> 0.6*50 + 0.4*80 = 62
    const result = computeAdoptionScore(5, 10, 80);
    expect(result).toEqual({ score: 62, reachPct: 50, basis: "reach_and_retention" });
  });

  it("falls back to reach alone when retention has no data yet, instead of scoring it zero", () => {
    const result = computeAdoptionScore(5, 10, null);
    expect(result).toEqual({ score: 50, reachPct: 50, basis: "reach_only" });
  });

  it("caps reach at 100% even if active users exceeds the tenant headcount", () => {
    const result = computeAdoptionScore(15, 10, null);
    expect(result?.reachPct).toBe(100);
    expect(result?.score).toBe(100);
  });

  it("returns null when the tenant user count is unknown", () => {
    expect(computeAdoptionScore(5, 0, 80)).toBeNull();
  });

  it("returns null when the agent has no adoption data at all", () => {
    expect(computeAdoptionScore(null, 10, 80)).toBeNull();
  });
});

describe("scoreTier", () => {
  it("tiers strong/moderate/low at 70 and 40", () => {
    expect(scoreTier(70)).toBe("success");
    expect(scoreTier(69)).toBe("warning");
    expect(scoreTier(40)).toBe("warning");
    expect(scoreTier(39)).toBe("danger");
  });
});

describe("buildLeaderboard", () => {
  it("computes score, up-rate, error-rate, retention, credits and top model per agent", () => {
    const agents = [makeAgent({ slug: "hr", name: "HR Assistant" })];
    const adoptionSummary: AdoptionSummaryPoint[] = [{ agent_slug: "hr", active_users: 5, conversations: 9 }];
    const feedback: FeedbackTrendPoint[] = [
      { date: "2026-01-01", agent_slug: "hr", thumbs_up: 3, thumbs_down: 1 },
    ];
    const errors: ErrorRatePoint[] = [
      { date: "2026-01-01", agent_slug: "hr", total: 10, errors: 2 },
    ];
    const retention: RetentionPoint[] = [
      { agent_slug: "hr", weeks_since_first_use: 0, retained_pct: 100, cohort_size: 4 },
      { agent_slug: "hr", weeks_since_first_use: 1, retained_pct: 75, cohort_size: 4 },
    ];
    const models: AgentModelBreakdown[] = [
      { agent_slug: "hr", model: "gpt-mini", requests: 3, credits: 1 },
      { agent_slug: "hr", model: "gpt-large", requests: 8, credits: 5 },
    ];

    const rows = buildLeaderboard({
      agents, adoptionSummary, tenantUserCount: 10, feedback, errors, retention, modelBreakdown: models,
    });

    expect(rows).toEqual([
      {
        slug: "hr",
        name: "HR Assistant",
        activeUsers: 5,
        conversations: 9,
        tenantUserCount: 10,
        reachPct: 50,
        upRatePct: 75,
        errorRatePct: 20,
        retentionPct: 75,
        retentionCohortSize: 4,
        adoptionScore: 60, // 0.6*50 + 0.4*75
        adoptionScoreBasis: "reach_and_retention",
        credits: 6,
        topModel: "gpt-large",
      },
    ]);
  });

  it("shows null metrics for an agent with no data in the window, not zero", () => {
    const rows = buildLeaderboard({
      agents: [makeAgent({ slug: "quiet", name: "Quiet Agent" })],
      adoptionSummary: [],
      tenantUserCount: 10,
      feedback: [],
      errors: [],
      retention: [],
      modelBreakdown: [],
    });
    expect(rows[0]).toMatchObject({
      activeUsers: null,
      conversations: null,
      adoptionScore: null,
      upRatePct: null,
      errorRatePct: null,
      retentionPct: null,
      credits: null,
      topModel: null,
    });
  });

  it("sorts by adoption score descending", () => {
    const agents = [makeAgent({ slug: "low", name: "Low" }), makeAgent({ slug: "high", name: "High" })];
    const adoptionSummary: AdoptionSummaryPoint[] = [
      { agent_slug: "low", active_users: 1, conversations: 1 },
      { agent_slug: "high", active_users: 9, conversations: 9 },
    ];
    const rows = buildLeaderboard({
      agents, adoptionSummary, tenantUserCount: 10, feedback: [], errors: [], retention: [], modelBreakdown: [],
    });
    expect(rows.map((r) => r.slug)).toEqual(["high", "low"]);
  });
});

function makeAgentList(): AgentSetting[] {
  return [makeAgent({ slug: "hr", name: "HR Assistant" })];
}

describe("AdminAnalyticsPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(api.listAgentSettings).mockResolvedValue(makeAgentList());
    vi.mocked(api.getAdoption).mockResolvedValue([
      { date: "2026-01-01", agent_slug: "hr", active_users: 4, conversations: 6 },
    ]);
    vi.mocked(api.getAdoptionSummary).mockResolvedValue({
      tenant_user_count: 10,
      by_agent: [{ agent_slug: "hr", active_users: 4, conversations: 6 }],
    });
    vi.mocked(api.getModelBreakdownByAgent).mockResolvedValue([
      { agent_slug: "hr", model: "gpt-mini", requests: 4, credits: 2 },
    ]);
    vi.mocked(api.getFeedbackTrend).mockResolvedValue([
      { date: "2026-01-01", agent_slug: "hr", thumbs_up: 2, thumbs_down: 0 },
    ]);
    vi.mocked(api.getErrorRate).mockResolvedValue([
      { date: "2026-01-01", agent_slug: "hr", total: 4, errors: 0 },
    ]);
    vi.mocked(api.getRetention).mockResolvedValue([
      { agent_slug: "hr", weeks_since_first_use: 1, retained_pct: 50, cohort_size: 2 },
    ]);
  });

  it("shows a loading state before data resolves", () => {
    vi.mocked(api.listAgentSettings).mockReturnValue(new Promise(() => {}));
    const { container } = render(<AdminAnalytics />);
    expect(container.querySelector(".animate-spin")).toBeInTheDocument();
  });

  it("renders the leaderboard with the adoption score and credits once data resolves", async () => {
    render(<AdminAnalytics />);
    expect(await screen.findByText("HR Assistant")).toBeInTheDocument();
    const row = screen.getByText("HR Assistant").closest("tr")!;
    // score = 0.6*reach(4/10=40) + 0.4*retention(50) = 44
    expect(within(row).getByText("44")).toBeInTheDocument();
    expect(within(row).getByText("2")).toBeInTheDocument(); // credits column
  });

  it("shows an em dash for an agent absent from every dataset", async () => {
    vi.mocked(api.listAgentSettings).mockResolvedValue([
      ...makeAgentList(),
      makeAgent({ slug: "quiet", name: "Quiet Agent" }),
    ]);
    render(<AdminAnalytics />);
    await screen.findByText("Quiet Agent");
    const row = screen.getByText("Quiet Agent").closest("tr");
    expect(row).not.toBeNull();
    expect(row!.textContent).toContain("—");
  });

  it("changing the day-range selector refetches all endpoints with the new value", async () => {
    const user = userEvent.setup();
    render(<AdminAnalytics />);
    await screen.findByText("HR Assistant");

    await user.selectOptions(screen.getByDisplayValue("analytics.days30"), "7");

    await waitFor(() => expect(api.getAdoption).toHaveBeenLastCalledWith({ days: 7 }));
    expect(api.getAdoptionSummary).toHaveBeenLastCalledWith({ days: 7 });
    expect(api.getFeedbackTrend).toHaveBeenLastCalledWith({ days: 7 });
    expect(api.getErrorRate).toHaveBeenLastCalledWith({ days: 7 });
    expect(api.getRetention).toHaveBeenLastCalledWith({ weeks: 4 });
  });

  it("an earlier in-flight fetch resolving after a newer one does not clobber the newer result", async () => {
    const user = userEvent.setup();
    let resolveSecond!: (v: AgentSetting[]) => void;
    vi.mocked(api.listAgentSettings)
      .mockResolvedValueOnce(makeAgentList())
      .mockImplementationOnce(() => new Promise((resolve) => { resolveSecond = resolve; }))
      .mockResolvedValueOnce([makeAgent({ slug: "final", name: "Final Agent" })]);
    render(<AdminAnalytics />);

    await screen.findByText("HR Assistant");
    await user.selectOptions(screen.getByDisplayValue("analytics.days30"), "7");
    await user.selectOptions(screen.getByDisplayValue("analytics.days7"), "14");
    await screen.findByText("Final Agent");

    resolveSecond([makeAgent({ slug: "stale", name: "Stale Agent" })]);
    await new Promise((r) => setTimeout(r, 0));

    expect(screen.queryByText("Stale Agent")).not.toBeInTheDocument();
    expect(screen.getByText("Final Agent")).toBeInTheDocument();
  });

  it("shows an error banner when loading fails", async () => {
    vi.mocked(api.listAgentSettings).mockRejectedValue(new Error("Analytics unavailable"));
    render(<AdminAnalytics />);
    expect(await screen.findByText("Analytics unavailable")).toBeInTheDocument();
  });
});

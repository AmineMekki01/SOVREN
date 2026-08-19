import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import AdminAnalytics, { buildLeaderboard, computeAdoptionScore, scoreTier } from "./AdminAnalyticsPage";
import type { AgentLabel } from "@/pages/admin/agents/api";
import type {
  AdoptionPoint,
  AdoptionSummaryPoint,
  AgentModelBreakdown,
  ErrorRatePoint,
  FeedbackTrendPoint,
  RetentionPoint,
} from "./api";

vi.mock("@/lib/api", () => ({
  api: {
    getAgentLabels: vi.fn(),
    getAdoption: vi.fn(),
    getAdoptionSummary: vi.fn(),
    getModelBreakdownByAgent: vi.fn(),
    getFeedbackTrend: vi.fn(),
    getErrorRate: vi.fn(),
    getRetention: vi.fn(),
  },
}));

import { api } from "@/lib/api";

function makeAgent(overrides: Partial<AgentLabel> = {}): AgentLabel {
  return { slug: "hr", name: "HR Assistant", ...overrides } as AgentLabel;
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

function makeAgentList(): AgentLabel[] {
  return [makeAgent({ slug: "hr", name: "HR Assistant" })];
}

function makeDesignAnalyticsFixture() {
  const dates = Array.from({ length: 13 }, (_, i) => new Date(Date.UTC(2026, 6, 20 + i)).toISOString().slice(0, 10));
  const lineSeries = [
    { slug: "finance", name: "Finance Agent", values: [12, 14, 15, 18, 20, 19, 22, 24, 23, 26, 28, 27, 30] },
    { slug: "it", name: "IT Support", values: [8, 9, 11, 10, 13, 14, 13, 15, 16, 15, 17, 18, 19] },
    { slug: "router", name: "General Router", values: [5, 6, 6, 7, 8, 7, 9, 10, 9, 11, 12, 11, 13] },
  ];
  const agents = [
    ...lineSeries.map(({ slug, name }) => makeAgent({ slug, name })),
    makeAgent({ slug: "hr", name: "HR Assistant" }),
    makeAgent({ slug: "research", name: "Deep Research" }),
  ];
  const adoption: AdoptionPoint[] = lineSeries.flatMap((series) =>
    series.values.map((active_users, i) => ({
      date: dates[i],
      agent_slug: series.slug,
      active_users,
      conversations: active_users * 3,
    }))
  );
  const adoptionSummary: AdoptionSummaryPoint[] = [
    { agent_slug: "finance", active_users: 144, conversations: 6200 },
    { agent_slug: "it", active_users: 120, conversations: 5000 },
    { agent_slug: "router", active_users: 140, conversations: 3000 },
    { agent_slug: "hr", active_users: 80, conversations: 2000 },
    { agent_slug: "research", active_users: 116, conversations: 2212 },
  ];
  const feedback: FeedbackTrendPoint[] = lineSeries.flatMap((series) =>
    series.values.map((value, i) => ({
      date: dates[i],
      agent_slug: series.slug,
      thumbs_up: value,
      thumbs_down: 100 - value,
    }))
  );
  const errors: ErrorRatePoint[] = lineSeries.flatMap((series) =>
    series.values.map((value, i) => ({
      date: dates[i],
      agent_slug: series.slug,
      total: 1000,
      errors: Math.round((100 - value) * 4),
    }))
  );
  const retention: RetentionPoint[] = [
    ["finance", 64],
    ["it", 51],
    ["router", 58],
    ["hr", 22],
  ].flatMap(([agent_slug, retained_pct]) => [
    { agent_slug: String(agent_slug), weeks_since_first_use: 0, retained_pct: 100, cohort_size: 50 },
    { agent_slug: String(agent_slug), weeks_since_first_use: 1, retained_pct: Number(retained_pct), cohort_size: 50 },
  ]);
  const modelBreakdown: AgentModelBreakdown[] = [
    ["finance", "GPT-4o", 12480],
    ["it", "GPT-4o", 8120],
    ["router", "GPT-4o mini", 5310],
    ["hr", "GPT-4o mini", 1240],
    ["research", "o3", 3960],
  ].map(([agent_slug, model, credits]) => ({
    agent_slug: String(agent_slug),
    model: String(model),
    requests: 100,
    credits: Number(credits),
  }));

  return {
    agents,
    adoption,
    adoptionSummary,
    feedback,
    errors,
    retention,
    modelBreakdown,
    tenantUserCount: 212,
  };
}

describe("AdminAnalyticsPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(api.getAgentLabels).mockResolvedValue(makeAgentList());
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
    vi.mocked(api.getAgentLabels).mockReturnValue(new Promise(() => {}));
    const { container } = render(<AdminAnalytics />);
    expect(container.querySelector(".animate-spin")).toBeInTheDocument();
  });

  it("renders the reference-shaped analytics fixture with populated cards and charts", async () => {
    const fixture = makeDesignAnalyticsFixture();
    vi.mocked(api.getAgentLabels).mockResolvedValue(fixture.agents);
    vi.mocked(api.getAdoption).mockResolvedValue(fixture.adoption);
    vi.mocked(api.getAdoptionSummary).mockResolvedValue({
      tenant_user_count: fixture.tenantUserCount,
      by_agent: fixture.adoptionSummary,
    });
    vi.mocked(api.getModelBreakdownByAgent).mockResolvedValue(fixture.modelBreakdown);
    vi.mocked(api.getFeedbackTrend).mockResolvedValue(fixture.feedback);
    vi.mocked(api.getErrorRate).mockResolvedValue(fixture.errors);
    vi.mocked(api.getRetention).mockResolvedValue(fixture.retention);

    const { container } = render(<AdminAnalytics />);

    expect((await screen.findAllByText("Finance Agent")).length).toBeGreaterThan(0);
    expect(screen.getByText("18,412")).toBeInTheDocument();
    expect(screen.getByText("212")).toBeInTheDocument();
    expect(container.querySelectorAll("polyline").length).toBeGreaterThanOrEqual(12);
    expect(container.querySelector("polyline")?.getAttribute("points")).toContain("600,");
    expect(screen.getAllByText("IT Support").length).toBeGreaterThan(0);
    expect(screen.getAllByText("General Router").length).toBeGreaterThan(0);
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
    vi.mocked(api.getAgentLabels).mockResolvedValue([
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
    let resolveSecond!: (v: AgentLabel[]) => void;
    vi.mocked(api.getAgentLabels)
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
    vi.mocked(api.getAgentLabels).mockRejectedValue(new Error("Analytics unavailable"));
    render(<AdminAnalytics />);
    expect(await screen.findByText("Analytics unavailable")).toBeInTheDocument();
  });
});

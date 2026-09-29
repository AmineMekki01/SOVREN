import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import AdminTraceView from "./AdminTraceViewPage";
import type { AgentSetting, TraceDetail, TraceObservation } from "@/lib/api";

const mockNavigate = vi.hoisted(() => vi.fn());
vi.mock("react-router-dom", async (importOriginal) => {
  const actual = await importOriginal<typeof import("react-router-dom")>();
  return { ...actual, useNavigate: () => mockNavigate };
});

vi.mock("@/lib/api", () => {
  class ApiError extends Error {
    status: number;
    detail: unknown;
    constructor(status: number, message: string, detail?: unknown) {
      super(message);
      this.status = status;
      this.detail = detail !== undefined ? detail : message;
    }
  }
  return {
    ApiError,
    api: {
      getMessageTrace: vi.fn(),
      getEvalResultTrace: vi.fn(),
      getAgentSetting: vi.fn(),
    },
  };
});

import { api, ApiError } from "@/lib/api";

const MASK_PLACEHOLDER = "[redacted: tenant tracing_mode=masked]";

function makeObservation(overrides: Partial<TraceObservation> = {}): TraceObservation {
  return {
    id: "obs-1",
    type: "llm",
    name: "generate_response",
    model: "gpt-mini",
    input: "What is the refund policy?",
    output: "You can request a refund within 30 days.",
    start_time: "2026-01-01T00:00:00.000Z",
    end_time: "2026-01-01T00:00:01.000Z",
    latency: 1.2,
    level: "DEFAULT",
    status_message: null,
    prompt_tokens: 20,
    completion_tokens: 10,
    total_tokens: 30,
    cost: 0.001,
    cost_credits: null,
    parent_observation_id: null,
    metadata: null,
    ...overrides,
  };
}

function makeTrace(overrides: Partial<TraceDetail> = {}): TraceDetail {
  return {
    id: "trace-1",
    name: "hr-conversation",
    timestamp: "2026-01-01T00:00:00.000Z",
    latency: 1.5,
    total_cost: 0.002,
    input: null,
    output: null,
    observations: [makeObservation()],
    total_credits: null,
    conversation_id: "conv-1",
    agent_id: "agent-1",
    ...overrides,
  };
}

function makeAgent(overrides: Partial<AgentSetting> = {}): AgentSetting {
  return {
    id: "agent-1", slug: "hr", name: "HR", description: "Handles HR questions", llm_model: "gpt-mini",
    system_prompt: "", retrieval_top_k: 5, retrieval_enabled: true, web_search_enabled: false,
    web_search_max_results: 5, jira_tickets_limit: 20, connected_sources: [], tools: ["web_search"],
    is_orchestrator: false, is_router: false, routes_to: [], suggested_prompts: [],
    visibility: "all", created_by: null, allow_uploads: true, allowed_users: [], beta_users: [],
    agent_type: "standard", research_config: null,
    legal_config: null, memory_enabled: false,
    created_at: "2026-01-01T00:00:00Z", updated_at: "2026-01-01T00:00:00Z", draft_config: null,
    is_published: false, published_at: null, published_version_id: null,
    ...overrides,
  };
}

function renderMessageTrace(messageId = "msg-1") {
  return render(
    <MemoryRouter initialEntries={[`/admin/messages/${messageId}/trace`]}>
      <Routes>
        <Route path="/admin/messages/:messageId/trace" element={<AdminTraceView />} />
      </Routes>
    </MemoryRouter>
  );
}

function renderEvalTrace(agentSlug = "hr", runId = "run-1", resultId = "result-1") {
  return render(
    <MemoryRouter initialEntries={[`/admin/agents/${agentSlug}/eval-runs/${runId}/results/${resultId}/trace`]}>
      <Routes>
        <Route
          path="/admin/agents/:agentSlug/eval-runs/:runId/results/:resultId/trace"
          element={<AdminTraceView />}
        />
      </Routes>
    </MemoryRouter>
  );
}

describe("AdminTraceViewPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(api.getMessageTrace).mockResolvedValue(makeTrace());
    vi.mocked(api.getEvalResultTrace).mockResolvedValue(makeTrace());
    vi.mocked(api.getAgentSetting).mockResolvedValue(makeAgent());
  });

  it("shows a loading state before the trace resolves", () => {
    vi.mocked(api.getMessageTrace).mockReturnValue(new Promise(() => {}));
    renderMessageTrace();

    expect(screen.getByText("traceView.loading")).toBeInTheDocument();
  });

  it("shows an error message when loading the trace fails", async () => {
    vi.mocked(api.getMessageTrace).mockRejectedValue(new ApiError(500, "Trace fetch failed"));
    renderMessageTrace();

    expect(await screen.findByText("Trace fetch failed")).toBeInTheDocument();
  });

  it("shows the step count and the root observation", async () => {
    renderMessageTrace();

    expect(await screen.findByText(/traceView.steps/)).toBeInTheDocument();
    expect(screen.getByText("generate_response")).toBeInTheDocument();
  });

  it("shows the ledger credit total in the header and credits chips on nodes", async () => {
    vi.mocked(api.getMessageTrace).mockResolvedValue(
      makeTrace({
        total_credits: 3,
        observations: [
          makeObservation({ id: "obs-1", name: "generate_response", cost_credits: 0.368 }),
          makeObservation({ id: "obs-2", type: "SPAN", name: "tools", model: null }),
          makeObservation({
            id: "obs-3",
            type: "EVENT",
            name: "web_search",
            parent_observation_id: "obs-2",
            metadata: { tool: "web_search", status: "ok", duration_ms: 400, billed_credits: 0.92 },
          }),
        ],
      })
    );
    renderMessageTrace();

    expect(await screen.findByText(/3 traceView.credits/)).toBeInTheDocument();
    expect(screen.getByText(/0\.368 traceView.credits/)).toBeInTheDocument();
    expect(screen.getByText(/0\.92 traceView.credits/)).toBeInTheDocument();
    // The tools node advertises which tool ran underneath it
    expect(screen.getAllByText("web_search").length).toBeGreaterThan(0);
    // Provider cost must never reach the tenant-facing trace view
    expect(screen.queryByText(/provider_cost_eur|providerCost/)).not.toBeInTheDocument();
  });

  it("shows detail, duration and status on a tool event row, hiding zero tokens", async () => {
    vi.mocked(api.getMessageTrace).mockResolvedValue(
      makeTrace({
        observations: [
          makeObservation({
            id: "obs-1", type: "SPAN", name: "tools", model: null,
            prompt_tokens: 0, completion_tokens: 0, total_tokens: 0,
          }),
          makeObservation({
            id: "obs-2", type: "EVENT", name: "execute_code",
            parent_observation_id: "obs-1", model: null, latency: null,
            prompt_tokens: 0, completion_tokens: 0, total_tokens: 0,
            metadata: {
              tool: "execute_code", status: "ok", duration_ms: 1250,
              detail: "Summarize sales by region",
            },
          }),
        ],
      })
    );
    renderMessageTrace();

    expect(await screen.findAllByText("execute_code")).not.toHaveLength(0);
    expect(screen.getByText("“Summarize sales by region”")).toBeInTheDocument();
    expect(screen.getByText("1.25s")).toBeInTheDocument();
    expect(screen.getByText("ok")).toBeInTheDocument();
    expect(screen.queryByText(/traceView\.tokens/)).not.toBeInTheDocument();
  });

  it("groups sibling nodes under graph step dividers", async () => {
    vi.mocked(api.getMessageTrace).mockResolvedValue(
      makeTrace({
        observations: [
          makeObservation({ id: "root", type: "SPAN", name: "LangGraph", model: null }),
          makeObservation({
            id: "n1", type: "SPAN", name: "data_analyst", parent_observation_id: "root",
            metadata: { tags: ["graph:step:1"] },
          }),
          makeObservation({
            id: "n2", type: "SPAN", name: "tools", parent_observation_id: "root",
            metadata: { tags: ["graph:step:2"] },
          }),
          makeObservation({
            id: "n3", type: "SPAN", name: "data_analyst", parent_observation_id: "root",
            metadata: { tags: ["graph:step:3"] },
          }),
        ],
      })
    );
    renderMessageTrace();

    expect(await screen.findAllByText("traceView.stepN")).toHaveLength(3);
  });

  it("renders a nested child observation under its parent", async () => {
    vi.mocked(api.getMessageTrace).mockResolvedValue(
      makeTrace({
        observations: [
          makeObservation({ id: "obs-1", name: "graph_run", parent_observation_id: null }),
          makeObservation({ id: "obs-2", name: "tool_call", parent_observation_id: "obs-1" }),
        ],
      })
    );
    renderMessageTrace();

    expect(await screen.findByText("graph_run")).toBeInTheDocument();
    expect(screen.getByText("tool_call")).toBeInTheDocument();
  });

  it("expanding an observation reveals its input and output", async () => {
    const user = userEvent.setup();
    renderMessageTrace();

    await user.click(await screen.findByText("generate_response"));

    expect(screen.getByText("traceView.input")).toBeInTheDocument();
    expect(screen.getByText("What is the refund policy?")).toBeInTheDocument();
    expect(screen.getByText("You can request a refund within 30 days.")).toBeInTheDocument();
  });

  it("shows the redacted badge instead of raw content for masked values", async () => {
    const user = userEvent.setup();
    vi.mocked(api.getMessageTrace).mockResolvedValue(
      makeTrace({ observations: [makeObservation({ input: MASK_PLACEHOLDER })] })
    );
    renderMessageTrace();

    await user.click(await screen.findByText("generate_response"));

    expect(screen.getByText("traceView.redacted")).toBeInTheDocument();
  });

  it("pretty view renders a chat-style message list, and raw view shows the JSON dump", async () => {
    const user = userEvent.setup();
    vi.mocked(api.getMessageTrace).mockResolvedValue(
      makeTrace({
        observations: [
          makeObservation({
            input: [
              { role: "user", content: "Hi there" },
              { role: "assistant", content: "Hello! How can I help?" },
            ],
          }),
        ],
      })
    );
    renderMessageTrace();

    await user.click(await screen.findByText("generate_response"));

    expect(screen.getByText("Hi there")).toBeInTheDocument();
    expect(screen.getByText("user")).toBeInTheDocument();

    await user.click(screen.getByText("traceView.rawView"));

    expect(screen.getByText(/"role": "user"/)).toBeInTheDocument();
  });

  it("renders the agent card when the trace has an agent_id", async () => {
    renderMessageTrace();

    expect(await screen.findByText("HR")).toBeInTheDocument();
    expect(screen.getByText("@hr")).toBeInTheDocument();
  });

  it("shows the no-agent-info placeholder when the trace has no agent_id", async () => {
    vi.mocked(api.getMessageTrace).mockResolvedValue(makeTrace({ agent_id: null }));
    renderMessageTrace();

    expect(await screen.findByText("traceView.noAgentInfo")).toBeInTheDocument();
  });

  it("shows the conversation id, and clicking back-to-conversation navigates to it", async () => {
    const user = userEvent.setup();
    renderMessageTrace();

    expect(await screen.findByText("conv-1")).toBeInTheDocument();
    await user.click(screen.getByText("traceView.backToConversation"));

    expect(mockNavigate).toHaveBeenCalledWith("/conv-1");
  });

  it("in eval-trace mode, calls getEvalResultTrace and navigates back to the eval run", async () => {
    const user = userEvent.setup();
    renderEvalTrace("hr", "run-1", "result-1");

    await waitFor(() =>
      expect(api.getEvalResultTrace).toHaveBeenCalledWith("hr", "run-1", "result-1")
    );
    await user.click(await screen.findByText("traceView.backToEvalRun"));

    expect(mockNavigate).toHaveBeenCalledWith("/admin/agents/hr/evaluation");
  });

  it("moves a memory_post_ node and everything after it into the background section", async () => {
    vi.mocked(api.getMessageTrace).mockResolvedValue(
      makeTrace({
        observations: [
          makeObservation({ id: "obs-1", name: "graph_run", start_time: "2026-01-01T00:00:00.000Z" }),
          makeObservation({ id: "obs-2", name: "memory_post_hr", start_time: "2026-01-01T00:00:05.000Z" }),
        ],
      })
    );
    renderMessageTrace();

    expect(await screen.findByText("traceView.backgroundSection")).toBeInTheDocument();
    expect(screen.getByText("memory_post_hr")).toBeInTheDocument();
  });
});

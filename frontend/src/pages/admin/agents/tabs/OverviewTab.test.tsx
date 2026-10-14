import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import OverviewTab from "./OverviewTab";
import type { AgentSetting, DbUser, ModelOption, ResearchConfig } from "@/lib/api";

const mockParseLegalConfigUpload = vi.hoisted(() => vi.fn());

vi.mock("@/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api")>();
  return { ...actual, api: { ...actual.api, parseLegalConfigUpload: mockParseLegalConfigUpload } };
});

function makeAgent(overrides: Partial<AgentSetting> = {}): AgentSetting {
  return {
    id: "agent-1",
    slug: "hr",
    name: "HR",
    description: "Handles HR questions",
    llm_model: "gpt-mini",
    system_prompt: "You are helpful.",
    retrieval_top_k: 5,
    retrieval_enabled: true,
    web_search_enabled: false,
    web_search_max_results: 5,
    jira_tickets_limit: 20,
    connected_sources: [],
    tools: [],
    is_orchestrator: false,
    is_router: false,
    routes_to: [],
    suggested_prompts: [],
    visibility: "all",
    created_by: null,
    allow_uploads: true,
    allowed_users: [],
    beta_users: [],
    agent_type: "standard",
    research_config: null,
    legal_config: null,
    memory_enabled: false,
    created_at: "2026-01-01T00:00:00Z",
    updated_at: "2026-01-01T00:00:00Z",
    draft_config: null,
    is_published: false,
    published_at: null,
    published_version_id: null,
    ...overrides,
  };
}

it("defaults verification to always and allows skipping quick mode", async () => {
  const user = userEvent.setup();
  const setSelected = vi.fn();
  render(<OverviewTab selected={makeAgent({ memory_enabled: true })} setSelected={setSelected} users={[]} models={[]} />);
  const select = screen.getByLabelText("overviewTab.memoryVerification");
  expect(select).toHaveValue("always");
  await user.selectOptions(select, "skip_quick");
  expect(setSelected).toHaveBeenCalledWith(expect.objectContaining({ memory_enabled: true, memory_verification_policy: "skip_quick" }));
});

it("shows a saved deep-only verification policy", () => {
  render(<OverviewTab selected={makeAgent({ memory_enabled: true, memory_verification_policy: "deep_only" })} setSelected={vi.fn()} users={[]} models={[]} />);
  expect(screen.getByLabelText("overviewTab.memoryVerification")).toHaveValue("deep_only");
});

it("hides verification when memory is disabled", () => {
  render(<OverviewTab selected={makeAgent()} setSelected={vi.fn()} users={[]} models={[]} />);
  expect(screen.queryByLabelText("overviewTab.memoryVerification")).not.toBeInTheDocument();
});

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

function makeModel(overrides: Partial<ModelOption> = {}): ModelOption {
  return {
    name: "gpt-mini",
    provider: "openai",
    label: "GPT Mini",
    jurisdiction: "US",
    context_window: 128_000,
    max_output_tokens: 16_000,
    selectable: true,
    cost_estimate: null,
    ...overrides,
  };
}

function makeResearchConfig(overrides: Partial<ResearchConfig> = {}): ResearchConfig {
  return {
    max_researcher_iterations: 5,
    max_concurrent_research_units: 3,
    max_react_tool_calls: 8,
    clarification_model: "gpt-mini",
    research_model: "gpt-mini",
    compression_model: "gpt-mini",
    final_report_model: "gpt-mini",
    search_tools: ["web_search"],
    connected_sources: [],
    ...overrides,
  };
}

describe("OverviewTab", () => {
  it("shows an explicit 'not set' option and does not silently fake-select the first model when llm_model is null", () => {
    render(
      <OverviewTab
        selected={makeAgent({ llm_model: null })}
        setSelected={vi.fn()}
        users={[]}
        models={[makeModel({ name: "gpt-mini", label: "GPT Mini" }), makeModel({ name: "gpt-other", label: "GPT Other" })]}
      />
    );

    const select = screen.getByDisplayValue("overviewTab.llmModelNotSet") as HTMLSelectElement;
    expect(select.value).toBe("");
    expect(screen.getByText("overviewTab.llmModelNotSetHint")).toBeInTheDocument();
  });

  it("selects the saved model (not the first in the list) and shows its jurisdiction when llm_model is set", () => {
    render(
      <OverviewTab
        selected={makeAgent({ llm_model: "gpt-other" })}
        setSelected={vi.fn()}
        users={[]}
        models={[
          makeModel({ name: "gpt-mini", label: "GPT Mini", jurisdiction: "US" }),
          makeModel({ name: "gpt-other", label: "GPT Other", jurisdiction: "EU" }),
        ]}
      />
    );

    const select = screen.getByDisplayValue("GPT Other") as HTMLSelectElement;
    expect(select.value).toBe("gpt-other");
    expect(screen.getByText("EU")).toBeInTheDocument();
    expect(screen.queryByText("overviewTab.llmModelNotSetHint")).not.toBeInTheDocument();
  });

  it("picking a model from the not-set state calls setSelected with that model id", () => {
    const setSelected = vi.fn();
    render(
      <OverviewTab
        selected={makeAgent({ llm_model: null })}
        setSelected={setSelected}
        users={[]}
        models={[makeModel({ name: "gpt-mini", label: "GPT Mini" })]}
      />
    );

    fireEvent.change(screen.getByDisplayValue("overviewTab.llmModelNotSet"), { target: { value: "gpt-mini" } });

    expect(setSelected).toHaveBeenCalledWith(expect.objectContaining({ llm_model: "gpt-mini" }));
  });

  it("changing the name field calls setSelected", () => {
    const setSelected = vi.fn();
    render(
      <OverviewTab selected={makeAgent()} setSelected={setSelected} users={[]} models={[makeModel()]} />
    );

    fireEvent.change(screen.getByDisplayValue("HR"), { target: { value: "HR Assistant" } });

    expect(setSelected).toHaveBeenCalledWith(expect.objectContaining({ name: "HR Assistant" }));
  });

  it("resolves the owner's display name and email from the users list", () => {
    render(
      <OverviewTab
        selected={makeAgent({ created_by: "jane@example.com" })}
        setSelected={vi.fn()}
        users={[makeUser()]}
        models={[makeModel()]}
      />
    );

    expect(screen.getByText("Jane Doe — jane@example.com")).toBeInTheDocument();
  });

  it("shows 'owner unknown' when there is no created_by", () => {
    render(
      <OverviewTab selected={makeAgent({ created_by: null })} setSelected={vi.fn()} users={[]} models={[makeModel()]} />
    );

    expect(screen.getByText("overviewTab.ownerUnknown")).toBeInTheDocument();
  });

  it("shows the deep-research agent-type label", () => {
    render(
      <OverviewTab
        selected={makeAgent({ agent_type: "deep_research", research_config: makeResearchConfig() })}
        setSelected={vi.fn()}
        users={[]}
        models={[makeModel()]}
      />
    );

    expect(screen.getByText("overviewTab.deepResearchAgent")).toBeInTheDocument();
  });

  it("shows the standard agent-type label for a standard agent", () => {
    render(
      <OverviewTab selected={makeAgent({ agent_type: "standard" })} setSelected={vi.fn()} users={[]} models={[makeModel()]} />
    );

    expect(screen.getByText("overviewTab.standardAgent")).toBeInTheDocument();
  });

  it("toggling the memory checkbox calls setSelected", async () => {
    const user = userEvent.setup();
    const setSelected = vi.fn();
    render(
      <OverviewTab
        selected={makeAgent({ memory_enabled: false })}
        setSelected={setSelected}
        users={[]}
        models={[makeModel()]}
      />
    );

    await user.click(screen.getByRole("checkbox", { name: /overviewTab.enableMemory/ }));

    expect(setSelected).toHaveBeenCalledWith(expect.objectContaining({ memory_enabled: true }));
  });

  it("shows the system prompt field for a standard agent but not the research config panel", () => {
    render(
      <OverviewTab selected={makeAgent({ agent_type: "standard" })} setSelected={vi.fn()} users={[]} models={[makeModel()]} />
    );

    expect(screen.getByText("overviewTab.instructionsSystemPrompt")).toBeInTheDocument();
    expect(screen.queryByText("overviewTab.deepResearchConfiguration")).not.toBeInTheDocument();
  });

  it("shows the research config panel and hides the system prompt for a deep-research agent", () => {
    render(
      <OverviewTab
        selected={makeAgent({ agent_type: "deep_research", research_config: makeResearchConfig() })}
        setSelected={vi.fn()}
        users={[]}
        models={[makeModel()]}
      />
    );

    expect(screen.getByText("overviewTab.deepResearchConfiguration")).toBeInTheDocument();
    expect(screen.queryByText("overviewTab.instructionsSystemPrompt")).not.toBeInTheDocument();
  });

  it("toggling a research search tool checkbox updates search_tools", async () => {
    const user = userEvent.setup();
    const setSelected = vi.fn();
    render(
      <OverviewTab
        selected={makeAgent({
          agent_type: "deep_research",
          research_config: makeResearchConfig({ search_tools: ["web_search"] }),
        })}
        setSelected={setSelected}
        users={[]}
        models={[makeModel()]}
      />
    );

    await user.click(screen.getByRole("checkbox", { name: /overviewTab.internalKnowledgeBase/ }));

    expect(setSelected).toHaveBeenCalledWith(
      expect.objectContaining({
        research_config: expect.objectContaining({ search_tools: ["web_search", "retrieve"] }),
      })
    );
  });

  it("changing a research numeric field calls setSelected with the parsed value", () => {
    const setSelected = vi.fn();
    render(
      <OverviewTab
        selected={makeAgent({
          agent_type: "deep_research",
          research_config: makeResearchConfig({ max_researcher_iterations: 5 }),
        })}
        setSelected={setSelected}
        users={[]}
        models={[makeModel()]}
      />
    );

    fireEvent.change(screen.getByDisplayValue("5"), { target: { value: "8" } });

    expect(setSelected).toHaveBeenCalledWith(
      expect.objectContaining({
        research_config: expect.objectContaining({ max_researcher_iterations: 8 }),
      })
    );
  });

  it("clamps a research numeric field to its declared max instead of saving it as typed", () => {
    const setSelected = vi.fn();
    render(
      <OverviewTab
        selected={makeAgent({
          agent_type: "deep_research",
          research_config: makeResearchConfig({ max_researcher_iterations: 5 }),
        })}
        setSelected={setSelected}
        users={[]}
        models={[makeModel()]}
      />
    );

    fireEvent.change(screen.getByDisplayValue("5"), { target: { value: "9999" } });

    expect(setSelected).toHaveBeenCalledWith(
      expect.objectContaining({
        research_config: expect.objectContaining({ max_researcher_iterations: 10 }),
      })
    );
  });

  it("clamps a research numeric field to its declared min instead of saving a negative value", () => {
    const setSelected = vi.fn();
    render(
      <OverviewTab
        selected={makeAgent({
          agent_type: "deep_research",
          research_config: makeResearchConfig({ max_concurrent_research_units: 3 }),
        })}
        setSelected={setSelected}
        users={[]}
        models={[makeModel()]}
      />
    );

    fireEvent.change(screen.getByDisplayValue("3"), { target: { value: "-5" } });

    expect(setSelected).toHaveBeenCalledWith(
      expect.objectContaining({
        research_config: expect.objectContaining({ max_concurrent_research_units: 1 }),
      })
    );
  });

  it("uploading a guidelines file parses it through the backend and stores the extracted text", async () => {
    mockParseLegalConfigUpload.mockResolvedValueOnce({
      text: "No unlimited liability.",
      filename: "guidelines.pdf",
    });
    const setSelected = vi.fn();
    const { container } = render(
      <OverviewTab
        selected={makeAgent({ agent_type: "legal", legal_config: null })}
        setSelected={setSelected}
        users={[]}
        models={[makeModel()]}
      />
    );

    const file = new File(["%PDF-fake-bytes"], "guidelines.pdf", { type: "application/pdf" });
    const fileInput = container.querySelectorAll<HTMLInputElement>('input[type="file"]')[0];
    await userEvent.upload(fileInput, file);

    await waitFor(() => expect(setSelected).toHaveBeenCalled());
    expect(mockParseLegalConfigUpload).toHaveBeenCalledWith(file);
    expect(setSelected).toHaveBeenCalledWith(
      expect.objectContaining({
        legal_config: expect.objectContaining({
          guidelines_text: "No unlimited liability.",
          guidelines_filename: "guidelines.pdf",
        }),
      })
    );
  });

  it("shows an error message when the upload fails and does not update legal_config", async () => {
    mockParseLegalConfigUpload.mockRejectedValueOnce(new Error("Upload bucket not configured"));
    const setSelected = vi.fn();
    const { container } = render(
      <OverviewTab
        selected={makeAgent({ agent_type: "legal", legal_config: null })}
        setSelected={setSelected}
        users={[]}
        models={[makeModel()]}
      />
    );

    const file = new File(["bad"], "guidelines.pdf", { type: "application/pdf" });
    const fileInput = container.querySelectorAll<HTMLInputElement>('input[type="file"]')[0];
    await userEvent.upload(fileInput, file);

    await waitFor(() => expect(screen.getByText("Upload bucket not configured")).toBeInTheDocument());
    expect(setSelected).not.toHaveBeenCalled();
  });
});

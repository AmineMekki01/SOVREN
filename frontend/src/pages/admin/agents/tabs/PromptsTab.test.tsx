import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import PromptsTab from "./PromptsTab";
import type { AgentSetting } from "@/lib/api";

function makeAgent(overrides: Partial<AgentSetting> = {}): AgentSetting {
  return {
    id: "agent-1",
    slug: "hr",
    name: "HR",
    description: null,
    llm_model: null,
    system_prompt: null,
    retrieval_top_k: 5,
    retrieval_enabled: false,
    web_search_enabled: false,
    web_search_max_results: 5,
    jira_tickets_limit: 20,
    connected_sources: [],
    tools: [],
    is_orchestrator: false,
    is_router: false,
    routes_to: [],
    suggested_prompts: [],
    mode_profile: null,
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
    is_published: true,
    published_at: "2026-01-01T00:00:00Z",
    published_version_id: null,
    ...overrides,
  };
}

describe("PromptsTab", () => {
  it("typing a prompt and clicking Add appends the trimmed value", async () => {
    const user = userEvent.setup();
    const selected = makeAgent({ suggested_prompts: [] });
    const setSelected = vi.fn();
    render(<PromptsTab selected={selected} setSelected={setSelected} />);

    const input = screen.getByPlaceholderText("promptsTab.inputPlaceholder");
    await user.type(input, "  What is our PTO policy?  ");
    await user.click(screen.getByRole("button", { name: "promptsTab.addButton" }));

    expect(setSelected).toHaveBeenCalledWith({
      ...selected,
      suggested_prompts: ["What is our PTO policy?"],
    });
  });

  it("clicking Remove filters out that prompt", async () => {
    const user = userEvent.setup();
    const selected = makeAgent({ suggested_prompts: ["Ask about PTO", "Ask about payroll"] });
    const setSelected = vi.fn();
    render(<PromptsTab selected={selected} setSelected={setSelected} />);

    const removeButtons = screen.getAllByRole("button", { name: "promptsTab.removeButton" });
    await user.click(removeButtons[0]);

    expect(setSelected).toHaveBeenCalledWith({
      ...selected,
      suggested_prompts: ["Ask about payroll"],
    });
  });

  it("disables Add once 6 prompts are present", () => {
    const selected = makeAgent({
      suggested_prompts: ["1", "2", "3", "4", "5", "6"],
    });
    render(<PromptsTab selected={selected} setSelected={vi.fn()} />);

    expect(screen.getByRole("button", { name: "promptsTab.addButton" })).toBeDisabled();
    expect(screen.getByPlaceholderText("promptsTab.inputPlaceholder")).toBeDisabled();
  });

  it("truncates typed input to 300 characters", () => {
    const selected = makeAgent({ suggested_prompts: [] });
    render(<PromptsTab selected={selected} setSelected={vi.fn()} />);

    // fireEvent.change (rather than user.type's per-keystroke simulation) --
    // the truncation logic lives entirely in the onChange handler, so one
    // bulk change event exercises it identically without 320 sequential
    // keystrokes.
    const input = screen.getByPlaceholderText("promptsTab.inputPlaceholder") as HTMLInputElement;
    fireEvent.change(input, { target: { value: "a".repeat(320) } });

    expect(input.value).toHaveLength(300);
  });
});

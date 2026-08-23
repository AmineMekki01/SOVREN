import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import ToolsTab from "./ToolsTab";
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

describe("ToolsTab", () => {
  it("shows the selected catalog tool and its description", () => {
    render(
      <ToolsTab
        selected={makeAgent({ tools: ["web_search"] })}
        setSelected={vi.fn()}
        toggleTool={vi.fn()}
        toolDefinitions={[{
          id: "tool-1", slug: "web_search", name: "Web Search", description: "Search current public information.", handler_key: "web_search", input_schema: null, category: "General", read_only: true, is_enabled: true, created_by: null, created_at: "", updated_at: "",
        }]}
      />
    );

    expect(screen.getByText("Web Search")).toBeInTheDocument();
    expect(screen.getByText("Search current public information.")).toBeInTheDocument();
  });

  it("adds a catalog tool from the picker", async () => {
    const user = userEvent.setup();
    const setSelected = vi.fn();
    const agent = makeAgent();
    render(
      <ToolsTab
        selected={agent}
        setSelected={setSelected}
        toggleTool={vi.fn()}
        toolDefinitions={[{
          id: "tool-1", slug: "web_search", name: "Web Search", description: "Search current public information.", handler_key: "web_search", input_schema: null, category: "General", read_only: true, is_enabled: true, created_by: null, created_at: "", updated_at: "",
        }]}
      />
    );

    await user.click(screen.getByRole("button", { name: "toolsTab.addTool" }));
    await user.click(screen.getByRole("checkbox"));

    expect(setSelected).toHaveBeenCalledWith(expect.objectContaining({ tools: ["web_search"] }));
  });

  it("shows Snowflake tool descriptions with an assigned connection", () => {
    render(
      <ToolsTab
        selected={makeAgent({ connected_connectors: ["snowflake-prod"] })}
        setSelected={vi.fn()}
        toggleTool={vi.fn()}
        connectors={[{ id: "connector-1", slug: "snowflake-prod", name: "Snowflake Production", connector_type: "snowflake", secret_id: null, secret_name: null, config: null, created_at: "" }]}
      />
    );

    expect(screen.getByText("toolsTab.snowflakeQuery")).toBeInTheDocument();
    expect(screen.getByText("toolsTab.snowflakeQueryDescription")).toBeInTheDocument();
  });
});

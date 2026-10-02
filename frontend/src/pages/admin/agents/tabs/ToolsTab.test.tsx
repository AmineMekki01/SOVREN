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

  it("shows a selected Snowflake tool definition", () => {
    render(
      <ToolsTab
        selected={makeAgent({ tools: ["query-revenue"] })}
        setSelected={vi.fn()}
        toggleTool={vi.fn()}
        toolDefinitions={[{
          id: "tool-1", slug: "query-revenue", name: "Query Revenue", description: "Use for current revenue questions.", handler_key: "snowflake_query", connector_slug: "snowflake-prod", resource_scope: { allowed_tables: ["REVENUE"] }, input_schema: null, category: "Snowflake", read_only: true, is_enabled: true, created_by: null, created_at: "", updated_at: "",
        }]}
      />
    );

    expect(screen.getByText("Query Revenue")).toBeInTheDocument();
    expect(screen.getByText("Use for current revenue questions.")).toBeInTheDocument();
  });

  it("shows the MCP connector and remote tool name for an imported mcp_tool, not a tables scope", () => {
    render(
      <ToolsTab
        selected={makeAgent({ tools: ["mcp-acme-mcp-get-user-deadbeef"] })}
        setSelected={vi.fn()}
        toggleTool={vi.fn()}
        connectors={[{
          id: "conn-1", slug: "acme-mcp", name: "Acme MCP", connector_type: "mcp", secret_id: null, secret_name: null, config: { url: "https://mcp.example.com/mcp" }, created_at: "",
        }]}
        toolDefinitions={[{
          id: "tool-1", slug: "mcp-acme-mcp-get-user-deadbeef", name: "Get user", description: "Remote get_user.", handler_key: "mcp_tool", connector_slug: "acme-mcp", resource_scope: { tool_name: "get_user", schema_hash: "abc" }, input_schema: null, category: "MCP", read_only: false, is_enabled: true, created_by: null, created_at: "", updated_at: "",
        }]}
      />
    );

    expect(screen.getByText("toolsTab.mcpScope")).toBeInTheDocument();
    expect(screen.queryByText("toolsTab.connectionScope")).not.toBeInTheDocument();
    expect(screen.queryByText("toolsTab.connectorScope")).not.toBeInTheDocument();
  });
});

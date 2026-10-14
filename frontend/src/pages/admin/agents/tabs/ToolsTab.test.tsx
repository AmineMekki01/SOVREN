import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { useState } from "react";
import userEvent from "@testing-library/user-event";
import ToolsTab from "./ToolsTab";
import { api, type AgentSetting, type ToolDefinition } from "@/lib/api";

vi.mock("@/lib/api", () => ({ api: { updateToolDefinition: vi.fn(), listToolDefinitions: vi.fn() } }));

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

function makeTool(overrides: Partial<ToolDefinition> = {}): ToolDefinition {
  return {
    id: "tool-1", slug: "web_search", name: "Web Search", description: "Search current public information.",
    handler_key: "web_search", input_schema: null, category: "General", read_only: true, is_enabled: true,
    created_by: null, created_at: "", updated_at: "", ...overrides,
  };
}

const travelTool = makeTool({ id: "tool-2", slug: "create-travel", name: "Create travel request", description: "Submit expenses.", category: "Travel", read_only: false });

describe("ToolsTab", () => {
  beforeEach(() => { vi.clearAllMocks(); });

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

  it("batches catalog tools across filters without mutating until review is confirmed", async () => {
    const user = userEvent.setup();
    const setSelected = vi.fn();
    const agent = makeAgent({ tools: ["missing", "existing"], is_published: true });
    const tools = [makeTool({ id: "old", slug: "existing", name: "Existing tool" }), makeTool(), travelTool];
    function Editor() {
      const [selected, updateSelected] = useState(agent);
      return <ToolsTab selected={selected} setSelected={(next) => { setSelected(next); updateSelected(next); }} toggleTool={vi.fn()} toolDefinitions={tools} />;
    }
    render(<Editor />);
    expect(screen.getByText("Existing tool")).toBeInTheDocument();
    expect(screen.queryByText("Web Search")).not.toBeInTheDocument();
    expect(screen.queryByRole("checkbox")).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "toolsTab.addTool" }));
    const picker = within(screen.getByRole("dialog"));
    expect(picker.getByRole("textbox")).toHaveFocus();
    expect(picker.getByRole("button", { name: "attachmentPicker.addSelected" })).toBeDisabled();
    expect(picker.getByRole("checkbox", { name: "Existing tool" })).toBeChecked();
    expect(picker.getByRole("checkbox", { name: "Existing tool" })).toBeDisabled();
    expect(picker.getByText("attachmentPicker.alreadyAdded")).toBeInTheDocument();
    await user.type(picker.getByRole("textbox"), "web_search");
    await user.click(picker.getByRole("checkbox", { name: "Web Search" }));
    await user.clear(picker.getByRole("textbox"));
    await user.type(picker.getByRole("textbox"), "expenses");
    await user.click(picker.getByRole("checkbox", { name: "Create travel request" }));
    expect(picker.getByText("2")).toBeInTheDocument();
    expect(setSelected).not.toHaveBeenCalled();
    await user.click(picker.getByRole("button", { name: "attachmentPicker.addSelected" }));
    const review = within(screen.getByRole("dialog"));
    expect(review.getByText("HR")).toBeInTheDocument();
    expect(review.getByText("hr")).toBeInTheDocument();
    expect(review.getByText("Web Search")).toBeInTheDocument();
    expect(review.getByText("Create travel request")).toBeInTheDocument();
    expect(review.queryByText("Existing tool")).not.toBeInTheDocument();
    expect(review.getByText("toolsTab.accessNote")).toBeInTheDocument();
    expect(review.getByText("toolsTab.writeWarning")).toBeInTheDocument();
    expect(review.getByText("attachmentPicker.editorSavePublishNote")).toBeInTheDocument();
    expect(review.getByRole("button", { name: "attachmentPicker.back" })).toHaveFocus();
    expect(setSelected).not.toHaveBeenCalled();
    await user.click(review.getByRole("button", { name: "attachmentPicker.back" }));
    expect(picker.getByRole("textbox")).toHaveValue("expenses");
    expect(picker.getByRole("checkbox", { name: "Create travel request" })).toBeChecked();
    await user.clear(picker.getByRole("textbox"));
    expect(picker.getByRole("checkbox", { name: "Web Search" })).toBeChecked();
    await user.click(picker.getByRole("button", { name: "attachmentPicker.addSelected" }));
    await user.click(screen.getByRole("button", { name: "attachmentPicker.confirmAdd" }));
    expect(setSelected).toHaveBeenCalledOnce();
    expect(setSelected).toHaveBeenCalledWith({ ...agent, tools: ["missing", "existing", "web_search", "create-travel"] });
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(screen.getByText("Create travel request")).toBeInTheDocument();
    expect(api.updateToolDefinition).not.toHaveBeenCalled();
    expect(api.listToolDefinitions).not.toHaveBeenCalled();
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

  it("keeps unavailable and disabled tools visible and removable", async () => {
    const user = userEvent.setup();
    const setSelected = vi.fn();
    const agent = makeAgent({ tools: ["deleted-tool", "web_search"] });
    const tools = [makeTool({ is_enabled: false })];
    function Editor() {
      const [selected, updateSelected] = useState(agent);
      return <ToolsTab selected={selected} setSelected={(next) => { setSelected(next); updateSelected(next); }} toggleTool={vi.fn()} toolDefinitions={tools} />;
    }
    render(<Editor />);
    expect(screen.getByText("deleted-tool")).toBeInTheDocument();
    expect(screen.getByText("attachmentPicker.unavailable")).toBeInTheDocument();
    expect(screen.getByText("attachmentPicker.disabled")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "toolsTab.removeTool deleted-tool" }));
    expect(setSelected).toHaveBeenLastCalledWith({ ...agent, tools: ["web_search"] });
    await user.click(screen.getByRole("button", { name: "toolsTab.removeTool Web Search" }));
    expect(setSelected).toHaveBeenLastCalledWith({ ...agent, tools: [] });
    expect(screen.getByText("toolsTab.noToolsSelected")).toBeInTheDocument();
  });

  it("shows an empty catalog picker with Add visible when no enabled tools exist", async () => {
    const user = userEvent.setup();
    const setSelected = vi.fn();
    render(<ToolsTab selected={makeAgent()} setSelected={setSelected} toggleTool={vi.fn()} toolDefinitions={[makeTool({ is_enabled: false })]} />);
    expect(screen.getByText("toolsTab.noToolsSelected")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "toolsTab.addTool" }));
    expect(screen.getByText("toolsTab.noToolsConfigured")).toBeInTheDocument();
    expect(screen.queryByRole("checkbox")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "attachmentPicker.addSelected" })).toBeDisabled();
    expect(setSelected).not.toHaveBeenCalled();
  });

  it.each(["Web", "web_search", "public", "General"])("searches tools by name, slug, description or category: %s", async (query) => {
    const user = userEvent.setup();
    render(<ToolsTab selected={makeAgent()} setSelected={vi.fn()} toggleTool={vi.fn()} toolDefinitions={[makeTool(), travelTool]} />);
    await user.click(screen.getByRole("button", { name: "toolsTab.addTool" }));
    await user.type(screen.getByRole("textbox"), query);
    expect(screen.getByRole("checkbox", { name: "Web Search" })).toBeInTheDocument();
    expect(screen.queryByRole("checkbox", { name: "Create travel request" })).not.toBeInTheDocument();
    await user.clear(screen.getByRole("textbox"));
    await user.type(screen.getByRole("textbox"), "not-a-tool");
    expect(screen.getByText("toolsTab.noToolsFound")).toBeInTheDocument();
    expect(screen.queryByText("toolsTab.noToolsConfigured")).not.toBeInTheDocument();
  });

  it.each([
    [false, "cancel"], [false, "close"], [false, "escape"], [false, "overlay"],
    [true, "cancel"], [true, "close"], [true, "escape"], [true, "overlay"],
  ] as const)("discards pending tools in review=%s on %s and resets on reopen", async (review, action) => {
    const user = userEvent.setup();
    const setSelected = vi.fn();
    render(<ToolsTab selected={makeAgent()} setSelected={setSelected} toggleTool={vi.fn()} toolDefinitions={[makeTool()]} />);
    await user.click(screen.getByRole("button", { name: "toolsTab.addTool" }));
    await user.type(screen.getByRole("textbox"), "web");
    await user.click(screen.getByRole("checkbox", { name: "Web Search" }));
    if (review) await user.click(screen.getByRole("button", { name: "attachmentPicker.addSelected" }));
    if (action === "cancel") await user.click(screen.getByRole("button", { name: "attachmentPicker.cancel" }));
    if (action === "close") await user.click(screen.getByRole("button", { name: "actions.close" }));
    if (action === "escape") await user.keyboard("{Escape}");
    if (action === "overlay") fireEvent.click(screen.getByRole("dialog").parentElement!);
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(setSelected).not.toHaveBeenCalled();
    await user.click(screen.getByRole("button", { name: "toolsTab.addTool" }));
    expect(screen.getByRole("textbox")).toHaveValue("");
    expect(screen.getByRole("checkbox", { name: "Web Search" })).not.toBeChecked();
    expect(screen.getByRole("button", { name: "attachmentPicker.addSelected" })).toBeDisabled();
  });

  it("allows clearing pending tools without changing the editor", async () => {
    const user = userEvent.setup();
    const setSelected = vi.fn();
    render(<ToolsTab selected={makeAgent()} setSelected={setSelected} toggleTool={vi.fn()} toolDefinitions={[makeTool()]} />);
    await user.click(screen.getByRole("button", { name: "toolsTab.addTool" }));
    await user.click(screen.getByRole("checkbox", { name: "Web Search" }));
    await user.click(screen.getByRole("checkbox", { name: "Web Search" }));
    expect(screen.getByRole("button", { name: "attachmentPicker.addSelected" })).toBeDisabled();
    expect(setSelected).not.toHaveBeenCalled();
  });

  it.each(["deleted", "disabled"])("revalidates a %s tool at review and attaches only remaining enabled items", async (change) => {
    const user = userEvent.setup();
    const setSelected = vi.fn();
    const agent = makeAgent({ tools: ["unknown"] });
    const tool = makeTool();
    const { rerender } = render(<ToolsTab selected={agent} setSelected={setSelected} toggleTool={vi.fn()} toolDefinitions={[tool, travelTool]} />);
    await user.click(screen.getByRole("button", { name: "toolsTab.addTool" }));
    await user.click(screen.getByRole("checkbox", { name: "Web Search" }));
    await user.click(screen.getByRole("checkbox", { name: "Create travel request" }));
    await user.click(screen.getByRole("button", { name: "attachmentPicker.addSelected" }));
    rerender(<ToolsTab selected={agent} setSelected={setSelected} toggleTool={vi.fn()} toolDefinitions={change === "deleted" ? [] : [makeTool({ is_enabled: false })]} />);
    expect(screen.getByRole("button", { name: "attachmentPicker.confirmAdd" })).toBeDisabled();
    expect(screen.getByText("attachmentPicker.selectionChanged")).toBeInTheDocument();
    expect(setSelected).not.toHaveBeenCalled();
    rerender(<ToolsTab selected={agent} setSelected={setSelected} toggleTool={vi.fn()} toolDefinitions={change === "deleted" ? [travelTool] : [makeTool({ is_enabled: false }), travelTool]} />);
    expect(within(screen.getByRole("dialog")).queryByText("Web Search")).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "attachmentPicker.confirmAdd" }));
    expect(setSelected).toHaveBeenCalledOnce();
    expect(setSelected).toHaveBeenCalledWith({ ...agent, tools: ["unknown", "create-travel"] });
  });

  it("does not duplicate a tool attached externally during review and omits write warnings for read-only tools", async () => {
    const user = userEvent.setup();
    const setSelected = vi.fn();
    const tools = [makeTool(), makeTool({ id: "tool-2", slug: "lookup", name: "Lookup" })];
    const { rerender } = render(<ToolsTab selected={makeAgent()} setSelected={setSelected} toggleTool={vi.fn()} toolDefinitions={tools} />);
    await user.click(screen.getByRole("button", { name: "toolsTab.addTool" }));
    await user.click(screen.getByRole("checkbox", { name: "Web Search" }));
    await user.click(screen.getByRole("checkbox", { name: "Lookup" }));
    await user.click(screen.getByRole("button", { name: "attachmentPicker.addSelected" }));
    expect(screen.queryByText("toolsTab.writeWarning")).not.toBeInTheDocument();
    const selected = makeAgent({ tools: ["web_search", "unknown"], name: "Updated agent" });
    rerender(<ToolsTab selected={selected} setSelected={setSelected} toggleTool={vi.fn()} toolDefinitions={tools} />);
    expect(within(screen.getByRole("dialog")).queryByText("Web Search")).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "attachmentPicker.confirmAdd" }));
    expect(setSelected).toHaveBeenCalledWith({ ...selected, tools: ["web_search", "unknown", "lookup"] });
  });

  it("preserves S3 scope display and shared scope editing", async () => {
    const user = userEvent.setup();
    const setSelected = vi.fn();
    const tool = makeTool({ handler_key: "s3_list_objects", connector_slug: "s3-prod", resource_scope: { bucket: "reports", allowed_prefixes: ["exports/"] } });
    vi.mocked(api.listToolDefinitions).mockResolvedValue([tool]);
    render(<ToolsTab selected={makeAgent({ tools: [tool.slug] })} setSelected={setSelected} toggleTool={vi.fn()} toolDefinitions={[tool]} />);
    expect(screen.getByText("toolsTab.s3Scope")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "toolsTab.editScope" }));
    expect(screen.getByText("toolsTab.scopeSharedNote")).toBeInTheDocument();
    expect(screen.getByPlaceholderText("toolsTab.s3BucketPlaceholder")).toHaveValue("reports");
    expect(screen.getByPlaceholderText("toolsTab.s3PrefixesPlaceholder")).toHaveValue("exports/");
    await user.clear(screen.getByPlaceholderText("toolsTab.s3BucketPlaceholder"));
    await user.type(screen.getByPlaceholderText("toolsTab.s3BucketPlaceholder"), "new-bucket");
    await user.click(screen.getByRole("button", { name: "toolsTab.saveScope" }));
    expect(api.updateToolDefinition).toHaveBeenCalledWith(tool.slug, { resource_scope: { bucket: "new-bucket", allowed_prefixes: ["exports/"] } });
    expect(api.listToolDefinitions).toHaveBeenCalledOnce();
    expect(setSelected).not.toHaveBeenCalled();
    expect(screen.getByRole("button", { name: "toolsTab.editScope" })).toBeInTheDocument();
  });

  it("does not reuse a refreshed catalog when parent tools change during review", async () => {
    const user = userEvent.setup();
    const setSelected = vi.fn();
    const tool = makeTool({ handler_key: "s3_list_objects", connector_slug: "s3-prod" });
    const selected = makeAgent({ tools: [tool.slug] });
    const catalog = [tool, travelTool];
    vi.mocked(api.listToolDefinitions).mockResolvedValue(catalog);
    const { rerender } = render(<ToolsTab selected={selected} setSelected={setSelected} toggleTool={vi.fn()} toolDefinitions={catalog} />);
    await user.click(screen.getByRole("button", { name: "toolsTab.editScope" }));
    await user.click(screen.getByRole("button", { name: "toolsTab.saveScope" }));
    await user.click(screen.getByRole("button", { name: "toolsTab.addTool" }));
    await user.click(screen.getByRole("checkbox", { name: "Create travel request" }));
    await user.click(screen.getByRole("button", { name: "attachmentPicker.addSelected" }));
    rerender(<ToolsTab selected={selected} setSelected={setSelected} toggleTool={vi.fn()} toolDefinitions={[tool, { ...travelTool, is_enabled: false }]} />);
    expect(screen.getByRole("button", { name: "attachmentPicker.confirmAdd" })).toBeDisabled();
    expect(within(screen.getByRole("dialog")).queryByText("Create travel request")).not.toBeInTheDocument();
    expect(setSelected).not.toHaveBeenCalled();
    expect(api.updateToolDefinition).toHaveBeenCalledOnce();
    expect(api.listToolDefinitions).toHaveBeenCalledOnce();
  });
});

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import AdminToolsPage from "./AdminToolsPage";
import type { Connector, RegisteredToolHandler, ToolDefinition } from "@/lib/api";

vi.mock("@/lib/api", () => ({
  api: {
    listToolDefinitions: vi.fn(),
    listRegisteredToolHandlers: vi.fn(),
    listConnectors: vi.fn(),
    createToolDefinition: vi.fn(),
    updateToolDefinition: vi.fn(),
    deleteToolDefinition: vi.fn(),
  },
}));

import { api } from "@/lib/api";

const handlers: RegisteredToolHandler[] = [
  { handler_key: "web_search", name: "Web search", description: "Search the web.", category: "General", read_only: true },
  { handler_key: "snowflake_query", name: "Query Snowflake", description: "Query approved Snowflake data.", category: "Snowflake", read_only: true },
];

const connector: Connector = {
  id: "connector-1",
  slug: "snowflake-prod",
  name: "Snowflake Production",
  connector_type: "snowflake",
  secret_id: "secret-1",
  secret_name: "Snowflake secret",
  config: null,
  created_at: "2026-01-01T00:00:00Z",
};

function makeTool(overrides: Partial<ToolDefinition> = {}): ToolDefinition {
  return {
    id: "tool-1",
    slug: "web-search",
    name: "Web search",
    description: "Search public information.",
    handler_key: "web_search",
    connector_slug: null,
    resource_scope: null,
    input_schema: null,
    category: "General",
    read_only: true,
    is_enabled: true,
    created_by: "admin@example.com",
    created_at: "2026-01-01T00:00:00Z",
    updated_at: "2026-01-01T00:00:00Z",
    ...overrides,
  };
}

describe("AdminToolsPage", () => {
  afterEach(() => { window.innerWidth = 1024; });
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(api.listToolDefinitions).mockResolvedValue([]);
    vi.mocked(api.listRegisteredToolHandlers).mockResolvedValue(handlers);
    vi.mocked(api.listConnectors).mockResolvedValue([]);
  });

  it("keeps long imported tool metadata and its editor reachable on mobile", async () => {
    window.innerWidth = 320;
    const name = "get_resource_info_with_an_exceptionally_long_remote_name";
    const tool = makeTool({ name, slug: `mcp-datagouv-public-${name}-aff63570`, category: "MCP" });
    vi.mocked(api.listToolDefinitions).mockResolvedValue([tool]);
    const user = userEvent.setup();
    render(<AdminToolsPage />);
    expect(await screen.findByRole("heading", { name })).toBeVisible();
    expect(screen.getByText(new RegExp(tool.slug))).toBeVisible();
    await user.click(screen.getByTitle("tools.edit"));
    expect(screen.getByDisplayValue(name)).toBeVisible();
    expect(screen.getByRole("button", { name: "tools.updateTool" })).toBeVisible();
  });

  it("loads tools and filters them by search text", async () => {
    vi.mocked(api.listToolDefinitions).mockResolvedValue([
      makeTool(),
      makeTool({ id: "tool-2", slug: "query-revenue", name: "Query Revenue", description: "Use for financial data." }),
    ]);
    const user = userEvent.setup();
    render(<AdminToolsPage />);

    expect(await screen.findByText("Query Revenue")).toBeInTheDocument();
    await user.type(screen.getByPlaceholderText("tools.searchPlaceholder"), "financial");

    expect(screen.getByText("Query Revenue")).toBeInTheDocument();
    expect(screen.queryByText("Web search")).not.toBeInTheDocument();
  });

  it("creates a Snowflake tool with a connector and table scope", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listConnectors).mockResolvedValue([connector]);
    vi.mocked(api.createToolDefinition).mockResolvedValue(makeTool({ handler_key: "snowflake_query", connector_slug: connector.slug }));
    render(<AdminToolsPage />);

    await user.click(screen.getByText("tools.newTool"));
    await user.click(screen.getByText("Query Snowflake"));
    const nameInput = screen.getByPlaceholderText("tools.namePlaceholder");
    expect(nameInput).toHaveValue("Query Snowflake");
    await user.clear(nameInput);
    await user.type(nameInput, "Query Revenue");
    expect(screen.getByPlaceholderText("tools.slugPlaceholder")).toHaveValue("query-revenue");
    await user.clear(screen.getByPlaceholderText("tools.descriptionPlaceholder"));
    await user.type(screen.getByPlaceholderText("tools.descriptionPlaceholder"), "Use for current revenue questions.");
    await user.selectOptions(screen.getByRole("combobox"), connector.slug);
    await user.type(screen.getByPlaceholderText("tools.allowedTablesPlaceholder"), "REVENUE");
    await user.click(screen.getByText("tools.saveTool"));

    expect(api.createToolDefinition).toHaveBeenCalledWith(expect.objectContaining({
      slug: "query-revenue",
      handler_key: "snowflake_query",
      connector_slug: "snowflake-prod",
      resource_scope: { allowed_tables: ["REVENUE"] },
    }));
  });

  it("shows the handler gallery and returns to it with Back", async () => {
    const user = userEvent.setup();
    render(<AdminToolsPage />);

    await user.click(screen.getByText("tools.newTool"));

    expect(screen.getByText("Web search")).toBeInTheDocument();
    expect(screen.getByText("Query Snowflake")).toBeInTheDocument();
    expect(screen.queryByPlaceholderText("tools.slugPlaceholder")).not.toBeInTheDocument();

    await user.click(screen.getByText("Web search"));
    expect(screen.getByPlaceholderText("tools.namePlaceholder")).toHaveValue("Web search");

    await user.click(screen.getByText("tools.back"));
    expect(screen.getByText("Query Snowflake")).toBeInTheDocument();
  });

  it("filters the gallery by category chip and search text", async () => {
    const user = userEvent.setup();
    render(<AdminToolsPage />);

    await user.click(screen.getByText("tools.newTool"));

    await user.click(screen.getByRole("button", { name: "Snowflake" }));
    expect(screen.getByText("Query Snowflake")).toBeInTheDocument();
    expect(screen.queryByText("Web search")).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "tools.allCategories" }));
    await user.type(screen.getByPlaceholderText("tools.gallerySearchPlaceholder"), "snowflake");
    expect(screen.getByText("Query Snowflake")).toBeInTheDocument();
    expect(screen.queryByText("Web search")).not.toBeInTheDocument();

    await user.clear(screen.getByPlaceholderText("tools.gallerySearchPlaceholder"));
    await user.type(screen.getByPlaceholderText("tools.gallerySearchPlaceholder"), "nonexistent");
    expect(screen.getByText("tools.noTypesFound")).toBeInTheDocument();
  });

  it("excludes the mcp_tool handler from the create gallery and points to Connectors", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listRegisteredToolHandlers).mockResolvedValue([
      ...handlers,
      { handler_key: "mcp_tool", name: "MCP tool", description: "Imported remote tool.", category: "MCP", read_only: false },
    ]);
    render(<AdminToolsPage />);

    await user.click(screen.getByText("tools.newTool"));

    expect(screen.queryByText("MCP tool")).not.toBeInTheDocument();
    expect(screen.getByText(/tools\.mcpImportHint/)).toBeInTheDocument();
  });

  it("shows the bound connector and remote name when editing an imported MCP tool, and saves only editable metadata", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listRegisteredToolHandlers).mockResolvedValue([
      ...handlers,
      { handler_key: "mcp_tool", name: "MCP tool", description: "Imported remote tool.", category: "MCP", read_only: false },
    ]);
    const mcpTool = makeTool({
      slug: "mcp-acme-mcp-get-user-deadbeef",
      name: "Get user",
      handler_key: "mcp_tool",
      connector_slug: "acme-mcp",
      resource_scope: { tool_name: "get_user", schema_hash: "abc123" },
      input_schema: { json_schema: { type: "object" }, fields: [{ name: "q", description: "" }] },
      category: "MCP",
      read_only: false,
      is_enabled: true,
    });
    vi.mocked(api.listToolDefinitions).mockResolvedValue([mcpTool]);
    vi.mocked(api.updateToolDefinition).mockResolvedValue({ ...mcpTool, is_enabled: false });
    render(<AdminToolsPage />);

    await user.click(await screen.findByTitle("tools.edit"));

    expect(await screen.findByText(/tools\.mcpBoundTo: acme-mcp/)).toBeInTheDocument();
    expect(screen.getByText(/tools\.mcpRemoteTool: get_user/)).toBeInTheDocument();
    expect(screen.getByText("tools.mcpEditHint")).toBeInTheDocument();
    // No connector picker is offered for an imported MCP tool.
    expect(screen.queryByText("tools.selectSnowflakeConnector")).not.toBeInTheDocument();

    await user.click(screen.getByText("tools.enabledLabel"));
    await user.click(screen.getByText("tools.updateTool"));

    expect(api.updateToolDefinition).toHaveBeenCalledWith(
      "mcp-acme-mcp-get-user-deadbeef",
      expect.not.objectContaining({ connector_slug: expect.anything(), resource_scope: expect.anything() })
    );
    expect(api.updateToolDefinition).toHaveBeenCalledWith(
      "mcp-acme-mcp-get-user-deadbeef",
      expect.objectContaining({ is_enabled: false })
    );
  });
});

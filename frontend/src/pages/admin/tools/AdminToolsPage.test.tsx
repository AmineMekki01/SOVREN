import { beforeEach, describe, expect, it, vi } from "vitest";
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
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(api.listToolDefinitions).mockResolvedValue([]);
    vi.mocked(api.listRegisteredToolHandlers).mockResolvedValue(handlers);
    vi.mocked(api.listConnectors).mockResolvedValue([]);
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
    await user.type(screen.getByPlaceholderText("tools.slugPlaceholder"), "query-revenue");
    await user.type(screen.getByPlaceholderText("tools.namePlaceholder"), "Query Revenue");
    await user.type(screen.getByPlaceholderText("tools.descriptionPlaceholder"), "Use for current revenue questions.");
    await user.selectOptions(screen.getAllByRole("combobox")[0], "snowflake_query");
    await user.selectOptions(screen.getAllByRole("combobox")[1], connector.slug);
    await user.type(screen.getByPlaceholderText("tools.allowedTablesPlaceholder"), "REVENUE");
    await user.click(screen.getByText("tools.saveTool"));

    expect(api.createToolDefinition).toHaveBeenCalledWith(expect.objectContaining({
      slug: "query-revenue",
      handler_key: "snowflake_query",
      connector_slug: "snowflake-prod",
      resource_scope: { allowed_tables: ["REVENUE"] },
    }));
  });
});

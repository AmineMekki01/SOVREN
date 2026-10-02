import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import MCPToolsDialog from "./MCPToolsDialog";
import type { Connector, McpDiscoveredTool } from "@/lib/api";

vi.mock("@/lib/api", () => ({
  api: {
    listMcpTools: vi.fn(),
    importMcpTools: vi.fn(),
  },
}));

import { api } from "@/lib/api";

const connector: Connector = {
  id: "conn-mcp",
  slug: "acme-mcp",
  name: "Acme MCP",
  connector_type: "mcp",
  secret_id: "sec-1",
  secret_name: "Acme MCP Secret",
  config: { url: "https://mcp.example.com/mcp", enabled: true },
  created_at: "2026-01-01T00:00:00Z",
};

function makeTool(overrides: Partial<McpDiscoveredTool> = {}): McpDiscoveredTool {
  return {
    name: "get_user",
    description: "Get one user.",
    input_schema: { type: "object", properties: { id: { type: "string" } } },
    read_only_hint: true,
    supported: true,
    reason: null,
    schema_hash: "hash-get-user",
    suggested_slug: "mcp-acme-mcp-get-user-deadbeef",
    imported_slug: null,
    ...overrides,
  };
}

function renderDialog(onClose = vi.fn()) {
  return render(
    <MemoryRouter>
      <MCPToolsDialog connector={connector} onClose={onClose} />
    </MemoryRouter>
  );
}

describe("MCPToolsDialog", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("loads tools and renders names and descriptions as plain text", async () => {
    vi.mocked(api.listMcpTools).mockResolvedValue([
      makeTool({ description: "<img src=x onerror=alert(1)> plain text" }),
    ]);
    renderDialog();

    expect(await screen.findByText("get_user")).toBeInTheDocument();
    expect(screen.getByText("<img src=x onerror=alert(1)> plain text")).toBeInTheDocument();
    expect(document.querySelector("img")).toBeNull();
  });

  it("keeps the import button disabled until a tool is selected and risks are acknowledged", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listMcpTools).mockResolvedValue([makeTool()]);
    renderDialog();

    const importButton = screen.getByRole("button", { name: "connectors.mcp.importSelected" });
    expect(await screen.findByText("get_user")).toBeInTheDocument();
    expect(importButton).toBeDisabled();

    await user.click(screen.getByRole("checkbox", { name: "get_user" }));
    expect(importButton).toBeDisabled();

    await user.click(screen.getByRole("checkbox", { name: "connectors.mcp.acknowledgeLabel" }));
    expect(importButton).not.toBeDisabled();
  });

  it("imports only the selected tools and shows the imported summary", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listMcpTools).mockResolvedValue([
      makeTool(),
      makeTool({ name: "delete_user", description: "", read_only_hint: false, schema_hash: "hash-delete-user", suggested_slug: "mcp-acme-mcp-delete-user-cafef00d" }),
    ]);
    vi.mocked(api.importMcpTools).mockResolvedValue({
      imported: [{ slug: "mcp-acme-mcp-get-user-deadbeef", name: "Get user", tool_name: "get_user" }],
      already_imported: [],
    });
    renderDialog();

    await user.click(await screen.findByRole("checkbox", { name: "get_user" }));
    await user.click(screen.getByRole("checkbox", { name: "connectors.mcp.acknowledgeLabel" }));
    await user.click(screen.getByRole("button", { name: "connectors.mcp.importSelected" }));

    expect(api.importMcpTools).toHaveBeenCalledWith("acme-mcp", {
      tool_names: ["get_user"],
      acknowledge_risks: true,
      schema_hashes: { get_user: "hash-get-user" },
    });
    expect(await screen.findByText(/connectors\.mcp\.importedResult/)).toBeInTheDocument();
  });

  it("disables imported and unsupported tools and shows their badges", async () => {
    vi.mocked(api.listMcpTools).mockResolvedValue([
      makeTool(),
      makeTool({ name: "search_docs", imported_slug: "mcp-acme-mcp-search-docs-01234567" }),
      makeTool({ name: "stream_all", supported: false, reason: "Schema uses $ref", read_only_hint: false, schema_hash: null }),
    ]);
    renderDialog();

    expect((await screen.findByRole("checkbox", { name: "get_user" })).closest("input")).not.toBeDisabled();
    expect(screen.getByRole("checkbox", { name: "search_docs" })).toBeDisabled();
    expect(screen.getByRole("checkbox", { name: "stream_all" })).toBeDisabled();
    expect(screen.getByText("Schema uses $ref")).toBeInTheDocument();
    expect(screen.getByText(/connectors\.mcp\.importedBadge/)).toBeInTheDocument();
    expect(screen.getByText("connectors.mcp.unsupportedBadge")).toBeInTheDocument();
    // Two read-only hints are rendered as informational badges.
    expect(screen.getAllByText("connectors.mcp.readOnlyHint")).toHaveLength(2);
  });

  it("shows the error and retry control when discovery fails", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listMcpTools)
      .mockRejectedValueOnce(new Error("Discovery failed"))
      .mockResolvedValueOnce([makeTool()]);
    renderDialog();

    expect(await screen.findByText("Discovery failed")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "connectors.retry" }));

    expect(await screen.findByText("get_user")).toBeInTheDocument();
    expect(api.listMcpTools).toHaveBeenCalledTimes(2);
  });

  it("shows the empty state when the server exposes no tools", async () => {
    vi.mocked(api.listMcpTools).mockResolvedValue([]);
    renderDialog();

    expect(await screen.findByText("connectors.mcp.empty")).toBeInTheDocument();
  });

  it("surfaces import failures without clearing the selection", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listMcpTools).mockResolvedValue([makeTool()]);
    vi.mocked(api.importMcpTools).mockRejectedValue(new Error("Server tool missing"));
    renderDialog();

    await user.click(await screen.findByRole("checkbox", { name: "get_user" }));
    await user.click(screen.getByRole("checkbox", { name: "connectors.mcp.acknowledgeLabel" }));
    await user.click(screen.getByRole("button", { name: "connectors.mcp.importSelected" }));

    expect(await screen.findByText("Server tool missing")).toBeInTheDocument();
    await waitFor(() => {
      expect(screen.getByRole("checkbox", { name: "get_user" })).toBeChecked();
    });
  });

  it("marks freshly imported tools as no longer selectable", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listMcpTools).mockResolvedValue([makeTool()]);
    vi.mocked(api.importMcpTools).mockResolvedValue({
      imported: [{ slug: "mcp-acme-mcp-get-user-deadbeef", name: "Get user", tool_name: "get_user" }],
      already_imported: [],
    });
    renderDialog();

    await user.click(await screen.findByRole("checkbox", { name: "get_user" }));
    await user.click(screen.getByRole("checkbox", { name: "connectors.mcp.acknowledgeLabel" }));
    await user.click(screen.getByRole("button", { name: "connectors.mcp.importSelected" }));

    await waitFor(() => {
      expect(screen.getByRole("checkbox", { name: "get_user" })).toBeDisabled();
    });
    expect(screen.getByText(/connectors\.mcp\.importedBadge/)).toBeInTheDocument();
  });

  it("ignores a late discovery response from a previous connector", async () => {
    let resolveFirst: (tools: McpDiscoveredTool[]) => void;
    vi.mocked(api.listMcpTools)
      .mockReturnValueOnce(new Promise((resolve) => { resolveFirst = resolve; }))
      .mockResolvedValueOnce([makeTool({ name: "tool_b" })]);

    const onClose = vi.fn();
    const { rerender } = render(
      <MemoryRouter>
        <MCPToolsDialog connector={connector} onClose={onClose} />
      </MemoryRouter>
    );

    rerender(
      <MemoryRouter>
        <MCPToolsDialog connector={{ ...connector, slug: "other-mcp", name: "Other MCP" }} onClose={onClose} />
      </MemoryRouter>
    );
    expect(await screen.findByText("tool_b")).toBeInTheDocument();

    // The stale response for the old connector must not overwrite the new list.
    resolveFirst!([makeTool({ name: "stale_tool" })]);
    await waitFor(() => {
      expect(screen.queryByText("stale_tool")).not.toBeInTheDocument();
    });
    expect(screen.getByText("tool_b")).toBeInTheDocument();
  });

  it("clears the selection and acknowledgement when the connector changes", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listMcpTools)
      .mockResolvedValueOnce([makeTool()])
      .mockResolvedValueOnce([makeTool({ name: "tool_b" })]);

    const onClose = vi.fn();
    const { rerender } = render(
      <MemoryRouter>
        <MCPToolsDialog connector={connector} onClose={onClose} />
      </MemoryRouter>
    );

    await user.click(await screen.findByRole("checkbox", { name: "get_user" }));
    await user.click(screen.getByRole("checkbox", { name: "connectors.mcp.acknowledgeLabel" }));
    expect(screen.getByRole("button", { name: "connectors.mcp.importSelected" })).not.toBeDisabled();

    rerender(
      <MemoryRouter>
        <MCPToolsDialog connector={{ ...connector, slug: "other-mcp", name: "Other MCP" }} onClose={onClose} />
      </MemoryRouter>
    );

    expect(await screen.findByText("tool_b")).toBeInTheDocument();
    expect(screen.getByRole("checkbox", { name: "connectors.mcp.acknowledgeLabel" })).not.toBeChecked();
    expect(screen.getByRole("button", { name: "connectors.mcp.importSelected" })).toBeDisabled();
  });

  it("bounds the selection to 50 tools and shows a warning", async () => {
    const user = userEvent.setup();
    const many = Array.from({ length: 51 }, (_, i) =>
      makeTool({ name: `tool_${i}`, description: "", read_only_hint: false }));
    vi.mocked(api.listMcpTools).mockResolvedValue(many);
    renderDialog();

    await screen.findByText("tool_50");
    for (let i = 0; i < 50; i += 1) {
      await user.click(screen.getByRole("checkbox", { name: `tool_${i}` }));
    }
    await user.click(screen.getByRole("checkbox", { name: "tool_50" }));

    expect(screen.getByRole("checkbox", { name: "tool_50" })).not.toBeChecked();
    expect(screen.getByText("connectors.mcp.selectionLimit")).toBeInTheDocument();
  });
});

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import AdminConnectors from "./AdminConnectorsPage";
import type { Connector, KnowledgeSource, Secret, UploadSettings } from "@/lib/api";

vi.mock("@/lib/api", () => ({
  api: {
    listConnectors: vi.fn(),
    listSecrets: vi.fn(),
    listKnowledgeSources: vi.fn(),
    getUploadSettings: vi.fn(),
    createConnector: vi.fn(),
    deleteConnector: vi.fn(),
    testConnector: vi.fn(),
    listMcpTools: vi.fn(),
  },
}));

import { api } from "@/lib/api";

function makeConnector(overrides: Partial<Connector> = {}): Connector {
  return {
    id: "conn-1",
    slug: "notion-main",
    name: "Notion Main",
    connector_type: "notion",
    secret_id: "sec-1",
    secret_name: "Notion Token",
    config: null,
    created_at: "2026-01-01T00:00:00Z",
    ...overrides,
  };
}

function makeSecret(overrides: Partial<Secret> = {}): Secret {
  return {
    id: "sec-1",
    slug: "notion-token",
    name: "Notion Token",
    secret_type: "notion",
    connector_count: 1,
    created_at: "2026-01-01T00:00:00Z",
    updated_at: "2026-01-01T00:00:00Z",
    ...overrides,
  };
}

function makeKnowledgeSource(overrides: Partial<KnowledgeSource> = {}): KnowledgeSource {
  return {
    id: "ks-1",
    slug: "handbook",
    name: "Employee Handbook",
    source_type: "s3",
    config: null,
    status: "ready",
    last_sync_at: null,
    chunk_count: 0,
    error_count: 0,
    connector_id: null,
    created_at: "2026-01-01T00:00:00Z",
    ...overrides,
  };
}

function makeUploadSettings(overrides: Partial<UploadSettings> = {}): UploadSettings {
  return {
    id: "upload-1",
    enabled: false,
    s3_connector_id: null,
    s3_bucket: "",
    s3_base_prefix: "",
    retention_days: 30,
    max_file_size_mb: 20,
    encryption: "none",
    ...overrides,
  };
}

function renderPage() {
  return render(
    <MemoryRouter>
      <AdminConnectors />
    </MemoryRouter>
  );
}

describe("AdminConnectorsPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(api.listConnectors).mockResolvedValue([]);
    vi.mocked(api.listSecrets).mockResolvedValue([]);
    vi.mocked(api.listKnowledgeSources).mockResolvedValue([]);
    vi.mocked(api.getUploadSettings).mockResolvedValue(makeUploadSettings());
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("loads and renders existing connectors", async () => {
    vi.mocked(api.listConnectors).mockResolvedValue([makeConnector()]);
    renderPage();

    expect(await screen.findByText("Notion Main")).toBeInTheDocument();
  });

  it("shows the empty state when there are no connectors", async () => {
    renderPage();

    expect(await screen.findByText("connectors.noConnectorsConfigured")).toBeInTheDocument();
  });

  it("the create button is disabled until a secret is selected", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listSecrets).mockResolvedValue([makeSecret()]);
    renderPage();

    await screen.findByText("connectors.noConnectorsConfigured");
    await user.click(screen.getByText("connectors.addConnector"));

    expect(screen.getByText("connectors.saveConnector").closest("button")).toBeDisabled();
  });

  it("filling the form and submitting calls createConnector, then refreshes and hides the form", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listSecrets).mockResolvedValue([makeSecret()]);
    vi.mocked(api.createConnector).mockResolvedValue(makeConnector());
    renderPage();

    await screen.findByText("connectors.noConnectorsConfigured");
    await user.click(screen.getByText("connectors.addConnector"));
    await user.type(screen.getByPlaceholderText("connectors.slugPlaceholder"), "notion-main");
    await user.type(screen.getByPlaceholderText("connectors.namePlaceholder"), "Notion Main");
    await user.selectOptions(screen.getByText("connectors.selectASecret").closest("select")!, "sec-1");
    await user.click(screen.getByText("connectors.saveConnector"));

    await waitFor(() =>
      expect(api.createConnector).toHaveBeenCalledWith(
        expect.objectContaining({ slug: "notion-main", name: "Notion Main", secret_id: "sec-1" })
      )
    );
    expect(screen.queryByText("connectors.newConnector")).not.toBeInTheDocument();
  });

  it("shows a link to create a secret when there are no matching secrets for the selected type", async () => {
    const user = userEvent.setup();
    renderPage();

    await screen.findByText("connectors.noConnectorsConfigured");
    await user.click(screen.getByText("connectors.addConnector"));

    expect(screen.getByText("connectors.createOne")).toBeInTheDocument();
  });

  it("selecting the Jira type shows the project-key field", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listSecrets).mockResolvedValue([makeSecret({ id: "sec-2", secret_type: "jira" })]);
    renderPage();

    await screen.findByText("connectors.noConnectorsConfigured");
    await user.click(screen.getByText("connectors.addConnector"));
    await user.selectOptions(screen.getByDisplayValue("Notion"), "jira");

    expect(screen.getByPlaceholderText("connectors.jiraProjectKeyPlaceholder")).toBeInTheDocument();
  });

  it("selecting the MCP type shows the URL field and requires it before saving", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listSecrets).mockResolvedValue([makeSecret({ id: "sec-4", secret_type: "mcp" })]);
    renderPage();

    await screen.findByText("connectors.noConnectorsConfigured");
    await user.click(screen.getByText("connectors.addConnector"));
    await user.selectOptions(screen.getByDisplayValue("Notion"), "mcp");
    await user.selectOptions(screen.getByText("connectors.selectASecret").closest("select")!, "sec-4");

    const urlField = screen.getByPlaceholderText("connectors.mcpUrlPlaceholder");
    expect(urlField).toBeInTheDocument();
    expect(screen.getByText("connectors.mcpEnabledLabel")).toBeInTheDocument();
    expect(screen.getByText("connectors.saveConnector").closest("button")).toBeDisabled();

    await user.type(urlField, "https://mcp.example.com/mcp");
    await user.type(screen.getByPlaceholderText("connectors.slugPlaceholder"), "acme-mcp");
    await user.type(screen.getByPlaceholderText("connectors.namePlaceholder"), "Acme MCP");
    await user.click(screen.getByText("connectors.saveConnector"));

    await waitFor(() =>
      expect(api.createConnector).toHaveBeenCalledWith(
        expect.objectContaining({
          connector_type: "mcp",
          config: { url: "https://mcp.example.com/mcp", enabled: true, auth_type: "bearer" },
        })
      )
    );
  });

  it("public MCP mode hides the secret picker and saves with no secret", async () => {
    const user = userEvent.setup();
    vi.mocked(api.createConnector).mockResolvedValue(makeConnector());
    renderPage();

    await screen.findByText("connectors.noConnectorsConfigured");
    await user.click(screen.getByText("connectors.addConnector"));
    await user.selectOptions(screen.getByDisplayValue("Notion"), "mcp");

    // The authentication selector defaults to bearer.
    const authSelect = screen.getByLabelText("connectors.mcpAuthLabel");
    expect(authSelect).toHaveValue("bearer");

    await user.selectOptions(authSelect, "none");

    // No secret picker and no create-secret CTA in public mode.
    expect(screen.queryByText("connectors.selectASecret")).not.toBeInTheDocument();
    expect(screen.queryByText("connectors.createOne")).not.toBeInTheDocument();
    expect(screen.getByText("connectors.mcpAuthNoneHint")).toBeInTheDocument();

    await user.type(screen.getByPlaceholderText("connectors.slugPlaceholder"), "public-mcp");
    await user.type(screen.getByPlaceholderText("connectors.namePlaceholder"), "Public MCP");
    await user.type(screen.getByPlaceholderText("connectors.mcpUrlPlaceholder"), "https://mcp.data.gouv.fr/mcp");

    const saveButton = screen.getByText("connectors.saveConnector").closest("button")!;
    expect(saveButton).not.toBeDisabled();
    await user.click(saveButton);

    await waitFor(() =>
      expect(api.createConnector).toHaveBeenCalledWith(
        expect.objectContaining({
          connector_type: "mcp",
          secret_id: null,
          config: { url: "https://mcp.data.gouv.fr/mcp", enabled: true, auth_type: "none" },
        })
      )
    );
  });

  it("switching MCP auth mode changes the save gating and clears the secret", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listSecrets).mockResolvedValue([makeSecret({ id: "sec-4", secret_type: "mcp" })]);
    renderPage();

    await screen.findByText("connectors.noConnectorsConfigured");
    await user.click(screen.getByText("connectors.addConnector"));
    await user.selectOptions(screen.getByDisplayValue("Notion"), "mcp");
    await user.type(screen.getByPlaceholderText("connectors.slugPlaceholder"), "acme-mcp");
    await user.type(screen.getByPlaceholderText("connectors.namePlaceholder"), "Acme MCP");
    await user.type(screen.getByPlaceholderText("connectors.mcpUrlPlaceholder"), "https://mcp.example.com/mcp");

    const saveButton = screen.getByText("connectors.saveConnector").closest("button")!;
    // Bearer mode still requires a secret.
    expect(saveButton).toBeDisabled();

    const authSelect = screen.getByLabelText("connectors.mcpAuthLabel");
    await user.selectOptions(authSelect, "none");
    expect(saveButton).not.toBeDisabled();

    // Switching back to bearer re-locks the form until a secret is picked,
    // even if one had been selected before.
    await user.selectOptions(authSelect, "bearer");
    expect(saveButton).toBeDisabled();
    await user.selectOptions(screen.getByText("connectors.selectASecret").closest("select")!, "sec-4");
    expect(saveButton).not.toBeDisabled();
  });

  it("editing a public MCP connector restores the public mode", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listConnectors).mockResolvedValue([
      makeConnector({
        slug: "public-mcp",
        name: "Public MCP",
        connector_type: "mcp",
        secret_id: null,
        config: { url: "https://mcp.data.gouv.fr/mcp", enabled: true, auth_type: "none" },
      }),
    ]);
    renderPage();

    await user.click(await screen.findByTitle("connectors.edit"));

    expect(screen.getByLabelText("connectors.mcpAuthLabel")).toHaveValue("none");
    expect(screen.queryByText("connectors.selectASecret")).not.toBeInTheDocument();
  });

  it("editing a legacy MCP connector restores the bearer mode", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listConnectors).mockResolvedValue([
      makeConnector({
        slug: "acme-mcp",
        name: "Acme MCP",
        connector_type: "mcp",
        config: { url: "https://mcp.example.com/mcp", enabled: true },
      }),
    ]);
    vi.mocked(api.listSecrets).mockResolvedValue([makeSecret({ id: "sec-4", secret_type: "mcp" })]);
    renderPage();

    await user.click(await screen.findByTitle("connectors.edit"));

    expect(screen.getByLabelText("connectors.mcpAuthLabel")).toHaveValue("bearer");
    expect(screen.getByText("connectors.selectASecret")).toBeInTheDocument();
  });

  it("shows a Discover tools action on an MCP connector card that opens the dialog", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listConnectors).mockResolvedValue([
      makeConnector({ slug: "acme-mcp", name: "Acme MCP", connector_type: "mcp", config: { url: "https://mcp.example.com/mcp" } }),
    ]);
    vi.mocked(api.listMcpTools).mockResolvedValue([]);
    renderPage();

    await user.click(await screen.findByRole("button", { name: "connectors.mcp.discover" }));

    expect(await screen.findByText("connectors.mcp.dialogTitle")).toBeInTheDocument();
    expect(api.listMcpTools).toHaveBeenCalledWith("acme-mcp");
  });

  it("does not show the Discover tools action on non-MCP connectors", async () => {
    vi.mocked(api.listConnectors).mockResolvedValue([makeConnector()]);
    renderPage();

    await screen.findByText("Notion Main");
    expect(screen.queryByRole("button", { name: "connectors.mcp.discover" })).not.toBeInTheDocument();
  });

  it("selecting the Slack type requires a team id before the save button enables", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listSecrets).mockResolvedValue([makeSecret({ id: "sec-3", secret_type: "slack" })]);
    renderPage();

    await screen.findByText("connectors.noConnectorsConfigured");
    await user.click(screen.getByText("connectors.addConnector"));
    await user.selectOptions(screen.getByDisplayValue("Notion"), "slack");
    await user.selectOptions(screen.getByText("connectors.selectASecret").closest("select")!, "sec-3");

    expect(screen.getByText("connectors.saveConnector").closest("button")).toBeDisabled();

    await user.type(screen.getByPlaceholderText("connectors.slackTeamIdPlaceholder"), "T123");

    expect(screen.getByText("connectors.saveConnector").closest("button")).not.toBeDisabled();
  });

  it("deleting a connector with no dependents opens a confirm modal with no warning, then calls deleteConnector", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listConnectors).mockResolvedValue([makeConnector()]);
    vi.mocked(api.deleteConnector).mockResolvedValue(undefined);
    renderPage();

    await user.click(await screen.findByTitle("connectors.delete"));

    expect(await screen.findByText("connectors.deleteConnectorTitle")).toBeInTheDocument();
    expect(screen.queryByText(/connectors.deleteConnectorReferencedBy/)).not.toBeInTheDocument();

    const modal = screen.getByRole("dialog");
    await user.click(within(modal).getByRole("button", { name: "connectors.delete" }));
    await waitFor(() => expect(api.deleteConnector).toHaveBeenCalledWith("notion-main"));
    expect(screen.queryByText("connectors.deleteConnectorTitle")).not.toBeInTheDocument();
  });

  it("clicking cancel in the delete modal closes it without deleting", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listConnectors).mockResolvedValue([makeConnector()]);
    renderPage();

    await user.click(await screen.findByTitle("connectors.delete"));
    await screen.findByText("connectors.deleteConnectorTitle");
    await user.click(screen.getByRole("button", { name: "connectors.cancel" }));

    expect(screen.queryByText("connectors.deleteConnectorTitle")).not.toBeInTheDocument();
    expect(api.deleteConnector).not.toHaveBeenCalled();
  });

  it("shows the referencedBy warning when a knowledge source depends on the connector", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listConnectors).mockResolvedValue([makeConnector({ id: "conn-1" })]);
    vi.mocked(api.listKnowledgeSources).mockResolvedValue([
      makeKnowledgeSource({ name: "Employee Handbook", connector_id: "conn-1" }),
    ]);
    renderPage();

    await user.click(await screen.findByTitle("connectors.delete"));

    expect(await screen.findByText("connectors.deleteConnectorReferencedBy")).toBeInTheDocument();
  });

  it("shows the referencedBy warning when chat upload settings depend on the connector", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listConnectors).mockResolvedValue([makeConnector({ id: "conn-1" })]);
    vi.mocked(api.getUploadSettings).mockResolvedValue(makeUploadSettings({ s3_connector_id: "conn-1" }));
    renderPage();

    await user.click(await screen.findByTitle("connectors.delete"));

    expect(await screen.findByText("connectors.deleteConnectorReferencedBy")).toBeInTheDocument();
  });

  it("does not show the referencedBy warning for a knowledge source pointing at a different connector", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listConnectors).mockResolvedValue([makeConnector({ id: "conn-1" })]);
    vi.mocked(api.listKnowledgeSources).mockResolvedValue([
      makeKnowledgeSource({ name: "Unrelated Source", connector_id: "conn-other" }),
    ]);
    renderPage();

    await user.click(await screen.findByTitle("connectors.delete"));
    await screen.findByText("connectors.deleteConnectorTitle");

    expect(screen.queryByText("connectors.deleteConnectorReferencedBy")).not.toBeInTheDocument();
  });

  it("testing a connector disables the button then shows a success indicator", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listConnectors).mockResolvedValue([makeConnector()]);
    let resolveTest: (v: { ok: boolean; detail: string | null }) => void;
    vi.mocked(api.testConnector).mockReturnValue(
      new Promise((resolve) => {
        resolveTest = resolve;
      })
    );
    renderPage();

    const button = await screen.findByTitle("connectors.testConnection");
    await user.click(button);

    expect(api.testConnector).toHaveBeenCalledWith("notion-main");
    expect(button).toBeDisabled();

    resolveTest!({ ok: true, detail: null });
    expect(await screen.findByText("connectors.testOk")).toBeInTheDocument();
  });

  it("testing a connector shows the failure detail when credentials don't authenticate", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listConnectors).mockResolvedValue([makeConnector()]);
    vi.mocked(api.testConnector).mockResolvedValue({ ok: false, detail: "invalid_auth" });
    renderPage();

    await user.click(await screen.findByTitle("connectors.testConnection"));

    expect(await screen.findByText("invalid_auth")).toBeInTheDocument();
  });

  it("testing a connector surfaces a network error as the failure detail", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listConnectors).mockResolvedValue([makeConnector()]);
    vi.mocked(api.testConnector).mockRejectedValue(new Error("Network error"));
    renderPage();

    await user.click(await screen.findByTitle("connectors.testConnection"));

    expect(await screen.findByText("Network error")).toBeInTheDocument();
  });

  it("shows an error banner instead of the empty state when the initial load fails", async () => {
    vi.mocked(api.listConnectors).mockRejectedValue(new Error("Network error"));
    renderPage();

    expect(await screen.findByText("Network error")).toBeInTheDocument();
    expect(screen.queryByText("connectors.noConnectorsConfigured")).not.toBeInTheDocument();
  });

  it("falls back to the loadFailed copy when the error has no message", async () => {
    vi.mocked(api.listConnectors).mockRejectedValue({});
    renderPage();

    expect(await screen.findByText("connectors.loadFailed")).toBeInTheDocument();
  });

  it("clicking retry after a failed load re-fetches and clears the error", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listConnectors)
      .mockRejectedValueOnce(new Error("Network error"))
      .mockResolvedValueOnce([makeConnector()]);
    renderPage();

    await screen.findByText("Network error");
    await user.click(screen.getByText("connectors.retry"));

    expect(await screen.findByText("Notion Main")).toBeInTheDocument();
    expect(screen.queryByText("Network error")).not.toBeInTheDocument();
  });

  it("shows an error banner when creating a connector fails", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listSecrets).mockResolvedValue([makeSecret()]);
    vi.mocked(api.createConnector).mockRejectedValue(new Error("Slug already exists"));
    renderPage();

    await screen.findByText("connectors.noConnectorsConfigured");
    await user.click(screen.getByText("connectors.addConnector"));
    await user.type(screen.getByPlaceholderText("connectors.slugPlaceholder"), "dup");
    await user.type(screen.getByPlaceholderText("connectors.namePlaceholder"), "Dup");
    await user.selectOptions(screen.getByText("connectors.selectASecret").closest("select")!, "sec-1");
    await user.click(screen.getByText("connectors.saveConnector"));

    expect(await screen.findByText("Slug already exists")).toBeInTheDocument();
  });
});

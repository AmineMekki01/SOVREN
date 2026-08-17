import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import AdminConnectors from "./AdminConnectorsPage";
import type { Connector, Secret } from "@/lib/api";

vi.mock("@/lib/api", () => ({
  api: {
    listConnectors: vi.fn(),
    listSecrets: vi.fn(),
    createConnector: vi.fn(),
    deleteConnector: vi.fn(),
    testConnector: vi.fn(),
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
    vi.spyOn(window, "confirm").mockReturnValue(true);
    vi.mocked(api.listConnectors).mockResolvedValue([]);
    vi.mocked(api.listSecrets).mockResolvedValue([]);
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

  it("deleting a connector confirms and calls deleteConnector", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listConnectors).mockResolvedValue([makeConnector()]);
    vi.mocked(api.deleteConnector).mockResolvedValue(undefined);
    renderPage();

    await user.click(await screen.findByTitle("connectors.delete"));

    expect(window.confirm).toHaveBeenCalled();
    await waitFor(() => expect(api.deleteConnector).toHaveBeenCalledWith("notion-main"));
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

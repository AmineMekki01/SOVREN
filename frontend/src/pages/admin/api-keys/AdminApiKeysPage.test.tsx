import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import AdminApiKeys from "./AdminApiKeysPage";
import type { AgentApiKey, AgentSetting } from "@/lib/api";

vi.mock("@/lib/api", () => ({
  api: {
    listApiKeys: vi.fn(),
    listAgentSettings: vi.fn(),
    createApiKey: vi.fn(),
    revokeApiKey: vi.fn(),
    deleteApiKey: vi.fn(),
  },
}));

import { api } from "@/lib/api";

function makeKey(overrides: Partial<AgentApiKey> = {}): AgentApiKey {
  return {
    id: "key-1",
    agent_slug: "test-agent",
    name: "Slack bot",
    created_at: "2026-01-01T00:00:00Z",
    last_used_at: null,
    revoked_at: null,
    ...overrides,
  };
}

function makeAgent(overrides: Partial<AgentSetting> = {}): AgentSetting {
  return {
    id: "agent-1",
    slug: "test-agent",
    name: "Test Agent",
    description: "A test agent",
    llm_model: null,
    system_prompt: null,
    retrieval_top_k: 0,
    retrieval_enabled: false,
    web_search_enabled: false,
    web_search_max_results: 0,
    jira_tickets_limit: 0,
    connected_sources: null,
    tools: null,
    is_orchestrator: false,
    is_router: false,
    routes_to: null,
    suggested_prompts: null,
    visibility: "private",
    created_by: null,
    allow_uploads: false,
    allowed_users: null,
    beta_users: null,
    agent_type: "standard",
    research_config: null,
    legal_config: null,
    memory_enabled: false,
    is_published: true,
    published_at: "2026-01-01T00:00:00Z",
    ...overrides,
  } as AgentSetting;
}

describe("AdminApiKeysPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.spyOn(window, "confirm").mockReturnValue(true);
    vi.mocked(api.listApiKeys).mockResolvedValue([]);
    vi.mocked(api.listAgentSettings).mockResolvedValue([]);
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("loads and renders existing keys", async () => {
    vi.mocked(api.listApiKeys).mockResolvedValue([makeKey()]);
    render(<AdminApiKeys />);

    expect(await screen.findByText("Slack bot")).toBeInTheDocument();
    expect(screen.getByText("test-agent")).toBeInTheDocument();
  });

  it("shows the empty state when there are no keys", async () => {
    render(<AdminApiKeys />);

    expect(await screen.findByText("apiKeys.noKeys")).toBeInTheDocument();
  });

  it("shows an error when loading fails", async () => {
    vi.mocked(api.listApiKeys).mockRejectedValue(new Error("boom"));
    render(<AdminApiKeys />);

    expect(await screen.findByText("boom")).toBeInTheDocument();
  });

  it("creates a key and shows the plaintext once", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listAgentSettings).mockResolvedValue([makeAgent()]);
    vi.mocked(api.createApiKey).mockResolvedValue({
      ...makeKey(),
      key: "sovren_sk_test123",
    });

    render(<AdminApiKeys />);
    await screen.findByText("apiKeys.noKeys");

    await user.click(screen.getByText("apiKeys.addKey"));
    await user.selectOptions(screen.getByRole("combobox"), "test-agent");
    await user.type(screen.getByPlaceholderText("apiKeys.namePlaceholder"), "CI pipeline");
    await user.click(screen.getByText("apiKeys.createKey"));

    await waitFor(() => {
      expect(screen.getByText("sovren_sk_test123")).toBeInTheDocument();
    });
    expect(api.createApiKey).toHaveBeenCalledWith({
      agent_slug: "test-agent",
      name: "CI pipeline",
    });
  });

  it("revokes a key on confirm", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listApiKeys).mockResolvedValue([makeKey()]);
    vi.mocked(api.revokeApiKey).mockResolvedValue({ ...makeKey(), revoked_at: "2026-01-02T00:00:00Z" });

    render(<AdminApiKeys />);
    await screen.findByText("Slack bot");

    await user.click(screen.getByTitle("apiKeys.revoke"));

    expect(api.revokeApiKey).toHaveBeenCalledWith("key-1");
  });

  it("does not show revoke/delete buttons for already-revoked keys", async () => {
    vi.mocked(api.listApiKeys).mockResolvedValue([
      makeKey({ revoked_at: "2026-01-02T00:00:00Z" }),
    ]);
    render(<AdminApiKeys />);

    await screen.findByText("Slack bot");
    expect(screen.queryByTitle("apiKeys.revoke")).not.toBeInTheDocument();
    expect(screen.queryByTitle("apiKeys.delete")).not.toBeInTheDocument();
    expect(screen.getByText("apiKeys.revoked")).toBeInTheDocument();
  });
});

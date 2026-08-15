import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import KnowledgeTab from "./KnowledgeTab";
import type { AgentSetting, KnowledgeSource, UploadSettings } from "@/lib/api";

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
    is_published: false,
    published_at: null,
    published_version_id: null,
    ...overrides,
  };
}

function makeSource(overrides: Partial<KnowledgeSource> = {}): KnowledgeSource {
  return {
    id: "src-1",
    slug: "handbook",
    name: "Employee Handbook",
    source_type: "s3",
    config: null,
    status: "ready",
    last_sync_at: null,
    chunk_count: 42,
    connector_id: null,
    created_at: "2026-01-01T00:00:00Z",
    ...overrides,
  };
}

function makeUploadSettings(overrides: Partial<UploadSettings> = {}): UploadSettings {
  return {
    id: "settings-1",
    enabled: true,
    s3_connector_id: "conn-1",
    s3_bucket: "uploads",
    s3_base_prefix: "chat/",
    retention_days: 90,
    max_file_size_mb: 25,
    encryption: "AES256",
    ...overrides,
  };
}

describe("KnowledgeTab", () => {
  it("changing top-K clamps to 1-20 and calls setSelected", () => {
    const setSelected = vi.fn();
    render(
      <KnowledgeTab
        selected={makeAgent({ retrieval_top_k: 5 })}
        setSelected={setSelected}
        sources={[]}
        uploadSettings={null}
      />
    );

    fireEvent.change(screen.getByDisplayValue("5"), { target: { value: "999" } });

    expect(setSelected).toHaveBeenLastCalledWith(
      expect.objectContaining({ retrieval_top_k: 20 })
    );
  });

  it("disables the allow-uploads checkbox when upload settings aren't fully configured", () => {
    render(
      <KnowledgeTab selected={makeAgent()} setSelected={vi.fn()} sources={[]} uploadSettings={null} />
    );

    expect(screen.getByRole("checkbox", { name: /knowledgeTab.allowUploads/ })).toBeDisabled();
  });

  it("enables the allow-uploads checkbox when upload settings are fully configured", () => {
    render(
      <KnowledgeTab
        selected={makeAgent()}
        setSelected={vi.fn()}
        sources={[]}
        uploadSettings={makeUploadSettings()}
      />
    );

    expect(screen.getByRole("checkbox", { name: /knowledgeTab.allowUploads/ })).toBeEnabled();
  });

  it("shows the empty state when there are no knowledge sources", () => {
    render(
      <KnowledgeTab selected={makeAgent()} setSelected={vi.fn()} sources={[]} uploadSettings={null} />
    );

    expect(screen.getByText("knowledgeTab.noSourcesConfigured")).toBeInTheDocument();
  });

  it("checking a source adds it to connected_sources", async () => {
    const user = userEvent.setup();
    const setSelected = vi.fn();
    render(
      <KnowledgeTab
        selected={makeAgent({ connected_sources: [] })}
        setSelected={setSelected}
        sources={[makeSource()]}
        uploadSettings={null}
      />
    );

    await user.click(screen.getByRole("checkbox", { name: /Employee Handbook/ }));

    expect(setSelected).toHaveBeenCalledWith(
      expect.objectContaining({ connected_sources: ["src-1"] })
    );
  });

  it("unchecking a connected source removes it", async () => {
    const user = userEvent.setup();
    const setSelected = vi.fn();
    render(
      <KnowledgeTab
        selected={makeAgent({ connected_sources: ["src-1"] })}
        setSelected={setSelected}
        sources={[makeSource()]}
        uploadSettings={null}
      />
    );

    await user.click(screen.getByRole("checkbox", { name: /Employee Handbook/ }));

    expect(setSelected).toHaveBeenCalledWith(
      expect.objectContaining({ connected_sources: [] })
    );
  });
});

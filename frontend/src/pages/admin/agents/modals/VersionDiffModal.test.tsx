import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import VersionDiffModal from "./VersionDiffModal";
import type { AgentSetting, AgentVersionDetail, KnowledgeSource } from "@/lib/api";

function makeAgent(overrides: Partial<AgentSetting> = {}): AgentSetting {
  return {
    id: "agent-1",
    slug: "hr",
    name: "HR",
    description: "Handles HR questions",
    llm_model: null,
    system_prompt: "You are helpful.",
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

function makeVersionDetail(overrides: Partial<AgentVersionDetail> = {}): AgentVersionDetail {
  return {
    id: "v1",
    agent_settings_id: "agent-1",
    version_number: 3,
    notes: "Initial version",
    created_by: "admin@example.com",
    created_at: "2026-01-01T00:00:00Z",
    config: {
      name: "HR",
      description: "Handles HR questions",
      system_prompt: "You are helpful.",
      connected_sources: [],
    },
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

describe("VersionDiffModal", () => {
  it("renders the version number and notes", () => {
    render(
      <VersionDiffModal
        versionDetail={makeVersionDetail()}
        selected={makeAgent()}
        sources={[]}
        onClose={vi.fn()}
      />
    );

    expect(screen.getByText("versionDiffModal.versionTitle")).toBeInTheDocument();
    expect(screen.getByText(/Initial version/)).toBeInTheDocument();
  });

  it("marks a field as changed when the version's value differs from live", () => {
    render(
      <VersionDiffModal
        versionDetail={makeVersionDetail({ config: { name: "Old Name", connected_sources: [] } })}
        selected={makeAgent({ name: "New Name" })}
        sources={[]}
        onClose={vi.fn()}
      />
    );

    expect(screen.getAllByText("versionDiffModal.changed").length).toBeGreaterThan(0);
    expect(screen.getByText("Old Name")).toBeInTheDocument();
    expect(screen.getByText("New Name")).toBeInTheDocument();
  });

  it("does not mark a field as changed when every diffed field matches", () => {
    const agent = makeAgent();
    render(
      <VersionDiffModal
        versionDetail={makeVersionDetail({
          config: {
            name: agent.name,
            description: agent.description,
            llm_model: agent.llm_model,
            system_prompt: agent.system_prompt,
            connected_sources: agent.connected_sources,
            tools: agent.tools,
            is_orchestrator: agent.is_orchestrator,
            routes_to: agent.routes_to,
            visibility: agent.visibility,
          },
        })}
        selected={agent}
        sources={[]}
        onClose={vi.fn()}
      />
    );

    expect(screen.queryByText("versionDiffModal.changed")).not.toBeInTheDocument();
  });

  it("resolves connected_sources ids to names for both version and live", () => {
    render(
      <VersionDiffModal
        versionDetail={makeVersionDetail({ config: { connected_sources: ["src-1"] } })}
        selected={makeAgent({ connected_sources: [] })}
        sources={[makeSource()]}
        onClose={vi.fn()}
      />
    );

    expect(screen.getByText("Employee Handbook")).toBeInTheDocument();
  });

  it("does not crash when connected_sources is missing from the version's config", () => {
    render(
      <VersionDiffModal
        versionDetail={makeVersionDetail({ config: { name: "HR" } })}
        selected={makeAgent()}
        sources={[]}
        onClose={vi.fn()}
      />
    );

    expect(screen.getByText("versionDiffModal.fieldKnowledgeSources")).toBeInTheDocument();
  });

  it("clicking close calls onClose", async () => {
    const user = userEvent.setup();
    const onClose = vi.fn();
    render(
      <VersionDiffModal
        versionDetail={makeVersionDetail()}
        selected={makeAgent()}
        sources={[]}
        onClose={onClose}
      />
    );

    await user.click(screen.getByText("versionDiffModal.close"));

    expect(onClose).toHaveBeenCalled();
  });

  it("the X close button has an accessible label", () => {
    render(
      <VersionDiffModal versionDetail={makeVersionDetail()} selected={makeAgent()} sources={[]} onClose={vi.fn()} />
    );

    expect(screen.getByRole("button", { name: "Close" })).toBeInTheDocument();
  });

  it("closes on Escape", () => {
    const onClose = vi.fn();
    render(
      <VersionDiffModal versionDetail={makeVersionDetail()} selected={makeAgent()} sources={[]} onClose={onClose} />
    );

    fireEvent.keyDown(window, { key: "Escape" });

    expect(onClose).toHaveBeenCalledTimes(1);
  });
});

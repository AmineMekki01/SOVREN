import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { useState } from "react";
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
    error_count: 0,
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
    fireEvent.change(screen.getByDisplayValue("5"), { target: { value: "0" } });
    expect(setSelected).toHaveBeenLastCalledWith(expect.objectContaining({ retrieval_top_k: 1 }));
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

  it("shows attached and catalog empty states separately with Add always visible", async () => {
    const user = userEvent.setup();
    const setSelected = vi.fn();
    render(<KnowledgeTab selected={makeAgent()} setSelected={setSelected} sources={[]} uploadSettings={null} />);
    expect(screen.getByText("knowledgeTab.noSourcesConnected")).toBeInTheDocument();
    expect(screen.queryByText("knowledgeTab.noSourcesConfigured")).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "knowledgeTab.addKnowledge" }));
    expect(within(screen.getByRole("dialog")).getByText("knowledgeTab.noSourcesConfigured")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "attachmentPicker.addSelected" })).toBeDisabled();
    expect(setSelected).not.toHaveBeenCalled();
  });

  it("batches additions across filters and only updates the editor on final confirmation", async () => {
    const user = userEvent.setup();
    const setSelected = vi.fn();
    const agent = makeAgent({ connected_sources: ["missing", "src-old"], is_published: true });
    const sources = [makeSource({ id: "src-old", name: "Existing policy" }), makeSource(), makeSource({ id: "src-2", slug: "travel", name: "Travel Rules", source_type: "url", status: "error" })];
    function Editor() {
      const [selected, updateSelected] = useState(agent);
      return <KnowledgeTab selected={selected} setSelected={(next) => { setSelected(next); updateSelected(next); }} sources={sources} uploadSettings={null} />;
    }
    render(<Editor />);
    expect(screen.getByText("Existing policy")).toBeInTheDocument();
    expect(screen.queryByText("Employee Handbook")).not.toBeInTheDocument();
    expect(screen.queryByRole("checkbox", { name: "Existing policy" })).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "knowledgeTab.addKnowledge" }));
    const picker = within(screen.getByRole("dialog"));
    expect(picker.getByRole("textbox")).toHaveFocus();
    expect(picker.getByRole("checkbox", { name: "Existing policy" })).toBeChecked();
    expect(picker.getByRole("checkbox", { name: "Existing policy" })).toBeDisabled();
    expect(picker.getByText("attachmentPicker.alreadyAdded")).toBeInTheDocument();
    await user.type(picker.getByRole("textbox"), "handbook");
    await user.click(picker.getByRole("checkbox", { name: "Employee Handbook" }));
    await user.clear(picker.getByRole("textbox"));
    await user.type(picker.getByRole("textbox"), "URL");
    await user.click(picker.getByRole("checkbox", { name: "Travel Rules" }));
    expect(picker.getByText("error")).toBeInTheDocument();
    expect(picker.getByText("2")).toBeInTheDocument();
    expect(setSelected).not.toHaveBeenCalled();
    await user.click(picker.getByRole("button", { name: "attachmentPicker.addSelected" }));
    const review = within(screen.getByRole("dialog"));
    expect(review.getByText("HR")).toBeInTheDocument();
    expect(review.getByText("hr")).toBeInTheDocument();
    expect(review.getByText("Employee Handbook")).toBeInTheDocument();
    expect(review.getByText("Travel Rules")).toBeInTheDocument();
    expect(review.queryByText("Existing policy")).not.toBeInTheDocument();
    expect(review.getByText("knowledgeTab.accessNote")).toBeInTheDocument();
    expect(review.getByText("attachmentPicker.editorSavePublishNote")).toBeInTheDocument();
    expect(review.getByRole("button", { name: "attachmentPicker.back" })).toHaveFocus();
    expect(setSelected).not.toHaveBeenCalled();
    await user.click(review.getByRole("button", { name: "attachmentPicker.back" }));
    expect(picker.getByRole("textbox")).toHaveValue("URL");
    expect(picker.getByRole("checkbox", { name: "Travel Rules" })).toBeChecked();
    await user.clear(picker.getByRole("textbox"));
    expect(picker.getByRole("checkbox", { name: "Employee Handbook" })).toBeChecked();
    await user.click(picker.getByRole("button", { name: "attachmentPicker.addSelected" }));
    await user.click(screen.getByRole("button", { name: "attachmentPicker.confirmAdd" }));
    expect(setSelected).toHaveBeenCalledTimes(1);
    expect(setSelected).toHaveBeenCalledWith({ ...agent, connected_sources: ["missing", "src-old", "src-1", "src-2"] });
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(screen.getByText("Travel Rules")).toBeInTheDocument();
  });

  it("removing a connected source updates only the local attachment list", async () => {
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

    await user.click(screen.getByRole("button", { name: "knowledgeTab.removeSource Employee Handbook" }));

    expect(setSelected).toHaveBeenCalledWith(
      expect.objectContaining({ connected_sources: [] })
    );
  });

  it("keeps unavailable attached IDs visible and removable", async () => {
    const user = userEvent.setup();
    const setSelected = vi.fn();
    const agent = makeAgent({ connected_sources: ["deleted-source"] });
    render(<KnowledgeTab selected={agent} setSelected={setSelected} sources={[]} uploadSettings={null} />);
    expect(screen.getByText("deleted-source")).toBeInTheDocument();
    expect(screen.getByText("attachmentPicker.unavailable")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "knowledgeTab.removeSource deleted-source" }));
    expect(setSelected).toHaveBeenCalledWith({ ...agent, connected_sources: [] });
  });

  it.each(["Employee", "handbook", "s3"])("searches sources by name, slug or type: %s", async (query) => {
    const user = userEvent.setup();
    render(<KnowledgeTab selected={makeAgent()} setSelected={vi.fn()} sources={[makeSource(), makeSource({ id: "src-2", name: "Travel", slug: "travel", source_type: "url" })]} uploadSettings={null} />);
    await user.click(screen.getByRole("button", { name: "knowledgeTab.addKnowledge" }));
    await user.type(screen.getByRole("textbox"), query);
    expect(screen.getByRole("checkbox", { name: "Employee Handbook" })).toBeInTheDocument();
    expect(screen.queryByRole("checkbox", { name: "Travel" })).not.toBeInTheDocument();
    await user.clear(screen.getByRole("textbox"));
    await user.type(screen.getByRole("textbox"), "not-a-source");
    expect(screen.getByText("knowledgeTab.noSourcesFound")).toBeInTheDocument();
    expect(screen.queryByText("knowledgeTab.noSourcesConfigured")).not.toBeInTheDocument();
  });

  it.each([
    [false, "cancel"], [false, "close"], [false, "escape"], [false, "overlay"],
    [true, "cancel"], [true, "close"], [true, "escape"], [true, "overlay"],
  ] as const)("discards pending knowledge in review=%s on %s and resets on reopen", async (review, action) => {
    const user = userEvent.setup();
    const setSelected = vi.fn();
    render(<KnowledgeTab selected={makeAgent()} setSelected={setSelected} sources={[makeSource()]} uploadSettings={null} />);
    await user.click(screen.getByRole("button", { name: "knowledgeTab.addKnowledge" }));
    await user.type(screen.getByRole("textbox"), "handbook");
    await user.click(screen.getByRole("checkbox", { name: "Employee Handbook" }));
    if (review) await user.click(screen.getByRole("button", { name: "attachmentPicker.addSelected" }));
    if (action === "cancel") await user.click(screen.getByRole("button", { name: "attachmentPicker.cancel" }));
    if (action === "close") await user.click(screen.getByRole("button", { name: "actions.close" }));
    if (action === "escape") await user.keyboard("{Escape}");
    if (action === "overlay") fireEvent.click(screen.getByRole("dialog").parentElement!);
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(setSelected).not.toHaveBeenCalled();
    await user.click(screen.getByRole("button", { name: "knowledgeTab.addKnowledge" }));
    expect(screen.getByRole("textbox")).toHaveValue("");
    expect(screen.getByRole("checkbox", { name: "Employee Handbook" })).not.toBeChecked();
    expect(screen.getByRole("button", { name: "attachmentPicker.addSelected" })).toBeDisabled();
  });

  it("keeps processing sources selectable and allows clearing pending selection without editor changes", async () => {
    const user = userEvent.setup();
    const setSelected = vi.fn();
    render(<KnowledgeTab selected={makeAgent()} setSelected={setSelected} sources={[makeSource({ status: "processing" })]} uploadSettings={null} />);
    await user.click(screen.getByRole("button", { name: "knowledgeTab.addKnowledge" }));
    expect(screen.getByText("processing")).toBeInTheDocument();
    await user.click(screen.getByRole("checkbox", { name: "Employee Handbook" }));
    await user.click(screen.getByRole("checkbox", { name: "Employee Handbook" }));
    expect(screen.getByRole("button", { name: "attachmentPicker.addSelected" })).toBeDisabled();
    expect(setSelected).not.toHaveBeenCalled();
    await user.click(screen.getByRole("checkbox", { name: "Employee Handbook" }));
    await user.click(screen.getByRole("button", { name: "attachmentPicker.addSelected" }));
    expect(screen.getByText("processing")).toBeInTheDocument();
    expect(setSelected).not.toHaveBeenCalled();
  });

  it("revalidates disappearing sources at review and blocks an empty confirmation", async () => {
    const user = userEvent.setup();
    const setSelected = vi.fn();
    const selected = makeAgent({ connected_sources: ["old"] });
    const source = makeSource();
    const second = makeSource({ id: "src-2", name: "Travel" });
    const { rerender } = render(<KnowledgeTab selected={selected} setSelected={setSelected} sources={[source, second]} uploadSettings={null} />);
    await user.click(screen.getByRole("button", { name: "knowledgeTab.addKnowledge" }));
    await user.click(screen.getByRole("checkbox", { name: "Employee Handbook" }));
    await user.click(screen.getByRole("checkbox", { name: "Travel" }));
    await user.click(screen.getByRole("button", { name: "attachmentPicker.addSelected" }));
    rerender(<KnowledgeTab selected={selected} setSelected={setSelected} sources={[]} uploadSettings={null} />);
    expect(screen.getByRole("button", { name: "attachmentPicker.confirmAdd" })).toBeDisabled();
    expect(screen.getByText("attachmentPicker.selectionChanged")).toBeInTheDocument();
    expect(setSelected).not.toHaveBeenCalled();
    rerender(<KnowledgeTab selected={selected} setSelected={setSelected} sources={[second]} uploadSettings={null} />);
    await user.click(screen.getByRole("button", { name: "attachmentPicker.confirmAdd" }));
    expect(setSelected).toHaveBeenCalledOnce();
    expect(setSelected).toHaveBeenCalledWith({ ...selected, connected_sources: ["old", "src-2"] });
  });

  it("does not duplicate a source attached externally while the picker is open", async () => {
    const user = userEvent.setup();
    const setSelected = vi.fn();
    const sources = [makeSource(), makeSource({ id: "src-2", name: "Travel" })];
    const { rerender } = render(<KnowledgeTab selected={makeAgent()} setSelected={setSelected} sources={sources} uploadSettings={null} />);
    await user.click(screen.getByRole("button", { name: "knowledgeTab.addKnowledge" }));
    await user.click(screen.getByRole("checkbox", { name: "Employee Handbook" }));
    await user.click(screen.getByRole("checkbox", { name: "Travel" }));
    await user.click(screen.getByRole("button", { name: "attachmentPicker.addSelected" }));
    const selected = makeAgent({ connected_sources: ["src-1", "unknown"], name: "Updated agent" });
    rerender(<KnowledgeTab selected={selected} setSelected={setSelected} sources={sources} uploadSettings={null} />);
    expect(within(screen.getByRole("dialog")).queryByText("Employee Handbook")).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "attachmentPicker.confirmAdd" }));
    expect(setSelected).toHaveBeenCalledWith({ ...selected, connected_sources: ["src-1", "unknown", "src-2"] });
  });
});

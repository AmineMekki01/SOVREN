import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import AdminLLMModels from "./AdminLLMModelsPage";
import type { LLMSettings, ModelOption } from "@/lib/api";

vi.mock("@/lib/api", () => ({
  api: {
    getLLMSettings: vi.fn(),
    updateLLMSettings: vi.fn(),
    listModels: vi.fn(),
    listLLMConnections: vi.fn(),
    createLLMConnection: vi.fn(),
    testLLMConnection: vi.fn(),
    addLLMConnectionModel: vi.fn(),
    deleteLLMConnection: vi.fn(),
  },
}));

import { api } from "@/lib/api";

function makeSettings(overrides: Partial<LLMSettings> = {}): LLMSettings {
  return {
    id: "settings-1",
    tracing_mode: "full",
    sovereignty_profile: "eu_sovereign",
    include_sovereign_models: false,
    ...overrides,
  };
}

function makeModel(overrides: Partial<ModelOption> = {}): ModelOption {
  return {
    name: "glm-5.2",
    provider: "scaleway",
    label: "GLM-5.2 (Scaleway)",
    jurisdiction: "EU jurisdiction, CLOUD Act immune",
    context_window: 262_144,
    max_output_tokens: 262_144,
    selectable: true,
    cost_estimate: {
      quick: 1,
      mid: 2,
      deep: 4,
      quick_with_search: 3,
      mid_with_search: 5,
      deep_with_search: 7,
    },
    ...overrides,
  };
}

describe("AdminLLMModelsPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(api.getLLMSettings).mockResolvedValue(makeSettings());
    vi.mocked(api.listModels).mockResolvedValue([makeModel()]);
    vi.mocked(api.listLLMConnections).mockResolvedValue([]);
  });

  it("explains deprecation instead of presenting it as a sovereignty mismatch", async () => {
    vi.mocked(api.listModels).mockResolvedValue([makeModel({status: "deprecated", selectable: false})]);
    const user = userEvent.setup();
    render(<AdminLLMModels />);
    await user.click(await screen.findByRole("button", {name: "llmModels.guideTab"}));
    expect(await screen.findByText("llmModels.deprecated")).toBeInTheDocument();
    expect(screen.queryByText("llmModels.notSelectable")).not.toBeInTheDocument();
  });

  it("shows a loading state before settings resolve", () => {
    vi.mocked(api.getLLMSettings).mockReturnValue(new Promise(() => {}));
    render(<AdminLLMModels />);

    expect(screen.getByText("llmModels.loading")).toBeInTheDocument();
  });

  it("shows an unable-to-load message when loading fails", async () => {
    vi.mocked(api.getLLMSettings).mockRejectedValue(new Error("boom"));
    render(<AdminLLMModels />);

    expect(await screen.findByText("llmModels.loadFailed")).toBeInTheDocument();
  });

  it("selects the loaded sovereignty profile radio", async () => {
    render(<AdminLLMModels />);

    const radio = (await screen.findByText("llmModels.euSovereignLabel"))
      .closest("label")!
      .querySelector("input")! as HTMLInputElement;
    expect(radio.checked).toBe(true);
  });

  it("shows the include-sovereign-models checkbox only for the frontier profile", async () => {
    const user = userEvent.setup();
    render(<AdminLLMModels />);

    await screen.findByText("llmModels.euSovereignLabel");
    expect(screen.queryByText("llmModels.includeSovereignModels")).not.toBeInTheDocument();

    const frontierRadio = screen
      .getByText("llmModels.frontierLabel")
      .closest("label")!
      .querySelector("input")! as HTMLInputElement;
    await user.click(frontierRadio);

    expect(screen.getByText("llmModels.includeSovereignModels")).toBeInTheDocument();
  });

  it("selecting a different tracing mode updates the checked radio", async () => {
    const user = userEvent.setup();
    render(<AdminLLMModels />);

    const offRadio = (await screen.findByText("llmModels.tracingOffLabel"))
      .closest("label")!
      .querySelector("input")! as HTMLInputElement;
    expect(offRadio.checked).toBe(false);

    await user.click(offRadio);

    expect(offRadio.checked).toBe(true);
  });

  it("saving calls updateLLMSettings with the current field values and shows a success message", async () => {
    const user = userEvent.setup();
    vi.mocked(api.updateLLMSettings).mockResolvedValue(makeSettings());
    render(<AdminLLMModels />);

    await screen.findByText("llmModels.euSovereignLabel");
    await user.click(screen.getByText("llmModels.saveSettings"));

    await waitFor(() =>
      expect(api.updateLLMSettings).toHaveBeenCalledWith({
        tracing_mode: "full",
        sovereignty_profile: "eu_sovereign",
        include_sovereign_models: false,
      })
    );
    expect(await screen.findByText("llmModels.saveSuccess")).toBeInTheDocument();
  });

  it("shows an error message when saving fails", async () => {
    const user = userEvent.setup();
    vi.mocked(api.updateLLMSettings).mockRejectedValue(new Error("Save rejected"));
    render(<AdminLLMModels />);

    await screen.findByText("llmModels.euSovereignLabel");
    await user.click(screen.getByText("llmModels.saveSettings"));

    expect(await screen.findByText("Save rejected")).toBeInTheDocument();
  });

  it("switching to the model guide tab shows each model's context window and per-mode cost", async () => {
    const user = userEvent.setup();
    render(<AdminLLMModels />);

    await screen.findByText("llmModels.euSovereignLabel");
    await user.click(screen.getByRole("button", { name: "llmModels.guideTab" }));

    expect(await screen.findByText("GLM-5.2 (Scaleway)")).toBeInTheDocument();
    expect(screen.getByText("1 llmModels.creditsShort (€0.01)")).toBeInTheDocument(); // quick
    expect(screen.getByText("4 llmModels.creditsShort (€0.04)")).toBeInTheDocument(); // deep
  });

  it("fetches the guide with all=true and flags models outside the current profile as not selectable", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listModels).mockResolvedValue([
      makeModel({ name: "glm-5.2", selectable: true }),
      makeModel({ name: "gpt-5.6-sol", label: "GPT-5.6 Sol", selectable: false }),
    ]);
    render(<AdminLLMModels />);

    await screen.findByText("llmModels.euSovereignLabel");
    expect(api.listModels).toHaveBeenCalledWith({ all: true });

    await user.click(screen.getByRole("button", { name: "llmModels.guideTab" }));

    await screen.findByText("GPT-5.6 Sol");
    expect(screen.getByText("llmModels.notSelectable")).toBeInTheDocument();
  });

  it("including web search cost swaps the guide table to the with-search estimates", async () => {
    const user = userEvent.setup();
    render(<AdminLLMModels />);

    await screen.findByText("llmModels.euSovereignLabel");
    await user.click(screen.getByRole("button", { name: "llmModels.guideTab" }));
    await screen.findByText("GLM-5.2 (Scaleway)");

    expect(screen.getByText("1 llmModels.creditsShort (€0.01)")).toBeInTheDocument();

    await user.click(screen.getByText("llmModels.includeSearchCost"));

    expect(screen.queryByText("1 llmModels.creditsShort (€0.01)")).not.toBeInTheDocument();
    expect(screen.getByText("3 llmModels.creditsShort (€0.03)")).toBeInTheDocument(); // quick_with_search
    expect(screen.getByText("7 llmModels.creditsShort (€0.07)")).toBeInTheDocument(); // deep_with_search
  });
});

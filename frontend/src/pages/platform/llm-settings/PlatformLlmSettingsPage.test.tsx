import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import PlatformLlmSettings from "./PlatformLlmSettingsPage";
import type { PlatformLLMSettings, PlatformModelOptions } from "@/lib/api";

vi.mock("@/lib/api", () => ({
  api: {
    getPlatformLlmSettings: vi.fn(),
    listPlatformLlmModels: vi.fn(),
    updatePlatformLlmSettings: vi.fn(),
  },
}));

import { api } from "@/lib/api";

function makeSettings(overrides: Partial<PlatformLLMSettings> = {}): PlatformLLMSettings {
  return {
    id: "settings-1",
    internal_model_eu_sovereign: "mistral-large-2512",
    internal_model_frontier: null,
    eval_judge_model_eu_sovereign: "glm-5.2",
    eval_judge_model_frontier: null,
    vision_model_eu_sovereign: "mistral-large-2512",
    vision_model_frontier: null,
    updated_at: "2026-01-01T00:00:00Z",
    ...overrides,
  };
}

function makeOptions(): PlatformModelOptions {
  return {
    eu_sovereign: [
      { name: "mistral-large-2512", provider: "mistral", label: "Mistral Large", jurisdiction: "EU jurisdiction" },
      { name: "glm-5.2", provider: "scaleway", label: "GLM-5.2 (Scaleway)", jurisdiction: "EU jurisdiction" },
    ],
    frontier: [
      { name: "gpt-5.6-luna", provider: "openai", label: "GPT-5.6 Luna", jurisdiction: "EU data residency" },
    ],
  };
}

describe("PlatformLlmSettingsPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(api.getPlatformLlmSettings).mockResolvedValue(makeSettings());
    vi.mocked(api.listPlatformLlmModels).mockResolvedValue(makeOptions());
  });

  it("keeps deprecated current selections visible but disables new selection", async () => {
    const options = makeOptions();
    options.frontier[0].status = "deprecated";
    vi.mocked(api.listPlatformLlmModels).mockResolvedValue(options);
    vi.mocked(api.getPlatformLlmSettings).mockResolvedValue(makeSettings({internal_model_frontier: "gpt-5.6-luna"}));
    render(<PlatformLlmSettings />);
    const retiredChoices = await screen.findAllByRole("option", {name: /catalogue.lifecycle.deprecated/});
    expect(retiredChoices).toHaveLength(3);
    expect(retiredChoices.every(choice => (choice as HTMLOptionElement).disabled)).toBe(true);
    expect((retiredChoices[0] as HTMLOptionElement).selected).toBe(true);
  });

  it("shows a loading state before settings resolve", () => {
    vi.mocked(api.getPlatformLlmSettings).mockReturnValue(new Promise(() => {}));
    render(<PlatformLlmSettings />);

    expect(document.querySelector(".animate-spin")).toBeInTheDocument();
  });

  it("shows an error message when loading fails", async () => {
    vi.mocked(api.getPlatformLlmSettings).mockRejectedValue(new Error("boom"));
    render(<PlatformLlmSettings />);

    expect(await screen.findByText("boom")).toBeInTheDocument();
  });

  it("selects the loaded eu-sovereign model", async () => {
    render(<PlatformLlmSettings />);

    const selects = await screen.findAllByDisplayValue("Mistral Large (EU jurisdiction)");
    expect(selects.length).toBeGreaterThanOrEqual(1);
  });

  it("selects the loaded eval-judge eu-sovereign model", async () => {
    render(<PlatformLlmSettings />);

    const select = await screen.findByDisplayValue("GLM-5.2 (Scaleway) (EU jurisdiction)");
    expect(select).toBeInTheDocument();
  });

  it("defaults all frontier models to 'none' when unset", async () => {
    render(<PlatformLlmSettings />);

    const frontierSelects = await screen.findAllByDisplayValue("llmSettings.frontierNone");
    expect(frontierSelects).toHaveLength(3);
  });

  it("saves all six fields and shows a success message", async () => {
    const user = userEvent.setup();
    vi.mocked(api.updatePlatformLlmSettings).mockResolvedValue(makeSettings());
    render(<PlatformLlmSettings />);

    await screen.findByText("llmSettings.title");
    const [internalFrontierSelect, judgeFrontierSelect, visionFrontierSelect] =
      await screen.findAllByDisplayValue("llmSettings.frontierNone");
    await user.selectOptions(internalFrontierSelect, "gpt-5.6-luna");
    await user.selectOptions(judgeFrontierSelect, "gpt-5.6-luna");
    await user.selectOptions(visionFrontierSelect, "gpt-5.6-luna");
    await user.click(screen.getByText("llmSettings.save"));

    await waitFor(() =>
      expect(api.updatePlatformLlmSettings).toHaveBeenCalledWith({
        internal_model_eu_sovereign: "mistral-large-2512",
        internal_model_frontier: "gpt-5.6-luna",
        eval_judge_model_eu_sovereign: "glm-5.2",
        eval_judge_model_frontier: "gpt-5.6-luna",
        vision_model_eu_sovereign: "mistral-large-2512",
        vision_model_frontier: "gpt-5.6-luna",
      })
    );
    expect(await screen.findByText("llmSettings.saved")).toBeInTheDocument();
  });

  it("shows an error message when saving fails", async () => {
    const user = userEvent.setup();
    vi.mocked(api.updatePlatformLlmSettings).mockRejectedValue(new Error("Save rejected"));
    render(<PlatformLlmSettings />);

    await screen.findByText("llmSettings.title");
    await user.click(screen.getByText("llmSettings.save"));

    expect(await screen.findByText("Save rejected")).toBeInTheDocument();
  });
});

import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import AdminLLMModels from "./AdminLLMModelsPage";
import type { LLMSettings } from "@/lib/api";

vi.mock("@/lib/api", () => ({
  api: {
    getLLMSettings: vi.fn(),
    updateLLMSettings: vi.fn(),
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

describe("AdminLLMModelsPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(api.getLLMSettings).mockResolvedValue(makeSettings());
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
});

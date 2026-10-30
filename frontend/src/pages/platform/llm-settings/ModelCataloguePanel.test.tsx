import {beforeEach, describe, expect, it, vi} from "vitest";
import {render, screen, waitFor, within} from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import {expectAccessible} from "@/test/axe";
import ModelCataloguePanel from "./ModelCataloguePanel";
import {catalogueApi, type Catalogue, type CatalogueModel} from "./catalogue-api";

vi.mock("./catalogue-api", () => ({catalogueApi: {list: vi.fn(), save: vi.fn(), discover: vi.fn(), controls: vi.fn()}}));
const pending: CatalogueModel = {
  id: "future-chat", provider: "openai", provider_model_id: "future-chat", label: "Discovered model",
  status: "pending", revision: 1, profile: "frontier_eu_resident", last_seen_at: null,
  context_window: null, max_output_tokens: null, cost_per_1k_in: null, cost_per_1k_out: null,
  supports_tools: false, supports_images: false, supports_reasoning_effort: false,
  default_reasoning_effort: "none", emits_reasoning: false, open_weight: false, use_responses_api: false,
};
const data: Catalogue = {
  generation: 1, default_model_id: "base-chat",
  providers: [{id: "openai", configured: true}, {id: "mistral", configured: false}],
  models: [{...pending, id: "base-chat", provider: "mistral", label: "Base model", status: "active",
    provider_model_id: "base-chat", profile: "eu_sovereign", context_window: 32000, max_output_tokens: 4000,
    cost_per_1k_in: 0.001, cost_per_1k_out: 0.002}, pending],
};
beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(catalogueApi.list).mockResolvedValue(data);
  vi.mocked(catalogueApi.save).mockResolvedValue(pending);
  vi.mocked(catalogueApi.discover).mockResolvedValue({added: 1, observed: 2});
  vi.mocked(catalogueApi.controls).mockResolvedValue({});
});

describe("staff model catalogue", () => {
  it("loads only on demand and exposes discovery controls without enabling a model", async () => {
    const user = userEvent.setup();
    const {container} = render(<ModelCataloguePanel onChanged={vi.fn()} />);
    expect(catalogueApi.list).not.toHaveBeenCalled();
    await user.click(screen.getByRole("button", {name: "catalogue.manage"}));
    await screen.findByText("Discovered model");
    expect(screen.getAllByRole("button", {name: "catalogue.discover"})[1]).toBeDisabled();
    await user.click(screen.getAllByRole("button", {name: "catalogue.discover"})[0]);
    await waitFor(() => expect(catalogueApi.discover).toHaveBeenCalledWith("openai"));
    expect(catalogueApi.save).not.toHaveBeenCalled();
    await expectAccessible(container);
  });

  it("saves reviewed capabilities and converts displayed million-token prices correctly", async () => {
    const user = userEvent.setup(), changed = vi.fn();
    render(<ModelCataloguePanel onChanged={changed} />);
    await user.click(screen.getByRole("button", {name: "catalogue.manage"}));
    await user.click(await screen.findByRole("button", {name: "catalogue.edit Discovered model"}));
    const dialog = within(screen.getByRole("dialog"));
    await user.type(dialog.getByLabelText("catalogue.fields.context_window"), "1050000");
    await user.type(dialog.getByLabelText("catalogue.fields.max_output_tokens"), "128000");
    await user.type(dialog.getByLabelText("catalogue.fields.cost_per_1k_in"), "2");
    await user.type(dialog.getByLabelText("catalogue.fields.cost_per_1k_out"), "10");
    await user.type(dialog.getByLabelText("catalogue.fields.cost_per_1k_cache_read"), "0.2");
    await user.type(dialog.getByLabelText("catalogue.fields.cost_per_1k_cache_write"), "2.5");
    await user.click(dialog.getByLabelText("catalogue.fields.supports_tools"));
    await user.click(dialog.getByLabelText("catalogue.fields.use_responses_api"));
    await user.click(dialog.getByLabelText("catalogue.fields.supports_reasoning_effort"));
    await user.selectOptions(dialog.getByLabelText("catalogue.reasoningDefault"), "low");
    await user.selectOptions(dialog.getByLabelText("catalogue.status"), "active");
    await user.click(dialog.getByRole("button", {name: "catalogue.save"}));
    await waitFor(() => expect(catalogueApi.save).toHaveBeenCalledWith(expect.objectContaining({
      id: "future-chat", provider_model_id: "future-chat", status: "active", expected_revision: 1,
      context_window: 1050000, max_output_tokens: 128000, cost_per_1k_in: 0.002, cost_per_1k_out: 0.01,
      cost_per_1k_cache_read: 0.0002, cost_per_1k_cache_write: 0.0025,
      use_responses_api: true, supports_tools: true, default_reasoning_effort: "low",
    }), true));
    await waitFor(() => expect(changed).toHaveBeenCalledOnce());
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("keeps the review form intact after a conflict or rejected activation", async () => {
    vi.mocked(catalogueApi.save).mockRejectedValue(new Error("Model changed; reload before saving"));
    const user = userEvent.setup();
    render(<ModelCataloguePanel onChanged={vi.fn()} />);
    await user.click(screen.getByRole("button", {name: "catalogue.manage"}));
    await user.click(await screen.findByRole("button", {name: "catalogue.edit Discovered model"}));
    const dialog = within(screen.getByRole("dialog"));
    await user.clear(dialog.getByLabelText("catalogue.label"));
    await user.type(dialog.getByLabelText("catalogue.label"), "Staff review");
    await user.click(dialog.getByRole("button", {name: "catalogue.save"}));
    expect(await screen.findByRole("alert")).toHaveTextContent("Model changed");
    expect(dialog.getByLabelText("catalogue.label")).toHaveValue("Staff review");
  });

  it("persists daily discovery only through explicit staff controls", async () => {
    const user = userEvent.setup();
    render(<ModelCataloguePanel onChanged={vi.fn()} />);
    await user.click(screen.getByRole("button", {name: "catalogue.manage"}));
    await screen.findByText("Discovered model");
    await user.click(screen.getAllByRole("checkbox", {name: "catalogue.daily"})[0]);
    await waitFor(() => expect(catalogueApi.controls).toHaveBeenCalledWith(1, "base-chat", {openai: true}));
    expect(catalogueApi.discover).not.toHaveBeenCalled();
  });
});

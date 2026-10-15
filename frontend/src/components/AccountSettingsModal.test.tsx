import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import AccountSettingsModal from "./AccountSettingsModal";
import { api } from "@/lib/api";

vi.mock("@/lib/api", () => ({
  api: {
    exportMyData: vi.fn(),
    clearMyData: vi.fn(),
  },
}));

describe("AccountSettingsModal", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    URL.createObjectURL = vi.fn(() => "blob:mock-url");
    URL.revokeObjectURL = vi.fn();
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    vi.spyOn(window, "confirm").mockReturnValue(true);
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("clicking the close button calls onClose", async () => {
    const user = userEvent.setup();
    const onClose = vi.fn();
    render(<AccountSettingsModal onClose={onClose} onDataCleared={vi.fn()} />);

    await user.click(screen.getByRole("button", { name: "common:actions.close" }));

    expect(onClose).toHaveBeenCalled();
  });

  it("exporting data calls the API and triggers a download", async () => {
    const user = userEvent.setup();
    vi.mocked(api.exportMyData).mockResolvedValue({ some: "data" });
    render(<AccountSettingsModal onClose={vi.fn()} onDataCleared={vi.fn()} />);

    await user.click(screen.getByText("accountSettings.exportButton"));

    expect(api.exportMyData).toHaveBeenCalled();
    expect(URL.createObjectURL).toHaveBeenCalled();
    expect(HTMLAnchorElement.prototype.click).toHaveBeenCalled();
    expect(URL.revokeObjectURL).toHaveBeenCalledWith("blob:mock-url");
  });

  it("shows an error message when export fails", async () => {
    const user = userEvent.setup();
    vi.mocked(api.exportMyData).mockRejectedValue(new Error("export blew up"));
    render(<AccountSettingsModal onClose={vi.fn()} onDataCleared={vi.fn()} />);

    await user.click(screen.getByText("accountSettings.exportButton"));

    expect(await screen.findByText("export blew up")).toBeInTheDocument();
  });

  it("clicking clear data prompts for confirmation and reveals the password field only when confirmed", async () => {
    const user = userEvent.setup();
    vi.spyOn(window, "confirm").mockReturnValue(false);
    render(<AccountSettingsModal onClose={vi.fn()} onDataCleared={vi.fn()} />);

    await user.click(screen.getByText("accountSettings.clearDataButton"));

    expect(window.confirm).toHaveBeenCalledWith("accountSettings.clearDataConfirm");
    expect(document.querySelector('input[type="password"]')).not.toBeInTheDocument();
  });

  it("confirming delete with a password calls the API and reports success", async () => {
    const user = userEvent.setup();
    const onDataCleared = vi.fn();
    vi.mocked(api.clearMyData).mockResolvedValue(undefined);
    render(<AccountSettingsModal onClose={vi.fn()} onDataCleared={onDataCleared} />);

    await user.click(screen.getByText("accountSettings.clearDataButton"));
    await user.type(document.querySelector('input[type="password"]')!, "hunter2");
    await user.click(screen.getByText("accountSettings.confirmClearDataButton"));

    expect(api.clearMyData).toHaveBeenCalledWith("hunter2");
    expect(onDataCleared).toHaveBeenCalled();
    expect(await screen.findByText("accountSettings.clearDataSuccess")).toBeInTheDocument();
  });

  it("shows an error message when the delete confirmation fails", async () => {
    const user = userEvent.setup();
    vi.mocked(api.clearMyData).mockRejectedValue(new Error("wrong password"));
    render(<AccountSettingsModal onClose={vi.fn()} onDataCleared={vi.fn()} />);

    await user.click(screen.getByText("accountSettings.clearDataButton"));
    await user.type(document.querySelector('input[type="password"]')!, "bad-pass");
    await user.click(screen.getByText("accountSettings.confirmClearDataButton"));

    expect(await screen.findByText("wrong password")).toBeInTheDocument();
  });

  it("the confirm-delete button is disabled while the password field is empty", async () => {
    const user = userEvent.setup();
    render(<AccountSettingsModal onClose={vi.fn()} onDataCleared={vi.fn()} />);

    await user.click(screen.getByText("accountSettings.clearDataButton"));

    expect(screen.getByText("accountSettings.confirmClearDataButton")).toBeDisabled();
  });
});

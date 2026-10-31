import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import AdminUploadSettings from "./AdminUploadSettingsPage";
import type { Connector, UploadSettings } from "@/lib/api";

vi.mock("@/lib/api", () => ({
  api: {
    getUploadSettings: vi.fn(),
    listConnectors: vi.fn(),
    updateUploadSettings: vi.fn(),
  },
}));

import { api } from "@/lib/api";

function makeSettings(overrides: Partial<UploadSettings> = {}): UploadSettings {
  return {
    id: "settings-1",
    enabled: true,
    s3_connector_id: "conn-1",
    s3_bucket: "uploads-bucket",
    s3_base_prefix: "uploads/",
    retention_days: 30,
    max_file_size_mb: 50,
    encryption: "AES256",
    ...overrides,
  };
}

function makeConnector(overrides: Partial<Connector> = {}): Connector {
  return {
    id: "conn-1",
    slug: "s3-main",
    name: "S3 Main",
    connector_type: "s3",
    secret_id: "sec-1",
    secret_name: "AWS Key",
    config: null,
    created_at: "2026-01-01T00:00:00Z",
    ...overrides,
  };
}

describe("AdminUploadSettingsPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(api.getUploadSettings).mockResolvedValue(makeSettings());
    vi.mocked(api.listConnectors).mockResolvedValue([makeConnector()]);
  });

  it("shows a loading state before settings resolve", () => {
    vi.mocked(api.getUploadSettings).mockReturnValue(new Promise(() => {}));
    render(<AdminUploadSettings />);

    expect(screen.getByText("uploadSettings.loading")).toBeInTheDocument();
  });

  it("loads and displays the existing settings", async () => {
    render(<AdminUploadSettings />);

    expect(await screen.findByDisplayValue("uploads-bucket")).toBeInTheDocument();
    expect(screen.getByDisplayValue("uploads/")).toBeInTheDocument();
  });

  it("shows an unable-to-load message when loading fails", async () => {
    vi.mocked(api.getUploadSettings).mockRejectedValue(new Error("boom"));
    render(<AdminUploadSettings />);

    expect(await screen.findByText("uploadSettings.loadFailed")).toBeInTheDocument();
  });

  it("shows a warning when there are no S3 connectors configured", async () => {
    vi.mocked(api.listConnectors).mockResolvedValue([]);
    render(<AdminUploadSettings />);

    expect(await screen.findByText("uploadSettings.noS3Connectors")).toBeInTheDocument();
  });

  it("toggling enabled and submitting calls updateUploadSettings with the updated value", async () => {
    const user = userEvent.setup();
    vi.mocked(api.updateUploadSettings).mockResolvedValue(makeSettings({ enabled: false }));
    render(<AdminUploadSettings />);

    await screen.findByDisplayValue("uploads-bucket");
    await user.click(screen.getByText("uploadSettings.enableUploads").closest("label")!.querySelector("input")!);
    expect(screen.getByText("uploadSettings.disableWarning")).toBeInTheDocument();
    expect(api.updateUploadSettings).not.toHaveBeenCalled();
    await user.click(screen.getByText("uploadSettings.disableConfirm"));
    await user.click(screen.getByText("uploadSettings.saveSettings"));

    await waitFor(() =>
      expect(api.updateUploadSettings).toHaveBeenCalledWith(
        expect.objectContaining({ enabled: false, confirm_disable: true, s3_bucket: "uploads-bucket" })
      )
    );
  });

  it("cancelling disable keeps uploads enabled", async () => {
    const user = userEvent.setup();
    render(<AdminUploadSettings />);
    await screen.findByDisplayValue("uploads-bucket");
    await user.click(screen.getByText("uploadSettings.enableUploads").closest("label")!.querySelector("input")!);
    await user.click(screen.getByText("uploadSettings.cancel"));
    expect(screen.getByText("uploadSettings.enableUploads").closest("label")!.querySelector("input")).toBeChecked();
    expect(api.updateUploadSettings).not.toHaveBeenCalled();
  });

  it("changing the retention-days field updates the value sent on save", async () => {
    const user = userEvent.setup();
    vi.mocked(api.updateUploadSettings).mockResolvedValue(makeSettings({ retention_days: 90 }));
    render(<AdminUploadSettings />);

    await screen.findByDisplayValue("uploads-bucket");
    fireEvent.change(screen.getByDisplayValue("30"), { target: { value: "90" } });
    await user.click(screen.getByText("uploadSettings.saveSettings"));

    await waitFor(() =>
      expect(api.updateUploadSettings).toHaveBeenCalledWith(
        expect.objectContaining({ retention_days: 90 })
      )
    );
  });

  it("shows an error message when saving fails", async () => {
    const user = userEvent.setup();
    vi.mocked(api.updateUploadSettings).mockRejectedValue(new Error("Save rejected"));
    render(<AdminUploadSettings />);

    await screen.findByDisplayValue("uploads-bucket");
    await user.click(screen.getByText("uploadSettings.saveSettings"));

    expect(await screen.findByText("Save rejected")).toBeInTheDocument();
  });
});

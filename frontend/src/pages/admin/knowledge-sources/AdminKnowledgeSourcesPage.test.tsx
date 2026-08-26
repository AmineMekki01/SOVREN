import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import AdminKnowledgeSources from "./AdminKnowledgeSourcesPage";
import type {
  Connector,
  GDriveResource,
  KnowledgeSource,
  NotionResource,
  S3Bucket,
  SyncStatusOut,
} from "@/lib/api";

vi.mock("@/lib/api", () => ({
  api: {
    listKnowledgeSources: vi.fn(),
    listConnectors: vi.fn(),
    createKnowledgeSource: vi.fn(),
    deleteKnowledgeSource: vi.fn(),
    updateKnowledgeSource: vi.fn(),
    syncKnowledgeSource: vi.fn(),
    getSyncStatus: vi.fn(),
    listNotionDatabases: vi.fn(),
    listNotionPages: vi.fn(),
    listS3Buckets: vi.fn(),
    listGDriveRoot: vi.fn(),
    listGDriveChildren: vi.fn(),
  },
}));

import { api } from "@/lib/api";

function makeSource(overrides: Partial<KnowledgeSource> = {}): KnowledgeSource {
  return {
    id: "src-1",
    slug: "handbook",
    name: "Employee Handbook",
    source_type: "notion",
    config: { database_id: "db-12345678abc" },
    status: "ready",
    last_sync_at: "2026-01-01T00:00:00Z",
    chunk_count: 42,
    error_count: 0,
    connector_id: "conn-1",
    created_at: "2026-01-01T00:00:00Z",
    ...overrides,
  };
}

function makeConnector(overrides: Partial<Connector> = {}): Connector {
  return {
    id: "conn-1",
    slug: "notion-main",
    name: "Notion Main",
    connector_type: "notion",
    secret_id: "sec-1",
    secret_name: "Notion Token",
    config: null,
    created_at: "2026-01-01T00:00:00Z",
    ...overrides,
  };
}

function makeNotionResource(overrides: Partial<NotionResource> = {}): NotionResource {
  return { id: "db-abc123", name: "HR Policies", type: "database", url: null, ...overrides };
}

function makeS3Bucket(overrides: Partial<S3Bucket> = {}): S3Bucket {
  return { name: "uploads-bucket", created_at: "2026-01-01T00:00:00Z", ...overrides };
}

function makeGDriveResource(overrides: Partial<GDriveResource> = {}): GDriveResource {
  return { id: "folder-1", name: "Shared Docs", type: "folder", mime_type: null, url: null, ...overrides };
}

function makeSyncStatus(overrides: Partial<SyncStatusOut> = {}): SyncStatusOut {
  return {
    slug: "handbook",
    status: "ready",
    last_sync_at: "2026-01-01T00:00:00Z",
    chunk_count: 42,
    document_count: 2,
    documents: [
      {
        source_id: "doc-1",
        title: "Policy - Refunds",
        chunk_count: 10,
        source_modified_at: "2026-01-01T00:00:00Z",
        ingested_at: "2026-01-01T00:00:00Z",
        source_type: "notion",
        file_name: null,
        source_url: null,
      },
    ],
    ...overrides,
  };
}

describe("AdminKnowledgeSourcesPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(api.listKnowledgeSources).mockResolvedValue([]);
    vi.mocked(api.listConnectors).mockResolvedValue([]);
  });

  afterEach(() => {
    vi.restoreAllMocks();
    vi.useRealTimers();
  });

  it("loads and renders existing knowledge sources", async () => {
    vi.mocked(api.listKnowledgeSources).mockResolvedValue([makeSource()]);
    vi.mocked(api.listConnectors).mockResolvedValue([makeConnector()]);
    render(<AdminKnowledgeSources />);

    expect(await screen.findByText("Employee Handbook")).toBeInTheDocument();
    expect(screen.getByText("knowledgeSources.connectorLabel")).toBeInTheDocument();
  });

  it("shows the partial status and failed count when some items failed to sync", async () => {
    vi.mocked(api.listKnowledgeSources).mockResolvedValue([
      makeSource({ status: "partial", error_count: 3 }),
    ]);
    vi.mocked(api.listConnectors).mockResolvedValue([makeConnector()]);
    render(<AdminKnowledgeSources />);

    await screen.findByText("Employee Handbook");
    expect(screen.getByText("knowledgeSources.statusPartial", { selector: "span" })).toBeInTheDocument();
    expect(screen.getByText(/knowledgeSources\.failedCount/)).toBeInTheDocument();
  });

  it("does not show a failed count when nothing failed", async () => {
    vi.mocked(api.listKnowledgeSources).mockResolvedValue([makeSource({ status: "ready", error_count: 0 })]);
    vi.mocked(api.listConnectors).mockResolvedValue([makeConnector()]);
    render(<AdminKnowledgeSources />);

    await screen.findByText("Employee Handbook");
    expect(screen.queryByText(/knowledgeSources\.failedCount/)).not.toBeInTheDocument();
  });

  it("shows the empty state when there are no sources", async () => {
    render(<AdminKnowledgeSources />);

    expect(await screen.findByText("knowledgeSources.noSourcesConfigured")).toBeInTheDocument();
  });

  it("searching filters sources by name, slug, and connector name", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listKnowledgeSources).mockResolvedValue([
      makeSource({ id: "src-1", slug: "handbook", name: "Employee Handbook", connector_id: "conn-1" }),
      makeSource({ id: "src-2", slug: "finance-docs", name: "Finance Documents", connector_id: "conn-2", source_type: "s3" }),
    ]);
    vi.mocked(api.listConnectors).mockResolvedValue([
      makeConnector({ id: "conn-1", name: "Notion Main" }),
      makeConnector({ id: "conn-2", name: "S3 Uploads", connector_type: "s3" }),
    ]);
    render(<AdminKnowledgeSources />);

    await screen.findByText("Employee Handbook");
    expect(screen.getByText("Finance Documents")).toBeInTheDocument();

    await user.type(screen.getByPlaceholderText("knowledgeSources.searchPlaceholder"), "finance");

    expect(screen.queryByText("Employee Handbook")).not.toBeInTheDocument();
    expect(screen.getByText("Finance Documents")).toBeInTheDocument();
  });

  it("filtering by type and status narrows the list, showing the no-matches empty state when nothing fits", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listKnowledgeSources).mockResolvedValue([
      makeSource({ id: "src-1", slug: "handbook", name: "Employee Handbook", source_type: "notion", status: "ready" }),
      makeSource({ id: "src-2", slug: "finance-docs", name: "Finance Documents", source_type: "s3", status: "error" }),
    ]);
    render(<AdminKnowledgeSources />);

    await screen.findByText("Employee Handbook");

    await user.selectOptions(screen.getByDisplayValue("knowledgeSources.allTypes"), "s3");
    expect(screen.queryByText("Employee Handbook")).not.toBeInTheDocument();
    expect(screen.getByText("Finance Documents")).toBeInTheDocument();

    await user.selectOptions(screen.getByDisplayValue("knowledgeSources.allStatuses"), "ready");
    expect(screen.queryByText("Finance Documents")).not.toBeInTheDocument();
    expect(screen.getByText("knowledgeSources.noMatchingSources")).toBeInTheDocument();
  });

  it("shows an error banner instead of the empty state when the initial load fails", async () => {
    vi.mocked(api.listKnowledgeSources).mockRejectedValue(new Error("Network error"));
    render(<AdminKnowledgeSources />);

    expect(await screen.findByText("Network error")).toBeInTheDocument();
    expect(screen.queryByText("knowledgeSources.noSourcesConfigured")).not.toBeInTheDocument();
  });

  it("falls back to the loadFailed copy when the error has no message", async () => {
    vi.mocked(api.listKnowledgeSources).mockRejectedValue({});
    render(<AdminKnowledgeSources />);

    expect(await screen.findByText("knowledgeSources.loadFailed")).toBeInTheDocument();
  });

  it("clicking retry after a failed load re-fetches and clears the error", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listKnowledgeSources)
      .mockRejectedValueOnce(new Error("Network error"))
      .mockResolvedValueOnce([makeSource()]);
    render(<AdminKnowledgeSources />);

    await screen.findByText("Network error");
    await user.click(screen.getByText("knowledgeSources.retry"));

    expect(await screen.findByText("Employee Handbook")).toBeInTheDocument();
    expect(screen.queryByText("Network error")).not.toBeInTheDocument();
  });

  it("shows a loading spinner while sources are loading", () => {
    vi.mocked(api.listKnowledgeSources).mockReturnValue(new Promise(() => {}));
    render(<AdminKnowledgeSources />);

    expect(screen.getByText("knowledgeSources.loadingSources")).toBeInTheDocument();
  });

  it("filters the connector select to connectors matching the chosen source type", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listConnectors).mockResolvedValue([
      makeConnector({ id: "conn-notion", connector_type: "notion", name: "Notion Conn" }),
      makeConnector({ id: "conn-s3", connector_type: "s3", name: "S3 Conn" }),
    ]);
    render(<AdminKnowledgeSources />);

    await screen.findByText("knowledgeSources.noSourcesConfigured");
    await user.click(screen.getByText("knowledgeSources.addSource"));

    expect(screen.getByText("Notion Conn (notion-main)")).toBeInTheDocument();
    expect(screen.queryByText("S3 Conn (s3-main)")).not.toBeInTheDocument();
  });

  it("shows a prompt to select a connector before browsing", async () => {
    const user = userEvent.setup();
    render(<AdminKnowledgeSources />);

    await screen.findByText("knowledgeSources.noSourcesConfigured");
    await user.click(screen.getByText("knowledgeSources.addSource"));

    expect(screen.getByText("knowledgeSources.selectNotionPrompt")).toBeInTheDocument();
  });

  it("creating a source with the minimum required fields calls createKnowledgeSource", async () => {
    const user = userEvent.setup();
    vi.mocked(api.createKnowledgeSource).mockResolvedValue(makeSource());
    render(<AdminKnowledgeSources />);

    await screen.findByText("knowledgeSources.noSourcesConfigured");
    await user.click(screen.getByText("knowledgeSources.addSource"));
    await user.type(screen.getByPlaceholderText("knowledgeSources.slugPlaceholder"), "policies");
    await user.type(screen.getByPlaceholderText("knowledgeSources.namePlaceholder"), "Policies");
    await user.click(screen.getByText("knowledgeSources.createSource"));

    await waitFor(() =>
      expect(api.createKnowledgeSource).toHaveBeenCalledWith(
        expect.objectContaining({ slug: "policies", name: "Policies", source_type: "notion" })
      )
    );
  });

  it("shows an inline error and keeps the modal open when creating a source fails", async () => {
    const user = userEvent.setup();
    vi.mocked(api.createKnowledgeSource).mockRejectedValue(new Error("Slug already exists"));
    render(<AdminKnowledgeSources />);

    await screen.findByText("knowledgeSources.noSourcesConfigured");
    await user.click(screen.getByText("knowledgeSources.addSource"));
    await user.type(screen.getByPlaceholderText("knowledgeSources.slugPlaceholder"), "policies");
    await user.type(screen.getByPlaceholderText("knowledgeSources.namePlaceholder"), "Policies");
    await user.click(screen.getByText("knowledgeSources.createSource"));

    expect(await screen.findByText("knowledgeSources.createFailed")).toBeInTheDocument();
    expect(screen.getByText("knowledgeSources.createSource")).toBeInTheDocument();
    expect(screen.getByPlaceholderText("knowledgeSources.slugPlaceholder")).toHaveValue("policies");
  });

  it("browsing Notion databases lists results, and selecting one fills in the database id", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listConnectors).mockResolvedValue([makeConnector()]);
    vi.mocked(api.listNotionDatabases).mockResolvedValue([makeNotionResource()]);
    render(<AdminKnowledgeSources />);

    await screen.findByText("knowledgeSources.noSourcesConfigured");
    await user.click(screen.getByText("knowledgeSources.addSource"));
    await user.selectOptions(screen.getByText("knowledgeSources.selectConnector").closest("select")!, "conn-1");
    await user.click(screen.getByText("knowledgeSources.browseNotion"));

    expect(await screen.findByText(/HR Policies/)).toBeInTheDocument();

    await user.click(screen.getByText(/HR Policies/));

    expect(screen.getByText(/knowledgeSources.selected/)).toBeInTheDocument();
  });

  it("shows a warning when browsing Notion finds nothing", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listConnectors).mockResolvedValue([makeConnector()]);
    vi.mocked(api.listNotionDatabases).mockResolvedValue([]);
    render(<AdminKnowledgeSources />);

    await screen.findByText("knowledgeSources.noSourcesConfigured");
    await user.click(screen.getByText("knowledgeSources.addSource"));
    await user.selectOptions(screen.getByText("knowledgeSources.selectConnector").closest("select")!, "conn-1");
    await user.click(screen.getByText("knowledgeSources.browseNotion"));

    expect(await screen.findByText("knowledgeSources.noDatabasesFound")).toBeInTheDocument();
  });

  it("browsing S3 lists buckets, and selecting one from the dropdown sets the bucket in config", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listConnectors).mockResolvedValue([makeConnector({ id: "conn-s3", connector_type: "s3", slug: "s3-main" })]);
    vi.mocked(api.listS3Buckets).mockResolvedValue([makeS3Bucket()]);
    render(<AdminKnowledgeSources />);

    await screen.findByText("knowledgeSources.noSourcesConfigured");
    await user.click(screen.getByText("knowledgeSources.addSource"));
    await user.selectOptions(screen.getByDisplayValue("Notion"), "s3");
    await user.selectOptions(screen.getByText("knowledgeSources.selectConnector").closest("select")!, "conn-s3");
    await user.click(screen.getByText("knowledgeSources.listBuckets"));

    const bucketSelect = await screen.findByText("knowledgeSources.selectBucket");
    await user.selectOptions(bucketSelect.closest("select")!, "uploads-bucket");

    expect(screen.getAllByDisplayValue("uploads-bucket").length).toBeGreaterThan(0);
  });

  it("browsing Google Drive lists folders, navigating into one shows a breadcrumb, and 'use this folder' fills the config", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listConnectors).mockResolvedValue([makeConnector({ id: "conn-gdrive", connector_type: "gdrive", slug: "gdrive-main" })]);
    vi.mocked(api.listGDriveRoot).mockResolvedValue([makeGDriveResource()]);
    vi.mocked(api.listGDriveChildren).mockResolvedValue([]);
    render(<AdminKnowledgeSources />);

    await screen.findByText("knowledgeSources.noSourcesConfigured");
    await user.click(screen.getByText("knowledgeSources.addSource"));
    await user.selectOptions(screen.getByDisplayValue("Notion"), "gdrive");
    await user.selectOptions(screen.getByText("knowledgeSources.selectConnector").closest("select")!, "conn-gdrive");
    await user.click(screen.getByText("knowledgeSources.browseDrive"));

    await user.click(await screen.findByText(/Shared Docs/));

    expect(await screen.findByText("Shared Docs")).toBeInTheDocument();
    expect(api.listGDriveChildren).toHaveBeenCalledWith("gdrive-main", "folder-1");

    await user.click(screen.getByText("knowledgeSources.useThisFolder"));

    expect(screen.getByDisplayValue("folder-1")).toBeInTheDocument();
  });

  it("deleting a source shows a confirmation modal and calls deleteKnowledgeSource on confirm", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listKnowledgeSources).mockResolvedValue([makeSource()]);
    vi.mocked(api.deleteKnowledgeSource).mockResolvedValue(undefined);
    render(<AdminKnowledgeSources />);

    await user.click(await screen.findByTitle("knowledgeSources.delete"));

    expect(await screen.findByText("knowledgeSources.deleteSourceTitle")).toBeInTheDocument();
    const modal = screen.getByRole("dialog");
    await user.click(within(modal).getByRole("button", { name: "knowledgeSources.delete" }));

    await waitFor(() => expect(api.deleteKnowledgeSource).toHaveBeenCalledWith("handbook"));
    expect(screen.queryByText("knowledgeSources.deleteSourceTitle")).not.toBeInTheDocument();
  });

  it("clicking cancel in the delete modal closes it without deleting", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listKnowledgeSources).mockResolvedValue([makeSource()]);
    render(<AdminKnowledgeSources />);

    await user.click(await screen.findByTitle("knowledgeSources.delete"));
    await screen.findByText("knowledgeSources.deleteSourceTitle");
    await user.click(screen.getByRole("button", { name: "knowledgeSources.cancel" }));

    expect(screen.queryByText("knowledgeSources.deleteSourceTitle")).not.toBeInTheDocument();
    expect(api.deleteKnowledgeSource).not.toHaveBeenCalled();
  });

  it("renaming a source inline saves on Enter and calls updateKnowledgeSource", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listKnowledgeSources).mockResolvedValue([makeSource()]);
    vi.mocked(api.updateKnowledgeSource).mockResolvedValue(makeSource({ name: "HR Handbook" }));
    render(<AdminKnowledgeSources />);

    await user.click(await screen.findByTitle("knowledgeSources.rename"));
    const input = screen.getByDisplayValue("Employee Handbook");
    await user.clear(input);
    await user.type(input, "HR Handbook{Enter}");

    await waitFor(() =>
      expect(api.updateKnowledgeSource).toHaveBeenCalledWith("handbook", { name: "HR Handbook" })
    );
  });

  it("pressing Escape while renaming cancels without saving", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listKnowledgeSources).mockResolvedValue([makeSource()]);
    render(<AdminKnowledgeSources />);

    await user.click(await screen.findByTitle("knowledgeSources.rename"));
    await user.type(screen.getByDisplayValue("Employee Handbook"), "{Escape}");

    expect(api.updateKnowledgeSource).not.toHaveBeenCalled();
    expect(screen.queryByDisplayValue(/Employee Handbook/)).not.toBeInTheDocument();
  });

  it("opening sync details fetches and shows the sync status once, without refetching on reopen", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listKnowledgeSources).mockResolvedValue([makeSource()]);
    vi.mocked(api.getSyncStatus).mockResolvedValue(makeSyncStatus());
    render(<AdminKnowledgeSources />);

    await user.click(await screen.findByText("knowledgeSources.details"));

    expect(await screen.findByText("2")).toBeInTheDocument();
    expect(api.getSyncStatus).toHaveBeenCalledTimes(1);

    await user.keyboard("{Escape}");
    expect(screen.queryByText("2")).not.toBeInTheDocument();

    await user.click(screen.getByText("knowledgeSources.details"));
    expect(await screen.findByText("2")).toBeInTheDocument();
    expect(api.getSyncStatus).toHaveBeenCalledTimes(1);
  });

  it("triggering a sync calls syncKnowledgeSource and shows the syncing state", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const user = userEvent.setup({ delay: null });
    vi.mocked(api.listKnowledgeSources).mockResolvedValue([makeSource({ status: "ready" })]);
    vi.mocked(api.syncKnowledgeSource).mockResolvedValue({ task_id: "task-1", status: "queued" });
    render(<AdminKnowledgeSources />);

    await user.click(await screen.findByText("knowledgeSources.sync"));

    await waitFor(() => expect(api.syncKnowledgeSource).toHaveBeenCalledWith("handbook"));
    expect(screen.getByText("knowledgeSources.syncingLabel")).toBeInTheDocument();

    vi.useRealTimers();
  });

  it("stops spinning and re-enables the sync button after 2 minutes if the source is still syncing", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const user = userEvent.setup({ delay: null });
    vi.mocked(api.listKnowledgeSources).mockResolvedValue([makeSource({ status: "syncing" })]);
    vi.mocked(api.syncKnowledgeSource).mockResolvedValue({ task_id: "task-1", status: "queued" });
    render(<AdminKnowledgeSources />);

    await user.click(await screen.findByText("knowledgeSources.sync"));
    await waitFor(() => expect(api.syncKnowledgeSource).toHaveBeenCalledWith("handbook"));
    expect(screen.getByText("knowledgeSources.syncingLabel")).toBeInTheDocument();

    await act(() => vi.advanceTimersByTimeAsync(121_000));

    await waitFor(() => expect(screen.getByText("knowledgeSources.sync")).toBeInTheDocument());
    expect(screen.getByText("knowledgeSources.sync").closest("button")).not.toBeDisabled();
    expect(screen.getByText("knowledgeSources.syncStillRunning")).toBeInTheDocument();

    vi.useRealTimers();
  });
});

import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import PlatformIssueReportsPage from "./PlatformIssueReportsPage";
import { api } from "@/lib/api";
import type { PlatformIssueReportOut } from "@/lib/api";

vi.mock("@/lib/api", () => ({
  api: {
    listPlatformIssueReports: vi.fn(),
    updatePlatformIssueReportStatus: vi.fn(),
    updatePlatformIssueReportVisibility: vi.fn(),
  },
}));

function makeIssue(overrides: Partial<PlatformIssueReportOut> = {}): PlatformIssueReportOut {
  return {
    id: "issue-1",
    subject: "Chat is slow",
    description: "Messages take 10s to send.",
    status: "open",
    tenant_id: "tenant-1",
    tenant_name: "Acme Ltd",
    reported_by_email: "jane@acme.com",
    is_public: false,
    created_at: "2026-01-01T00:00:00Z",
    ...overrides,
  } as PlatformIssueReportOut;
}

describe("PlatformIssueReportsPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("shows the empty state when there are no issues", async () => {
    vi.mocked(api.listPlatformIssueReports).mockResolvedValue([]);
    render(<PlatformIssueReportsPage />);

    expect(await screen.findByText("issueReports.noIssuesYet")).toBeInTheDocument();
  });

  it("renders a row per issue with subject, tenant, and reporter", async () => {
    vi.mocked(api.listPlatformIssueReports).mockResolvedValue([makeIssue()]);
    render(<PlatformIssueReportsPage />);

    expect(await screen.findByText("Chat is slow")).toBeInTheDocument();
    expect(screen.getByText(/Acme Ltd/)).toBeInTheDocument();
    expect(screen.getByText(/jane@acme.com/)).toBeInTheDocument();
  });

  it("shows an error message when loading fails", async () => {
    vi.mocked(api.listPlatformIssueReports).mockRejectedValue(new Error("network down"));
    render(<PlatformIssueReportsPage />);

    expect(await screen.findByText("network down")).toBeInTheDocument();
  });

  it("marking an issue with a new status calls the API", async () => {
    const user = userEvent.setup();
    const issue = makeIssue();
    vi.mocked(api.listPlatformIssueReports).mockResolvedValue([issue]);
    vi.mocked(api.updatePlatformIssueReportStatus).mockResolvedValue({
      ...issue,
      status: "investigating",
    });
    render(<PlatformIssueReportsPage />);

    await screen.findByText("Chat is slow");
    const row = screen.getByText("Chat is slow").closest("article")!;
    await user.click(within(row).getByRole("button", { name: "issueReports.statusInvestigating" }));

    expect(api.updatePlatformIssueReportStatus).toHaveBeenCalledWith("issue-1", "investigating");
  });

  it("toggling visibility publishes the issue as a known issue", async () => {
    const user = userEvent.setup();
    const issue = makeIssue({ is_public: false });
    vi.mocked(api.listPlatformIssueReports).mockResolvedValue([issue]);
    vi.mocked(api.updatePlatformIssueReportVisibility).mockResolvedValue({
      ...issue,
      is_public: true,
    });
    render(<PlatformIssueReportsPage />);

    await screen.findByText("Chat is slow");
    await user.click(screen.getByRole("button", { name: /issueReports.publishAsKnownIssue/ }));

    expect(api.updatePlatformIssueReportVisibility).toHaveBeenCalledWith("issue-1", true);
    expect(await screen.findByText("issueReports.knownIssue")).toBeInTheDocument();
  });
});

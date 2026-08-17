import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import AdminSupport from "./AdminSupportPage";
import type { IssueReportOut, PublicIssueReportOut } from "@/lib/api";

vi.mock("@/lib/api", () => ({
  api: {
    listIssueReports: vi.fn(),
    createIssueReport: vi.fn(),
    listKnownIssues: vi.fn(),
    listConversations: vi.fn(),
  },
}));

import { api } from "@/lib/api";

function makeIssue(overrides: Partial<IssueReportOut> = {}): IssueReportOut {
  return {
    id: "issue-1",
    subject: "Export button is broken",
    description: "Clicking export does nothing",
    status: "open",
    reported_by_email: "jane@example.com",
    is_public: false,
    conversation_id: null,
    created_at: "2026-01-01T00:00:00Z",
    updated_at: "2026-01-01T00:00:00Z",
    ...overrides,
  };
}

function makeKnownIssue(overrides: Partial<PublicIssueReportOut> = {}): PublicIssueReportOut {
  return {
    id: "known-1",
    subject: "Slow search results",
    description: "Search takes over 10s during peak hours",
    status: "investigating",
    created_at: "2026-01-01T00:00:00Z",
    updated_at: "2026-01-01T00:00:00Z",
    ...overrides,
  };
}

describe("AdminSupportPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(api.listIssueReports).mockResolvedValue([makeIssue()]);
    vi.mocked(api.listKnownIssues).mockResolvedValue([makeKnownIssue()]);
    vi.mocked(api.listConversations).mockResolvedValue([]);
  });

  it("loads and renders known issues and the user's own reports", async () => {
    render(<AdminSupport />);

    expect(await screen.findByText("Slow search results")).toBeInTheDocument();
    expect(await screen.findByText("Export button is broken")).toBeInTheDocument();
  });

  it("shows the known-issues empty state", async () => {
    vi.mocked(api.listKnownIssues).mockResolvedValue([]);
    render(<AdminSupport />);

    expect(await screen.findByText("support.noKnownIssues")).toBeInTheDocument();
  });

  it("shows the your-reports empty state", async () => {
    vi.mocked(api.listIssueReports).mockResolvedValue([]);
    render(<AdminSupport />);

    expect(await screen.findByText("support.noReportsYet")).toBeInTheDocument();
  });

  it("shows the known-issue badge on a report marked public", async () => {
    vi.mocked(api.listIssueReports).mockResolvedValue([makeIssue({ is_public: true })]);
    render(<AdminSupport />);

    expect(await screen.findByText("support.knownIssueBadge")).toBeInTheDocument();
  });

  it("clicking a status filter in the known-issues section re-fetches known issues with that status", async () => {
    const user = userEvent.setup();
    render(<AdminSupport />);

    await screen.findByText("Slow search results");
    const openChips = screen.getAllByText("support.statusOpen");
    await user.click(openChips[0]);

    await waitFor(() => expect(api.listKnownIssues).toHaveBeenLastCalledWith("open"));
  });

  it("clicking a status filter in the your-reports section re-fetches issue reports with that status", async () => {
    const user = userEvent.setup();
    render(<AdminSupport />);

    await screen.findByText("Export button is broken");
    const openChips = screen.getAllByText("support.statusOpen");
    await user.click(openChips[1]);

    await waitFor(() => expect(api.listIssueReports).toHaveBeenLastCalledWith("open"));
  });

  it("the submit button is disabled until both subject and description are filled, and submitting calls createIssueReport", async () => {
    const user = userEvent.setup();
    vi.mocked(api.createIssueReport).mockResolvedValue(
      makeIssue({ id: "issue-2", subject: "New bug", status: "open" })
    );
    render(<AdminSupport />);

    await screen.findByText("Export button is broken");
    expect(screen.getByText("support.submit").closest("button")).toBeDisabled();

    await user.type(screen.getByPlaceholderText("support.subjectPlaceholder"), "New bug");
    await user.type(screen.getByPlaceholderText("support.descriptionPlaceholder"), "It happens every time");
    await user.click(screen.getByText("support.submit"));

    await waitFor(() =>
      expect(api.createIssueReport).toHaveBeenCalledWith({
        subject: "New bug",
        description: "It happens every time",
        conversation_id: null,
      })
    );
    expect(await screen.findByText("New bug")).toBeInTheDocument();
  });

  it("does not show the conversation picker when the user has no conversations", async () => {
    render(<AdminSupport />);

    await screen.findByText("Export button is broken");
    expect(screen.queryByText("support.relatedConversationNone")).not.toBeInTheDocument();
  });

  it("shows the conversation picker and submits the selected conversation_id", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listConversations).mockResolvedValue([
      { id: "conv-1", title: "Debugging export", folder_id: null, entry_agent: null, created_at: "", updated_at: "" },
    ]);
    vi.mocked(api.createIssueReport).mockResolvedValue(makeIssue({ id: "issue-2", subject: "New bug" }));
    render(<AdminSupport />);

    await screen.findByText("Export button is broken");
    await user.type(screen.getByPlaceholderText("support.subjectPlaceholder"), "New bug");
    await user.type(screen.getByPlaceholderText("support.descriptionPlaceholder"), "Details");
    await user.selectOptions(screen.getByText("support.relatedConversationNone").closest("select")!, "conv-1");
    await user.click(screen.getByText("support.submit"));

    await waitFor(() =>
      expect(api.createIssueReport).toHaveBeenCalledWith({
        subject: "New bug",
        description: "Details",
        conversation_id: "conv-1",
      })
    );
  });

  it("shows an error message when submitting an issue fails", async () => {
    const user = userEvent.setup();
    vi.mocked(api.createIssueReport).mockRejectedValue(new Error("Submission failed"));
    render(<AdminSupport />);

    await screen.findByText("Export button is broken");
    await user.type(screen.getByPlaceholderText("support.subjectPlaceholder"), "New bug");
    await user.type(screen.getByPlaceholderText("support.descriptionPlaceholder"), "Details");
    await user.click(screen.getByText("support.submit"));

    expect(await screen.findByText("Submission failed")).toBeInTheDocument();
  });

  it("shows an error message when loading issue reports fails", async () => {
    vi.mocked(api.listIssueReports).mockRejectedValue(new Error("Reports unavailable"));
    render(<AdminSupport />);

    expect(await screen.findByText("Reports unavailable")).toBeInTheDocument();
  });
});

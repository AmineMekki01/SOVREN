import { describe, expect, it, vi, beforeEach, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import ErrorBoundary from "./ErrorBoundary";
import { api } from "@/lib/api";

vi.mock("@/lib/api", () => ({
  api: {
    createIssueReport: vi.fn(),
  },
}));

const mockAuthState: { user: { email: string } | null } = { user: null };
vi.mock("@/stores/auth", () => ({
  useAuth: () => mockAuthState,
}));

function Bomb(): React.ReactNode {
  throw new Error("boom");
}

const mockCreateIssueReport = vi.mocked(api.createIssueReport);

describe("ErrorBoundary", () => {
  beforeEach(() => {
    mockAuthState.user = null;
    vi.spyOn(console, "error").mockImplementation(() => {});
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders children normally when nothing throws", () => {
    render(
      <ErrorBoundary>
        <p>all good</p>
      </ErrorBoundary>
    );
    expect(screen.getByText("all good")).toBeInTheDocument();
  });

  it("renders the fallback instead of crashing the whole tree when a child throws", () => {
    render(
      <ErrorBoundary>
        <Bomb />
      </ErrorBoundary>
    );
    expect(screen.getByText("boom")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "errorBoundary.reload" })).toBeInTheDocument();
  });

  it("does not show the Report button when the user is not authenticated", () => {
    render(
      <ErrorBoundary>
        <Bomb />
      </ErrorBoundary>
    );
    expect(screen.queryByRole("button", { name: "errorBoundary.reportIssue" })).not.toBeInTheDocument();
  });

  it("shows and wires the Report button when the user is authenticated", async () => {
    mockAuthState.user = { email: "admin@example.com" };
    mockCreateIssueReport.mockResolvedValueOnce({
      id: "r1", subject: "Unexpected error", description: "boom", status: "open",
      reported_by_email: "admin@example.com", is_public: false, conversation_id: null,
      created_at: "2026-01-01T00:00:00Z", updated_at: "2026-01-01T00:00:00Z",
    });
    render(
      <ErrorBoundary>
        <Bomb />
      </ErrorBoundary>
    );

    const reportButton = screen.getByRole("button", { name: "errorBoundary.reportIssue" });
    fireEvent.click(reportButton);

    await waitFor(() => expect(screen.getByRole("button", { name: "errorBoundary.reported" })).toBeInTheDocument());
    expect(mockCreateIssueReport).toHaveBeenCalledWith(
      expect.objectContaining({ subject: "Unexpected error" })
    );
  });

  it("resets the fallback when resetKey changes", () => {
    const { rerender } = render(
      <ErrorBoundary resetKey="/admin/agents">
        <Bomb />
      </ErrorBoundary>
    );
    expect(screen.getByText("boom")).toBeInTheDocument();

    rerender(
      <ErrorBoundary resetKey="/admin/users">
        <p>recovered</p>
      </ErrorBoundary>
    );
    expect(screen.getByText("recovered")).toBeInTheDocument();
  });
});

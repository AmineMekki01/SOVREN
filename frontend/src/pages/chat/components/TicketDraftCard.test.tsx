import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import TicketDraftCard from "./TicketDraftCard";
import { api } from "@/lib/api";
import type { JiraTicketDraft } from "@/lib/api";

vi.mock("@/lib/api", () => ({
  api: {
    createJiraTicket: vi.fn(),
  },
}));

function makeDraft(overrides: Partial<JiraTicketDraft> = {}): JiraTicketDraft {
  return {
    summary: "Fix the login bug",
    description: "Users can't log in with SSO.",
    project_key: "ENG",
    issue_type: "Bug",
    ...overrides,
  };
}

describe("TicketDraftCard", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("pre-fills the form fields from the draft", () => {
    render(<TicketDraftCard conversationId="conv-1" draft={makeDraft()} />);

    expect(screen.getByDisplayValue("Fix the login bug")).toBeInTheDocument();
    expect(screen.getByDisplayValue("Users can't log in with SSO.")).toBeInTheDocument();
    expect(screen.getByDisplayValue("ENG")).toBeInTheDocument();
  });

  it("creating the ticket calls the API with the edited fields and shows the created state", async () => {
    const user = userEvent.setup();
    const onCreated = vi.fn();
    vi.mocked(api.createJiraTicket).mockResolvedValue({
      id: "ticket-1",
      key: "ENG-42",
      url: "https://jira.example.com/ENG-42",
      summary: "Fix the login bug",
    });
    render(<TicketDraftCard conversationId="conv-1" draft={makeDraft()} onCreated={onCreated} />);

    const summaryInput = screen.getByDisplayValue("Fix the login bug");
    await user.clear(summaryInput);
    await user.type(summaryInput, "Fix the SSO login bug");
    await user.click(screen.getByRole("button", { name: "chat.jira.createTicketButton" }));

    expect(api.createJiraTicket).toHaveBeenCalledWith("conv-1", {
      summary: "Fix the SSO login bug",
      description: "Users can't log in with SSO.",
      project_key: "ENG",
      issue_type: "Bug",
    });
    expect(await screen.findByText("chat.jira.ticketCreated")).toBeInTheDocument();
    expect(screen.getByText(/ENG-42/)).toBeInTheDocument();
    expect(onCreated).toHaveBeenCalledWith(
      expect.objectContaining({ key: "ENG-42" })
    );
  });

  it("shows an error message when creation fails", async () => {
    const user = userEvent.setup();
    vi.mocked(api.createJiraTicket).mockRejectedValue(new Error("Jira unreachable"));
    render(<TicketDraftCard conversationId="conv-1" draft={makeDraft()} />);

    await user.click(screen.getByRole("button", { name: "chat.jira.createTicketButton" }));

    expect(await screen.findByText("Jira unreachable")).toBeInTheDocument();
  });

  it("clicking cancel calls onDecline", async () => {
    const user = userEvent.setup();
    const onDecline = vi.fn();
    render(<TicketDraftCard conversationId="conv-1" draft={makeDraft()} onDecline={onDecline} />);

    await user.click(screen.getByRole("button", { name: "chat.jira.cancel" }));

    expect(onDecline).toHaveBeenCalled();
  });
});

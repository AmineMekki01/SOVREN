import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import JiraTicketButton from "./JiraTicketButton";
import { api } from "@/lib/api";

vi.mock("@/lib/api", () => ({
  api: {
    generateJiraDraft: vi.fn(),
  },
}));

describe("JiraTicketButton", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("generating a draft calls the API and renders the draft card", async () => {
    const user = userEvent.setup();
    vi.mocked(api.generateJiraDraft).mockResolvedValue({
      summary: "Fix bug",
      description: "Details",
      project_key: null,
      issue_type: "Bug",
    });
    render(<JiraTicketButton conversationId="conv-1" />);

    await user.click(screen.getByRole("button", { name: "chat.jira.createTicket" }));

    expect(api.generateJiraDraft).toHaveBeenCalledWith("conv-1");
    expect(await screen.findByDisplayValue("Fix bug")).toBeInTheDocument();
  });

  it("shows an error message when draft generation fails", async () => {
    const user = userEvent.setup();
    vi.mocked(api.generateJiraDraft).mockRejectedValue(new Error("generation failed"));
    render(<JiraTicketButton conversationId="conv-1" />);

    await user.click(screen.getByRole("button", { name: "chat.jira.createTicket" }));

    expect(await screen.findByText("generation failed")).toBeInTheDocument();
  });

  it("declining the draft returns to the initial button", async () => {
    const user = userEvent.setup();
    vi.mocked(api.generateJiraDraft).mockResolvedValue({
      summary: "Fix bug",
      description: "Details",
      project_key: null,
      issue_type: "Bug",
    });
    render(<JiraTicketButton conversationId="conv-1" />);

    await user.click(screen.getByRole("button", { name: "chat.jira.createTicket" }));
    await screen.findByDisplayValue("Fix bug");
    await user.click(screen.getByRole("button", { name: "chat.jira.cancel" }));

    expect(screen.getByRole("button", { name: "chat.jira.createTicket" })).toBeInTheDocument();
  });
});

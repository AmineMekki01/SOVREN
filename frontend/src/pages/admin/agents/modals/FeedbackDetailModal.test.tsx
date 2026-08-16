import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import FeedbackDetailModal from "./FeedbackDetailModal";
import type { MessageFeedback } from "@/lib/api";

function makeFeedback(overrides: Partial<MessageFeedback> = {}): MessageFeedback {
  return {
    id: "f1",
    message_id: "m1",
    conversation_id: "c1",
    user_id: "12345678-user-id",
    agent_id: "hr",
    thumbs_up: true,
    comment: null,
    screenshot_attachment_id: null,
    conversation_snapshot: null,
    tool_calls_log: null,
    retrieved_sources: null,
    conversation_actions: null,
    created_at: "2026-01-01T00:00:00Z",
    ...overrides,
  };
}

describe("FeedbackDetailModal", () => {
  it("renders the thumbs-up header and a truncated user id", () => {
    render(<FeedbackDetailModal feedback={makeFeedback({ thumbs_up: true })} onClose={vi.fn()} />);

    expect(screen.getByText(/feedbackDetailModal.thumbsUp/)).toBeInTheDocument();
    expect(screen.getByText(/12345678/)).toBeInTheDocument();
  });

  it("renders the thumbs-down header when thumbs_up is false", () => {
    render(<FeedbackDetailModal feedback={makeFeedback({ thumbs_up: false })} onClose={vi.fn()} />);

    expect(screen.getByText(/feedbackDetailModal.thumbsDown/)).toBeInTheDocument();
  });

  it("shows the user comment when present", () => {
    render(
      <FeedbackDetailModal feedback={makeFeedback({ comment: "This was unhelpful" })} onClose={vi.fn()} />
    );

    expect(screen.getByText("This was unhelpful")).toBeInTheDocument();
  });

  it("does not render the comment section when there is no comment", () => {
    render(<FeedbackDetailModal feedback={makeFeedback({ comment: null })} onClose={vi.fn()} />);

    expect(screen.queryByText("feedbackDetailModal.userComment")).not.toBeInTheDocument();
  });

  it("renders conversation actions with the ticket link", () => {
    render(
      <FeedbackDetailModal
        feedback={makeFeedback({
          conversation_actions: [
            {
              type: "jira_ticket_created",
              ticket_key: "ENG-42",
              ticket_url: "https://jira.example.com/ENG-42",
              message_id: "m1",
              created_at: "2026-01-01T00:00:00Z",
            },
          ],
        })}
        onClose={vi.fn()}
      />
    );

    expect(screen.getByText("ENG-42")).toHaveAttribute("href", "https://jira.example.com/ENG-42");
  });

  it("renders the conversation snapshot messages", () => {
    render(
      <FeedbackDetailModal
        feedback={makeFeedback({
          conversation_snapshot: [
            { id: "s1", role: "user", content: "What's the PTO policy?", created_at: "2026-01-01T00:00:00Z" },
            { id: "s2", role: "assistant", content: "You get 25 days.", agent_id: "hr", created_at: "2026-01-01T00:00:00Z" },
          ],
        })}
        onClose={vi.fn()}
      />
    );

    expect(screen.getByText("What's the PTO policy?")).toBeInTheDocument();
    expect(screen.getByText("You get 25 days.")).toBeInTheDocument();
  });

  it("renders tool calls and expands a long result on click", async () => {
    const user = userEvent.setup();
    const longResult = "x".repeat(250);
    render(
      <FeedbackDetailModal
        feedback={makeFeedback({
          tool_calls_log: [{ tool: "retrieve", args: { query: "PTO" }, result: longResult }],
        })}
        onClose={vi.fn()}
      />
    );

    expect(screen.getByText("retrieve")).toBeInTheDocument();
    expect(screen.getByText("feedbackDetailModal.more")).toBeInTheDocument();

    await user.click(screen.getByText(/feedbackDetailModal.more/));

    expect(screen.getByText("feedbackDetailModal.less")).toBeInTheDocument();
  });

  it("renders retrieved sources and expands details on click", async () => {
    const user = userEvent.setup();
    render(
      <FeedbackDetailModal
        feedback={makeFeedback({
          retrieved_sources: [{ rank: 1, title: "HR Handbook", id: "src-1", url: "https://example.com/handbook" }],
        })}
        onClose={vi.fn()}
      />
    );

    expect(screen.getByText("HR Handbook")).toBeInTheDocument();
    expect(screen.queryByText("feedbackDetailModal.openSource")).not.toBeInTheDocument();

    await user.click(screen.getByText("HR Handbook"));

    expect(screen.getByText("feedbackDetailModal.openSource")).toBeInTheDocument();
  });

  it("clicking close calls onClose", async () => {
    const user = userEvent.setup();
    const onClose = vi.fn();
    render(<FeedbackDetailModal feedback={makeFeedback()} onClose={onClose} />);

    await user.click(screen.getByRole("button"));

    expect(onClose).toHaveBeenCalled();
  });

  it("the close button has an accessible label", () => {
    render(<FeedbackDetailModal feedback={makeFeedback()} onClose={vi.fn()} />);

    expect(screen.getByRole("button", { name: "Close" })).toBeInTheDocument();
  });

  it("closes on Escape", () => {
    const onClose = vi.fn();
    render(<FeedbackDetailModal feedback={makeFeedback()} onClose={onClose} />);

    fireEvent.keyDown(window, { key: "Escape" });

    expect(onClose).toHaveBeenCalledTimes(1);
  });
});

import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import FeedbackTab from "./FeedbackTab";
import type { MessageFeedback } from "@/lib/api";

function makeFeedback(overrides: Partial<MessageFeedback> = {}): MessageFeedback {
  return {
    id: "f1",
    message_id: "m1",
    conversation_id: "c1",
    user_id: "12345678-user-id",
    agent_id: "hr",
    thumbs_up: true,
    comment: "Great answer",
    screenshot_attachment_id: null,
    conversation_snapshot: null,
    tool_calls_log: null,
    retrieved_sources: null,
    conversation_actions: null,
    created_at: "2026-01-01T00:00:00Z",
    ...overrides,
  };
}

describe("FeedbackTab", () => {
  it("renders the summary grid when feedbackSummary is provided", () => {
    render(
      <FeedbackTab
        feedbackSummary={{ total: 10, thumbs_up: 7, thumbs_down: 3, up_rate_pct: 70 }}
        feedbackList={[]}
        feedbackLoading={false}
        onSelectFeedback={vi.fn()}
      />
    );

    expect(screen.getByText("10")).toBeInTheDocument();
    expect(screen.getByText("7")).toBeInTheDocument();
    expect(screen.getByText("3")).toBeInTheDocument();
    expect(screen.getByText("70%")).toBeInTheDocument();
  });

  it("renders a loading spinner and no table or empty state while feedbackLoading is true", () => {
    render(
      <FeedbackTab feedbackSummary={null} feedbackList={[]} feedbackLoading={true} onSelectFeedback={vi.fn()} />
    );

    expect(screen.queryByText("feedbackTab.noFeedback")).not.toBeInTheDocument();
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
  });

  it("renders the empty state when the list is empty and not loading", () => {
    render(
      <FeedbackTab feedbackSummary={null} feedbackList={[]} feedbackLoading={false} onSelectFeedback={vi.fn()} />
    );
    expect(screen.getByText("feedbackTab.noFeedback")).toBeInTheDocument();
  });

  it("clicking a feedback row calls onSelectFeedback with that row's data", async () => {
    const user = userEvent.setup();
    const onSelectFeedback = vi.fn();
    const feedback = makeFeedback();
    render(
      <FeedbackTab
        feedbackSummary={null}
        feedbackList={[feedback]}
        feedbackLoading={false}
        onSelectFeedback={onSelectFeedback}
      />
    );

    const row = screen.getByText("Great answer").closest("tr")!;
    await user.click(row);

    expect(onSelectFeedback).toHaveBeenCalledWith(feedback);
  });
});

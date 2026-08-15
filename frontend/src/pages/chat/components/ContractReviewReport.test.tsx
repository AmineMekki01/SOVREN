import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import ContractReviewReport from "./ContractReviewReport";
import type { ContractReview } from "@/pages/chat/api";

const review: ContractReview = {
  critical_count: 1,
  moderate_count: 1,
  compliant_count: 1,
  findings: [
    {
      clause_id: "4.2",
      clause_title: "Limitation of Liability",
      contract_text_excerpt: "Liability capped at fees paid.",
      verdict: "critical",
      issue_explanation: "Cap set too low per company guidelines.",
      citations: [{ source: "guidelines", locator: "Guidelines §3.1" }],
      suggested_text: "Liability shall not exceed 2x annual contract value.",
    },
    {
      clause_id: "7.1",
      clause_title: "Termination for Convenience",
      contract_text_excerpt: "No notice period specified.",
      verdict: "moderate",
      issue_explanation: "Missing a 30-day notice requirement.",
      citations: [{ source: "guidelines", locator: "Guidelines §5.4" }],
      suggested_text: null,
    },
    {
      clause_id: "9.0",
      clause_title: "Governing Law",
      contract_text_excerpt: "Governed by the laws of France.",
      verdict: "compliant",
      issue_explanation: "Matches the gold-standard template exactly.",
      citations: [],
      suggested_text: null,
    },
  ],
};

describe("ContractReviewReport", () => {
  it("shows the summary counts", () => {
    render(<ContractReviewReport review={review} />);
    expect(screen.getByText("chat.contractReview.criticalCount")).toBeInTheDocument();
    expect(screen.getByText("chat.contractReview.moderateCount")).toBeInTheDocument();
    expect(screen.getByText("chat.contractReview.compliantCount")).toBeInTheDocument();
  });

  it("renders a verdict badge and title for every clause", () => {
    render(<ContractReviewReport review={review} />);
    expect(screen.getByText("Limitation of Liability")).toBeInTheDocument();
    expect(screen.getByText("Termination for Convenience")).toBeInTheDocument();
    expect(screen.getByText("Governing Law")).toBeInTheDocument();
    expect(screen.getByText("chat.contractReview.verdict.critical")).toBeInTheDocument();
    expect(screen.getByText("chat.contractReview.verdict.moderate")).toBeInTheDocument();
    expect(screen.getByText("chat.contractReview.verdict.compliant")).toBeInTheDocument();
  });

  it("displays citations as pills", () => {
    render(<ContractReviewReport review={review} />);
    expect(screen.getByText("Guidelines §3.1")).toBeInTheDocument();
    expect(screen.getByText("Guidelines §5.4")).toBeInTheDocument();
  });

  it("only shows a suggested-replacement box when suggested_text is present", () => {
    render(<ContractReviewReport review={review} />);
    expect(screen.getByText("Liability shall not exceed 2x annual contract value.")).toBeInTheDocument();
    expect(screen.getAllByText("chat.contractReview.suggestedText")).toHaveLength(1);
  });
});

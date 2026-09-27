import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { ContextModal, LaunchRunModal, RunDetailModal } from "./EvalModals";
import type { AgentEvalRunDetail, AgentEvalTestSetDetail } from "@/lib/api";

const mockNavigate = vi.hoisted(() => vi.fn());

vi.mock("react-router-dom", async (importOriginal) => {
  const actual = await importOriginal<typeof import("react-router-dom")>();
  return { ...actual, useNavigate: () => mockNavigate };
});

function makeTestSet(overrides: Partial<AgentEvalTestSetDetail> = {}): AgentEvalTestSetDetail {
  return {
    id: "set-1",
    agent_id: "hr",
    name: "Basics",
    description: null,
    created_at: "2026-01-01T00:00:00Z",
    created_by: "admin@example.com",
    tests: [],
    ...overrides,
  };
}

function makeRunDetail(overrides: Partial<AgentEvalRunDetail> = {}): AgentEvalRunDetail {
  return {
    id: "run-1",
    agent_id: "hr",
    name: "Nightly",
    status: "completed",
    thresholds: { score: 0.8 },
    config_source: "published",
    started_at: "2026-01-01T00:00:00Z",
    completed_at: "2026-01-01T00:05:00Z",
    created_at: "2026-01-01T00:00:00Z",
    created_by: "admin@example.com",
    pass_count: 1,
    fail_count: 0,
    total_tests: 1,
    results: [],
    ...overrides,
  };
}

describe("LaunchRunModal", () => {
  it("typing the run name calls setLaunchRunForm", async () => {
    const user = userEvent.setup();
    const setLaunchRunForm = vi.fn();
    render(
      <LaunchRunModal
        launchRunForm={{ name: "", thresholds: { score: 0.5 }, selectedTestSetIds: new Set() }}
        setLaunchRunForm={setLaunchRunForm}
        evalTestSets={[]}
        onClose={vi.fn()}
        onLaunch={vi.fn()}
      />
    );

    await user.type(screen.getByRole("textbox"), "N");

    expect(setLaunchRunForm).toHaveBeenCalled();
  });

  it("the launch button is disabled without a name or a selected test set", () => {
    render(
      <LaunchRunModal
        launchRunForm={{ name: "", thresholds: {}, selectedTestSetIds: new Set() }}
        setLaunchRunForm={vi.fn()}
        evalTestSets={[]}
        onClose={vi.fn()}
        onLaunch={vi.fn()}
      />
    );

    expect(screen.getByText("evalModals.launch").closest("button")).toBeDisabled();
  });

  it("the launch button is enabled with a name and a selected test set", () => {
    render(
      <LaunchRunModal
        launchRunForm={{ name: "Nightly", thresholds: {}, selectedTestSetIds: new Set(["set-1"]) }}
        setLaunchRunForm={vi.fn()}
        evalTestSets={[makeTestSet()]}
        onClose={vi.fn()}
        onLaunch={vi.fn()}
      />
    );

    expect(screen.getByText("evalModals.launch").closest("button")).toBeEnabled();
  });

  it("checking a test set calls setLaunchRunForm to add it", async () => {
    const user = userEvent.setup();
    const setLaunchRunForm = vi.fn();
    render(
      <LaunchRunModal
        launchRunForm={{ name: "Nightly", thresholds: {}, selectedTestSetIds: new Set() }}
        setLaunchRunForm={setLaunchRunForm}
        evalTestSets={[makeTestSet()]}
        onClose={vi.fn()}
        onLaunch={vi.fn()}
      />
    );

    await user.click(screen.getByRole("checkbox"));

    expect(setLaunchRunForm).toHaveBeenCalled();
  });

  it("clicking launch calls onLaunch", async () => {
    const user = userEvent.setup();
    const onLaunch = vi.fn();
    render(
      <LaunchRunModal
        launchRunForm={{ name: "Nightly", thresholds: {}, selectedTestSetIds: new Set(["set-1"]) }}
        setLaunchRunForm={vi.fn()}
        evalTestSets={[makeTestSet()]}
        onClose={vi.fn()}
        onLaunch={onLaunch}
      />
    );

    await user.click(screen.getByText("evalModals.launch"));

    expect(onLaunch).toHaveBeenCalled();
  });

  it("the close button has an accessible label", () => {
    render(
      <LaunchRunModal
        launchRunForm={{ name: "", thresholds: {}, selectedTestSetIds: new Set() }}
        setLaunchRunForm={vi.fn()}
        evalTestSets={[]}
        onClose={vi.fn()}
        onLaunch={vi.fn()}
      />
    );

    expect(screen.getByRole("button", { name: "Close" })).toBeInTheDocument();
  });

  it("closes on Escape", () => {
    const onClose = vi.fn();
    render(
      <LaunchRunModal
        launchRunForm={{ name: "", thresholds: {}, selectedTestSetIds: new Set() }}
        setLaunchRunForm={vi.fn()}
        evalTestSets={[]}
        onClose={onClose}
        onLaunch={vi.fn()}
      />
    );

    fireEvent.keyDown(window, { key: "Escape" });

    expect(onClose).toHaveBeenCalledTimes(1);
  });
});

describe("RunDetailModal", () => {
  it("uses a wide viewport-sized dialog instead of the default narrow modal", () => {
    render(
      <MemoryRouter>
        <RunDetailModal run={makeRunDetail()} agentSlug="hr" onClose={vi.fn()} onContextClick={vi.fn()} />
      </MemoryRouter>
    );

    expect(screen.getByRole("dialog").className).toContain("!max-w-[80rem]");
  });

  it("shows the empty state when there are no results", () => {
    render(
      <MemoryRouter>
        <RunDetailModal run={makeRunDetail()} agentSlug="hr" onClose={vi.fn()} onContextClick={vi.fn()} />
      </MemoryRouter>
    );

    expect(screen.getByText("evalModals.noResultsYet")).toBeInTheDocument();
  });

  it("renders a result row with its pass/fail badge", () => {
    render(
      <MemoryRouter>
        <RunDetailModal
          run={makeRunDetail({
            results: [
              {
                id: "res-1",
                run_id: "run-1",
                test_id: "test-1",
                test_name: "Handles refund policy",
                actual_answer: "You get a refund within 30 days.",
                retrieved_contexts: null,
                metrics: { relevance: 0.9 },
                metric_passes: { relevance: true },
                score: 0.9,
                passed: true,
                duration_ms: 120,
                trace_url: null,
                created_at: "2026-01-01T00:00:00Z",
              },
            ],
          })}
          agentSlug="hr"
          onClose={vi.fn()}
          onContextClick={vi.fn()}
        />
      </MemoryRouter>
    );

    expect(screen.getByText("Handles refund policy")).toBeInTheDocument();
    expect(screen.getByText("evalModals.pass_badge")).toBeInTheDocument();
  });

  it("switches the detail pane when a result is selected from the list", async () => {
    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <RunDetailModal
          run={makeRunDetail({
            results: [
              {
                id: "res-1", run_id: "run-1", test_id: "test-1", test_name: "First question",
                question: "First question", actual_answer: "First answer", retrieved_contexts: null,
                metrics: null, metric_passes: null, score: 0.9, passed: true, duration_ms: 120,
                trace_url: null, created_at: "2026-01-01T00:00:00Z",
              },
              {
                id: "res-2", run_id: "run-1", test_id: "test-2", test_name: "Second question",
                question: "Second question", actual_answer: "Second answer", retrieved_contexts: null,
                metrics: null, metric_passes: null, score: 0.4, passed: false, duration_ms: 250,
                trace_url: null, created_at: "2026-01-01T00:00:00Z",
              },
            ],
          })}
          agentSlug="hr"
          onClose={vi.fn()}
          onContextClick={vi.fn()}
        />
      </MemoryRouter>
    );

    expect(screen.getByText("First answer")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /2\. Second question/ }));
    expect(screen.getByText("Second answer")).toBeInTheDocument();
  });

  it("keeps judge reasoning concise and lets users reveal more claims", async () => {
    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <RunDetailModal
          run={makeRunDetail({
            results: [{
              id: "res-1", run_id: "run-1", test_id: "test-1", test_name: "Reimbursement question",
              question: "What is covered?", actual_answer: "Dental care is covered.", retrieved_contexts: null,
              metrics: { answer_correctness: 0.5 }, metric_passes: { answer_correctness: false },
              details: {
                answer_correctness: {
                  FN: [1, 2, 3, 4, 5].map((n) => ({
                    statement: `Missing claim ${n}`,
                    reason: `Reason for missing claim ${n}`,
                  })),
                  FP: [], TP: [],
                },
              },
              score: 0.5, passed: false, duration_ms: 120, trace_url: null,
              created_at: "2026-01-01T00:00:00Z",
            }],
          })}
          agentSlug="hr"
          onClose={vi.fn()}
          onContextClick={vi.fn()}
        />
      </MemoryRouter>
    );

    expect(screen.queryByText("Missing claim 1")).not.toBeInTheDocument();
    await user.click(screen.getByText("evalModals.whyThisScore"));
    expect(screen.getByText("Missing claim 1")).toBeInTheDocument();
    expect(screen.getByText("Missing claim 3")).toBeInTheDocument();
    expect(screen.queryByText("Missing claim 4")).not.toBeInTheDocument();
    await user.click(screen.getByText("evalModals.showMoreClaims"));
    expect(screen.getByText("Missing claim 4")).toBeInTheDocument();
    expect(screen.getByText("Missing claim 5")).toBeInTheDocument();
  });

  it("shows the total run duration in the run header", () => {
    render(
      <MemoryRouter>
        <RunDetailModal
          run={makeRunDetail({ results: [] })}
          agentSlug="hr"
          onClose={vi.fn()}
          onContextClick={vi.fn()}
        />
      </MemoryRouter>
    );

    expect(screen.getByText(/evalModals.totalDuration/)).toBeInTheDocument();
  });

  it("shows deterministic assertion results separately from judge metrics", () => {
    render(
      <MemoryRouter>
        <RunDetailModal
          run={makeRunDetail({
            results: [{
              id: "res-1", run_id: "run-1", test_id: "test-1", test_name: "Policy response",
              question: "What is covered?", actual_answer: "Dental is covered", retrieved_contexts: null,
              metrics: { answer_correctness: 0.9, assert_output: 0 },
              metric_passes: { answer_correctness: true, assert_output: false },
              assertions: { output: { must_contain: ["required phrase"], must_not_contain: ["mekki"] } },
              details: { assertions: { assert_output: [
                { code: "required_text_missing", index: 1, passed: false },
                { code: "forbidden_text_absent", index: 1, expected: "mekki", passed: true },
              ] } },
              score: 0.9, passed: false, duration_ms: 120, trace_url: null,
              created_at: "2026-01-01T00:00:00Z",
            }],
          })}
          agentSlug="hr"
          onClose={vi.fn()}
          onContextClick={vi.fn()}
        />
      </MemoryRouter>
    );

    expect(screen.getByText("evalModals.deterministicChecks")).toBeInTheDocument();
    expect(screen.getByText("evalModals.assertionChecks.requiredTextMissing")).toBeInTheDocument();
    expect(screen.getByText("evalModals.assertionChecks.forbiddenTextAbsent")).toBeInTheDocument();
    expect(screen.queryByText("assert_output")).not.toBeInTheDocument();
  });

  it("clicking the trace button navigates to the trace page", async () => {
    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <RunDetailModal
          run={makeRunDetail({
            results: [
              {
                id: "res-1",
                run_id: "run-1",
                test_id: "test-1",
                test_name: "Handles refund policy",
                actual_answer: null,
                retrieved_contexts: null,
                metrics: null,
                metric_passes: null,
                score: null,
                passed: null,
                duration_ms: 120,
                trace_url: "https://trace.example.com/1",
                created_at: "2026-01-01T00:00:00Z",
              },
            ],
          })}
          agentSlug="hr"
          onClose={vi.fn()}
          onContextClick={vi.fn()}
        />
      </MemoryRouter>
    );

    await user.click(screen.getByText("evalModals.trace"));

    expect(mockNavigate).toHaveBeenCalledWith("/admin/traces/eval/hr/run-1/res-1");
  });

  it("clicking a retrieved context calls onContextClick", async () => {
    const user = userEvent.setup();
    const onContextClick = vi.fn();
    render(
      <MemoryRouter>
        <RunDetailModal
          run={makeRunDetail({
            results: [
              {
                id: "res-1",
                run_id: "run-1",
                test_id: "test-1",
                test_name: "Handles refund policy",
                actual_answer: null,
                retrieved_contexts: ["Full context text here"],
                metrics: null,
                metric_passes: null,
                score: null,
                passed: null,
                duration_ms: 120,
                trace_url: null,
                created_at: "2026-01-01T00:00:00Z",
              },
            ],
          })}
          agentSlug="hr"
          onClose={vi.fn()}
          onContextClick={onContextClick}
        />
      </MemoryRouter>
    );

    await user.click(screen.getByText(/retrievedContexts/));
    await user.click(screen.getByText(/Full context text here/));

    expect(onContextClick).toHaveBeenCalledWith("Full context text here");
  });

  it("the close button has an accessible label", () => {
    render(
      <MemoryRouter>
        <RunDetailModal run={makeRunDetail()} agentSlug="hr" onClose={vi.fn()} onContextClick={vi.fn()} />
      </MemoryRouter>
    );

    expect(screen.getByRole("button", { name: "Close" })).toBeInTheDocument();
  });

  it("closes on Escape", () => {
    const onClose = vi.fn();
    render(
      <MemoryRouter>
        <RunDetailModal run={makeRunDetail()} agentSlug="hr" onClose={onClose} onContextClick={vi.fn()} />
      </MemoryRouter>
    );

    fireEvent.keyDown(window, { key: "Escape" });

    expect(onClose).toHaveBeenCalledTimes(1);
  });
});

describe("ContextModal", () => {
  it("renders the given context text", () => {
    render(<ContextModal context="The full retrieved context." onClose={vi.fn()} />);

    expect(screen.getByText("The full retrieved context.")).toBeInTheDocument();
  });

  it("clicking close calls onClose", async () => {
    const user = userEvent.setup();
    const onClose = vi.fn();
    render(<ContextModal context="context" onClose={onClose} />);

    await user.click(screen.getByRole("button"));

    expect(onClose).toHaveBeenCalled();
  });

  it("the close button has an accessible label", () => {
    render(<ContextModal context="context" onClose={vi.fn()} />);

    expect(screen.getByRole("button", { name: "Close" })).toBeInTheDocument();
  });

  it("closes on Escape", () => {
    const onClose = vi.fn();
    render(<ContextModal context="context" onClose={onClose} />);

    fireEvent.keyDown(window, { key: "Escape" });

    expect(onClose).toHaveBeenCalledTimes(1);
  });
});

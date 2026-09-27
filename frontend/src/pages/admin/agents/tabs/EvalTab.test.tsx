import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import EvalTab from "./EvalTab";
import type {
  AgentEvalRun,
  AgentEvalSchedule,
  AgentEvalTest,
  AgentEvalTestSetDetail,
  KnowledgeSource,
  SyncStatusOut,
} from "@/lib/api";

vi.mock("@/lib/api", () => ({
  api: {
    createEvalTestSet: vi.fn().mockResolvedValue(undefined),
    updateEvalTestSet: vi.fn().mockResolvedValue(undefined),
    deleteEvalTestSet: vi.fn().mockResolvedValue(undefined),
    createEvalTest: vi.fn().mockResolvedValue(undefined),
    updateEvalTest: vi.fn().mockResolvedValue(undefined),
    deleteEvalTest: vi.fn().mockResolvedValue(undefined),
    getSyncStatus: vi.fn().mockResolvedValue(undefined),
    createEvalSchedule: vi.fn().mockResolvedValue(undefined),
    updateEvalSchedule: vi.fn().mockResolvedValue(undefined),
    deleteEvalSchedule: vi.fn().mockResolvedValue(undefined),
  },
}));

import { api } from "@/lib/api";

function makeTest(overrides: Partial<AgentEvalTest> = {}): AgentEvalTest {
  return {
    id: "test-1",
    test_set_id: "ts-1",
    question: "What is the refund window?",
    expected_answer: "30 days",
    created_at: "2026-01-01T00:00:00Z",
    ...overrides,
  };
}

function makeTestSet(overrides: Partial<AgentEvalTestSetDetail> = {}): AgentEvalTestSetDetail {
  return {
    id: "ts-1",
    agent_id: "agent-1",
    name: "Core Set",
    description: "Basic sanity checks",
    created_at: "2026-01-01T00:00:00Z",
    created_by: "admin@example.com",
    tests: [],
    ...overrides,
  };
}

function makeRun(overrides: Partial<AgentEvalRun> = {}): AgentEvalRun {
  return {
    id: "run-1",
    agent_id: "agent-1",
    name: "Nightly Run",
    status: "completed",
    thresholds: { answer_correctness: 0.5 },
    config_source: "published",
    agent_version_id: null,
    started_at: "2026-01-01T00:00:00Z",
    completed_at: "2026-01-01T00:05:00Z",
    created_at: "2026-01-01T00:00:00Z",
    created_by: "admin@example.com",
    pass_count: 8,
    fail_count: 2,
    total_tests: 10,
    ...overrides,
  };
}

function makeSchedule(overrides: Partial<AgentEvalSchedule> = {}): AgentEvalSchedule {
  return {
    id: "sched-1",
    agent_id: "agent-1",
    name: "Weekly Check",
    frequency: "weeks",
    interval: 1,
    start_date: "2026-01-01T00:00:00Z",
    end_date: null,
    test_set_ids: ["ts-1"],
    thresholds: { answer_correctness: 0.5 },
    enabled: true,
    last_triggered_at: null,
    created_at: "2026-01-01T00:00:00Z",
    created_by: "admin@example.com",
    ...overrides,
  };
}

function baseProps() {
  return {
    assignedTools: [
      { slug: "retrieve", label: "Knowledge search" },
      { slug: "web_search", label: "Web search" },
    ],
    connectedSources: [{
      id: "source-1", slug: "handbook", name: "Employee Handbook", source_type: "notion",
      config: null, status: "ready", last_sync_at: null, chunk_count: 12,
      error_count: 0, connector_id: null, created_at: "2026-01-01T00:00:00Z",
    }] as KnowledgeSource[],
    evalTestSets: [] as AgentEvalTestSetDetail[],
    evalRuns: [] as AgentEvalRun[],
    evalLoading: false,
    evalSubTab: "tests" as "tests" | "runs" | "schedules",
    setEvalSubTab: vi.fn(),
    agentSlug: "hr",
    evalSchedules: [] as AgentEvalSchedule[],
    onSchedulesChanged: vi.fn(),
    onTestDataChanged: vi.fn(),
    onLaunchRun: vi.fn(),
    onViewRun: vi.fn(),
    onDeleteRun: vi.fn(),
  };
}

describe("EvalTab", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.spyOn(window, "confirm").mockReturnValue(true);
    vi.mocked(api.getSyncStatus).mockResolvedValue({
      slug: "handbook",
      status: "ready",
      last_sync_at: null,
      chunk_count: 12,
      document_count: 1,
      documents: [{
        source_id: "doc-1",
        title: "Annual Leave Policy",
        chunk_count: 4,
        source_modified_at: null,
        ingested_at: null,
        source_type: "notion",
        file_name: "leave-policy.md",
        source_url: null,
      }],
    } satisfies SyncStatusOut);
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("shows a loading spinner and no tab content while loading", () => {
    const { container } = render(<EvalTab {...baseProps()} evalLoading={true} />);

    expect(container.querySelector(".animate-spin")).toBeInTheDocument();
    expect(screen.queryByText("evalTab.testSetsHeading")).not.toBeInTheDocument();
  });

  it("shows the test sets heading and empty state by default", () => {
    const { container } = render(<EvalTab {...baseProps()} />);

    expect(screen.getByText("evalTab.testSetsHeading")).toBeInTheDocument();
    expect(screen.getByText("evalTab.noTestSetsYet")).toBeInTheDocument();
    expect(container.firstElementChild).toHaveClass("w-full", "min-w-0");
  });

  it("clicking a tab button calls setEvalSubTab with the tab name", async () => {
    const user = userEvent.setup();
    const setEvalSubTab = vi.fn();
    render(<EvalTab {...baseProps()} setEvalSubTab={setEvalSubTab} />);

    await user.click(screen.getByText("evalTab.tabRuns"));

    expect(setEvalSubTab).toHaveBeenCalledWith("runs");
  });

  it("creating a test set fills the form and calls api.createEvalTestSet then onTestDataChanged", async () => {
    const user = userEvent.setup();
    const onTestDataChanged = vi.fn();
    render(<EvalTab {...baseProps()} onTestDataChanged={onTestDataChanged} />);

    await user.click(screen.getByRole("button", { name: "evalTab.newTestSet" }));
    expect(screen.getByLabelText("evalTab.testSetNameLabel")).toBeInTheDocument();
    expect(screen.getByLabelText("evalTab.descriptionLabel")).toBeInTheDocument();
    await user.type(screen.getByPlaceholderText("evalTab.testSetNamePlaceholder"), "Onboarding Set");
    await user.type(screen.getByPlaceholderText("evalTab.descriptionOptionalPlaceholder"), "Covers onboarding");
    await user.click(screen.getByRole("button", { name: "evalTab.create" }));

    expect(api.createEvalTestSet).toHaveBeenCalledWith("hr", {
      name: "Onboarding Set",
      description: "Covers onboarding",
    });
    await waitFor(() => expect(onTestDataChanged).toHaveBeenCalled());
  });

  it("the create-test-set save button is disabled until a name is entered", async () => {
    const user = userEvent.setup();
    render(<EvalTab {...baseProps()} />);

    await user.click(screen.getByRole("button", { name: "evalTab.newTestSet" }));

    expect(screen.getByRole("button", { name: "evalTab.create" })).toBeDisabled();
  });

  it("editing an existing test set pre-fills the form", async () => {
    const user = userEvent.setup();
    const testSet = makeTestSet();
    render(<EvalTab {...baseProps()} evalTestSets={[testSet]} />);

    await user.click(screen.getByTitle("evalTab.edit"));

    expect(screen.getByDisplayValue("Core Set")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "evalTab.update" })).toBeInTheDocument();
  });

  it("deleting a test set confirms via window.confirm and calls api.deleteEvalTestSet", async () => {
    const user = userEvent.setup();
    const onTestDataChanged = vi.fn();
    const testSet = makeTestSet();
    render(<EvalTab {...baseProps()} evalTestSets={[testSet]} onTestDataChanged={onTestDataChanged} />);

    await user.click(screen.getByTitle("evalTab.delete"));

    expect(window.confirm).toHaveBeenCalled();
    expect(api.deleteEvalTestSet).toHaveBeenCalledWith("hr", "ts-1");
    await waitFor(() => expect(onTestDataChanged).toHaveBeenCalled());
  });

  it("does not delete a test set when confirm is cancelled", async () => {
    vi.spyOn(window, "confirm").mockReturnValue(false);
    const user = userEvent.setup();
    const testSet = makeTestSet();
    render(<EvalTab {...baseProps()} evalTestSets={[testSet]} />);

    await user.click(screen.getByTitle("evalTab.delete"));

    expect(api.deleteEvalTestSet).not.toHaveBeenCalled();
  });

  it("expanding a test set reveals its tests", async () => {
    const user = userEvent.setup();
    const testSet = makeTestSet({ tests: [makeTest()] });
    render(<EvalTab {...baseProps()} evalTestSets={[testSet]} />);

    await user.click(screen.getByText("Core Set"));

    expect(screen.getByText(/What is the refund window\?/)).toBeInTheDocument();
  });

  it("collapses long expected answers and expands them on request", async () => {
    const user = userEvent.setup();
    const answer = "Expected policy detail. ".repeat(20);
    render(<EvalTab {...baseProps()} evalTestSets={[makeTestSet({ tests: [makeTest({ expected_answer: answer })] })]} />);

    await user.click(screen.getByText("Core Set"));
    const answerText = screen.getByText(/Expected policy detail\./);
    expect(answerText).toHaveClass("line-clamp-3");

    await user.click(screen.getByRole("button", { name: "evalTab.showFullAnswer" }));
    expect(answerText).not.toHaveClass("line-clamp-3");
  });

  it("adding a test to an expanded set calls api.createEvalTest", async () => {
    const user = userEvent.setup();
    const onTestDataChanged = vi.fn();
    const testSet = makeTestSet();
    render(<EvalTab {...baseProps()} evalTestSets={[testSet]} onTestDataChanged={onTestDataChanged} />);

    await user.click(screen.getByText("Core Set"));
    await user.click(screen.getByText("evalTab.addTestButton"));
    expect(screen.getByLabelText("evalTab.questionLabel")).toBeInTheDocument();
    expect(screen.getByLabelText("evalTab.expectedAnswerLabel")).toBeInTheDocument();
    await user.type(screen.getByPlaceholderText("evalTab.questionPlaceholder"), "Is shipping free?");
    await user.type(screen.getByPlaceholderText("evalTab.expectedAnswerPlaceholder"), "Yes, over $50");
    await user.click(screen.getByText("evalTab.deterministicChecks"));
    await user.type(screen.getByLabelText("evalTab.exactAnswer"), "Yes, over $50");
    await user.type(screen.getByLabelText("evalTab.mustContain"), "Yes");
    await user.type(screen.getByLabelText("evalTab.regexPatterns"), "^Yes");
    expect(screen.getByRole("option", { name: "Knowledge search" })).toBeInTheDocument();
    expect(screen.queryByRole("option", { name: "create_jira_ticket" })).not.toBeInTheDocument();
    await user.click(screen.getByRole("checkbox", { name: "evalTab.requiredTools: Knowledge search" }));
    fireEvent.change(screen.getByLabelText("evalTab.toolArgumentChecks: retrieve"), {
      target: { value: '{"required_keys":["query"]}' },
    });
    await user.click(screen.getByRole("button", { name: /evalTab.allowedSources/ }));
    const sourceDialog = screen.getByRole("dialog");
    expect(await within(sourceDialog).findByText("Annual Leave Policy")).toBeInTheDocument();
    expect(within(sourceDialog).getAllByRole("checkbox")).toHaveLength(1);
    await user.click(within(sourceDialog).getByRole("checkbox", { name: /Annual Leave Policy/ }));
    await user.click(screen.getByRole("button", { name: "evalTab.applySources" }));
    await user.click(screen.getByLabelText("evalTab.requireCitations"));
    await user.click(screen.getByRole("button", { name: "evalTab.add" }));

    expect(api.createEvalTest).toHaveBeenCalledWith("hr", "ts-1", {
      question: "Is shipping free?",
      expected_answer: "Yes, over $50",
      assertions: {
        output: { exact: "Yes, over $50", must_contain: ["Yes"], regex: ["^Yes"] },
        tools: { required: ["retrieve"], arguments: { retrieve: { required_keys: ["query"] } } },
        sources: { allowed_document_ids: ["doc-1"], require_citations: true },
      },
    });
    await waitFor(() => expect(onTestDataChanged).toHaveBeenCalled());
  });

  it("shows the runs empty state and a disabled launch button when there are no tests", () => {
    render(<EvalTab {...baseProps()} evalSubTab="runs" />);

    expect(screen.getByText("evalTab.noRunsYet")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /evalTab.launchRun/ })).toBeDisabled();
  });

  it("clicking launch run calls onLaunchRun when tests exist", async () => {
    const user = userEvent.setup();
    const onLaunchRun = vi.fn();
    const testSet = makeTestSet({ tests: [makeTest()] });
    render(
      <EvalTab {...baseProps()} evalSubTab="runs" evalTestSets={[testSet]} onLaunchRun={onLaunchRun} />
    );

    await user.click(screen.getByRole("button", { name: /evalTab.launchRun/ }));

    expect(onLaunchRun).toHaveBeenCalled();
  });

  it("clicking a run row calls onViewRun", async () => {
    const user = userEvent.setup();
    const onViewRun = vi.fn();
    const run = makeRun({
      started_at: "2026-01-01T00:00:00Z",
      completed_at: "2026-01-01T00:01:05Z",
    });
    render(<EvalTab {...baseProps()} evalSubTab="runs" evalRuns={[run]} onViewRun={onViewRun} />);

    expect(screen.getByText("1m 5s")).toBeInTheDocument();
    await user.click(screen.getByText("Nightly Run"));

    expect(onViewRun).toHaveBeenCalledWith(run);
  });

  it("clicking a run's delete button calls onDeleteRun without triggering onViewRun", async () => {
    const user = userEvent.setup();
    const onViewRun = vi.fn();
    const onDeleteRun = vi.fn();
    const run = makeRun();
    render(
      <EvalTab
        {...baseProps()}
        evalSubTab="runs"
        evalRuns={[run]}
        onViewRun={onViewRun}
        onDeleteRun={onDeleteRun}
      />
    );

    await user.click(screen.getByTitle("evalTab.delete"));

    expect(onDeleteRun).toHaveBeenCalledWith(run);
    expect(onViewRun).not.toHaveBeenCalled();
  });

  it("shows the schedules empty state and disables the new-schedule button without test sets", () => {
    render(<EvalTab {...baseProps()} evalSubTab="schedules" />);

    expect(screen.getByText("evalTab.noSchedulesYet")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /evalTab.newSchedule/ })).toBeDisabled();
  });

  it("creating a schedule calls api.createEvalSchedule and onSchedulesChanged", async () => {
    const user = userEvent.setup();
    const onSchedulesChanged = vi.fn();
    const testSet = makeTestSet();
    render(
      <EvalTab
        {...baseProps()}
        evalSubTab="schedules"
        evalTestSets={[testSet]}
        onSchedulesChanged={onSchedulesChanged}
      />
    );

    await user.click(screen.getByRole("button", { name: /evalTab.newSchedule/ }));
    expect(screen.getByLabelText("evalTab.scheduleNameLabel")).toBeInTheDocument();
    await user.type(screen.getByPlaceholderText("evalTab.scheduleNamePlaceholder"), "Daily Check");
    await user.click(screen.getByRole("button", { name: "evalTab.create" }));

    expect(api.createEvalSchedule).toHaveBeenCalledWith(
      "hr",
      expect.objectContaining({ name: "Daily Check" })
    );
    await waitFor(() => expect(onSchedulesChanged).toHaveBeenCalled());
  });

  it("toggling a schedule's enabled state calls api.updateEvalSchedule with the flipped value", async () => {
    const user = userEvent.setup();
    const onSchedulesChanged = vi.fn();
    const schedule = makeSchedule({ enabled: true });
    render(
      <EvalTab
        {...baseProps()}
        evalSubTab="schedules"
        evalSchedules={[schedule]}
        onSchedulesChanged={onSchedulesChanged}
      />
    );

    await user.click(screen.getByTitle("evalTab.disable"));

    expect(api.updateEvalSchedule).toHaveBeenCalledWith("hr", "sched-1", { enabled: false });
    await waitFor(() => expect(onSchedulesChanged).toHaveBeenCalled());
  });

  it("deleting a schedule confirms and calls api.deleteEvalSchedule", async () => {
    const user = userEvent.setup();
    const onSchedulesChanged = vi.fn();
    const schedule = makeSchedule();
    render(
      <EvalTab
        {...baseProps()}
        evalSubTab="schedules"
        evalSchedules={[schedule]}
        onSchedulesChanged={onSchedulesChanged}
      />
    );

    await user.click(screen.getByTitle("evalTab.delete"));

    expect(window.confirm).toHaveBeenCalled();
    expect(api.deleteEvalSchedule).toHaveBeenCalledWith("hr", "sched-1");
    await waitFor(() => expect(onSchedulesChanged).toHaveBeenCalled());
  });
});

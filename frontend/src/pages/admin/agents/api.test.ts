import { describe, expect, it, vi } from "vitest";
import { agentsApi } from "./api";
import { request } from "@/lib/api-client";

vi.mock("@/lib/api-client", () => ({
  request: vi.fn(),
}));

describe("agentsApi", () => {
  it("listAgentSettings GETs /admin/agents", () => {
    agentsApi.listAgentSettings();
    expect(request).toHaveBeenCalledWith("/admin/agents");
  });

  it("createAgentSetting POSTs the create body", () => {
    agentsApi.createAgentSetting({ slug: "hr", name: "HR" });
    expect(request).toHaveBeenCalledWith("/admin/agents", {
      method: "POST",
      body: JSON.stringify({ slug: "hr", name: "HR" }),
    });
  });

  it("updateAgentSetting PUTs to the encoded slug", () => {
    agentsApi.updateAgentSetting("hr agent", { name: "New name" });
    expect(request).toHaveBeenCalledWith("/admin/agents/hr%20agent", {
      method: "PUT",
      body: JSON.stringify({ name: "New name" }),
    });
  });

  it("deleteAgentSetting DELETEs the encoded slug", () => {
    agentsApi.deleteAgentSetting("hr");
    expect(request).toHaveBeenCalledWith("/admin/agents/hr", { method: "DELETE" });
  });

  it("publishAgent POSTs an empty body by default", () => {
    agentsApi.publishAgent("hr");
    expect(request).toHaveBeenCalledWith("/admin/agents/hr/publish", {
      method: "POST",
      body: JSON.stringify({}),
    });
  });

  it("publishAgent POSTs the given body when provided", () => {
    agentsApi.publishAgent("hr", { notes: "release notes" });
    expect(request).toHaveBeenCalledWith("/admin/agents/hr/publish", {
      method: "POST",
      body: JSON.stringify({ notes: "release notes" }),
    });
  });

  it("discardAgentDraft POSTs to the discard-draft endpoint", () => {
    agentsApi.discardAgentDraft("hr");
    expect(request).toHaveBeenCalledWith("/admin/agents/hr/discard-draft", { method: "POST" });
  });

  it("listAgentVersions GETs the versions endpoint", () => {
    agentsApi.listAgentVersions("hr");
    expect(request).toHaveBeenCalledWith("/admin/agents/hr/versions");
  });

  it("getAgentVersion GETs a specific version, encoding both ids", () => {
    agentsApi.getAgentVersion("hr", "v 1");
    expect(request).toHaveBeenCalledWith("/admin/agents/hr/versions/v%201");
  });

  it("restoreAgentVersion POSTs to the restore endpoint", () => {
    agentsApi.restoreAgentVersion("hr", "v1");
    expect(request).toHaveBeenCalledWith("/admin/agents/hr/restore/v1", { method: "POST" });
  });

  it("getAgentSetting GETs the encoded slug", () => {
    agentsApi.getAgentSetting("hr");
    expect(request).toHaveBeenCalledWith("/admin/agents/hr");
  });

  it("listAgentWorkflows GETs the workflows list endpoint", () => {
    agentsApi.listAgentWorkflows("hr");
    expect(request).toHaveBeenCalledWith("/admin/agents/hr/workflows");
  });

  it("getAgentWorkflow GETs a specific workflow", () => {
    agentsApi.getAgentWorkflow("hr", "offboarding");
    expect(request).toHaveBeenCalledWith("/admin/agents/hr/workflows/offboarding");
  });

  it("saveAgentWorkflowDraft POSTs to the draft endpoint", () => {
    const body = {
      name: "Onboarding",
      enabled: true,
      definition: { input_schema: [], nodes: [], edges: [], output: "" },
    };
    agentsApi.saveAgentWorkflowDraft("hr", "offboarding", body);
    expect(request).toHaveBeenCalledWith("/admin/agents/hr/workflows/offboarding/draft", {
      method: "POST",
      body: JSON.stringify(body),
    });
  });

  it("publishAgentWorkflow POSTs an empty body by default", () => {
    agentsApi.publishAgentWorkflow("hr", "offboarding");
    expect(request).toHaveBeenCalledWith("/admin/agents/hr/workflows/offboarding/publish", {
      method: "POST",
      body: JSON.stringify({}),
    });
  });

  it("publishAgentWorkflow POSTs the given body when provided", () => {
    agentsApi.publishAgentWorkflow("hr", "offboarding", { notes: "first publish" });
    expect(request).toHaveBeenCalledWith("/admin/agents/hr/workflows/offboarding/publish", {
      method: "POST",
      body: JSON.stringify({ notes: "first publish" }),
    });
  });

  it("discardAgentWorkflowDraft POSTs to the discard-draft endpoint", () => {
    agentsApi.discardAgentWorkflowDraft("hr", "offboarding");
    expect(request).toHaveBeenCalledWith("/admin/agents/hr/workflows/offboarding/discard-draft", { method: "POST" });
  });

  it("listAgentWorkflowVersions GETs the versions endpoint", () => {
    agentsApi.listAgentWorkflowVersions("hr", "offboarding");
    expect(request).toHaveBeenCalledWith("/admin/agents/hr/workflows/offboarding/versions");
  });

  it("getAgentWorkflowVersion GETs a specific version, encoding both ids", () => {
    agentsApi.getAgentWorkflowVersion("hr", "offboarding", "v 1");
    expect(request).toHaveBeenCalledWith("/admin/agents/hr/workflows/offboarding/versions/v%201");
  });

  it("restoreAgentWorkflowVersion POSTs to the restore endpoint", () => {
    agentsApi.restoreAgentWorkflowVersion("hr", "offboarding", "v1");
    expect(request).toHaveBeenCalledWith("/admin/agents/hr/workflows/offboarding/restore/v1", { method: "POST" });
  });

  it("testRunAgentWorkflow POSTs to the test-run endpoint", () => {
    const body = {
      definition: { input_schema: [{ name: "query" }], nodes: [], edges: [], output: "" },
      input: { query: "hello" },
    };
    agentsApi.testRunAgentWorkflow("hr", "offboarding", body);
    expect(request).toHaveBeenCalledWith("/admin/agents/hr/workflows/offboarding/test-run", {
      method: "POST",
      body: JSON.stringify(body),
    });
  });

  it("deleteAgentWorkflow DELETEs the workflow endpoint", () => {
    agentsApi.deleteAgentWorkflow("hr", "offboarding");
    expect(request).toHaveBeenCalledWith("/admin/agents/hr/workflows/offboarding", { method: "DELETE" });
  });

  it("getAgentFeedbackSummary GETs the summary endpoint", () => {
    agentsApi.getAgentFeedbackSummary("hr");
    expect(request).toHaveBeenCalledWith("/admin/agents/hr/feedback/summary");
  });

  it("getAgentFeedback GETs the bare endpoint when no params are given", () => {
    agentsApi.getAgentFeedback("hr");
    expect(request).toHaveBeenCalledWith("/admin/agents/hr/feedback");
  });

  it("getAgentFeedback appends only the provided params, filtering out undefined", () => {
    agentsApi.getAgentFeedback("hr", { thumbs_up: true, skip: undefined, limit: 10 });
    const [path] = vi.mocked(request).mock.calls.at(-1)!;
    expect(path).toContain("thumbs_up=true");
    expect(path).toContain("limit=10");
    expect(path).not.toContain("skip");
  });

  it("listEvalTestSets GETs the eval-test-sets endpoint", () => {
    agentsApi.listEvalTestSets("hr");
    expect(request).toHaveBeenCalledWith("/admin/agents/hr/eval-test-sets");
  });

  it("createEvalTestSet POSTs the test set body", () => {
    agentsApi.createEvalTestSet("hr", { name: "Basics" });
    expect(request).toHaveBeenCalledWith("/admin/agents/hr/eval-test-sets", {
      method: "POST",
      body: JSON.stringify({ name: "Basics" }),
    });
  });

  it("updateEvalTestSet PUTs the test set body", () => {
    agentsApi.updateEvalTestSet("hr", "set-1", { name: "Renamed" });
    expect(request).toHaveBeenCalledWith("/admin/agents/hr/eval-test-sets/set-1", {
      method: "PUT",
      body: JSON.stringify({ name: "Renamed" }),
    });
  });

  it("deleteEvalTestSet DELETEs the test set", () => {
    agentsApi.deleteEvalTestSet("hr", "set-1");
    expect(request).toHaveBeenCalledWith("/admin/agents/hr/eval-test-sets/set-1", {
      method: "DELETE",
    });
  });

  it("createEvalTest POSTs a new test under the test set", () => {
    agentsApi.createEvalTest("hr", "set-1", { question: "Q", expected_answer: "A" });
    expect(request).toHaveBeenCalledWith("/admin/agents/hr/eval-test-sets/set-1/tests", {
      method: "POST",
      body: JSON.stringify({ question: "Q", expected_answer: "A" }),
    });
  });

  it("updateEvalTest PUTs the test body", () => {
    agentsApi.updateEvalTest("hr", "set-1", "test-1", { question: "Q2" });
    expect(request).toHaveBeenCalledWith("/admin/agents/hr/eval-test-sets/set-1/tests/test-1", {
      method: "PUT",
      body: JSON.stringify({ question: "Q2" }),
    });
  });

  it("deleteEvalTest DELETEs the test", () => {
    agentsApi.deleteEvalTest("hr", "set-1", "test-1");
    expect(request).toHaveBeenCalledWith("/admin/agents/hr/eval-test-sets/set-1/tests/test-1", {
      method: "DELETE",
    });
  });

  it("listEvalRuns GETs the eval-runs endpoint", () => {
    agentsApi.listEvalRuns("hr");
    expect(request).toHaveBeenCalledWith("/admin/agents/hr/eval-runs");
  });

  it("createEvalRun POSTs the run body", () => {
    agentsApi.createEvalRun("hr", { name: "Nightly", test_set_ids: ["set-1"], thresholds: { score: 0.8 } });
    expect(request).toHaveBeenCalledWith("/admin/agents/hr/eval-runs", {
      method: "POST",
      body: JSON.stringify({ name: "Nightly", test_set_ids: ["set-1"], thresholds: { score: 0.8 } }),
    });
  });

  it("getEvalRunDetail GETs a specific run", () => {
    agentsApi.getEvalRunDetail("hr", "run-1");
    expect(request).toHaveBeenCalledWith("/admin/agents/hr/eval-runs/run-1");
  });

  it("deleteEvalRun DELETEs the run", () => {
    agentsApi.deleteEvalRun("hr", "run-1");
    expect(request).toHaveBeenCalledWith("/admin/agents/hr/eval-runs/run-1", { method: "DELETE" });
  });

  it("listEvalSchedules GETs the eval-schedules endpoint", () => {
    agentsApi.listEvalSchedules("hr");
    expect(request).toHaveBeenCalledWith("/admin/agents/hr/eval-schedules");
  });

  it("createEvalSchedule POSTs the schedule body", () => {
    agentsApi.createEvalSchedule("hr", { name: "Weekly", frequency: "weekly", start_date: "2026-01-01" });
    expect(request).toHaveBeenCalledWith("/admin/agents/hr/eval-schedules", {
      method: "POST",
      body: JSON.stringify({ name: "Weekly", frequency: "weekly", start_date: "2026-01-01" }),
    });
  });

  it("updateEvalSchedule PUTs the schedule body", () => {
    agentsApi.updateEvalSchedule("hr", "sched-1", { enabled: false });
    expect(request).toHaveBeenCalledWith("/admin/agents/hr/eval-schedules/sched-1", {
      method: "PUT",
      body: JSON.stringify({ enabled: false }),
    });
  });

  it("deleteEvalSchedule DELETEs the schedule", () => {
    agentsApi.deleteEvalSchedule("hr", "sched-1");
    expect(request).toHaveBeenCalledWith("/admin/agents/hr/eval-schedules/sched-1", {
      method: "DELETE",
    });
  });

  it("listAgentSkills GETs the skills endpoint", () => {
    agentsApi.listAgentSkills("hr");
    expect(request).toHaveBeenCalledWith("/admin/agents/hr/skills");
  });

  it("createAgentSkill POSTs the skill body", () => {
    agentsApi.createAgentSkill("hr", { name: "Refunds", description: "Explain refund policy" });
    expect(request).toHaveBeenCalledWith("/admin/agents/hr/skills", {
      method: "POST",
      body: JSON.stringify({ name: "Refunds", description: "Explain refund policy" }),
    });
  });

  it("updateAgentSkill PUTs the skill body", () => {
    agentsApi.updateAgentSkill("hr", "skill-1", { name: "Renamed" });
    expect(request).toHaveBeenCalledWith("/admin/agents/hr/skills/skill-1", {
      method: "PUT",
      body: JSON.stringify({ name: "Renamed" }),
    });
  });

  it("deleteAgentSkill DELETEs the skill", () => {
    agentsApi.deleteAgentSkill("hr", "skill-1");
    expect(request).toHaveBeenCalledWith("/admin/agents/hr/skills/skill-1", { method: "DELETE" });
  });

  it("toggleAgentSkill POSTs to the toggle endpoint", () => {
    agentsApi.toggleAgentSkill("hr", "skill-1");
    expect(request).toHaveBeenCalledWith("/admin/agents/hr/skills/skill-1/toggle", { method: "POST" });
  });

  it("assignSharedSkill POSTs the skill id", () => {
    agentsApi.assignSharedSkill("hr", "skill-1");
    expect(request).toHaveBeenCalledWith("/admin/agents/hr/skills/assign", {
      method: "POST",
      body: JSON.stringify({ skill_id: "skill-1" }),
    });
  });

  it("unassignSharedSkill DELETEs the unassign endpoint", () => {
    agentsApi.unassignSharedSkill("hr", "skill-1");
    expect(request).toHaveBeenCalledWith("/admin/agents/hr/skills/skill-1/unassign", {
      method: "DELETE",
    });
  });

  it("batchUpdateAgentSkills POSTs the assign/unassign body", () => {
    agentsApi.batchUpdateAgentSkills("hr", { assign: ["skill-1"], unassign: ["skill-2"] });
    expect(request).toHaveBeenCalledWith("/admin/agents/hr/skills/batch", {
      method: "POST",
      body: JSON.stringify({ assign: ["skill-1"], unassign: ["skill-2"] }),
    });
  });
});

import Modal from "@/components/ui/Modal";
import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useTranslation } from "react-i18next";
import type { TFunction } from "i18next";
import {
  api,
  ApiError,
  type AgentSetting,
  type AgentWorkflow,
  type AgentWorkflowUpsert,
  type AgentWorkflowVersion,
  type WorkflowNode,
} from "@/lib/api";
import {
  AlertTriangle,
  ArrowLeft,
  History,
  Loader2,
  Rocket,
  Save,
  ToggleLeft,
  ToggleRight,
  Trash2,
  WandSparkles,
  X,
} from "lucide-react";
import WorkflowDiagramEditor from "@/pages/admin/agents/WorkflowDiagramEditor";
import WorkflowVersionsPanel from "@/pages/admin/agents/WorkflowVersionsPanel";
import { formatDateTime } from "./agentUtils";
import { synthesizeInputOutputNodes } from "@/pages/admin/agents/workflowYaml";

interface Props {
  agentSlug: string;
  workflowSlug: string;
  agents: AgentSetting[];
}

const makeEmptyWorkflow = (t: TFunction): AgentWorkflowUpsert => ({
  name: t("workflowEditor.newWorkflow"),
  description: "",
  trigger_description: "",
  enabled: false,
  assigned_agent_slugs: [],
  definition: synthesizeInputOutputNodes({
    nodes: [makeStep(t, 0)],
    edges: [],
    input_schema: [{ name: "query", description: "" }],
    output: "{{step_1.output}}",
  }),
});

const makeStep = (t: TFunction, index: number, prevOutputVar?: string): WorkflowNode => ({
  id: `step_${index + 1}`,
  agent_slug: "",
  label: t("workflowEditor.stepLabel", { n: index + 1 }),
  instructions:
    index === 0
      ? t("workflowEditor.firstStepInstructions")
      : t("workflowEditor.nextStepInstructions"),
  inputs:
    index === 0
      ? [
          {
            name: "query",
            source: "input.query",
            description: t("workflowEditor.queryInputDescription"),
          },
        ]
      : [
          {
            name: "context",
            source: `step_${index}.${prevOutputVar ?? "result"}`,
            description: t("workflowEditor.contextInputDescription"),
          },
        ],
  outputs: [
    {
      name: index === 0 ? "result" : `result_${index + 1}`,
      description: t("workflowEditor.resultOutputDescription"),
    },
  ],
  prompt_template: null,
  output_var: index === 0 ? "result" : `result_${index + 1}`,
  position: { x: 120, y: 120 },
});

/** Editing state is always a full AgentWorkflowUpsert -- the draft body --
 * even when the workflow has never been published, so the diagram editor
 * has one shape to work with regardless of publish state. */
type EditingDraft = AgentWorkflowUpsert;

const draftFromWorkflow = (workflow: AgentWorkflow, t: TFunction): EditingDraft => {
  if (workflow.draft_definition) {
    return workflow.draft_definition as unknown as EditingDraft;
  }
  if (workflow.definition) {
    return {
      name: workflow.name ?? "",
      description: workflow.description,
      trigger_description: workflow.trigger_description,
      enabled: workflow.enabled,
      assigned_agent_slugs: workflow.assigned_agent_slugs ?? [],
      definition: workflow.definition,
    };
  }
  return makeEmptyWorkflow(t);
};

/** This is a dedicated single-workflow editor page (routed as
 * /admin/workflows/:slug) -- there's nothing else to show here, so it opens
 * straight into the editor for both a brand-new and an existing workflow,
 * rather than gating behind an extra "open" click. */
export default function AgentWorkflowEditor({ agentSlug, workflowSlug, agents }: Props) {
  const { t } = useTranslation("adminAgents");
  const navigate = useNavigate();
  const [workflow, setWorkflow] = useState<AgentWorkflow | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [publishing, setPublishing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [editing, setEditing] = useState<EditingDraft | null>(null);
  const [showPublishModal, setShowPublishModal] = useState(false);
  const [publishNotes, setPublishNotes] = useState("");
  const [showVersions, setShowVersions] = useState(false);
  const [versions, setVersions] = useState<AgentWorkflowVersion[]>([]);
  const [restoring, setRestoring] = useState(false);
  const [editorTab, setEditorTab] = useState<"overview" | "workflow">("workflow");

  const refresh = useCallback(async () => {
    setLoading(true);
    setLoadError(null);
    try {
      const data = await api.getAgentWorkflow(agentSlug, workflowSlug);
      setWorkflow(data);
      setEditing(draftFromWorkflow(data, t));
    } catch (e: unknown) {
      if (e instanceof ApiError && e.status === 404) {
        // A freshly-chosen workflow slug has no row yet -- go straight into
        // the empty draft form instead of treating this as a load failure.
        setWorkflow(null);
        setEditing(makeEmptyWorkflow(t));
      } else {
        setLoadError((e as Error).message);
      }
    } finally {
      setLoading(false);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps -- t's identity
    // isn't stable across renders; it's only used for static key lookups
    // here, so it doesn't need to retrigger this callback/effect.
  }, [agentSlug, workflowSlug]);

  useEffect(() => {
    refresh();
  }, [refresh]);

  const hasDraftPending = !!workflow?.draft_definition;

  const leaveEditor = () => navigate("/admin/workflows");

  const handleWorkflowChange = useCallback((next: AgentWorkflow | AgentWorkflowUpsert) => {
    setEditing(next as EditingDraft);
  }, []);

  const saveDraft = async () => {
    if (!editing) return;
    setSaving(true);
    setError(null);
    try {
      const saved = await api.saveAgentWorkflowDraft(agentSlug, workflowSlug, editing);
      setWorkflow(saved);
    } catch (e: unknown) {
      setError((e as Error).message);
    } finally {
      setSaving(false);
    }
  };

  const openPublishModal = async () => {
    if (editing) {
      await saveDraft();
    }
    setPublishNotes("");
    setShowPublishModal(true);
  };

  const publish = async () => {
    setPublishing(true);
    setError(null);
    try {
      const published = await api.publishAgentWorkflow(agentSlug, workflowSlug, { notes: publishNotes || null });
      setWorkflow(published);
      setEditing(draftFromWorkflow(published, t));
      setShowPublishModal(false);
    } catch (e: unknown) {
      setError((e as Error).message);
    } finally {
      setPublishing(false);
    }
  };

  const discardDraft = async () => {
    setError(null);
    try {
      const reverted = await api.discardAgentWorkflowDraft(agentSlug, workflowSlug);
      setWorkflow(reverted);
      setEditing(draftFromWorkflow(reverted, t));
    } catch (e: unknown) {
      setError((e as Error).message);
    }
  };

  const remove = async () => {
    setError(null);
    try {
      await api.deleteAgentWorkflow(agentSlug, workflowSlug);
      leaveEditor();
    } catch (e: unknown) {
      setError((e as Error).message);
    }
  };

  const openVersions = async () => {
    setError(null);
    try {
      const list = await api.listAgentWorkflowVersions(agentSlug, workflowSlug);
      setVersions(list);
      setShowVersions(true);
    } catch (e: unknown) {
      setError((e as Error).message);
    }
  };

  const restoreVersion = async (versionId: string) => {
    setRestoring(true);
    setError(null);
    try {
      const restored = await api.restoreAgentWorkflowVersion(agentSlug, workflowSlug, versionId);
      setWorkflow(restored);
      setEditing(draftFromWorkflow(restored, t));
      setShowVersions(false);
    } catch (e: unknown) {
      setError((e as Error).message);
    } finally {
      setRestoring(false);
    }
  };

  const updateMeta = (field: "name" | "description" | "trigger_description", value: string) => {
    setEditing((prev) => (prev ? { ...prev, [field]: value } : prev));
  };

  const toggleWorkflowEnabled = () => {
    setEditing((prev) => (prev ? { ...prev, enabled: !prev.enabled } : prev));
  };

  if (loading) {
    return (
      <div className="flex items-center justify-center py-10 text-tertiary">
        <Loader2 className="h-4 w-4 animate-spin" />
      </div>
    );
  }

  if (loadError || !editing) {
    return (
      <div className="bg-danger-soft border border-danger/30 text-danger text-sm px-4 py-3 rounded-xl flex items-center gap-2">
        <span className="h-1.5 w-1.5 rounded-full bg-danger shrink-0" />
        {loadError}
      </div>
    );
  }

  return (
    <>
      <Modal open onClose={leaveEditor} ariaLabel={editing.name || agentSlug} className="!h-full !max-h-none !max-w-none flex flex-col rounded-none bg-canvas p-4" overlayClassName="!p-0">
        <div className="flex items-center gap-4 border-b border-line/60 px-6 py-4 bg-canvas backdrop-blur-sm">
          <button
            onClick={leaveEditor}
            className="flex items-center gap-2 rounded-xl px-3 py-2 text-sm text-secondary hover:bg-hover hover:text-primary transition"
          >
            <ArrowLeft className="h-4 w-4" />
            <span className="hidden sm:inline">{t("workflowEditor.backToAgent")}</span>
          </button>

          <div className="h-6 w-px bg-hover" />

          <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-indigo-500/20 to-violet-500/20 ring-1 ring-line/60">
            <WandSparkles className="h-4 w-4 text-brand" />
          </div>

          <div className="flex flex-1 items-center gap-3 min-w-0">
            <input
              value={editing.name}
              onChange={(e) => updateMeta("name", e.target.value)}
              placeholder={t("workflowEditor.workflowNamePlaceholder")}
              className="min-w-0 flex-1 rounded-xl border border-line/60 bg-card px-3 py-2 text-sm font-medium text-primary outline-none transition focus:border-brand/50 focus:ring-2 focus:ring-brand/10"
            />
            <button aria-label={t("workflowEditor.toggleEnabledTooltip")}
              onClick={toggleWorkflowEnabled}
              className="flex items-center gap-2 rounded-xl border border-line/60 bg-card px-3 py-2 text-sm transition hover:bg-hover"
              title={t("workflowEditor.toggleEnabledTooltip")}
            >
              {editing.enabled ? (
                <ToggleRight className="h-5 w-5 text-success" />
              ) : (
                <ToggleLeft className="h-5 w-5 text-tertiary" />
              )}
              <span className="text-xs font-medium text-secondary">
                {editing.enabled ? t("workflowEditor.enabled") : t("workflowEditor.disabled")}
              </span>
            </button>
          </div>

          {workflow && (
            <span className="hidden shrink-0 text-[10px] font-medium uppercase tracking-wide text-tertiary sm:inline">
              {!workflow.is_published
                ? t("workflowEditor.neverPublished")
                : workflow.enabled
                  ? t("workflowEditor.active")
                  : t("workflowEditor.inactive")}
            </span>
          )}

          {hasDraftPending && (
            <span className="shrink-0 rounded-full bg-warning-soft px-2 py-0.5 text-[10px] font-medium uppercase tracking-wide text-warning">
              {t("workflowEditor.draftPending")}
            </span>
          )}

          {workflow && (
            <button aria-label={t("workflowEditor.versionsButtonTooltip")}
              onClick={openVersions}
              className="rounded-xl border border-line/60 bg-card p-2 text-secondary transition hover:bg-hover"
              title={t("workflowEditor.versionsButtonTooltip")}
            >
              <History className="h-4 w-4" />
            </button>
          )}

          {workflow && (
            <button aria-label={t("workflowEditor.deleteWorkflowTooltip")}
              onClick={remove}
              className="rounded-xl border border-line/60 bg-card p-2 text-tertiary transition hover:border-danger/30 hover:bg-danger-soft hover:text-danger"
              title={t("workflowEditor.deleteWorkflowTooltip")}
            >
              <Trash2 className="h-4 w-4" />
            </button>
          )}

          {hasDraftPending && (
            <button
              onClick={discardDraft}
              className="rounded-xl border border-line/60 bg-card px-3 py-2 text-sm text-secondary transition hover:bg-hover"
            >
              {t("workflowEditor.discardDraft")}
            </button>
          )}

          <button
            onClick={saveDraft}
            disabled={saving}
            className="flex items-center gap-1.5 rounded-xl border border-line/60 bg-card px-4 py-2 text-sm font-medium text-secondary transition hover:bg-hover disabled:opacity-50"
          >
            {saving ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}
            {saving ? t("workflowEditor.saving") : t("workflowEditor.saveDraft")}
          </button>

          <button
            onClick={openPublishModal}
            className="flex items-center gap-1.5 rounded-xl bg-gradient-to-br from-action to-violet-600 hover:from-action-hover hover:to-violet-600 px-4 py-2 text-sm font-medium text-white transition shadow-lg shadow-brand/15"
          >
            <Rocket className="h-4 w-4" />
            {t("workflowEditor.publish")}
          </button>

          <button
            onClick={leaveEditor}
            className="rounded-xl p-2 text-tertiary hover:bg-hover hover:text-secondary transition"
            aria-label={t("workflowEditor.close")}
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="flex items-center gap-1 border-b border-line/60 bg-canvas px-6 pt-2">
          <button
            onClick={() => setEditorTab("overview")}
            className={"rounded-t-lg px-3 py-2 text-sm font-medium transition " + (editorTab === "overview" ? "border-b-2 border-brand text-primary" : "text-tertiary hover:text-secondary")}
          >
            {t("workflowEditor.overviewTabLabel")}
          </button>
          <button
            onClick={() => setEditorTab("workflow")}
            className={"rounded-t-lg px-3 py-2 text-sm font-medium transition " + (editorTab === "workflow" ? "border-b-2 border-brand text-primary" : "text-tertiary hover:text-secondary")}
          >
            {t("workflowEditor.workflowTabLabel")}
          </button>
        </div>

        {error && (
          <div className="mx-6 mt-3 bg-danger-soft border border-danger/30 text-danger text-sm px-4 py-3 rounded-xl flex items-center gap-2">
            <span className="h-1.5 w-1.5 rounded-full bg-danger shrink-0" />
            {error}
          </div>
        )}

        <div hidden={editorTab !== "overview"}>
          <div className="flex items-center gap-3 border-b border-line/60 px-6 py-3 bg-canvas">
            <span className="text-xs font-medium text-tertiary shrink-0">{t("workflowEditor.descriptionLabel")}</span>
            <input
              value={editing.description || ""}
              onChange={(e) => updateMeta("description", e.target.value)}
              placeholder={t("workflowEditor.descriptionPlaceholder")}
              className="flex-1 rounded-xl border border-line/60 bg-card px-3 py-1.5 text-sm text-secondary outline-none transition focus:border-brand/40 focus:ring-2 focus:ring-brand/10"
            />
          </div>

          <div className="border-b border-line/60 px-6 py-3 bg-canvas">
            <label className="block">
              <span className="text-xs font-medium text-secondary">{t("workflowEditor.triggerDescriptionField")}</span>
              <p className="text-[11px] text-tertiary mb-1">{t("workflowEditor.triggerDescriptionHint")}</p>
              <textarea
                aria-label={t("workflowEditor.triggerDescriptionField")}
                value={editing.trigger_description || ""}
                onChange={(e) => updateMeta("trigger_description", e.target.value)}
                rows={2}
                className="w-full resize-y rounded-xl border border-line/60 bg-card px-3 py-2 text-sm text-primary outline-none transition focus:border-brand/50"
              />
            </label>
          </div>

          {workflow?.last_run_at && (
            <div className="mx-6 my-3 rounded-xl border border-line/60 bg-card px-3 py-2 text-xs text-tertiary">
              <span className="font-medium text-secondary">{t("workflowEditor.lastRunLabel")}:</span>{" "}
              {formatDateTime(workflow.last_run_at)}
              {workflow.last_run_skipped_steps && workflow.last_run_skipped_steps.length > 0 && (
                <div className="mt-1.5 space-y-1">
                  {workflow.last_run_skipped_steps.map((s) => (
                    <div key={s.node_id} className="flex items-start gap-1.5 text-warning">
                      <AlertTriangle className="mt-0.5 h-3 w-3 shrink-0" />
                      <span>{s.label}: {s.reason}</span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>

        <div className="flex-1 min-h-0 p-4" hidden={editorTab !== "workflow"}>
          <WorkflowDiagramEditor
            workflowKey={agentSlug}
            agentSlug={agentSlug}
            agents={agents}
            workflow={editing}
            onChange={handleWorkflowChange}
            onTestRun={(input) => api.testRunAgentWorkflow(agentSlug, workflowSlug, { definition: editing.definition, input })}
            onTestRunContinue={(continuation_token, answer) =>
              api.continueAgentWorkflowTestRun(agentSlug, workflowSlug, { continuation_token, answer, definition: editing.definition })
            }
          />
        </div>
      </Modal>

      {showPublishModal && (
        <Modal open onClose={() => setShowPublishModal(false)} ariaLabel={t("workflowEditor.publishModalTitle")} className="animate-scale-in w-full max-w-sm space-y-4 rounded-2xl border border-line bg-canvas p-6 shadow-2xl">
            <div className="flex items-center gap-3">
              <div className="flex h-10 w-10 items-center justify-center rounded-full bg-brand/10">
                <Rocket className="h-5 w-5 text-brand" />
              </div>
              <div>
                <h2 className="text-lg font-semibold">{t("workflowEditor.publishModalTitle")}</h2>
                <p className="text-xs text-tertiary">{t("workflowEditor.publishModalHint")}</p>
              </div>
            </div>

            <label className="block">
              <span className="text-xs font-medium text-secondary">{t("workflowEditor.notesOptional")}</span>
              <textarea
                value={publishNotes}
                onChange={(e) => setPublishNotes(e.target.value)}
                rows={3}
                className="mt-1 w-full resize-none rounded-lg border border-line bg-card px-3 py-2 text-sm text-primary outline-none transition focus:border-brand/50"
              />
            </label>

            <div className="flex justify-end gap-2">
              <button
                onClick={() => setShowPublishModal(false)}
                className="rounded-lg px-3 py-2 text-sm text-secondary transition hover:bg-hover"
              >
                {t("workflowEditor.cancel")}
              </button>
              <button
                onClick={publish}
                disabled={publishing}
                className="flex items-center gap-1.5 rounded-lg bg-action px-4 py-2 text-sm font-medium text-white transition hover:bg-action-hover disabled:opacity-50"
              >
                {publishing ? <Loader2 className="h-4 w-4 animate-spin" /> : <Rocket className="h-4 w-4" />}
                {publishing ? t("workflowEditor.publishing") : t("workflowEditor.publish")}
              </button>
            </div>
          </Modal>
      )}

      {showVersions && (
        <WorkflowVersionsPanel
          versions={versions}
          restoring={restoring}
          onClose={() => setShowVersions(false)}
          onRestore={restoreVersion}
          onView={(versionId) => api.getAgentWorkflowVersion(agentSlug, workflowSlug, versionId)}
        />
      )}
    </>
  );
}

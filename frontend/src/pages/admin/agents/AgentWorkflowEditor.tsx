import { useCallback, useEffect, useState } from "react";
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
  Bot,
  History,
  Loader2,
  Plus,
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
  definition: {
    input_schema: [{ name: "query", description: "" }],
    nodes: [makeStep(t, 0)],
    edges: [],
    output: "{{step_1.output}}",
  },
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
      definition: workflow.definition,
    };
  }
  return makeEmptyWorkflow(t);
};

export default function AgentWorkflowEditor({ agentSlug, workflowSlug, agents }: Props) {
  const { t } = useTranslation("adminAgents");
  const [workflow, setWorkflow] = useState<AgentWorkflow | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [publishing, setPublishing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [isEditing, setIsEditing] = useState(false);
  const [editing, setEditing] = useState<EditingDraft | null>(null);
  const [showPublishModal, setShowPublishModal] = useState(false);
  const [publishNotes, setPublishNotes] = useState("");
  const [showVersions, setShowVersions] = useState(false);
  const [versions, setVersions] = useState<AgentWorkflowVersion[]>([]);
  const [restoring, setRestoring] = useState(false);
  const [editorTab, setEditorTab] = useState<"overview" | "workflow">("workflow");

  const refresh = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await api.getAgentWorkflow(agentSlug, workflowSlug);
      setWorkflow(data);
    } catch (e: unknown) {
      if (e instanceof ApiError && e.status === 404) {
        // A freshly-chosen workflow slug has no row yet -- go straight into
        // the empty draft form instead of treating this as a load failure.
        setWorkflow(null);
        setEditing(makeEmptyWorkflow(t));
        setIsEditing(true);
      } else {
        setError((e as Error).message);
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

  const startCreate = () => {
    setEditing(makeEmptyWorkflow(t));
    setIsEditing(true);
    setEditorTab("workflow");
  };

  const startEdit = () => {
    if (!workflow) return;
    const base = draftFromWorkflow(workflow, t);
    setEditing({ ...base, definition: { ...base.definition, nodes: [...base.definition.nodes], edges: [...base.definition.edges] } });
    setIsEditing(true);
    setEditorTab("workflow");
  };

  const handleWorkflowChange = useCallback((next: AgentWorkflow | AgentWorkflowUpsert) => {
    setEditing(next as EditingDraft);
  }, []);

  const closeEditor = () => {
    setIsEditing(false);
    setEditing(null);
    setError(null);
  };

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
      setShowPublishModal(false);
      closeEditor();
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
      closeEditor();
    } catch (e: unknown) {
      setError((e as Error).message);
    }
  };

  const remove = async () => {
    setError(null);
    try {
      await api.deleteAgentWorkflow(agentSlug, workflowSlug);
      setWorkflow(null);
      closeEditor();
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
      setShowVersions(false);
      closeEditor();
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

  const addInputSchemaEntry = () => {
    setEditing((prev) =>
      prev
        ? {
            ...prev,
            definition: {
              ...prev.definition,
              input_schema: [...prev.definition.input_schema, { name: "", description: "" }],
            },
          }
        : prev
    );
  };

  const updateInputSchemaEntry = (index: number, field: "name" | "description", value: string) => {
    setEditing((prev) =>
      prev
        ? {
            ...prev,
            definition: {
              ...prev.definition,
              input_schema: prev.definition.input_schema.map((entry, i) =>
                i === index ? { ...entry, [field]: value } : entry
              ),
            },
          }
        : prev
    );
  };

  const removeInputSchemaEntry = (index: number) => {
    setEditing((prev) =>
      prev
        ? {
            ...prev,
            definition: {
              ...prev.definition,
              input_schema: prev.definition.input_schema.filter((_, i) => i !== index),
            },
          }
        : prev
    );
  };

  if (loading) {
    return (
      <div className="flex items-center justify-center py-10 text-tertiary">
        <Loader2 className="h-4 w-4 animate-spin" />
      </div>
    );
  }

  return (
    <>
      <div className="space-y-4">
        {error && !isEditing && (
          <div className="bg-danger-soft border border-danger/30 text-danger text-sm px-4 py-3 rounded-xl flex items-center gap-2">
            <span className="h-1.5 w-1.5 rounded-full bg-danger shrink-0" />
            {error}
          </div>
        )}

        {!workflow && (
          <div className="rounded-2xl border border-line/60 bg-card p-6 text-center shadow-sm backdrop-blur-sm">
            <div className="mx-auto mb-3 flex h-12 w-12 items-center justify-center rounded-2xl bg-hover ring-1 ring-line/60">
              <Bot className="h-6 w-6 text-tertiary" />
            </div>
            <p className="mb-3 text-sm text-tertiary">{t("workflowEditor.noWorkflowYet")}</p>
            <button
              onClick={startCreate}
              className="inline-flex items-center gap-1.5 text-xs bg-gradient-to-br from-brand to-violet-600 hover:from-brand-hover hover:to-violet-500 px-2.5 py-1.5 rounded-lg font-medium text-white transition shadow-lg shadow-brand/15"
            >
              <Plus className="h-3 w-3" />
              {t("workflowEditor.buildAWorkflow")}
            </button>
          </div>
        )}

        {workflow && (
          <div
            onClick={startEdit}
            className="group flex items-center justify-between rounded-xl border border-line/60 bg-card px-3 py-3 cursor-pointer transition-all duration-200 hover:bg-hover"
          >
            <div className="flex items-center gap-3 min-w-0">
              {workflow.enabled ? (
                <ToggleRight className="h-5 w-5 text-success shrink-0" />
              ) : (
                <ToggleLeft className="h-5 w-5 text-tertiary shrink-0" />
              )}
              <div className="min-w-0">
                <div className="text-sm font-medium text-primary truncate">{workflow.name || t("workflowEditor.newWorkflow")}</div>
                <div className="text-xs text-tertiary truncate">{workflow.description || t("workflowEditor.noDescription")}</div>
              </div>
            </div>
            <div className="flex items-center gap-2 shrink-0">
              {hasDraftPending && (
                <span className="rounded-full bg-warning-soft px-2 py-0.5 text-[10px] font-medium uppercase tracking-wide text-warning">
                  {t("workflowEditor.draftPending")}
                </span>
              )}
              <span className="text-[10px] font-medium uppercase tracking-wide text-tertiary">
                {!workflow.is_published
                  ? t("workflowEditor.neverPublished")
                  : workflow.enabled
                    ? t("workflowEditor.active")
                    : t("workflowEditor.inactive")}
              </span>
              <button
                onClick={(e) => {
                  e.stopPropagation();
                  remove();
                }}
                className="rounded-lg p-1.5 text-tertiary hover:text-danger hover:bg-danger-soft transition"
                title={t("workflowEditor.deleteWorkflowTooltip")}
              >
                <Trash2 className="h-3.5 w-3.5" />
              </button>
            </div>
          </div>
        )}

        {workflow?.last_run_at && (
          <div className="rounded-xl border border-line/60 bg-card px-3 py-2 text-xs text-tertiary">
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

      {isEditing && editing && (
        <div className="fixed inset-0 z-[90] flex flex-col bg-canvas animate-fade-in">
          <div className="flex items-center gap-4 border-b border-line/60 px-6 py-4 bg-canvas backdrop-blur-sm">
            <button
              onClick={closeEditor}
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
              <button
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
              <button
                onClick={openVersions}
                className="rounded-xl border border-line/60 bg-card p-2 text-secondary transition hover:bg-hover"
                title={t("workflowEditor.versionsButtonTooltip")}
              >
                <History className="h-4 w-4" />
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
              className="flex items-center gap-1.5 rounded-xl bg-gradient-to-br from-brand to-violet-600 hover:from-brand-hover hover:to-violet-500 px-4 py-2 text-sm font-medium text-white transition shadow-lg shadow-brand/15"
            >
              <Rocket className="h-4 w-4" />
              {t("workflowEditor.publish")}
            </button>

            <button
              onClick={closeEditor}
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

            <div className="border-b border-line/60 px-6 py-3 bg-canvas">
              <div className="flex items-center justify-between">
                <span className="text-xs font-medium text-secondary">{t("workflowEditor.inputSchemaLabel")}</span>
                <button
                  onClick={addInputSchemaEntry}
                  className="flex items-center gap-1 rounded-lg border border-line bg-card px-2.5 py-1.5 text-xs text-secondary transition hover:bg-hover"
                >
                  <Plus className="h-3 w-3" />
                  {t("workflowEditor.add")}
                </button>
              </div>
              <div className="mt-2 space-y-2">
                {editing.definition.input_schema.map((entry, index) => (
                  <div key={index} className="flex gap-2">
                    <input
                      value={entry.name}
                      onChange={(e) => updateInputSchemaEntry(index, "name", e.target.value)}
                      placeholder={t("workflowEditor.inputSchemaNamePlaceholder")}
                      className="w-1/3 rounded-lg border border-line bg-card px-2 py-1.5 text-xs text-primary outline-none"
                    />
                    <input
                      value={entry.description || ""}
                      onChange={(e) => updateInputSchemaEntry(index, "description", e.target.value)}
                      placeholder={t("workflowEditor.inputSchemaDescriptionPlaceholder")}
                      className="flex-1 rounded-lg border border-line bg-card px-2 py-1.5 text-xs text-primary outline-none"
                    />
                    <button
                      onClick={() => removeInputSchemaEntry(index)}
                      className="shrink-0 rounded-lg border border-line bg-card px-2 text-tertiary transition hover:bg-hover hover:text-danger"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                ))}
              </div>
            </div>
          </div>

          <div className="flex-1 min-h-0 p-4" hidden={editorTab !== "workflow"}>
            <WorkflowDiagramEditor
              workflowKey={agentSlug}
              agentSlug={agentSlug}
              agents={agents}
              workflow={editing}
              onChange={handleWorkflowChange}
              onTestRun={(input) => api.testRunAgentWorkflow(agentSlug, workflowSlug, { definition: editing.definition, input })}
            />
          </div>
        </div>
      )}

      {showPublishModal && (
        <div className="animate-fade-in fixed inset-0 z-[120] flex items-center justify-center bg-black/70 p-4 backdrop-blur-sm">
          <div className="animate-scale-in w-full max-w-sm space-y-4 rounded-2xl border border-line bg-canvas p-6 shadow-2xl">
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
                className="flex items-center gap-1.5 rounded-lg bg-brand px-4 py-2 text-sm font-medium text-white transition hover:bg-brand-hover disabled:opacity-50"
              >
                {publishing ? <Loader2 className="h-4 w-4 animate-spin" /> : <Rocket className="h-4 w-4" />}
                {publishing ? t("workflowEditor.publishing") : t("workflowEditor.publish")}
              </button>
            </div>
          </div>
        </div>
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

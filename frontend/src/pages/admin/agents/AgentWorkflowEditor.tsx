import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import type { TFunction } from "i18next";
import {
  api,
  type AgentSetting,
  type AgentWorkflow,
  type AgentWorkflowCreate,
  type AgentWorkflowUpdate,
  type WorkflowNode,
} from "@/lib/api";
import {
  ArrowLeft,
  Loader2,
  Plus,
  Save,
  Trash2,
  ToggleLeft,
  ToggleRight,
  Bot,
  WandSparkles,
  X,
} from "lucide-react";
import WorkflowDiagramEditor from "@/pages/admin/agents/WorkflowDiagramEditor";

interface Props {
  agentSlug: string;
  agents: AgentSetting[];
}

const makeEmptyWorkflow = (t: TFunction): AgentWorkflowCreate => ({
  name: t("workflowEditor.newWorkflow"),
  description: "",
  enabled: false,
  definition: {
    input_schema: ["query"],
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

export default function AgentWorkflowEditor({ agentSlug, agents }: Props) {
  const { t } = useTranslation("adminAgents");
  const [workflows, setWorkflows] = useState<AgentWorkflow[]>([]);
  const [, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [selectedWorkflowId, setSelectedWorkflowId] = useState<string | null>(null);
  const [editing, setEditing] = useState<AgentWorkflow | AgentWorkflowCreate | null>(null);
  const [showCreate, setShowCreate] = useState(false);

  const refresh = async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await api.listAgentWorkflows(agentSlug);
      setWorkflows(data);
      if (selectedWorkflowId) {
        const stillExists = data.find((w) => w.id === selectedWorkflowId);
        if (!stillExists) {
          setSelectedWorkflowId(null);
          setEditing(null);
        }
      }
    } catch (e: unknown) {
      setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    refresh();
  }, [agentSlug]);

  const startCreate = () => {
    setShowCreate(true);
    setEditing(makeEmptyWorkflow(t));
    setSelectedWorkflowId(null);
  };

  const startEdit = (wf: AgentWorkflow) => {
    setShowCreate(false);
    setSelectedWorkflowId(wf.id);
    setEditing({ ...wf, definition: { ...wf.definition, nodes: [...wf.definition.nodes], edges: [...wf.definition.edges] } });
  };

  const handleWorkflowChange = useCallback((next: AgentWorkflow | AgentWorkflowCreate) => {
    setEditing(next);
  }, []);

  const closeEditor = () => {
    setShowCreate(false);
    setEditing(null);
    setSelectedWorkflowId(null);
    setError(null);
  };

  const save = async () => {
    if (!editing) return;
    setSaving(true);
    setError(null);
    try {
      if (showCreate) {
        const created = await api.createAgentWorkflow(agentSlug, editing as AgentWorkflowCreate);
        setShowCreate(false);
        setSelectedWorkflowId(created.id);
        setEditing(created);
      } else if (selectedWorkflowId && "id" in editing) {
        const updated = await api.updateAgentWorkflow(agentSlug, selectedWorkflowId, editing as AgentWorkflowUpdate);
        setEditing(updated);
      }
      await refresh();
      closeEditor();
    } catch (e: unknown) {
      setError((e as Error).message);
    } finally {
      setSaving(false);
    }
  };

  const remove = async (id: string) => {
    setError(null);
    try {
      await api.deleteAgentWorkflow(agentSlug, id);
      if (selectedWorkflowId === id) {
        closeEditor();
      }
      await refresh();
    } catch (e: unknown) {
      setError((e as Error).message);
    }
  };

  const toggleEnabled = async (wf: AgentWorkflow) => {
    setError(null);
    try {
      await api.updateAgentWorkflow(agentSlug, wf.id, { enabled: !wf.enabled });
      await refresh();
    } catch (e: unknown) {
      setError((e as Error).message);
    }
  };

  const updateMeta = (field: "name" | "description", value: string) => {
    setEditing((prev) => (prev ? { ...prev, [field]: value } : prev));
  };

  const toggleWorkflowEnabled = () => {
    setEditing((prev) => {
      if (!prev) return prev;
      if ("enabled" in prev) {
        return { ...prev, enabled: !prev.enabled };
      }
      return prev;
    });
  };

  const isEditing = editing !== null;

  return (
    <>
      {/* Workflow list — stays in the agent page */}
      <div className="space-y-4">
        {error && !isEditing && (
          <div className="bg-danger-soft border border-danger/30 text-danger text-sm px-4 py-3 rounded-xl flex items-center gap-2">
            <span className="h-1.5 w-1.5 rounded-full bg-danger shrink-0" />
            {error}
          </div>
        )}

        <div className="flex items-center justify-between">
          <h3 className="text-sm font-semibold text-primary">{t("workflowEditor.workflowsTitle")}</h3>
          <button
            onClick={startCreate}
            className="flex items-center gap-1.5 text-xs bg-gradient-to-br from-brand to-violet-600 hover:from-brand-hover hover:to-violet-500 px-2.5 py-1.5 rounded-lg font-medium text-white transition shadow-lg shadow-brand/15"
          >
            <Plus className="h-3 w-3" />
            {t("workflowEditor.newWorkflow")}
          </button>
        </div>

        {workflows.length === 0 && !showCreate && (
          <div className="rounded-2xl border border-line/60 bg-card p-6 text-center shadow-sm backdrop-blur-sm">
            <div className="mx-auto mb-3 flex h-12 w-12 items-center justify-center rounded-2xl bg-hover ring-1 ring-line/60">
              <Bot className="h-6 w-6 text-tertiary" />
            </div>
            <p className="text-sm text-tertiary">{t("workflowEditor.noWorkflowsYet")}</p>
          </div>
        )}

        <div className="space-y-2">
          {workflows.map((wf) => (
            <div
              key={wf.id}
              onClick={() => startEdit(wf)}
              className="group flex items-center justify-between rounded-xl border border-line/60 bg-card px-3 py-3 cursor-pointer transition-all duration-200 hover:border-line/60 hover:bg-hover"
            >
              <div className="flex items-center gap-3 min-w-0">
                <button
                  onClick={(e) => {
                    e.stopPropagation();
                    toggleEnabled(wf);
                  }}
                  className="shrink-0"
                  title={wf.enabled ? t("workflowEditor.enabled") : t("workflowEditor.disabled")}
                >
                  {wf.enabled ? (
                    <ToggleRight className="h-5 w-5 text-success" />
                  ) : (
                    <ToggleLeft className="h-5 w-5 text-tertiary" />
                  )}
                </button>
                <div className="min-w-0">
                  <div className="text-sm font-medium text-primary truncate">{wf.name}</div>
                  <div className="text-xs text-tertiary truncate">{wf.description || t("workflowEditor.noDescription")}</div>
                </div>
              </div>
              <div className="flex items-center gap-2 shrink-0">
                <span className="text-[10px] font-medium uppercase tracking-wide text-tertiary group-hover:text-tertiary transition">
                  {wf.enabled ? t("workflowEditor.active") : t("workflowEditor.inactive")}
                </span>
                <button
                  onClick={(e) => {
                    e.stopPropagation();
                    remove(wf.id);
                  }}
                  className="rounded-lg p-1.5 text-tertiary hover:text-danger hover:bg-danger-soft transition"
                  title={t("workflowEditor.deleteWorkflowTooltip")}
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </button>
              </div>
            </div>
          ))}
        </div>
      </div>

      {/* Full-screen workflow configuration overlay */}
      {isEditing && (
        <div className="fixed inset-0 z-[90] flex flex-col bg-canvas animate-fade-in">
          {/* Header bar */}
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
                {"enabled" in editing && editing.enabled ? (
                  <ToggleRight className="h-5 w-5 text-success" />
                ) : (
                  <ToggleLeft className="h-5 w-5 text-tertiary" />
                )}
                <span className="text-xs font-medium text-secondary">
                  {"enabled" in editing && editing.enabled ? t("workflowEditor.enabled") : t("workflowEditor.disabled")}
                </span>
              </button>
            </div>

            <button
              onClick={save}
              disabled={saving}
              className="flex items-center gap-1.5 rounded-xl bg-gradient-to-br from-brand to-violet-600 hover:from-brand-hover hover:to-violet-500 px-4 py-2 text-sm font-medium text-white transition disabled:opacity-50 shadow-lg shadow-brand/15"
            >
              {saving ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}
              {saving ? t("workflowEditor.saving") : t("workflowEditor.saveAndClose")}
            </button>

            <button
              onClick={closeEditor}
              className="rounded-xl p-2 text-tertiary hover:bg-hover hover:text-secondary transition"
              aria-label={t("workflowEditor.close")}
            >
              <X className="h-5 w-5" />
            </button>
          </div>

          {/* Description bar */}
          <div className="flex items-center gap-3 border-b border-line/60 px-6 py-3 bg-canvas">
            <span className="text-xs font-medium text-tertiary shrink-0">{t("workflowEditor.descriptionLabel")}</span>
            <input
              value={editing.description || ""}
              onChange={(e) => updateMeta("description", e.target.value)}
              placeholder={t("workflowEditor.descriptionPlaceholder")}
              className="flex-1 rounded-xl border border-line/60 bg-card px-3 py-1.5 text-sm text-secondary outline-none transition focus:border-brand/40 focus:ring-2 focus:ring-brand/10"
            />
          </div>

          {/* Error */}
          {error && (
            <div className="mx-6 mt-3 bg-danger-soft border border-danger/30 text-danger text-sm px-4 py-3 rounded-xl flex items-center gap-2">
              <span className="h-1.5 w-1.5 rounded-full bg-danger shrink-0" />
              {error}
            </div>
          )}

          {/* Diagram editor — fills remaining space */}
          <div className="flex-1 min-h-0 p-4">
            <WorkflowDiagramEditor
              workflowKey={selectedWorkflowId ?? (showCreate ? "new-workflow" : "workflow")}
              agentSlug={agentSlug}
              agents={agents}
              workflow={editing}
              onChange={handleWorkflowChange}
            />
          </div>
        </div>
      )}
    </>
  );
}

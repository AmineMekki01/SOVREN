import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Plus } from "lucide-react";
import { api, type AgentWorkflowSummary } from "@/lib/api";
import { formatDateTime } from "./agentUtils";

const SLUG_PATTERN = /^[a-z][a-z0-9_-]*$/;

interface Props {
  agentSlug: string;
  onSelect: (workflowSlug: string) => void;
  onCreateNew: (workflowSlug: string) => void;
}

export default function AgentWorkflowsListPage({ agentSlug, onSelect, onCreateNew }: Props) {
  const { t } = useTranslation("adminAgents");
  const [workflows, setWorkflows] = useState<AgentWorkflowSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [creating, setCreating] = useState(false);
  const [newSlug, setNewSlug] = useState("");

  useEffect(() => {
    setLoading(true);
    api.listAgentWorkflows(agentSlug).then(setWorkflows).finally(() => setLoading(false));
  }, [agentSlug]);

  const slugValid = SLUG_PATTERN.test(newSlug) && !workflows.some((w) => w.slug === newSlug);

  if (loading) {
    return <div className="text-sm text-tertiary">{t("workflowsList.loading")}</div>;
  }

  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between">
        <span className="text-xs font-medium text-secondary">{t("workflowsList.title")}</span>
        {!creating && (
          <button
            onClick={() => setCreating(true)}
            className="flex items-center gap-1.5 rounded-lg bg-brand px-3 py-2 text-xs font-medium text-white transition hover:bg-brand-hover"
          >
            <Plus className="h-3.5 w-3.5" />
            {t("workflowsList.newWorkflow")}
          </button>
        )}
      </div>

      {creating && (
        <div className="flex items-center gap-2 rounded-lg border border-line bg-card p-3">
          <input
            autoFocus
            value={newSlug}
            onChange={(e) => setNewSlug(e.target.value)}
            placeholder={t("workflowsList.newWorkflowSlugPlaceholder")}
            className="flex-1 rounded-lg border border-line bg-canvas px-3 py-2 text-sm text-primary outline-none"
          />
          <button
            disabled={!slugValid}
            onClick={() => onCreateNew(newSlug)}
            className="rounded-lg bg-brand px-3 py-2 text-xs font-medium text-white disabled:opacity-40"
          >
            {t("workflowsList.create")}
          </button>
          <button
            onClick={() => { setCreating(false); setNewSlug(""); }}
            className="rounded-lg border border-line bg-card px-3 py-2 text-xs text-secondary"
          >
            {t("workflowsList.cancel")}
          </button>
        </div>
      )}

      {workflows.length === 0 && !creating ? (
        <div className="rounded-lg border border-dashed border-line px-4 py-6 text-center text-sm text-tertiary">
          {t("workflowsList.empty")}
        </div>
      ) : (
        <div className="space-y-2">
          {workflows.map((w) => (
            <button
              key={w.id}
              onClick={() => onSelect(w.slug)}
              className="flex w-full items-center justify-between rounded-lg border border-line bg-card px-4 py-3 text-left transition hover:bg-hover"
            >
              <div>
                <div className="text-sm font-medium text-primary">{w.name || w.slug}</div>
                <div className="text-[11px] text-tertiary">
                  {w.is_published ? t("workflowsList.published") : t("workflowsList.draftOnly")}
                  {w.enabled ? ` · ${t("workflowsList.enabled")}` : ""}
                  {w.last_run_at ? ` · ${t("workflowsList.lastRun")}: ${formatDateTime(w.last_run_at)}` : ""}
                </div>
              </div>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

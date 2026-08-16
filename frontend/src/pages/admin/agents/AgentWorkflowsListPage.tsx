import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Plus, Workflow } from "lucide-react";
import { api, type AgentWorkflowSummary } from "@/lib/api";
import { formatDateTime } from "./agentUtils";
import Button from "@/components/ui/Button";
import Input from "@/components/ui/Input";
import Tag from "@/components/ui/Tag";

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
  const [error, setError] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const [newSlug, setNewSlug] = useState("");

  const load = () => {
    setLoading(true);
    setError(null);
    api.listAgentWorkflows(agentSlug)
      .then(setWorkflows)
      .catch((e: any) => setError(t("workflowsList.loadFailed", { message: e.message || "Unknown error" })))
      .finally(() => setLoading(false));
  };

  useEffect(load, [agentSlug]);

  const slugValid = SLUG_PATTERN.test(newSlug) && !workflows.some((w) => w.slug === newSlug);

  if (loading) {
    return <div className="text-sm text-tertiary">{t("workflowsList.loading")}</div>;
  }

  if (error) {
    return (
      <div className="max-w-[920px] space-y-3">
        <div className="flex items-center gap-2 border border-danger/30 bg-danger-soft px-4 py-3 text-sm text-danger">
          <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-danger" />
          {error}
        </div>
        <Button variant="secondary" size="sm" onClick={load}>
          {t("workflowsList.retry")}
        </Button>
      </div>
    );
  }

  return (
    <div className="max-w-[920px] space-y-3">
      <div className="flex items-baseline justify-between">
        <p className="eyebrow">{t("workflowsList.title")} · {workflows.length}</p>
        {!creating && (
          <Button variant="secondary" size="sm" onClick={() => setCreating(true)}>
            <Plus className="h-3.5 w-3.5" />
            {t("workflowsList.newWorkflow")}
          </Button>
        )}
      </div>

      {creating && (
        <div className="flex items-center gap-2 border border-line bg-card p-3">
          <Input
            autoFocus
            value={newSlug}
            onChange={(e) => setNewSlug(e.target.value)}
            placeholder={t("workflowsList.newWorkflowSlugPlaceholder")}
            className="flex-1"
          />
          <Button variant="primary" size="sm" disabled={!slugValid} onClick={() => onCreateNew(newSlug)}>
            {t("workflowsList.create")}
          </Button>
          <Button
            variant="secondary"
            size="sm"
            onClick={() => {
              setCreating(false);
              setNewSlug("");
            }}
          >
            {t("workflowsList.cancel")}
          </Button>
        </div>
      )}

      {workflows.length === 0 && !creating ? (
        <div className="border border-dashed border-line py-10 text-center">
          <Workflow className="mx-auto mb-2 h-8 w-8 text-tertiary" />
          <p className="text-sm text-tertiary">{t("workflowsList.empty")}</p>
        </div>
      ) : (
        <div className="border border-line">
          {workflows.map((w) => (
            <button
              key={w.id}
              onClick={() => onSelect(w.slug)}
              className="flex w-full items-center gap-3 border-t border-line px-3 py-2.5 text-left text-sm transition first:border-t-0 hover:bg-hover"
            >
              <Workflow className="h-3.5 w-3.5 shrink-0 text-brand" />
              <div className="min-w-0 flex-1">
                <p className="truncate font-medium text-primary">{w.name || w.slug}</p>
                <p className="truncate text-xs text-tertiary">
                  {w.last_run_at ? `${t("workflowsList.lastRun")}: ${formatDateTime(w.last_run_at)}` : t("workflowsList.neverRun")}
                </p>
              </div>
              <div className="flex shrink-0 items-center gap-1.5">
                {w.enabled && <Tag variant="success">{t("workflowsList.enabled")}</Tag>}
                <Tag variant={w.is_published ? "accent" : "neutral"}>
                  {w.is_published ? t("workflowsList.published") : t("workflowsList.draftOnly")}
                </Tag>
              </div>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

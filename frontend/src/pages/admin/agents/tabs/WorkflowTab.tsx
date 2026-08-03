import { useState } from "react";
import { useTranslation } from "react-i18next";
import { ArrowLeft } from "lucide-react";
import type { AgentSetting } from "@/lib/api";
import AgentWorkflowEditor from "@/pages/admin/agents/AgentWorkflowEditor";
import AgentWorkflowsListPage from "@/pages/admin/agents/AgentWorkflowsListPage";

interface Props {
  selected: AgentSetting;
  agents: AgentSetting[];
}

export default function WorkflowTab({ selected, agents }: Props) {
  const { t } = useTranslation("adminAgents");
  const [activeWorkflowSlug, setActiveWorkflowSlug] = useState<string | null>(null);

  return (
    <div className="space-y-4">
      <div>
        <h3 className="text-sm font-medium text-secondary mb-1">{t("workflowTab.title")}</h3>
        <p className="text-xs text-tertiary">{t("workflowTab.description")}</p>
      </div>
      {activeWorkflowSlug ? (
        <>
          <button
            onClick={() => setActiveWorkflowSlug(null)}
            className="flex items-center gap-1 text-xs text-secondary hover:text-primary"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            {t("workflowsList.backToList")}
          </button>
          <AgentWorkflowEditor agentSlug={selected.slug} workflowSlug={activeWorkflowSlug} agents={agents} />
        </>
      ) : (
        <AgentWorkflowsListPage
          agentSlug={selected.slug}
          onSelect={setActiveWorkflowSlug}
          onCreateNew={setActiveWorkflowSlug}
        />
      )}
    </div>
  );
}

import { useTranslation } from "react-i18next";
import type { AgentSetting } from "@/lib/api";
import AgentWorkflowEditor from "@/pages/admin/agents/AgentWorkflowEditor";

interface Props {
  selected: AgentSetting;
  agents: AgentSetting[];
}

export default function WorkflowTab({ selected, agents }: Props) {
  const { t } = useTranslation("adminAgents");
  return (
    <div className="space-y-4">
      <div>
        <h3 className="text-sm font-medium text-secondary mb-1">{t("workflowTab.title")}</h3>
        <p className="text-xs text-tertiary">{t("workflowTab.description")}</p>
      </div>
      <AgentWorkflowEditor agentSlug={selected.slug} agents={agents} />
    </div>
  );
}

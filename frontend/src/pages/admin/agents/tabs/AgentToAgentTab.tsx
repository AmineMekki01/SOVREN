import { useTranslation } from "react-i18next";
import type { AgentSetting, AgentSettingCreate } from "@/lib/api";
import AgentWorkflowEditor from "@/pages/admin/agents/AgentWorkflowEditor";

interface Props {
  selected: AgentSetting;
  setSelected: (a: AgentSetting) => void;
  agents: AgentSetting[];
  toggleRoute: (agent: AgentSetting | AgentSettingCreate, slug: string) => void;
}

export default function AgentToAgentTab({ selected, setSelected, agents, toggleRoute }: Props) {
  const { t } = useTranslation("adminAgents");
  return (
    <div className="space-y-6">
      <label className="flex items-center gap-2 cursor-pointer rounded-lg border border-line bg-canvas px-3 py-2.5">
        <input
          type="checkbox"
          checked={selected.is_router || false}
          onChange={(e) => setSelected({ ...selected, is_router: e.target.checked, is_orchestrator: false })}
          className="accent-warning"
        />
        <span>
          <span className="block text-sm font-medium text-primary">{t("agentToAgentTab.enableRouting")}</span>
          <span className="block text-xs text-tertiary">
            {t("agentToAgentTab.routingDescription")}
          </span>
        </span>
      </label>

      {selected.is_router && (
        <div className="block">
          <span className="text-xs font-medium text-secondary">{t("agentToAgentTab.routesTo")}</span>
          <div className="mt-1 space-y-1 max-h-48 overflow-y-auto bg-canvas border border-line rounded-lg px-3 py-2">
            {agents
              .filter((a) => a.slug !== selected.slug)
              .map((a) => {
                const checked = (selected.routes_to || []).includes(a.slug);
                return (
                  <label key={a.slug} className="flex items-center gap-2 text-sm text-secondary cursor-pointer hover:bg-hover rounded-md px-1 py-0.5 transition">
                    <input
                      type="checkbox"
                      checked={checked}
                      onChange={() => toggleRoute(selected, a.slug)}
                      className="accent-warning"
                    />
                    <span>{a.name || a.slug}</span>
                    <span className="text-xs text-tertiary">@{a.slug}</span>
                  </label>
                );
              })}
            {agents.length <= 1 && (
              <p className="text-xs text-tertiary">{t("agentToAgentTab.noOtherAgentsToRoute")}</p>
            )}
          </div>
        </div>
      )}

      <label className="flex items-center gap-2 cursor-pointer rounded-lg border border-line bg-canvas px-3 py-2.5">
        <input
          type="checkbox"
          checked={selected.is_orchestrator || false}
          onChange={(e) => setSelected({ ...selected, is_orchestrator: e.target.checked, is_router: false })}
          className="accent-violet-500"
        />
        <span>
          <span className="block text-sm font-medium text-primary">{t("agentToAgentTab.enableOrchestration")}</span>
          <span className="block text-xs text-tertiary">
            {t("agentToAgentTab.orchestrationDescription")}
          </span>
        </span>
      </label>

      {selected.is_orchestrator && (
        <div className="block">
          <span className="text-xs font-medium text-secondary">{t("agentToAgentTab.childAgents")}</span>
          <div className="mt-1 space-y-1 max-h-48 overflow-y-auto bg-canvas border border-line rounded-lg px-3 py-2">
            {agents
              .filter((a) => a.slug !== selected.slug)
              .map((a) => {
                const checked = (selected.routes_to || []).includes(a.slug);
                return (
                  <label key={a.slug} className="flex items-center gap-2 text-sm text-secondary cursor-pointer hover:bg-hover rounded-md px-1 py-0.5 transition">
                    <input
                      type="checkbox"
                      checked={checked}
                      onChange={() => toggleRoute(selected, a.slug)}
                      className="accent-violet-500"
                    />
                    <span>{a.name || a.slug}</span>
                    <span className="text-xs text-tertiary">@{a.slug}</span>
                  </label>
                );
              })}
            {agents.length <= 1 && (
              <p className="text-xs text-tertiary">{t("agentToAgentTab.noOtherAgents")}</p>
            )}
          </div>
        </div>
      )}

      <div className="border-t border-line pt-4">
        <h3 className="text-sm font-medium text-secondary mb-1">{t("agentToAgentTab.workflows")}</h3>
        <p className="text-xs text-tertiary mb-3">
          {t("agentToAgentTab.workflowsDescription")}
        </p>
        <AgentWorkflowEditor agentSlug={selected.slug} agents={agents} />
      </div>
    </div>
  );
}

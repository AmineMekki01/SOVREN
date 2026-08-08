import { useTranslation } from "react-i18next";
import type { AgentSetting, AgentSettingCreate } from "@/lib/api";

interface Props {
  selected: AgentSetting;
  setSelected: (a: AgentSetting) => void;
  agents: AgentSetting[];
  toggleRoute: (agent: AgentSetting | AgentSettingCreate, slug: string) => void;
}

type Mode = "alone" | "routes" | "supervises";

export default function RoutingTab({ selected, setSelected, agents, toggleRoute }: Props) {
  const { t } = useTranslation("adminAgents");
  const mode: Mode = selected.is_router ? "routes" : selected.is_orchestrator ? "supervises" : "alone";

  const setMode = (next: Mode) => {
    setSelected({
      ...selected,
      is_router: next === "routes",
      is_orchestrator: next === "supervises",
    });
  };

  const otherAgents = agents.filter((a) => a.slug !== selected.slug);

  return (
    <div className="max-w-[760px] space-y-2">
      <label
        className={`flex cursor-pointer gap-3 border p-3 ${mode === "alone" ? "border-2 border-brand bg-brand-soft" : "border-line"}`}
      >
        <input type="radio" checked={mode === "alone"} onChange={() => setMode("alone")} className="mt-0.5 accent-brand" />
        <div>
          <p className="text-sm font-semibold text-primary">{t("agentToAgentTab.aloneTitle")}</p>
          <p className="mt-0.5 text-xs text-secondary">{t("agentToAgentTab.aloneDescription")}</p>
        </div>
      </label>

      <label
        className={`flex cursor-pointer gap-3 border p-3 ${mode === "routes" ? "border-2 border-brand bg-brand-soft" : "border-line"}`}
      >
        <input type="radio" checked={mode === "routes"} onChange={() => setMode("routes")} className="mt-0.5 accent-brand" />
        <div>
          <p className="text-sm font-semibold text-primary">{t("agentToAgentTab.enableRouting")}</p>
          <p className="mt-0.5 text-xs text-secondary">{t("agentToAgentTab.routingDescription")}</p>
        </div>
      </label>

      <label
        className={`flex cursor-pointer gap-3 border p-3 ${mode === "supervises" ? "border-2 border-brand bg-brand-soft" : "border-line"}`}
      >
        <input type="radio" checked={mode === "supervises"} onChange={() => setMode("supervises")} className="mt-0.5 accent-brand" />
        <div>
          <p className="text-sm font-semibold text-primary">{t("agentToAgentTab.enableOrchestration")}</p>
          <p className="mt-0.5 text-xs text-secondary">{t("agentToAgentTab.orchestrationDescription")}</p>
        </div>
      </label>

      {mode !== "alone" && (
        <div className="mt-4 border-l-2 border-line p-3">
          <p className="eyebrow">{mode === "routes" ? t("agentToAgentTab.routesTo") : t("agentToAgentTab.childAgents")}</p>
          <div className="mt-2 max-h-48 space-y-0.5 overflow-y-auto">
            {otherAgents.map((a) => {
              const checked = (selected.routes_to || []).includes(a.slug);
              return (
                <label key={a.slug} className="flex cursor-pointer items-center gap-2 px-1 py-1 text-sm text-secondary transition hover:bg-hover">
                  <input
                    type="checkbox"
                    checked={checked}
                    onChange={() => toggleRoute(selected, a.slug)}
                    className="accent-brand"
                  />
                  <span>{a.name || a.slug}</span>
                  <span className="text-xs text-tertiary">@{a.slug}</span>
                </label>
              );
            })}
            {otherAgents.length === 0 && (
              <p className="text-xs text-tertiary">
                {mode === "routes" ? t("agentToAgentTab.noOtherAgentsToRoute") : t("agentToAgentTab.noOtherAgents")}
              </p>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

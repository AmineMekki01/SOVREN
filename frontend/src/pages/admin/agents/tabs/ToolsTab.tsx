import { useTranslation } from "react-i18next";
import type { AgentSetting, AgentSettingCreate } from "@/lib/api";
import ToolsGrid from "../ToolsGrid";

interface Props {
  selected: AgentSetting;
  setSelected: (a: AgentSetting) => void;
  toggleTool: (agent: AgentSetting | AgentSettingCreate, tool: string) => void;
}

export default function ToolsTab({ selected, setSelected, toggleTool }: Props) {
  const { t } = useTranslation("adminAgents");
  return (
    <div className="max-w-[920px] space-y-4">
      <div>
        <p className="eyebrow">{t("toolsTab.enabledTools")}</p>
        <p className="mt-0.5 text-xs text-tertiary">{t("toolsTab.description")}</p>
      </div>
      <ToolsGrid
        selectedTools={selected.tools || []}
        values={{ web_search_max_results: selected.web_search_max_results, jira_tickets_limit: selected.jira_tickets_limit }}
        onToggle={(tool) => toggleTool(selected, tool)}
        onValueChange={(key, value) => setSelected({ ...selected, [key]: value })}
      />
    </div>
  );
}

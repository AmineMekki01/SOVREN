import { useTranslation } from "react-i18next";
import type { AgentSetting, AgentSettingCreate, Connector } from "@/lib/api";
import ToolsGrid from "../ToolsGrid";

interface Props {
  selected: AgentSetting;
  setSelected: (a: AgentSetting) => void;
  toggleTool: (agent: AgentSetting | AgentSettingCreate, tool: string) => void;
  connectors?: Connector[];
}

export default function ToolsTab({ selected, setSelected, toggleTool, connectors = [] }: Props) {
  const { t } = useTranslation("adminAgents");
  const snowflakeConnectors = connectors.filter((connector) => connector.connector_type === "snowflake");
  const connectedConnectors = selected.connected_connectors ?? [];
  return (
    <div className="max-w-[920px] space-y-4">
      {snowflakeConnectors.length > 0 && (
        <div className="space-y-3 border border-line bg-card p-4">
          <div>
            <p className="eyebrow">{t("toolsTab.snowflakeConnections")}</p>
            <p className="mt-0.5 text-xs text-tertiary">{t("toolsTab.snowflakeDescription")}</p>
          </div>
          <div className="space-y-3">
            {snowflakeConnectors.map((connector) => {
              const checked = connectedConnectors.includes(connector.slug);
              return (
                <div key={connector.id} className="space-y-2">
                  <label className="flex cursor-pointer items-center gap-2 text-sm text-primary">
                    <input
                      type="checkbox"
                      checked={checked}
                      onChange={() => setSelected({
                        ...selected,
                        connected_connectors: checked
                          ? connectedConnectors.filter((slug) => slug !== connector.slug)
                          : [...connectedConnectors, connector.slug],
                      })}
                    />
                    <span className="font-medium">{connector.name}</span>
                    <span className="text-xs text-tertiary">{connector.slug}</span>
                  </label>
                  <div className="ml-6 space-y-1 border-l border-line pl-3 text-xs">
                    <div><span className="font-medium text-primary">{t("toolsTab.snowflakeListTables")}</span><span className="ml-2 text-tertiary">{t("toolsTab.snowflakeListTablesDescription")}</span></div>
                    <div><span className="font-medium text-primary">{t("toolsTab.snowflakeDescribeTable")}</span><span className="ml-2 text-tertiary">{t("toolsTab.snowflakeDescribeTableDescription")}</span></div>
                    <div><span className="font-medium text-primary">{t("toolsTab.snowflakeQuery")}</span><span className="ml-2 text-tertiary">{t("toolsTab.snowflakeQueryDescription")}</span></div>
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}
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

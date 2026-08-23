import { useState } from "react";
import { useTranslation } from "react-i18next";
import type { AgentSetting, AgentSettingCreate, Connector, ToolDefinition } from "@/lib/api";
import Input from "@/components/ui/Input";
import Modal from "@/components/ui/Modal";

interface Props {
  selected: AgentSetting;
  setSelected: (a: AgentSetting) => void;
  toggleTool: (agent: AgentSetting | AgentSettingCreate, tool: string) => void;
  connectors?: Connector[];
  toolDefinitions?: ToolDefinition[];
}

export default function ToolsTab({ selected, setSelected, connectors = [], toolDefinitions = [] }: Props) {
  const { t } = useTranslation("adminAgents");
  const [showToolPicker, setShowToolPicker] = useState(false);
  const catalogTools = toolDefinitions.filter((tool) => tool.is_enabled);
  const [toolSearch, setToolSearch] = useState("");
  const filteredCatalogTools = catalogTools.filter((tool) => {
    const query = toolSearch.trim().toLowerCase();
    return !query || [tool.name, tool.slug, tool.description, tool.category].some((value) => value.toLowerCase().includes(query));
  });
  const selectedToolSlugs = selected.tools ?? [];
  const snowflakeConnectors = connectors.filter((connector) => connector.connector_type === "snowflake");
  const connectedConnectors = selected.connected_connectors ?? [];
  return (
    <div className="max-w-[920px] space-y-4">
      {catalogTools.length > 0 && (
        <div className="space-y-3 border border-line bg-card p-4">
          <div className="flex items-start justify-between gap-3">
            <div>
              <p className="eyebrow">{t("toolsTab.toolCatalog")}</p>
              <p className="mt-0.5 text-xs text-tertiary">{t("toolsTab.toolCatalogDescription")}</p>
            </div>
            <button type="button" onClick={() => { setToolSearch(""); setShowToolPicker(true); }} className="rounded-lg border border-line px-2.5 py-1.5 text-xs font-medium text-secondary hover:bg-hover hover:text-primary">
              {t("toolsTab.addTool")}
            </button>
          </div>
          <div className="space-y-2">
            {catalogTools.filter((tool) => selectedToolSlugs.includes(tool.slug)).map((tool) => (
              <div key={tool.id} className="rounded-lg bg-hover px-3 py-2">
                <div className="flex items-center justify-between gap-3">
                  <span className="text-sm font-medium text-primary">{tool.name}</span>
                  <button type="button" onClick={() => setSelected({ ...selected, tools: selectedToolSlugs.filter((slug) => slug !== tool.slug) })} className="text-xs text-tertiary hover:text-danger">
                    {t("toolsTab.removeTool")}
                  </button>
                </div>
                <p className="mt-0.5 text-xs leading-relaxed text-secondary">{tool.description}</p>
              </div>
            ))}
            {selectedToolSlugs.every((slug) => !catalogTools.some((tool) => tool.slug === slug)) && (
              <p className="text-xs text-tertiary">{t("toolsTab.noToolsSelected")}</p>
            )}
          </div>
          <Modal open={showToolPicker} onClose={() => setShowToolPicker(false)} title={t("toolsTab.toolPickerTitle")} className="max-w-2xl">
            <div className="space-y-3 p-5">
              <Input autoFocus value={toolSearch} onChange={(e) => setToolSearch(e.target.value)} placeholder={t("toolsTab.toolSearchPlaceholder")} />
              <div className="max-h-[min(60vh,420px)] space-y-1 overflow-y-auto">
                {filteredCatalogTools.map((tool) => {
                  const checked = selectedToolSlugs.includes(tool.slug);
                  return (
                    <label key={tool.id} className="flex cursor-pointer gap-3 rounded-lg border border-transparent px-3 py-2.5 hover:border-line hover:bg-hover">
                      <input type="checkbox" checked={checked} onChange={() => setSelected({ ...selected, tools: checked ? selectedToolSlugs.filter((slug) => slug !== tool.slug) : [...selectedToolSlugs, tool.slug] })} />
                      <span className="min-w-0"><span className="block text-sm font-medium text-primary">{tool.name}</span><span className="mt-0.5 block text-xs leading-relaxed text-secondary">{tool.description}</span><span className="mt-1 block text-[10px] text-tertiary">{tool.category} · {tool.read_only ? t("toolsTab.readOnly") : t("toolsTab.writesData")}</span></span>
                    </label>
                  );
                })}
                {filteredCatalogTools.length === 0 && <p className="px-3 py-8 text-center text-sm text-tertiary">{t("toolsTab.noToolsFound")}</p>}
              </div>
            </div>
          </Modal>
        </div>
      )}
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
    </div>
  );
}

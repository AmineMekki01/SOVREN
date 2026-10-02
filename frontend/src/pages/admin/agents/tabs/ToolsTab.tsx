import { useState } from "react";
import { useTranslation } from "react-i18next";
import { api, type AgentSetting, type AgentSettingCreate, type Connector, type ToolDefinition } from "@/lib/api";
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
  const [refreshedTools, setRefreshedTools] = useState<ToolDefinition[] | null>(null);
  const [editingScopeSlug, setEditingScopeSlug] = useState<string | null>(null);
  const [scopeForm, setScopeForm] = useState({ bucket: "", allowedPrefixes: "" });
  const [savingScope, setSavingScope] = useState(false);
  const catalogTools = (refreshedTools ?? toolDefinitions).filter((tool) => tool.is_enabled);
  const [toolSearch, setToolSearch] = useState("");
  const filteredCatalogTools = catalogTools.filter((tool) => {
    const query = toolSearch.trim().toLowerCase();
    return !query || [tool.name, tool.slug, tool.description, tool.category].some((value) => value.toLowerCase().includes(query));
  });
  const selectedToolSlugs = selected.tools ?? [];

  const openScopeEditor = (tool: ToolDefinition) => {
    const scope = tool.resource_scope || {};
    setEditingScopeSlug(tool.slug);
    setScopeForm({
      bucket: String(scope.bucket || ""),
      allowedPrefixes: Array.isArray(scope.allowed_prefixes) ? scope.allowed_prefixes.join(", ") : "",
    });
  };

  const saveScope = async (tool: ToolDefinition) => {
    setSavingScope(true);
    try {
      await api.updateToolDefinition(tool.slug, {
        resource_scope: {
          ...(scopeForm.bucket.trim() ? { bucket: scopeForm.bucket.trim() } : {}),
          allowed_prefixes: scopeForm.allowedPrefixes.split(",").map((v) => v.trim()).filter(Boolean),
        },
      });
      setRefreshedTools(await api.listToolDefinitions());
      setEditingScopeSlug(null);
    } finally {
      setSavingScope(false);
    }
  };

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
                {tool.connector_slug && (
                  <p className="mt-1 text-[11px] text-tertiary">
                    {(() => {
                      const connector = connectors.find((item) => item.slug === tool.connector_slug)?.name ?? tool.connector_slug;
                      const scope = tool.resource_scope || {};
                      const prefixes = Array.isArray(scope.allowed_prefixes) && scope.allowed_prefixes.length > 0
                        ? scope.allowed_prefixes.join(", ")
                        : t("toolsTab.connectorScopePrefixes");
                      if (tool.handler_key?.startsWith("s3_")) {
                        return t("toolsTab.s3Scope", {
                          connector,
                          bucket: scope.bucket || t("toolsTab.connectorScopeBucket"),
                          prefixes,
                        });
                      }
                      if (tool.handler_key === "mcp_tool") {
                        return t("toolsTab.mcpScope", {
                          connector,
                          tool: String(scope.tool_name || tool.slug),
                        });
                      }
                      return t("toolsTab.connectionScope", {
                        connector,
                        tables: Array.isArray(scope.allowed_tables) && scope.allowed_tables.length > 0
                          ? scope.allowed_tables.join(", ")
                          : t("toolsTab.connectorScope"),
                      });
                    })()}
                  </p>
                )}
                {tool.handler_key?.startsWith("s3_") && (
                  editingScopeSlug === tool.slug ? (
                    <div className="mt-2 space-y-2 border-t border-line pt-2">
                      <Input value={scopeForm.bucket} onChange={(e) => setScopeForm({ ...scopeForm, bucket: e.target.value })} placeholder={t("toolsTab.s3BucketPlaceholder")} />
                      <Input value={scopeForm.allowedPrefixes} onChange={(e) => setScopeForm({ ...scopeForm, allowedPrefixes: e.target.value })} placeholder={t("toolsTab.s3PrefixesPlaceholder")} />
                      <p className="text-[11px] text-warning">{t("toolsTab.scopeSharedNote")}</p>
                      <div className="flex gap-2">
                        <button type="button" disabled={savingScope} onClick={() => saveScope(tool)} className="rounded border border-line px-2 py-1 text-xs font-medium text-primary hover:bg-card disabled:opacity-50">
                          {savingScope ? t("toolsTab.savingScope") : t("toolsTab.saveScope")}
                        </button>
                        <button type="button" onClick={() => setEditingScopeSlug(null)} className="text-xs text-tertiary hover:text-primary">
                          {t("toolsTab.cancelScope")}
                        </button>
                      </div>
                    </div>
                  ) : (
                    <button type="button" onClick={() => openScopeEditor(tool)} className="mt-1.5 text-[11px] font-medium text-brand hover:underline">
                      {t("toolsTab.editScope")}
                    </button>
                  )
                )}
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
    </div>
  );
}

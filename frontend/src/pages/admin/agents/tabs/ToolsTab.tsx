import { useState } from "react";
import Button from "@/components/ui/Button";
import Tag from "@/components/ui/Tag";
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
  const [refreshedTools, setRefreshedTools] = useState<{ definitions: ToolDefinition[]; sourceCatalog: ToolDefinition[] } | null>(null);
  const [editingScopeSlug, setEditingScopeSlug] = useState<string | null>(null);
  const [scopeForm, setScopeForm] = useState({ bucket: "", allowedPrefixes: "" });
  const [savingScope, setSavingScope] = useState(false);
  const allTools = refreshedTools?.sourceCatalog === toolDefinitions ? refreshedTools.definitions : toolDefinitions;
  const catalogTools = allTools.filter((tool) => tool.is_enabled);
  const [toolSearch, setToolSearch] = useState("");
  const [pendingSlugs, setPendingSlugs] = useState<string[]>([]);
  const [review, setReview] = useState(false);
  const filteredCatalogTools = catalogTools.filter((tool) => {
    const query = toolSearch.trim().toLowerCase();
    return !query || [tool.name, tool.slug, tool.description, tool.category].some((value) => value.toLowerCase().includes(query));
  });
  const selectedToolSlugs = selected.tools ?? [];
  const pendingTools = pendingSlugs.flatMap((slug) => {
    const tool = catalogTools.find((item) => item.slug === slug);
    return tool && !selectedToolSlugs.includes(slug) ? [tool] : [];
  });
  const closeToolPicker = () => {
    setShowToolPicker(false);
    setPendingSlugs([]);
    setToolSearch("");
    setReview(false);
  };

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
      setRefreshedTools({ definitions: await api.listToolDefinitions(), sourceCatalog: toolDefinitions });
      setEditingScopeSlug(null);
    } finally {
      setSavingScope(false);
    }
  };

  return (
    <div className="max-w-[920px] space-y-4">
        <div className="space-y-3 rounded-[14px] border border-line bg-card p-4">
          <div className="flex items-start justify-between gap-3">
            <div>
              <p className="eyebrow">{t("toolsTab.toolCatalog")} · {selectedToolSlugs.length}</p>
              <p className="mt-0.5 text-xs text-tertiary">{t("toolsTab.toolCatalogDescription")}</p>
            </div>
            <Button type="button" className="shrink-0" onClick={() => { setToolSearch(""); setPendingSlugs([]); setReview(false); setShowToolPicker(true); }}>
              {t("toolsTab.addTool")}
            </Button>
          </div>
          <div className="space-y-2">
            {selectedToolSlugs.map((slug) => {
              const tool = allTools.find((item) => item.slug === slug);
              const name = tool?.name ?? slug;
              return (
              <div key={slug} className="rounded-lg bg-hover px-3 py-2">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <span className="min-w-0 break-words text-sm font-medium text-primary">{name}</span>
                  {(!tool || !tool.is_enabled) && <Tag variant="warning">{t(tool ? "attachmentPicker.disabled" : "attachmentPicker.unavailable")}</Tag>}
                  <Button type="button" variant="ghost" size="sm" aria-label={`${t("toolsTab.removeTool")} ${name}`} onClick={() => setSelected({ ...selected, tools: selectedToolSlugs.filter((item) => item !== slug) })}>
                    {t("toolsTab.removeTool")}
                  </Button>
                </div>
                {tool && <>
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
                </>}
              </div>
              );
            })}
            {selectedToolSlugs.length === 0 && (
              <p className="text-xs text-tertiary">{t("toolsTab.noToolsSelected")}</p>
            )}
          </div>
          <Modal open={showToolPicker} onClose={closeToolPicker} title={t(review ? "toolsTab.reviewTitle" : "toolsTab.toolPickerTitle")} className="flex max-h-[calc(100dvh-2rem)] max-w-2xl flex-col overflow-hidden">
            <div className="flex min-h-0 flex-col">
              <div className="space-y-3 overflow-y-auto p-5">
                {review ? (
                  <>
                    <div className="rounded-lg border border-line bg-hover p-3">
                      <p className="eyebrow">{t("attachmentPicker.targetAgent")}</p>
                      <p className="text-sm font-semibold text-primary">{selected.name || selected.slug}</p>
                      <p className="break-all font-mono text-xs text-tertiary">{selected.slug}</p>
                    </div>
                    <p className="text-sm text-secondary">{t("toolsTab.accessNote")}</p>
                    <div className="divide-y divide-line rounded-lg border border-line">
                      {pendingTools.map((tool) => (
                        <div key={tool.slug} className="px-3 py-2.5">
                          <p className="break-words text-sm font-medium text-primary">{tool.name}</p>
                          <p className="mt-0.5 text-xs text-secondary">{tool.description}</p>
                          <p className="mt-1 text-[11px] text-tertiary">{tool.category} · {tool.read_only ? t("toolsTab.readOnly") : t("toolsTab.writesData")}</p>
                        </div>
                      ))}
                    </div>
                    {pendingTools.length !== pendingSlugs.length && <p className="text-xs text-warning">{t("attachmentPicker.selectionChanged")}</p>}
                    {pendingTools.some((tool) => tool.read_only === false) && <p className="rounded-lg border border-warning/30 bg-warning-soft p-3 text-xs leading-relaxed text-warning">{t("toolsTab.writeWarning")}</p>}
                    <p className="text-xs leading-relaxed text-tertiary">{t("attachmentPicker.editorSavePublishNote")}</p>
                  </>
                ) : (
                  <>
                    <Input autoFocus aria-label={t("toolsTab.toolSearchPlaceholder")} value={toolSearch} onChange={(e) => setToolSearch(e.target.value)} placeholder={t("toolsTab.toolSearchPlaceholder")} />
                    <p className="text-xs text-tertiary">{t("attachmentPicker.selectionHint")}</p>
                    <div className="space-y-1">
                      {filteredCatalogTools.map((tool) => {
                        const alreadyAdded = selectedToolSlugs.includes(tool.slug);
                        return (
                          <label key={tool.id} className={`flex gap-3 rounded-lg border border-line px-3 py-2.5 ${alreadyAdded ? "opacity-60" : "cursor-pointer hover:bg-hover"}`}>
                            <input type="checkbox" aria-label={tool.name} checked={alreadyAdded || pendingSlugs.includes(tool.slug)} disabled={alreadyAdded} onChange={(e) => setPendingSlugs((current) => e.target.checked ? [...current, tool.slug] : current.filter((slug) => slug !== tool.slug))} className="mt-0.5 h-[15px] w-[15px] shrink-0 accent-brand" />
                            <span className="min-w-0"><span className="block break-words text-sm font-medium text-primary">{tool.name}</span><span className="mt-0.5 block text-xs leading-relaxed text-secondary">{tool.description}</span><span className="mt-1 block text-[11px] text-tertiary">{tool.category} · {tool.read_only ? t("toolsTab.readOnly") : t("toolsTab.writesData")}</span>{alreadyAdded && <span className="mt-1 block text-xs text-tertiary">{t("attachmentPicker.alreadyAdded")}</span>}</span>
                          </label>
                        );
                      })}
                      {filteredCatalogTools.length === 0 && <p className="px-3 py-8 text-center text-sm text-tertiary">{t(catalogTools.length === 0 ? "toolsTab.noToolsConfigured" : "toolsTab.noToolsFound")}</p>}
                    </div>
                  </>
                )}
              </div>
              <div className="flex shrink-0 flex-wrap items-center justify-between gap-3 border-t border-line p-4">
                <p className="text-xs text-tertiary"><span className="font-semibold text-primary">{pendingTools.length}</span> {t("attachmentPicker.selectedCount", { count: pendingTools.length })}</p>
                <div className="flex flex-wrap gap-2">
                  {review && <Button type="button" autoFocus onClick={() => setReview(false)}>{t("attachmentPicker.back")}</Button>}
                  <Button type="button" variant="ghost" onClick={closeToolPicker}>{t("attachmentPicker.cancel")}</Button>
                  <Button type="button" variant="primary" disabled={pendingTools.length === 0} onClick={() => {
                    if (!review) { setReview(true); return; }
                    if (pendingTools.length === 0) return;
                    setSelected({ ...selected, tools: [...new Set([...selectedToolSlugs, ...pendingTools.map((tool) => tool.slug)])] });
                    closeToolPicker();
                  }}>{t(review ? "attachmentPicker.confirmAdd" : "attachmentPicker.addSelected")}</Button>
                </div>
              </div>
            </div>
          </Modal>
        </div>
    </div>
  );
}

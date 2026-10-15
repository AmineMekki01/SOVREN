import { useCallback, useEffect, useState } from "react";
import {
  ArrowLeft, Database, Globe, HardDrive, Loader2, Mail, Pencil, Plug, Plus,
  RefreshCw, Save, SquareTerminal, Ticket, Trash2, Wrench,
  type LucideIcon,
} from "lucide-react";
import { useTranslation } from "react-i18next";

import Button from "@/components/ui/Button";
import Input from "@/components/ui/Input";
import Modal from "@/components/ui/Modal";
import Select from "@/components/ui/Select";
import Tag from "@/components/ui/Tag";
import Textarea from "@/components/ui/Textarea";
import AdminPageHeader from "@/pages/admin/shared/AdminPageHeader";
import { api, type Connector, type RegisteredToolHandler, type ToolDefinition, type ToolDefinitionCreate } from "@/lib/api";

const EMPTY_FORM: ToolDefinitionCreate = {
  slug: "",
  name: "",
  description: "",
  handler_key: "web_search",
  category: "General",
  read_only: true,
  is_enabled: true,
};

const S3_HANDLERS = new Set(["s3_list_objects", "s3_get_object", "s3_put_object"]);

const HANDLER_ICONS: Record<string, LucideIcon> = {
  web_search: Globe,
  create_jira_ticket: Ticket,
  get_my_jira_tickets: Ticket,
  get_jira_ticket: Ticket,
  execute_code: SquareTerminal,
  snowflake_query: Database,
  send_email: Mail,
  s3_list_objects: HardDrive,
  s3_get_object: HardDrive,
  s3_put_object: HardDrive,
  mcp_tool: Plug,
};

const slugify = (value: string) =>
  value.toLowerCase().trim().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "");

const handlerIcon = (handlerKey: string | undefined) =>
  HANDLER_ICONS[handlerKey ?? ""] ?? Wrench;

export default function AdminToolsPage() {
  const { t } = useTranslation("admin");
  const [tools, setTools] = useState<ToolDefinition[]>([]);
  const [handlers, setHandlers] = useState<RegisteredToolHandler[]>([]);
  const [connectors, setConnectors] = useState<Connector[]>([]);
  const [form, setForm] = useState<ToolDefinitionCreate>(EMPTY_FORM);
  const [snowflakeTables, setSnowflakeTables] = useState("");
  const [s3Scope, setS3Scope] = useState({ bucket: "", allowedPrefixes: "" });
  const [editingSlug, setEditingSlug] = useState<string | null>(null);
  const [searchQuery, setSearchQuery] = useState("");
  const [editorOpen, setEditorOpen] = useState(false);
  const [editorStep, setEditorStep] = useState<"pick" | "configure">("pick");
  const [slugTouched, setSlugTouched] = useState(false);
  const [gallerySearch, setGallerySearch] = useState("");
  const [galleryCategory, setGalleryCategory] = useState("all");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const [definitions, registeredHandlers, connectorData] = await Promise.all([
        api.listToolDefinitions(),
        api.listRegisteredToolHandlers(),
        api.listConnectors(),
      ]);
      setTools(definitions);
      setHandlers(registeredHandlers);
      setConnectors(connectorData);
    } catch (e) {
      setError((e as Error).message || t("tools.loadFailed"));
    } finally {
      setLoading(false);
    }
  }, [t]);

  useEffect(() => {
    load();
  }, [load]);

  const closeEditor = () => {
    if (saving) return;
    setEditorOpen(false);
    setEditingSlug(null);
  };

  const openCreate = () => {
    setEditingSlug(null);
    setForm(EMPTY_FORM);
    setSnowflakeTables("");
    setS3Scope({ bucket: "", allowedPrefixes: "" });
    setSlugTouched(false);
    setGallerySearch("");
    setGalleryCategory("all");
    setEditorStep("pick");
    setEditorOpen(true);
  };

  const pickHandler = (handler: RegisteredToolHandler) => {
    setForm({
      slug: slugify(handler.name),
      name: handler.name,
      description: handler.description,
      handler_key: handler.handler_key,
      connector_slug: "",
      category: handler.category,
      read_only: handler.read_only,
      is_enabled: true,
    });
    setSlugTouched(false);
    setEditorStep("configure");
  };

  const openEdit = (tool: ToolDefinition) => {
    setEditingSlug(tool.slug);
    setForm({
      slug: tool.slug,
      name: tool.name,
      description: tool.description,
      handler_key: tool.handler_key,
      connector_slug: tool.connector_slug,
      resource_scope: tool.resource_scope,
      category: tool.category,
      read_only: tool.read_only,
      is_enabled: tool.is_enabled,
    });
    const allowedTables = tool.resource_scope?.allowed_tables;
    setSnowflakeTables(Array.isArray(allowedTables) ? allowedTables.join(", ") : "");
    const allowedPrefixes = tool.resource_scope?.allowed_prefixes;
    setS3Scope({
      bucket: String(tool.resource_scope?.bucket || ""),
      allowedPrefixes: Array.isArray(allowedPrefixes) ? allowedPrefixes.join(", ") : "",
    });
    setSlugTouched(true);
    setEditorStep("configure");
    setEditorOpen(true);
  };

  const save = async () => {
    if (!form.slug.trim() || !form.name.trim() || !form.description.trim()) return;
    setSaving(true);
    setError("");
    try {
      const resourceScope = form.handler_key === "snowflake_query"
        ? { allowed_tables: snowflakeTables.split(",").map((value) => value.trim()).filter(Boolean) }
        : S3_HANDLERS.has(form.handler_key ?? "")
          ? {
              ...(s3Scope.bucket.trim() ? { bucket: s3Scope.bucket.trim() } : {}),
              allowed_prefixes: s3Scope.allowedPrefixes.split(",").map((value) => value.trim()).filter(Boolean),
            }
          : undefined;
      if (editingSlug) {
        const isMcpTool = tools.find((tool) => tool.slug === editingSlug)?.handler_key === "mcp_tool";
        // The remote binding of an imported MCP tool is immutable; only
        // catalog metadata and the enabled flag can change.
        await api.updateToolDefinition(
          editingSlug,
          isMcpTool
            ? {
                name: form.name,
                description: form.description,
                category: form.category,
                read_only: form.read_only,
                is_enabled: form.is_enabled,
              }
            : {
                name: form.name,
                description: form.description,
                category: form.category,
                read_only: form.read_only,
                is_enabled: form.is_enabled,
                connector_slug: form.connector_slug,
                resource_scope: resourceScope,
              },
        );
      } else {
        await api.createToolDefinition({ ...form, slug: form.slug.trim(), resource_scope: resourceScope });
      }
      setEditorOpen(false);
      setEditingSlug(null);
      await load();
    } catch (e) {
      setError((e as Error).message || t("tools.saveFailed"));
    } finally {
      setSaving(false);
    }
  };

  const visibleTools = tools.filter((tool) => {
    const query = searchQuery.trim().toLowerCase();
    return !query || [tool.name, tool.slug, tool.description, tool.category].some((value) => value.toLowerCase().includes(query));
  });

  const remove = async (tool: ToolDefinition) => {
    if (!window.confirm(t("tools.deleteConfirm", { name: tool.name }))) return;
    setError("");
    try {
      await api.deleteToolDefinition(tool.slug);
      await load();
    } catch (e) {
      setError((e as Error).message || t("tools.deleteFailed"));
    }
  };

  const creatableHandlers = handlers.filter((handler) => handler.handler_key !== "mcp_tool");
  const galleryCategories = [...new Set(creatableHandlers.map((handler) => handler.category))];
  const visibleHandlers = creatableHandlers.filter((handler) => {
    if (galleryCategory !== "all" && handler.category !== galleryCategory) return false;
    const query = gallerySearch.trim().toLowerCase();
    return !query || [handler.name, handler.description, handler.category].some((value) => value.toLowerCase().includes(query));
  });
  const selectedHandler = handlers.find((handler) => handler.handler_key === form.handler_key);
  const SelectedIcon = handlerIcon(form.handler_key);
  const saveDisabled =
    saving ||
    !form.slug.trim() ||
    !form.name.trim() ||
    !form.description.trim() ||
    (form.handler_key === "snowflake_query" && !form.connector_slug) ||
    (S3_HANDLERS.has(form.handler_key ?? "") && !form.connector_slug);

  return (
    <div>
      <AdminPageHeader title={t("tools.title")} description={t("tools.description")} icon={Wrench}>
        <Button variant="primary" onClick={openCreate}>
          <Plus className="h-3.5 w-3.5" />
          {t("tools.newTool")}
        </Button>
        <Button variant="secondary" onClick={load}>
          <RefreshCw className="h-3.5 w-3.5" />
          {t("tools.refresh")}
        </Button>
      </AdminPageHeader>

      {error && <div className="mb-4 border border-danger/30 bg-danger-soft px-4 py-2.5 text-sm text-danger">{error}</div>}

      <div className="mb-4 max-w-xl">
        <Input value={searchQuery} onChange={(e) => setSearchQuery(e.target.value)} placeholder={t("tools.searchPlaceholder")} />
      </div>

      <Modal
        open={editorOpen}
        onClose={closeEditor}
        title={t(editingSlug ? "tools.editTool" : editorStep === "pick" ? "tools.galleryTitle" : "tools.configureTitle")}
        className="flex max-h-[calc(100dvh-2rem)] max-w-2xl flex-col overflow-hidden"
      >
        <div className="flex min-h-0 flex-col">
          <div className="space-y-3 overflow-y-auto p-5">
            {editorStep === "pick" ? (
              <>
                <p className="text-xs text-tertiary">{t("tools.galleryHint")}</p>
                <Input
                  autoFocus
                  aria-label={t("tools.gallerySearchPlaceholder")}
                  value={gallerySearch}
                  onChange={(e) => setGallerySearch(e.target.value)}
                  placeholder={t("tools.gallerySearchPlaceholder")}
                />
                <div className="flex flex-wrap gap-1.5">
                  {["all", ...galleryCategories].map((category) => (
                    <button
                      key={category}
                      type="button"
                      onClick={() => setGalleryCategory(category)}
                      className={`rounded-full border px-2.5 py-1 text-xs transition ${galleryCategory === category ? "border-brand bg-brand-soft font-medium text-brand" : "border-line bg-card text-secondary hover:bg-hover"}`}
                    >
                      {category === "all" ? t("tools.allCategories") : category}
                    </button>
                  ))}
                </div>
                <div className="grid gap-2 sm:grid-cols-2">
                  {visibleHandlers.map((handler) => {
                    const Icon = handlerIcon(handler.handler_key);
                    return (
                      <button
                        key={handler.handler_key}
                        type="button"
                        onClick={() => pickHandler(handler)}
                        className="rounded-lg border border-line p-3 text-left transition hover:border-brand hover:bg-brand-soft"
                      >
                        <span className="flex items-center gap-2">
                          <Icon className="h-4 w-4 shrink-0 text-brand" />
                          <span className="truncate text-sm font-medium text-primary">{handler.name}</span>
                        </span>
                        <span className="mt-1.5 block text-xs leading-relaxed text-secondary">{handler.description}</span>
                        <span className="mt-2 flex items-center gap-1.5">
                          <span className="rounded-md border border-line bg-hover px-1.5 py-0.5 text-[10px] text-tertiary">{handler.category}</span>
                          <Tag variant={handler.read_only ? "neutral" : "warning"}>
                            {t(handler.read_only ? "tools.readOnly" : "tools.writesData")}
                          </Tag>
                        </span>
                      </button>
                    );
                  })}
                </div>
                {visibleHandlers.length === 0 && (
                  <p className="py-8 text-center text-sm text-tertiary">{t("tools.noTypesFound")}</p>
                )}
                <p className="text-xs text-tertiary">
                  {t("tools.mcpImportHint")}{" "}
                  <a href="/admin/connectors" className="text-brand hover:underline">{t("tools.mcpImportLink")}</a>
                </p>
              </>
            ) : (
              <>
                <div className="flex items-center gap-2 rounded-lg border border-line bg-hover p-3">
                  <SelectedIcon className="h-4 w-4 shrink-0 text-brand" />
                  <p className="text-sm font-medium text-primary">{selectedHandler?.name || form.handler_key}</p>
                  <span className="rounded-md border border-line bg-card px-1.5 py-0.5 text-[10px] text-tertiary">{t("tools.typeLabel")}</span>
                  <Tag variant={selectedHandler?.read_only ?? form.read_only ? "neutral" : "warning"}>
                    {t((selectedHandler?.read_only ?? form.read_only) ? "tools.readOnly" : "tools.writesData")}
                  </Tag>
                </div>
                <Input autoFocus value={form.name} onChange={(e) => {
                  const name = e.target.value;
                  setForm({ ...form, name, slug: slugTouched ? form.slug : slugify(name) });
                }} placeholder={t("tools.namePlaceholder")} />
                <Input disabled={!!editingSlug} value={form.slug} onChange={(e) => { setSlugTouched(true); setForm({ ...form, slug: e.target.value }); }} placeholder={t("tools.slugPlaceholder")} />
                <Textarea value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} placeholder={t("tools.descriptionPlaceholder")} rows={4} />
                <Input value={form.category} onChange={(e) => setForm({ ...form, category: e.target.value })} placeholder={t("tools.categoryPlaceholder")} />
                {form.handler_key === "snowflake_query" && (
                  <div className="space-y-3 rounded-lg border border-line bg-hover p-3">
                    <Select value={form.connector_slug ?? ""} onChange={(e) => setForm({ ...form, connector_slug: e.target.value })}>
                      <option value="">{t("tools.selectSnowflakeConnector")}</option>
                      {connectors.filter((connector) => connector.connector_type === "snowflake").map((connector) => <option key={connector.id} value={connector.slug}>{connector.name}</option>)}
                    </Select>
                    <Input value={snowflakeTables} onChange={(e) => setSnowflakeTables(e.target.value)} placeholder={t("tools.allowedTablesPlaceholder")} />
                  </div>
                )}
                {S3_HANDLERS.has(form.handler_key ?? "") && (
                  <div className="space-y-3 rounded-lg border border-line bg-hover p-3">
                    <Select value={form.connector_slug ?? ""} onChange={(e) => setForm({ ...form, connector_slug: e.target.value })}>
                      <option value="">{t("tools.selectS3Connector")}</option>
                      {connectors.filter((connector) => connector.connector_type === "s3").map((connector) => <option key={connector.id} value={connector.slug}>{connector.name}</option>)}
                    </Select>
                    <Input value={s3Scope.bucket} onChange={(e) => setS3Scope({ ...s3Scope, bucket: e.target.value })} placeholder={t("tools.s3BucketPlaceholder")} />
                    <Input value={s3Scope.allowedPrefixes} onChange={(e) => setS3Scope({ ...s3Scope, allowedPrefixes: e.target.value })} placeholder={t("tools.s3PrefixesPlaceholder")} />
                    <p className="text-xs text-tertiary">{t("tools.s3ConnectorHint")}</p>
                  </div>
                )}
                {form.handler_key === "send_email" && (
                  <div className="space-y-2 rounded-lg border border-line bg-hover p-3">
                    <Select value={form.connector_slug ?? ""} onChange={(e) => setForm({ ...form, connector_slug: e.target.value })}>
                      <option value="">{t("tools.sendEmailPlatformMailer")}</option>
                      {connectors.filter((connector) => connector.connector_type === "smtp").map((connector) => <option key={connector.id} value={connector.slug}>{connector.name}</option>)}
                    </Select>
                    <p className="text-xs text-tertiary">{t("tools.sendEmailConnectorHint")}</p>
                  </div>
                )}
                {form.handler_key === "mcp_tool" && (
                  <div className="space-y-2 rounded-lg border border-line bg-hover p-3 text-sm">
                    <p className="text-secondary">
                      {t("tools.mcpBoundTo")}: {form.connector_slug} · {t("tools.mcpRemoteTool")}: {String(form.resource_scope?.tool_name || "")}
                    </p>
                    <p className="text-xs text-tertiary">{t("tools.mcpEditHint")}</p>
                  </div>
                )}
                <label className="flex items-center gap-2 text-sm text-secondary">
                  <input type="checkbox" checked={form.read_only} onChange={(e) => setForm({ ...form, read_only: e.target.checked })} />
                  {t("tools.readOnly")}
                </label>
                <label className="flex items-center gap-2 text-sm text-secondary">
                  <input type="checkbox" checked={form.is_enabled !== false} onChange={(e) => setForm({ ...form, is_enabled: e.target.checked })} />
                  {t("tools.enabledLabel")}
                </label>
              </>
            )}
          </div>
          <div className="flex shrink-0 flex-wrap items-center justify-end gap-2 border-t border-line p-4">
            {editorStep === "configure" && !editingSlug && (
              <Button type="button" variant="secondary" onClick={() => setEditorStep("pick")} disabled={saving}>
                <ArrowLeft className="h-3.5 w-3.5" />
                {t("tools.back")}
              </Button>
            )}
            <Button type="button" variant="ghost" onClick={closeEditor} disabled={saving}>
              {t("tools.cancel")}
            </Button>
            {editorStep === "configure" && (
              <Button variant="primary" onClick={save} disabled={saveDisabled}>
                {saving ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}
                {t(editingSlug ? "tools.updateTool" : "tools.saveTool")}
              </Button>
            )}
          </div>
        </div>
      </Modal>

      {loading ? (
        <div className="flex items-center justify-center py-12 text-tertiary"><Loader2 className="h-5 w-5 animate-spin" /></div>
      ) : (
        <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
          {visibleTools.map((tool) => (
            <div key={tool.id} className="group min-w-0 rounded-[14px] border border-line bg-card p-4 shadow-sm">
              <div className="flex min-w-0 flex-col gap-3 xl:flex-row xl:items-start xl:justify-between">
                <div className="min-w-0 flex-1 [overflow-wrap:anywhere]">
                  <div className="flex flex-wrap items-center gap-2">
                    {(() => { const Icon = handlerIcon(tool.handler_key); return <Icon className="h-4 w-4 shrink-0 text-brand" />; })()}
                    <h2 className="min-w-0 max-w-full font-medium text-primary">{tool.name}</h2>
                    <span className="shrink-0 rounded-md border border-line bg-hover px-1.5 py-0.5 text-[10px] text-tertiary">{tool.category}</span>
                  </div>
                  <p className="mt-2 text-sm leading-relaxed text-secondary">{tool.description}</p>
                  <p className="mt-2 font-mono text-[11px] text-tertiary">{tool.slug} · {tool.read_only ? t("tools.readOnly") : t("tools.writesData")}</p>
                </div>
                <div className="flex shrink-0 flex-wrap gap-1 self-end opacity-100 transition xl:self-start">
                  <button aria-label={t("tools.edit")} type="button" onClick={() => openEdit(tool)} className="rounded p-2 text-tertiary hover:bg-hover hover:text-primary" title={t("tools.edit")}><Pencil className="h-4 w-4" /></button>
                  <button aria-label={t("tools.delete")} type="button" onClick={() => remove(tool)} className="rounded p-2 text-tertiary hover:bg-danger-soft hover:text-danger" title={t("tools.delete")}><Trash2 className="h-4 w-4" /></button>
                </div>
              </div>
            </div>
          ))}
          {visibleTools.length === 0 && <p className="col-span-full py-12 text-center text-sm text-tertiary">{t("tools.noToolsFound")}</p>}
        </div>
      )}
    </div>
  );
}

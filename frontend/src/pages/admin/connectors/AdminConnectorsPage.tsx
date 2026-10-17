import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useTranslation } from "react-i18next";
import {
  AlertTriangle, CheckCircle2, ExternalLink, Loader2, Pencil, Plus, PlugZap, RefreshCw, Save, Trash2, Plug, XCircle,
} from "lucide-react";
import { api, type Connector, type ConnectorCreate, type KnowledgeSource, type Secret, type UploadSettings } from "@/lib/api";
import MCPToolsDialog from "@/pages/admin/connectors/MCPToolsDialog";
import ServiceIcon from "@/pages/admin/shared/ServiceIcon";
import AdminPageHeader from "@/pages/admin/shared/AdminPageHeader";
import Button from "@/components/ui/Button";
import Card from "@/components/ui/Card";
import Input from "@/components/ui/Input";
import Modal from "@/components/ui/Modal";
import Select from "@/components/ui/Select";
import Tag from "@/components/ui/Tag";

const CONNECTOR_TAG_VARIANT: Record<string, "accent" | "warning" | "success" | "neutral"> = {
  notion: "accent",
  jira: "accent",
  s3: "warning",
  gdrive: "success",
  slack: "accent",
  snowflake: "success",
};

function ConnectorBadge({ type }: { type: string }) {
  return <Tag variant={CONNECTOR_TAG_VARIANT[type.toLowerCase()] || "neutral"}>{type}</Tag>;
}

export default function AdminConnectors() {
  const { t } = useTranslation("admin");
  const [connectors, setConnectors] = useState<Connector[]>([]);
  const [secrets, setSecrets] = useState<Secret[]>([]);
  const [knowledgeSources, setKnowledgeSources] = useState<KnowledgeSource[]>([]);
  const [uploadSettings, setUploadSettings] = useState<UploadSettings | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [showForm, setShowForm] = useState(false);
  const [editingSlug, setEditingSlug] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [form, setForm] = useState<ConnectorCreate>({
    slug: "",
    name: "",
    connector_type: "notion",
    secret_id: "",
  });
  const [projectKey, setProjectKey] = useState("");
  const [slackTeamId, setSlackTeamId] = useState("");
  const [snowflakeConfig, setSnowflakeConfig] = useState({ role: "", warehouse: "", database: "", schema: "", allowedSchemas: "", allowedTables: "", maxRows: "1000", timeout: "30" });
  const [s3Config, setS3Config] = useState({ bucket: "", allowedPrefixes: "" });
  const [gitConfig, setGitConfig] = useState({ provider: "gitlab", base_url: "https://gitlab.com", repository: "", default_branch: "main", enabled: true });
  const [mcpConfig, setMcpConfig] = useState<{ url: string; enabled: boolean; auth_type: "bearer" | "none" }>({ url: "", enabled: true, auth_type: "bearer" });
  const [mcpDiscoverTarget, setMcpDiscoverTarget] = useState<Connector | null>(null);
  const [testStates, setTestStates] = useState<
    Record<string, { status: "loading" | "ok" | "error"; detail?: string | null }>
  >({});
  const [deleteTarget, setDeleteTarget] = useState<Connector | null>(null);
  const [deleting, setDeleting] = useState(false);

  const refresh = async () => {
    setLoading(true);
    setError(null);
    try {
      const [conns, secs, sources, upload] = await Promise.all([
        api.listConnectors(),
        api.listSecrets(),
        api.listKnowledgeSources(),
        api.getUploadSettings(),
      ]);
      setConnectors(conns);
      setSecrets(secs);
      setKnowledgeSources(sources);
      setUploadSettings(upload);
    } catch (e: any) {
      setError(e.message || t("connectors.loadFailed"));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    refresh();
  }, []);

  const matchingSecrets = secrets.filter((s) => s.secret_type === form.connector_type);
  // A public MCP server takes no credential; every other mode still requires one.
  const requiresSecret = form.connector_type !== "mcp" || mcpConfig.auth_type !== "none";

  const resetForm = () => {
    setForm({ slug: "", name: "", connector_type: "notion", secret_id: "" });
    setProjectKey("");
    setSlackTeamId("");
    setSnowflakeConfig({ role: "", warehouse: "", database: "", schema: "", allowedSchemas: "", allowedTables: "", maxRows: "1000", timeout: "30" });
    setS3Config({ bucket: "", allowedPrefixes: "" });
    setMcpConfig({ url: "", enabled: true, auth_type: "bearer" });
    setGitConfig({ provider: "gitlab", base_url: "https://gitlab.com", repository: "", default_branch: "main", enabled: true });
  };

  const closeForm = () => {
    setShowForm(false);
    setEditingSlug(null);
    resetForm();
  };

  const openEdit = (connector: Connector) => {
    const config = connector.config || {};
    setEditingSlug(connector.slug);
    setForm({ slug: connector.slug, name: connector.name, connector_type: connector.connector_type, secret_id: connector.secret_id || "" });
    setGitConfig({ provider: String(config.provider || "gitlab"), base_url: String(config.base_url || "https://gitlab.com"), repository: String(config.repository || ""), default_branch: String(config.default_branch || "main"), enabled: config.enabled !== false });
    setProjectKey(String(config.project_key || ""));
    setSlackTeamId(String(config.team_id || ""));
    setSnowflakeConfig({
      role: String(config.role || ""),
      warehouse: String(config.warehouse || ""),
      database: String(config.database || ""),
      schema: String(config.schema || config.default_schema || ""),
      allowedSchemas: Array.isArray(config.allowed_schemas) ? config.allowed_schemas.join(", ") : "",
      allowedTables: Array.isArray(config.allowed_tables) ? config.allowed_tables.join(", ") : "",
      maxRows: String(config.max_rows || 1000),
      timeout: String(config.query_timeout_seconds || 30),
    });
    setS3Config({
      bucket: String(config.bucket || ""),
      allowedPrefixes: Array.isArray(config.allowed_prefixes) ? config.allowed_prefixes.join(", ") : "",
    });
    setMcpConfig({
      url: String(config.url || ""),
      enabled: config.enabled !== false,
      // Connectors saved before auth modes existed are bearer.
      auth_type: config.auth_type === "none" ? "none" : "bearer",
    });
    setShowForm(true);
  };

  const saveConnector = async () => {
    if (!form.slug.trim() || !form.name.trim() || (requiresSecret && !form.secret_id)) return;
    setSaving(true);
    setError(null);
    try {
      const body: ConnectorCreate = { ...form };
      if (form.connector_type === "jira" && projectKey.trim()) body.config = { project_key: projectKey.trim() };
      if (form.connector_type === "slack" && slackTeamId.trim()) body.config = { team_id: slackTeamId.trim() };
      if (form.connector_type === "snowflake") {
        body.config = {
          role: snowflakeConfig.role.trim(), warehouse: snowflakeConfig.warehouse.trim(), database: snowflakeConfig.database.trim(), schema: snowflakeConfig.schema.trim(),
          allowed_schemas: snowflakeConfig.allowedSchemas.split(",").map((v) => v.trim()).filter(Boolean),
          allowed_tables: snowflakeConfig.allowedTables.split(",").map((v) => v.trim()).filter(Boolean),
          max_rows: Number(snowflakeConfig.maxRows) || 1000,
          query_timeout_seconds: Number(snowflakeConfig.timeout) || 30,
        };
      }
      if (form.connector_type === "s3" && s3Config.bucket.trim()) {
        body.config = {
          bucket: s3Config.bucket.trim(),
          allowed_prefixes: s3Config.allowedPrefixes.split(",").map((v) => v.trim()).filter(Boolean),
        };
      }
      if (form.connector_type === "git") body.config = { ...gitConfig };
      if (form.connector_type === "mcp") {
        body.config = { url: mcpConfig.url.trim(), enabled: mcpConfig.enabled, auth_type: mcpConfig.auth_type };
        if (mcpConfig.auth_type === "none") body.secret_id = null;
      }
      if (editingSlug) {
        await api.updateConnector(editingSlug, { name: body.name, secret_id: body.secret_id ?? null, config: body.config });
      } else {
        await api.createConnector(body);
      }
      closeForm();
      await refresh();
    } catch (e: any) {
      setError(e.message || t(editingSlug ? "connectors.updateFailed" : "connectors.createFailed"));
    } finally {
      setSaving(false);
    }
  };

  const testConnection = async (slug: string) => {
    setTestStates((prev) => ({ ...prev, [slug]: { status: "loading" } }));
    try {
      const result = await api.testConnector(slug);
      setTestStates((prev) => ({ ...prev, [slug]: { status: result.ok ? "ok" : "error", detail: result.detail } }));
    } catch (e: any) {
      setTestStates((prev) => ({ ...prev, [slug]: { status: "error", detail: e.message || t("connectors.testFailed") } }));
    }
  };

  const referencedByFor = (connector: Connector): string[] => [
    ...knowledgeSources.filter((ks) => ks.connector_id === connector.id).map((ks) => ks.name),
    ...(uploadSettings?.s3_connector_id === connector.id ? [t("connectors.uploadSettingsLabel")] : []),
  ];

  const confirmDelete = async () => {
    if (!deleteTarget) return;
    setDeleting(true);
    setError(null);
    try {
      await api.deleteConnector(deleteTarget.slug);
      setDeleteTarget(null);
      await refresh();
    } catch (e: any) {
      setError(e.message || t("connectors.deleteFailed"));
      setDeleteTarget(null);
    } finally {
      setDeleting(false);
    }
  };

  return (
    <div>
      <AdminPageHeader
        title={t("connectors.title")}
        description={t("connectors.description")}
        icon={Plug}
        iconColor="text-brand"
        iconBg="bg-brand/10"
      >
        <Button variant="primary" onClick={showForm ? closeForm : () => { setEditingSlug(null); resetForm(); setShowForm(true); }}>
          {showForm ? <XCircle className="h-3.5 w-3.5" /> : <Plus className="h-3.5 w-3.5" />}
          {showForm ? t("connectors.cancel") : t("connectors.addConnector")}
        </Button>
        <Button variant="secondary" onClick={refresh}>
          <RefreshCw className="h-3.5 w-3.5" />
          {t("connectors.refresh")}
        </Button>
      </AdminPageHeader>

      {error && (
        <div className="mb-4 flex items-center gap-3 border border-danger/30 bg-danger-soft px-4 py-2.5 text-sm text-danger">
          <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-danger" />
          <span className="flex-1">{error}</span>
          <Button variant="secondary" size="sm" onClick={refresh}>
            {t("connectors.retry")}
          </Button>
        </div>
      )}

      {showForm && (
        <Card className="mb-6 max-w-lg space-y-3">
          <p className="eyebrow">{t(editingSlug ? "connectors.editConnector" : "connectors.newConnector")}</p>
          <Input
            value={form.slug}
            disabled={!!editingSlug}
            onChange={(e) => setForm({ ...form, slug: e.target.value })}
            placeholder={t("connectors.slugPlaceholder")}
          />
          <Input
            value={form.name}
            onChange={(e) => setForm({ ...form, name: e.target.value })}
            placeholder={t("connectors.namePlaceholder")}
          />
          <Select
            value={form.connector_type}
            disabled={!!editingSlug}
            onChange={(e) => setForm({ ...form, connector_type: e.target.value, secret_id: "" })}
          >
            <option value="notion">Notion</option>
            <option value="jira">Jira</option>
            <option value="s3">S3</option>
            <option value="gdrive">Google Drive</option>
            <option value="slack">Slack</option>
            <option value="snowflake">Snowflake</option>
            <option value="smtp">SMTP Email</option>
            <option value="mcp">MCP Server</option>
            <option value="git">Git repository (GitHub / GitLab)</option>
          </Select>

          {form.connector_type === "git" && <div className="space-y-3">
            <label className="block text-sm">{t("coding.provider")}<Select value={gitConfig.provider} onChange={e => setGitConfig({...gitConfig, provider: e.target.value, base_url: e.target.value === "github" ? "https://github.com" : "https://gitlab.com"})}><option value="gitlab">GitLab</option><option value="github">GitHub</option></Select></label>
            {(["base_url", "repository", "default_branch"] as const).map(key => <label key={key} className="block text-sm">{t(`coding.${key}`)}<Input value={gitConfig[key]} onChange={e => setGitConfig({...gitConfig, [key]: e.target.value})} required /></label>)}
            <label className="flex min-h-10 items-center gap-2 text-sm"><input type="checkbox" checked={gitConfig.enabled} onChange={e => setGitConfig({...gitConfig, enabled: e.target.checked})} />{t("coding.enabled")}</label>
          </div>}
          {form.connector_type === "mcp" && (
            <div>
              <label htmlFor="mcp-auth-type" className="block text-sm font-medium text-secondary">
                {t("connectors.mcpAuthLabel")}
              </label>
              <Select
                id="mcp-auth-type"
                value={mcpConfig.auth_type}
                onChange={(e) => {
                  const authType = e.target.value === "none" ? "none" : "bearer";
                  setMcpConfig({ ...mcpConfig, auth_type: authType });
                  // Public mode sends no credential; switching back to
                  // bearer requires picking a matching secret again.
                  if (authType === "none") setForm({ ...form, secret_id: "" });
                }}
              >
                <option value="bearer">{t("connectors.mcpAuthBearer")}</option>
                <option value="none">{t("connectors.mcpAuthNone")}</option>
              </Select>
              {mcpConfig.auth_type === "none" && (
                <p className="mt-1 text-xs text-tertiary">{t("connectors.mcpAuthNoneHint")}</p>
              )}
            </div>
          )}

          {requiresSecret && (matchingSecrets.length === 0 ? (
            <div className="border border-dashed border-line px-3 py-2.5 text-sm text-tertiary">
              {t("connectors.noSecretsYet", { type: form.connector_type })}{" "}
              <Link to="/admin/secrets" className="inline-flex items-center gap-1 text-brand hover:underline">
                {t("connectors.createOne")} <ExternalLink className="h-3 w-3" />
              </Link>
            </div>
          ) : (
            <Select
              value={form.secret_id ?? ""}
              onChange={(e) => setForm({ ...form, secret_id: e.target.value })}
            >
              <option value="">{t("connectors.selectASecret")}</option>
              {matchingSecrets.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name}
                </option>
              ))}
            </Select>
          ))}

          {form.connector_type === "jira" && (
            <Input
              value={projectKey}
              onChange={(e) => setProjectKey(e.target.value)}
              placeholder={t("connectors.jiraProjectKeyPlaceholder")}
            />
          )}

          {form.connector_type === "slack" && (
            <Input
              value={slackTeamId}
              onChange={(e) => setSlackTeamId(e.target.value)}
              placeholder={t("connectors.slackTeamIdPlaceholder")}
            />
          )}

          {form.connector_type === "snowflake" && (
            <div className="space-y-3 border-t border-line pt-3">
              <Input value={snowflakeConfig.role} onChange={(e) => setSnowflakeConfig({ ...snowflakeConfig, role: e.target.value })} placeholder="Snowflake role" />
              <Input value={snowflakeConfig.warehouse} onChange={(e) => setSnowflakeConfig({ ...snowflakeConfig, warehouse: e.target.value })} placeholder="Warehouse" />
              <Input value={snowflakeConfig.database} onChange={(e) => setSnowflakeConfig({ ...snowflakeConfig, database: e.target.value })} placeholder="Database" />
              <Input value={snowflakeConfig.schema} onChange={(e) => setSnowflakeConfig({ ...snowflakeConfig, schema: e.target.value })} placeholder="Default schema" />
              <Input value={snowflakeConfig.allowedSchemas} onChange={(e) => setSnowflakeConfig({ ...snowflakeConfig, allowedSchemas: e.target.value })} placeholder="Allowed schemas, comma-separated" />
              <Input value={snowflakeConfig.allowedTables} onChange={(e) => setSnowflakeConfig({ ...snowflakeConfig, allowedTables: e.target.value })} placeholder="Allowed tables, optional" />
              <div className="grid grid-cols-2 gap-3">
                <Input type="number" min={1} max={10000} value={snowflakeConfig.maxRows} onChange={(e) => setSnowflakeConfig({ ...snowflakeConfig, maxRows: e.target.value })} placeholder="Max rows" />
                <Input type="number" min={1} max={300} value={snowflakeConfig.timeout} onChange={(e) => setSnowflakeConfig({ ...snowflakeConfig, timeout: e.target.value })} placeholder="Timeout seconds" />
              </div>
            </div>
          )}

          {form.connector_type === "s3" && (
            <div className="space-y-3 border-t border-line pt-3">
              <Input
                value={s3Config.bucket}
                onChange={(e) => setS3Config({ ...s3Config, bucket: e.target.value })}
                placeholder={t("connectors.s3BucketPlaceholder")}
              />
              <Input
                value={s3Config.allowedPrefixes}
                onChange={(e) => setS3Config({ ...s3Config, allowedPrefixes: e.target.value })}
                placeholder={t("connectors.s3PrefixesPlaceholder")}
              />
              <p className="text-xs text-tertiary">{t("connectors.s3ConfigHint")}</p>
            </div>
          )}

          {form.connector_type === "mcp" && (
            <div className="space-y-3 border-t border-line pt-3">
              <label htmlFor="mcp-endpoint-url" className="block text-sm font-medium text-secondary">
                {t("connectors.mcpUrlLabel")}
              </label>
              <Input
                id="mcp-endpoint-url"
                value={mcpConfig.url}
                onChange={(e) => setMcpConfig({ ...mcpConfig, url: e.target.value })}
                placeholder={t("connectors.mcpUrlPlaceholder")}
              />
              <label className="flex items-center gap-2 text-sm text-secondary">
                <input
                  type="checkbox"
                  checked={mcpConfig.enabled}
                  onChange={(e) => setMcpConfig({ ...mcpConfig, enabled: e.target.checked })}
                />
                {t("connectors.mcpEnabledLabel")}
              </label>
              <p className="text-xs text-tertiary">{t("connectors.mcpConfigHint")}</p>
            </div>
          )}

          <Button
            variant="primary"
            onClick={saveConnector}
            disabled={saving || (requiresSecret && !form.secret_id) || (form.connector_type === "slack" && !slackTeamId.trim()) || (form.connector_type === "mcp" && !mcpConfig.url.trim()) || (form.connector_type === "snowflake" && (!snowflakeConfig.role.trim() || !snowflakeConfig.warehouse.trim() || !snowflakeConfig.database.trim() || !snowflakeConfig.schema.trim() || !snowflakeConfig.allowedSchemas.trim()))}
          >
            {saving ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}
            {t(editingSlug ? "connectors.updateConnector" : "connectors.saveConnector")}
          </Button>
        </Card>
      )}

      {loading && (
        <div className="flex items-center gap-2 py-2 text-sm text-tertiary">
          <Loader2 className="h-4 w-4 animate-spin" />
          {t("connectors.loadingConnectors")}
        </div>
      )}
      <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
        {connectors.map((c) => (
          <div
            key={c.id}
            className="flex min-w-0 flex-col items-stretch gap-3 rounded-[14px] border border-line bg-card p-4 shadow-sm transition hover:border-secondary/40"
          >
            <div className="flex min-w-0 items-center gap-3">
              <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg border border-line bg-soft">
                <ServiceIcon type={c.connector_type} size={30} />
              </div>
              <div className="min-w-0 flex-1 break-words">
                <div className="flex flex-wrap items-center gap-2 font-medium text-primary">
                  <span className="min-w-0 [overflow-wrap:anywhere]">{c.name}</span>
                  <ConnectorBadge type={c.connector_type} />
                </div>
                <div className="text-xs text-tertiary">
                  {c.slug}
                  {c.secret_name && <> · {t("connectors.secretLabel")}: {c.secret_name}</>}
                </div>
              </div>
            </div>
            <div className="flex max-w-full flex-wrap items-center gap-2 border-t border-line pt-3">
              {c.connector_type === "mcp" && (
                <Button variant="secondary" size="sm" onClick={() => setMcpDiscoverTarget(c)}>
                  {t("connectors.mcp.discover")}
                </Button>
              )}
              <button aria-label={t("connectors.edit")}
                onClick={() => openEdit(c)}
                className="p-2 text-tertiary transition hover:bg-hover hover:text-primary"
                title={t("connectors.edit")}
              >
                <Pencil className="h-4 w-4" />
              </button>
              {testStates[c.slug]?.status === "ok" && (
                <span className="flex items-center gap-1 text-xs text-success">
                  <CheckCircle2 className="h-3.5 w-3.5" />
                  {t("connectors.testOk")}
                </span>
              )}
              {testStates[c.slug]?.status === "error" && (
                <span
                  className="flex max-w-[220px] items-center gap-1 truncate text-xs text-danger"
                  title={testStates[c.slug]?.detail || t("connectors.testFailed")}
                >
                  <XCircle className="h-3.5 w-3.5 shrink-0" />
                  {testStates[c.slug]?.detail || t("connectors.testFailed")}
                </span>
              )}
              <button aria-label={t("connectors.testConnection")}
                onClick={() => testConnection(c.slug)}
                disabled={testStates[c.slug]?.status === "loading"}
                className="p-2 text-tertiary transition hover:bg-hover hover:text-primary disabled:opacity-50"
                title={t("connectors.testConnection")}
              >
                {testStates[c.slug]?.status === "loading" ? (
                  <Loader2 className="h-4 w-4 animate-spin" />
                ) : (
                  <PlugZap className="h-4 w-4" />
                )}
              </button>
              <button aria-label={t("connectors.delete")}
                onClick={() => setDeleteTarget(c)}
                className="p-2 text-tertiary transition hover:bg-danger-soft hover:text-danger"
                title={t("connectors.delete")}
              >
                <Trash2 className="h-4 w-4" />
              </button>
            </div>
          </div>
        ))}
        {!loading && !error && connectors.length === 0 && (
          <div className="flex flex-col items-center justify-center py-12 text-tertiary">
            <Plug className="mb-3 h-10 w-10 text-tertiary" />
            <p className="text-sm">{t("connectors.noConnectorsConfigured")}</p>
          </div>
        )}
      </div>

      {mcpDiscoverTarget && (
        <MCPToolsDialog
          connector={mcpDiscoverTarget}
          onClose={() => setMcpDiscoverTarget(null)}
        />
      )}

      {deleteTarget && (
        <Modal open onClose={() => setDeleteTarget(null)} ariaLabel={t("connectors.deleteConnectorTitle")} className="max-w-sm">
          <div className="space-y-4 p-6">
            <div className="flex items-center gap-3">
              <div className="flex h-10 w-10 items-center justify-center rounded-full bg-danger-soft">
                <Trash2 className="h-5 w-5 text-danger" />
              </div>
              <h2 className="text-lg font-semibold">{t("connectors.deleteConnectorTitle")}</h2>
            </div>
            <p className="text-sm text-secondary">
              {t("connectors.deleteConnectorConfirmPrefix")} <strong className="text-primary">{deleteTarget.name}</strong>
              {t("connectors.deleteConnectorConfirmSuffix")}
            </p>
            {referencedByFor(deleteTarget).length > 0 && (
              <p className="flex items-start gap-2 border border-warning/30 bg-warning-soft px-3 py-2 text-xs text-warning">
                <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                {t("connectors.deleteConnectorReferencedBy", { items: referencedByFor(deleteTarget).join(", ") })}
              </p>
            )}
            <div className="flex justify-end gap-2 pt-2">
              <Button variant="secondary" onClick={() => setDeleteTarget(null)}>
                {t("connectors.cancel")}
              </Button>
              <Button variant="danger" onClick={confirmDelete} disabled={deleting}>
                {deleting && <Loader2 className="h-4 w-4 animate-spin" />}
                {deleting ? t("connectors.deleting") : t("connectors.delete")}
              </Button>
            </div>
          </div>
        </Modal>
      )}
    </div>
  );
}

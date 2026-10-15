import Modal from "@/components/ui/Modal";
import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { Loader2, Store, Bot, ChevronRight, Wrench, Rocket, BookOpen, Eye, X, Check, AlertTriangle, CheckCircle2 } from "lucide-react";
import { api, type AgentTemplate, type AgentTemplateDetail, type AgentTemplateDeployRequest, type Connector, type AgentSetting } from "@/lib/api";
import AdminPageHeader from "@/pages/admin/shared/AdminPageHeader";

const TAG_COLORS: Record<string, string> = {
  starter: "bg-success-soft text-success border-success/20",
  general: "bg-blue-500/10 text-blue-800 dark:text-blue-300 border-blue-500/20",
  research: "bg-warning-soft text-warning border-warning/20",
  support: "bg-danger-soft text-danger border-danger/20",
  it: "bg-orange-500/10 text-orange-800 dark:text-orange-300 border-orange-500/20",
  hr: "bg-pink-500/10 text-pink-800 dark:text-pink-300 border-pink-500/20",
  finance: "bg-teal-500/10 text-teal-800 dark:text-teal-300 border-teal-500/20",
  coding: "bg-violet-500/10 text-violet-800 dark:text-violet-300 border-violet-500/20",
  sales: "bg-cyan-500/10 text-cyan-800 dark:text-cyan-300 border-cyan-500/20",
};

function tagColor(tag: string): string {
  return TAG_COLORS[tag] || "bg-hover text-secondary border-line/60";
}

/** Agent types capped at one instance per tenant, each with a fixed slug --
 * mirrors backend/app/domains/agents/singleton_agents.py. Kept in sync by
 * hand; it's three entries, not worth a round-trip to fetch. */
const SINGLETON_AGENT_SLUGS: Record<string, string> = {
  deep_research: "deep_research",
  legal: "legal_contract",
  data_analysis: "data_analyst",
};

export default function AdminAgentTemplates() {
  const { t } = useTranslation("admin");
  const navigate = useNavigate();
  const [templates, setTemplates] = useState<AgentTemplate[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [selectedTemplate, setSelectedTemplate] = useState<AgentTemplateDetail | null>(null);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [deploying, setDeploying] = useState(false);
  const [deployForm, setDeployForm] = useState<AgentTemplateDeployRequest>({ slug: "" });
  const [deployError, setDeployError] = useState<string | null>(null);
  const [deployedSlug, setDeployedSlug] = useState<string | null>(null);
  const [connectors, setConnectors] = useState<Connector[]>([]);
  const [agents, setAgents] = useState<AgentSetting[]>([]);

  const loadTemplates = async () => {
    setLoading(true);
    setError(null);
    try {
      const [data, connData, agentData] = await Promise.all([
        api.listAgentTemplates(),
        api.listConnectors(),
        api.listAgentSettings(),
      ]);
      setTemplates(data);
      setConnectors(connData);
      setAgents(agentData);
    } catch (e: unknown) {
      const err = e as Error;
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadTemplates();
  }, []);

  const openPreview = async (id: string) => {
    setPreviewLoading(true);
    setSelectedTemplate(null);
    try {
      const detail = await api.getAgentTemplate(id);
      setSelectedTemplate(detail);
      const agentType = (detail.agent_config?.agent_type as string | undefined) || "standard";
      const singletonSlug = SINGLETON_AGENT_SLUGS[agentType];
      const suggested = singletonSlug || `${detail.id}-1`;
      setDeployForm({ slug: suggested, name: detail.name, description: detail.description || "" });
      setDeployError(null);
      setDeployedSlug(null);
    } catch (e: unknown) {
      const err = e as Error;
      setError(err.message);
    } finally {
      setPreviewLoading(false);
    }
  };

  const closePreview = () => {
    setSelectedTemplate(null);
    setDeployError(null);
    setDeployedSlug(null);
  };

  const handleDeploy = async () => {
    if (!selectedTemplate || !deployForm.slug.trim()) return;
    setDeploying(true);
    setDeployError(null);
    try {
      const result = await api.deployAgentTemplate(selectedTemplate.id, {
        slug: deployForm.slug.trim(),
        name: deployForm.name?.trim() || undefined,
        description: deployForm.description?.trim() || undefined,
      });
      setDeployedSlug(result.slug);
      setTimeout(() => {
        navigate("/admin/agents", { state: { selectedSlug: result.slug } });
      }, 1200);
    } catch (e: unknown) {
      const err = e as Error;
      setDeployError(err.message);
    } finally {
      setDeploying(false);
    }
  };

  const agentConfig = selectedTemplate?.agent_config || {};
  const tools = (agentConfig.tools as string[] | undefined) || [];
  const connectedSources = (agentConfig.connected_sources as string[] | undefined) || [];
  const workflows = selectedTemplate?.workflows || [];
  const isOrchestrator = Boolean(agentConfig.is_orchestrator);
  const isRouter = Boolean(agentConfig.is_router);
  const singletonAgentType = (agentConfig.agent_type as string | undefined) || undefined;
  const singletonSlug = singletonAgentType ? SINGLETON_AGENT_SLUGS[singletonAgentType] : undefined;
  const existingSingletonAgent = singletonAgentType
    ? agents.find((a) => a.agent_type === singletonAgentType)
    : undefined;

  return (
    <div className="space-y-6">
      <AdminPageHeader
        title={t("agentTemplates.title")}
        description={t("agentTemplates.description")}
        icon={Store}
      />

      {error && (
        <div className="rounded-lg border border-danger/20 bg-danger-soft px-4 py-3 text-sm text-danger">
          {error}
        </div>
      )}

      {loading ? (
        <div className="flex items-center gap-2 text-sm text-tertiary">
          <Loader2 className="h-4 w-4 animate-spin" />
          {t("agentTemplates.loadingTemplates")}
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {templates.map((tmpl) => (
            <button
              key={tmpl.id}
              onClick={() => openPreview(tmpl.id)}
              className="group relative flex flex-col gap-3 rounded-[14px] border border-line bg-card p-5 text-left shadow-sm transition-all duration-200 hover:border-secondary/40 hover:bg-hover hover:shadow-md"
            >
              <div className="flex items-start justify-between">
                <div className="flex items-center gap-3">
                  <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-brand/10 ring-1 ring-line/60 transition group-hover:bg-brand/15">
                    <Bot className="h-5 w-5 text-brand" />
                  </div>
                  <div>
                    <h3 className="text-sm font-medium text-primary group-hover:text-primary transition">
                      {tmpl.name}
                    </h3>
                    <p className="text-xs text-tertiary">{tmpl.id}</p>
                  </div>
                </div>
                <ChevronRight className="h-4 w-4 text-tertiary transition-all group-hover:translate-x-0.5 group-hover:text-secondary" />
              </div>
              <p className="text-sm text-secondary line-clamp-2">{tmpl.description}</p>
              <div className="mt-auto flex flex-wrap gap-1.5">
                {tmpl.tags.map((tag) => (
                  <span
                    key={tag}
                    className={`rounded-full border px-2 py-0.5 text-[11px] font-medium ${tagColor(tag)}`}
                  >
                    {tag}
                  </span>
                ))}
              </div>
            </button>
          ))}
        </div>
      )}

      {/* Preview / Deploy Modal */}
      {selectedTemplate && (
        <Modal open onClose={closePreview} ariaLabel={selectedTemplate.name} className="animate-scale-in w-full max-w-lg rounded-2xl border border-line/80 bg-canvas p-6 shadow-2xl">
            <div className="mb-5 flex items-start justify-between">
              <div className="flex items-center gap-3">
                <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-brand/10">
                  <Bot className="h-5 w-5 text-brand" />
                </div>
                <div>
                  <h2 className="text-base font-semibold text-primary">{selectedTemplate.name}</h2>
                  <p className="text-xs text-tertiary">{selectedTemplate.id}</p>
                </div>
              </div>
              <button aria-label={t("common:actions.close")}
                onClick={closePreview}
                className="rounded-lg p-1 text-tertiary hover:bg-hover hover:text-secondary"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <p className="mb-4 text-sm text-secondary">{selectedTemplate.description}</p>

            {/* Template details */}
            <div className="mb-5 space-y-3 rounded-lg border border-line/80 bg-card p-4">
              <div className="flex items-center gap-2 text-sm text-secondary">
                <Eye className="h-4 w-4 text-tertiary" />
                <span className="font-medium">{t("agentTemplates.model")}</span>
                <span className="text-secondary">{(agentConfig.llm_model as string) || "—"}</span>
              </div>
              {tools.length > 0 && (
                <div className="flex items-start gap-2 text-sm text-secondary">
                  <Wrench className="mt-0.5 h-4 w-4 text-tertiary" />
                  <span className="font-medium">{t("agentTemplates.tools")}</span>
                  <span className="text-secondary">{tools.join(", ")}</span>
                </div>
              )}
              {connectedSources.length > 0 && (
                <div className="flex items-start gap-2 text-sm text-secondary">
                  <BookOpen className="mt-0.5 h-4 w-4 text-tertiary" />
                  <span className="font-medium">{t("agentTemplates.knowledge")}</span>
                  <span className="text-secondary">{t("agentTemplates.sourcesCount", { count: connectedSources.length })}</span>
                </div>
              )}
              {workflows.length > 0 && (
                <div className="flex items-center gap-2 text-sm text-secondary">
                  <Rocket className="h-4 w-4 text-tertiary" />
                  <span className="font-medium">{t("agentTemplates.workflows")}</span>
                  <span className="text-secondary">{workflows.length}</span>
                </div>
              )}
              {isRouter && (
                <div className="flex items-center gap-2 text-sm text-warning">
                  <Rocket className="h-4 w-4 text-warning" />
                  <span className="font-medium">{t("agentTemplates.routerEnabled")}</span>
                </div>
              )}
              {isOrchestrator && (
                <div className="flex items-center gap-2 text-sm text-violet-800 dark:text-violet-300">
                  <Rocket className="h-4 w-4 text-violet-500" />
                  <span className="font-medium">{t("agentTemplates.orchestratorEnabled")}</span>
                </div>
              )}
            </div>

            {/* Dependencies */}
            <div className="mb-5 space-y-2 rounded-lg border border-line/80 bg-card p-4">
              <h3 className="text-xs font-semibold uppercase tracking-wider text-tertiary">{t("agentTemplates.dependencies")}</h3>
              {tools.includes("create_jira_ticket") && (
                <div className="flex items-center gap-2 text-sm">
                  {connectors.some((c) => c.connector_type === "jira") ? (
                    <>
                      <CheckCircle2 className="h-4 w-4 text-success" />
                      <span className="text-secondary">{t("agentTemplates.jiraConnectorConfigured")}</span>
                    </>
                  ) : (
                    <>
                      <AlertTriangle className="h-4 w-4 text-warning" />
                      <span className="text-warning">
                        {t("agentTemplates.jiraConnectorMissingPrefix")} <strong>{t("agentTemplates.connectorsWord")}</strong> {t("agentTemplates.jiraConnectorMissingSuffix")}
                      </span>
                    </>
                  )}
                </div>
              )}
              {isRouter && (
                <div className="flex items-start gap-2 text-sm text-blue-800 dark:text-blue-300">
                  <Rocket className="mt-0.5 h-4 w-4 shrink-0 text-blue-800 dark:text-blue-300" />
                  <span>
                    {t("agentTemplates.routingAgentNoticePrefix")} <strong>{t("agentTemplates.routingAgentWord")}</strong>{t("agentTemplates.routingAgentNoticeSuffix")}
                  </span>
                </div>
              )}
              {isOrchestrator && (
                <div className="flex items-start gap-2 text-sm text-violet-800 dark:text-violet-300">
                  <Rocket className="mt-0.5 h-4 w-4 shrink-0 text-violet-800 dark:text-violet-300" />
                  <span>
                    {t("agentTemplates.orchestratorAgentNoticePrefix")} <strong>{t("agentTemplates.orchestratorAgentWord")}</strong>{t("agentTemplates.orchestratorAgentNoticeSuffix")}
                  </span>
                </div>
              )}
              {existingSingletonAgent && (
                <div className="flex items-start gap-2 text-sm">
                  <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-danger" />
                  <span className="text-danger">
                    {t("agentTemplates.singletonAlreadyDeployed", { slug: existingSingletonAgent.slug })}
                  </span>
                </div>
              )}
              {singletonSlug && !existingSingletonAgent && (
                <div className="flex items-start gap-2 text-sm text-secondary">
                  <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-tertiary" />
                  <span>{t("agentTemplates.singletonNotice")}</span>
                </div>
              )}
              {deployForm.slug.trim() && agents.some((a) => a.slug === deployForm.slug.trim()) && !existingSingletonAgent && (
                <div className="flex items-center gap-2 text-sm">
                  <AlertTriangle className="h-4 w-4 text-danger" />
                  <span className="text-danger">
                    {t("agentTemplates.slugExistsPrefix")} <code className="rounded bg-hover px-1 py-0.5 text-xs text-secondary">{deployForm.slug.trim()}</code> {t("agentTemplates.slugExistsSuffix")}
                  </span>
                </div>
              )}
              {!tools.includes("create_jira_ticket") && !isRouter && !isOrchestrator && !singletonSlug && !agents.some((a) => a.slug === deployForm.slug.trim()) && (
                <p className="text-sm text-tertiary">{t("agentTemplates.noDependencies")}</p>
              )}
            </div>

            {previewLoading && (
              <div className="mb-4 flex items-center gap-2 text-sm text-tertiary">
                <Loader2 className="h-4 w-4 animate-spin" />
                {t("agentTemplates.loadingPreview")}
              </div>
            )}

            {/* Deploy form */}
            {deployedSlug ? (
              <div className="mb-4 rounded-lg border border-success/20 bg-success-soft px-4 py-3 text-sm text-success">
                <div className="flex items-center gap-2">
                  <Check className="h-4 w-4" />
                  {t("agentTemplates.deployedNotice", { slug: deployedSlug })}
                </div>
                <p className="mt-1 text-xs text-success/70">{t("agentTemplates.redirectingNotice")}</p>
              </div>
            ) : (
              <div className="mb-4 space-y-3">
                <div>
                  <label className="mb-1 block text-xs font-medium text-secondary">{t("agentTemplates.slug")}</label>
                  <input
                    type="text"
                    value={deployForm.slug}
                    onChange={(e) => setDeployForm((prev) => ({ ...prev, slug: e.target.value }))}
                    disabled={Boolean(singletonSlug)}
                    className="w-full rounded-lg border border-line bg-card px-3 py-2 text-sm text-primary outline-none focus:border-brand disabled:cursor-not-allowed disabled:opacity-60"
                    placeholder={t("agentTemplates.slugPlaceholder")}
                  />
                  {singletonSlug && (
                    <p className="mt-1 text-xs text-tertiary">{t("agentTemplates.singletonSlugFixed")}</p>
                  )}
                </div>
                <div>
                  <label className="mb-1 block text-xs font-medium text-secondary">{t("agentTemplates.name")}</label>
                  <input
                    type="text"
                    value={deployForm.name || ""}
                    onChange={(e) => setDeployForm((prev) => ({ ...prev, name: e.target.value }))}
                    className="w-full rounded-lg border border-line bg-card px-3 py-2 text-sm text-primary outline-none focus:border-brand"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-xs font-medium text-secondary">{t("agentTemplates.descriptionLabel")}</label>
                  <textarea
                    value={deployForm.description || ""}
                    onChange={(e) => setDeployForm((prev) => ({ ...prev, description: e.target.value }))}
                    rows={2}
                    className="w-full rounded-lg border border-line bg-card px-3 py-2 text-sm text-primary outline-none focus:border-brand"
                  />
                </div>
              </div>
            )}

            {deployError && (
              <div className="mb-3 rounded-lg border border-danger/20 bg-danger-soft px-3 py-2 text-xs text-danger">
                {deployError}
              </div>
            )}

            <div className="flex items-center justify-end gap-2">
              <button
                onClick={closePreview}
                className="rounded-lg px-3 py-2 text-sm text-secondary hover:bg-hover hover:text-primary"
              >
                {t("agentTemplates.cancel")}
              </button>
              {!deployedSlug && (
                <button
                  onClick={handleDeploy}
                  disabled={deploying || !deployForm.slug.trim() || Boolean(existingSingletonAgent) || agents.some((a) => a.slug === deployForm.slug.trim())}
                  className="flex items-center gap-2 rounded-lg bg-action px-4 py-2 text-sm font-medium text-white hover:bg-action-hover disabled:opacity-50 disabled:cursor-not-allowed"
                >
                  {deploying ? (
                    <>
                      <Loader2 className="h-3.5 w-3.5 animate-spin" />
                      {t("agentTemplates.adding")}
                    </>
                  ) : (
                    <>
                      <Bot className="h-3.5 w-3.5" />
                      {t("agentTemplates.addAgent")}
                    </>
                  )}
                </button>
              )}
            </div>
          </Modal>
      )}
    </div>
  );
}

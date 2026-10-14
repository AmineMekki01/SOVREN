import { useEffect, useRef, useState, useCallback } from "react";
import { useParams, useNavigate } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { Plus, RefreshCw, Bot } from "lucide-react";
import Button from "@/components/ui/Button";
import { api, ApiError, type AgentSetting, type AgentSettingCreate, type KnowledgeSource, type Connector, type ToolDefinition, type DbUser, type AgentVersion, type AgentVersionDetail, type MessageFeedback, type AgentFeedbackSummary, type AgentEvalTestSetDetail, type AgentEvalRun, type AgentEvalRunDetail, type AgentEvalSchedule, type UploadSettings, type ModelOption, type Skill, type SkillCreate, type EvalGateFailureDetail } from "@/lib/api";
import AgentListTable from "@/pages/admin/agents/AgentListTable";
import CreateAgentPanel from "@/pages/admin/agents/CreateAgentPanel";
import AdminPageHeader from "@/pages/admin/shared/AdminPageHeader";
import AgentDetailPanel from "@/pages/admin/agents/AgentDetailPanel";
import { DeleteConfirmModal } from "@/pages/admin/agents/modals/SimpleModals";
import { useAuth } from "@/stores/auth";
import { mergeAgentDraft, mergeUnsavedAgentEdits, makeDefaultNewAgent, hasUnsavedEdits, hasDraftChanges, type TabKey } from "@/pages/admin/agents/agentUtils";

const VALID_TABS: TabKey[] = ["overview","tools","skills","knowledge","routing","workflow","prompts","deploy","versions","feedback","evaluation"];

export default function AdminAgents() {
  const { t } = useTranslation("adminAgents");
  const { user: currentUser } = useAuth();
  const { agentSlug: urlAgentSlug, tab: urlTab } = useParams<{ agentSlug?: string; tab?: string }>();
  const navigate = useNavigate();
  const baselineRef = useRef<AgentSetting | null>(null);
  const [agents, setAgents] = useState<AgentSetting[]>([]);
  const [sources, setSources] = useState<KnowledgeSource[]>([]);
  const [connectors, setConnectors] = useState<Connector[]>([]);
  const [toolDefinitions, setToolDefinitions] = useState<ToolDefinition[]>([]);
  const [users, setUsers] = useState<DbUser[]>([]);
  const [models, setModels] = useState<ModelOption[]>([]);
  const [selected, setSelected] = useState<AgentSetting | null>(null);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [showCreate, setShowCreate] = useState(false);
  const [creating, setCreating] = useState(false);
  const [newAgent, setNewAgent] = useState<AgentSettingCreate>(() => makeDefaultNewAgent());
  const [deleteConfirm, setDeleteConfirm] = useState<string | null>(null);
  const [deleting, setDeleting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [activeTab, setActiveTab] = useState<TabKey>("overview");
  const [versions, setVersions] = useState<AgentVersion[]>([]);
  const [feedbackList, setFeedbackList] = useState<MessageFeedback[]>([]);
  const [feedbackSummary, setFeedbackSummary] = useState<AgentFeedbackSummary | null>(null);
  const [feedbackLoading, setFeedbackLoading] = useState(false);
  const [selectedFeedback, setSelectedFeedback] = useState<MessageFeedback | null>(null);
  const [showPublishModal, setShowPublishModal] = useState(false);
  const [publishNotes, setPublishNotes] = useState("");
  const [showDeployModal, setShowDeployModal] = useState(false);
  const [deploying, setDeploying] = useState(false);
  const [showAnnounceModal, setShowAnnounceModal] = useState(false);
  const [showAnnouncePrompt, setShowAnnouncePrompt] = useState(false);
  const [publishing, setPublishing] = useState(false);
  const [evalGateFailure, setEvalGateFailure] = useState<EvalGateFailureDetail | null>(null);
  const [restoring, setRestoring] = useState(false);
  const [versionDetail, setVersionDetail] = useState<AgentVersionDetail | null>(null);

  const [evalTestSets, setEvalTestSets] = useState<AgentEvalTestSetDetail[]>([]);
  const [evalRuns, setEvalRuns] = useState<AgentEvalRun[]>([]);
  const [evalLoading, setEvalLoading] = useState(false);
  const [evalSubTab, setEvalSubTab] = useState<"tests" | "runs" | "schedules">("tests");
  const [showLaunchRunModal, setShowLaunchRunModal] = useState(false);
  const [launchRunForm, setLaunchRunForm] = useState<{
    name: string;
    thresholds: Record<string, number>;
    selectedTestSetIds: Set<string>;
  }>({
    name: "",
    thresholds: { answer_correctness: 0.5, faithfulness: 0.5, answer_relevancy: 0.5 },
    selectedTestSetIds: new Set<string>(),
  });
  const [selectedEvalRun, setSelectedEvalRun] = useState<AgentEvalRunDetail | null>(null);
  const [evalSchedules, setEvalSchedules] = useState<AgentEvalSchedule[]>([]);
  const [selectedContext, setSelectedContext] = useState<string | null>(null);
  const [uploadSettings, setUploadSettings] = useState<UploadSettings | null>(null);
  const [agentSkills, setAgentSkills] = useState<Skill[]>([]);
  const [sharedSkills, setSharedSkills] = useState<Skill[]>([]);
  const [assignedSkillIds, setAssignedSkillIds] = useState<Set<string>>(new Set());
  const [skillsLoading, setSkillsLoading] = useState(false);
  const skillsRequestSequenceRef = useRef(0);

  const closeSelected = () => {
    setSelected(null);
    baselineRef.current = null;
    setActiveTab("overview");
    navigate("/admin/agents");
  };

  const handleTabChange = (t: TabKey) => {
    setActiveTab(t);
    if (selected) {
      navigate(`/admin/agents/${selected.slug}/${t}`);
    }
  };

  const refresh = async (preserveUnsavedEdits = false) => {
    const capturedSelected = selected;
    const capturedBaseline = baselineRef.current;
    setLoading(true);
    setError(null);
    try {
      const [agentData, sourceData, connectorData, toolData, userData, modelData, uploadData] = await Promise.all([
        api.listAgentSettings(),
        api.listKnowledgeSources(),
        api.listConnectors().catch(() => []),
        api.listToolDefinitions().catch(() => []),
        api.listUsers().catch(() => []),
        api.listModels(),
        api.getUploadSettings().catch(() => null),
      ]);
      setUploadSettings(uploadData);
      const mergedAgents = agentData.map(mergeAgentDraft);
      setAgents(mergedAgents);
      setSources(sourceData);
      setConnectors(connectorData);
      setToolDefinitions(toolData);
      setUsers(userData);
      setModels(modelData);

      if (capturedSelected && baselineRef.current?.slug === capturedSelected.slug) {
        const updated = mergedAgents.find((a) => a.slug === capturedSelected.slug);
        if (updated) {
          setSelected((current) => {
            if (!current || current.slug !== capturedSelected.slug) return current;
            return preserveUnsavedEdits && capturedBaseline
              ? mergeUnsavedAgentEdits(current, capturedBaseline, updated)
              : updated;
          });
          baselineRef.current = updated;
        }
      }
    } catch (e: any) {
      setError(e.message || t("page.failedToLoadAgents"));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => { refresh(); }, []);

  // The URL is the source of truth for the open agent and tab, so deep links
  // (e.g. "view evaluation" from a trace), back/forward, and refreshes all
  // resolve the same way instead of applying only the first one seen. Losing
  // the slug only closes the panel when the URL actually had one before: a
  // selection made by clicking survives re-renders while its navigation is
  // still committing (and where params never update, e.g. tests).
  const prevSlugRef = useRef<string | undefined>(urlAgentSlug);
  useEffect(() => {
    const prevSlug = prevSlugRef.current;
    prevSlugRef.current = urlAgentSlug;
    if (!urlAgentSlug) {
      if (prevSlug && selected) {
        setSelected(null);
        baselineRef.current = null;
        setActiveTab("overview");
      }
      return;
    }
    if (agents.length === 0) return;
    const target = agents.find((a) => a.slug === urlAgentSlug);
    if (target && target.slug !== selected?.slug) {
      setSelected(target);
      baselineRef.current = target;
    }
    setActiveTab(urlTab && VALID_TABS.includes(urlTab as TabKey) ? (urlTab as TabKey) : "overview");
  }, [urlAgentSlug, urlTab, agents, selected?.slug]);

  const loadVersions = useCallback(async (slug: string) => {
    try {
      const data = await api.listAgentVersions(slug);
      setVersions(data);
    } catch {
      setVersions([]);
    }
  }, []);

  useEffect(() => {
    if (selected && activeTab === "versions") {
      loadVersions(selected.slug);
    }
  }, [selected, activeTab, loadVersions]);

  const loadFeedback = useCallback(async (slug: string) => {
    setFeedbackLoading(true);
    try {
      const [list, summary] = await Promise.all([
        api.getAgentFeedback(slug),
        api.getAgentFeedbackSummary(slug),
      ]);
      setFeedbackList(list);
      setFeedbackSummary(summary);
    } catch {
      setFeedbackList([]);
      setFeedbackSummary(null);
    } finally {
      setFeedbackLoading(false);
    }
  }, []);

  useEffect(() => {
    if (selected && activeTab === "feedback") {
      loadFeedback(selected.slug);
    }
  }, [selected, activeTab, loadFeedback]);

  const loadEvalData = useCallback(async (slug: string) => {
    setEvalLoading(true);
    try {
      const [testSets, runs, schedules] = await Promise.all([
        api.listEvalTestSets(slug),
        api.listEvalRuns(slug),
        api.listEvalSchedules(slug),
      ]);
      setEvalTestSets(testSets);
      setEvalRuns(runs);
      setEvalSchedules(schedules);
    } catch {
      setEvalTestSets([]);
      setEvalRuns([]);
      setEvalSchedules([]);
    } finally {
      setEvalLoading(false);
    }
  }, []);

  useEffect(() => {
    if (selected && activeTab === "evaluation") {
      loadEvalData(selected.slug);
    }
  }, [selected, activeTab, loadEvalData]);

  const loadSkills = useCallback(async (slug: string) => {
    if (baselineRef.current?.slug !== slug) return;
    const sequence = ++skillsRequestSequenceRef.current;
    const isCurrentRequest = () => skillsRequestSequenceRef.current === sequence && baselineRef.current?.slug === slug;
    setSkillsLoading(true);
    try {
      const [agentSkillList, allShared] = await Promise.all([
        api.listAgentSkills(slug),
        api.listAllSkills(),
      ]);
      if (!isCurrentRequest()) return;
      setAgentSkills(agentSkillList.filter((s) => s.scope === "agent"));
      const shared = allShared.filter((s) => s.scope === "shared");
      setSharedSkills(shared);
      const assigned = new Set(agentSkillList.filter((s) => s.scope === "shared").map((s) => s.id));
      setAssignedSkillIds(assigned);
    } catch {
      if (!isCurrentRequest()) return;
      setAgentSkills([]);
      setSharedSkills([]);
      setAssignedSkillIds(new Set());
    } finally {
      if (isCurrentRequest()) setSkillsLoading(false);
    }
  }, []);

  useEffect(() => {
    skillsRequestSequenceRef.current += 1;
    setAgentSkills([]);
    setAssignedSkillIds(new Set());
    setSkillsLoading(false);
  }, [selected?.slug]);

  useEffect(() => {
    if (selected && activeTab === "skills") {
      loadSkills(selected.slug);
    }
  }, [selected, activeTab, loadSkills]);

  const handleCreateAgentSkill = async (body: SkillCreate) => {
    if (!selected) return;
    setError(null);
    try {
      await api.createAgentSkill(selected.slug, body);
      await loadSkills(selected.slug);
      await refresh();
    } catch (e) {
      setError((e as Error).message || t("page.skillCreateFailed"));
      throw e;
    }
  };

  const handleUpdateAgentSkill = async (skillId: string, body: Partial<SkillCreate>) => {
    if (!selected) return;
    setError(null);
    try {
      await api.updateAgentSkill(selected.slug, skillId, body);
      await loadSkills(selected.slug);
      await refresh();
    } catch (e) {
      setError((e as Error).message || t("page.skillUpdateFailed"));
      throw e;
    }
  };

  const handleDeleteAgentSkill = async (skillId: string) => {
    if (!selected) return;
    setError(null);
    try {
      await api.deleteAgentSkill(selected.slug, skillId);
      await loadSkills(selected.slug);
      await refresh();
    } catch (e) {
      setError((e as Error).message || t("page.skillDeleteFailed"));
      throw e;
    }
  };

  const handleToggleAgentSkill = async (skillId: string) => {
    if (!selected) return;
    setError(null);
    try {
      await api.toggleAgentSkill(selected.slug, skillId);
      await loadSkills(selected.slug);
      await refresh();
    } catch (e) {
      setError((e as Error).message || t("page.skillToggleFailed"));
      throw e;
    }
  };

  const handleBatchAssignSkills = async (assign: string[], unassign: string[]) => {
    if (!selected) return;
    setError(null);
    try {
      await api.batchUpdateAgentSkills(selected.slug, { assign, unassign });
      await loadSkills(selected.slug);
      await refresh(true);
    } catch (e) {
      setError((e as Error).message || t("page.skillAssignFailed"));
      throw e;
    }
  };

  const publishAgent = async (force: boolean) => {
    if (!selected) return;
    setPublishing(true);
    setError(null);
    try {
      await api.publishAgent(selected.slug, {
        notes: publishNotes.trim() || undefined,
        force_publish_despite_failing_eval: force || undefined,
      });
      setShowPublishModal(false);
      setPublishNotes("");
      setEvalGateFailure(null);
      await refresh();
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) {
        setEvalGateFailure(e.detail as EvalGateFailureDetail);
      } else {
        setError((e as Error).message || t("page.publishFailed"));
      }
    } finally {
      setPublishing(false);
    }
  };

  const handlePublish = () => publishAgent(false);
  const handlePublishAnyway = () => publishAgent(true);

  const onOpenAnnounceModal = () => {
    setActiveTab("deploy");
    setShowAnnounceModal(true);
    setShowAnnouncePrompt(false);
  };
  const onCloseAnnounceModal = () => setShowAnnounceModal(false);
  const onDismissAnnouncePrompt = () => setShowAnnouncePrompt(false);

  const handleDiscardDraft = async () => {
    if (!selected) return;
    setError(null);
    try {
      await api.discardAgentDraft(selected.slug);
      await refresh();
    } catch (e: any) {
      setError(e.message || t("page.discardFailed"));
    }
  };

  const handleRestoreVersion = async (versionId: string) => {
    if (!selected) return;
    setRestoring(true);
    setError(null);
    try {
      await api.restoreAgentVersion(selected.slug, versionId);
      await refresh();
    } catch (e: any) {
      setError(e.message || t("page.restoreFailed"));
    } finally {
      setRestoring(false);
    }
  };

  const handleViewVersion = async (versionId: string) => {
    if (!selected) return;
    try {
      const detail = await api.getAgentVersion(selected.slug, versionId);
      setVersionDetail(detail);
    } catch (e: any) {
      setError(e.message || t("page.failedToLoadVersion"));
    }
  };

  const handleTestDraft = () => {
    if (!selected) return;
    navigate("/", { state: { presetAgentSlug: selected.slug, presetTestDraft: true } });
  };

  const save = async () => {
    if (!selected || !hasUnsavedEdits(selected, baselineRef.current)) return;
    setSaving(true);
    setError(null);
    try {
      const {
        id, slug, created_at, updated_at, updated_by, is_published, published_at, draft_config,
        visibility, allowed_users, beta_users, ...rest
      } = selected;
      await api.updateAgentSetting(selected.slug, rest as any);
      await refresh();
    } catch (e: any) {
      setError(e.message || t("page.saveFailed"));
    } finally {
      setSaving(false);
    }
  };

  const deployAgent = async (payload: { visibility: string; allowed_users: string[]; beta_users: string[] }) => {
    if (!selected) return;
    setDeploying(true);
    setError(null);
    try {
      await api.updateAgentSetting(selected.slug, payload as any);
      setShowDeployModal(false);
      setShowAnnouncePrompt(true);
      await refresh();
    } catch (e: any) {
      setError(e.message || t("page.saveFailed"));
    } finally {
      setDeploying(false);
    }
  };

  const create = async () => {
    if (!newAgent.slug.trim()) {
      setError(t("page.slugRequired"));
      return;
    }
    setCreating(true);
    setError(null);
    try {
      await api.createAgentSetting(newAgent);
      setShowCreate(false);
      setNewAgent(makeDefaultNewAgent(currentUser?.email || ""));
      await refresh();
    } catch (e: any) {
      setError(e.message || t("page.createFailed"));
    } finally {
      setCreating(false);
    }
  };

  const remove = async (slug: string) => {
    setDeleting(true);
    setError(null);
    try {
      await api.deleteAgentSetting(slug);
      setDeleteConfirm(null);
      if (selected?.slug === slug) closeSelected();
      await refresh();
    } catch (e: any) {
      setError(e.message || t("page.deleteFailed"));
    } finally {
      setDeleting(false);
    }
  };

  const toggleTool = (agent: AgentSetting | AgentSettingCreate, tool: string) => {
    const current = agent.tools || [];
    const next = current.includes(tool)
      ? current.filter((t) => t !== tool)
      : [...current, tool];
    if ("id" in agent) {
      setSelected({ ...(agent as AgentSetting), tools: next });
    } else {
      setNewAgent({ ...agent, tools: next });
    }
  };

  const toggleRoute = (agent: AgentSetting | AgentSettingCreate, slug: string) => {
    const current = agent.routes_to || [];
    const next = current.includes(slug)
      ? current.filter((s) => s !== slug)
      : [...current, slug];
    if ("id" in agent) {
      setSelected({ ...(agent as AgentSetting), routes_to: next });
    } else {
      setNewAgent({ ...agent, routes_to: next });
    }
  };

  const handleLaunchRun = () => {
    setLaunchRunForm({
      name: `Run ${new Date().toLocaleString()}`,
      thresholds: { answer_correctness: 0.5, faithfulness: 0.5, answer_relevancy: 0.5 },
      selectedTestSetIds: new Set(evalTestSets.map((ts) => ts.id)),
    });
    setShowLaunchRunModal(true);
  };

  const handleConfirmLaunchRun = async () => {
    if (!selected) return;
    if (!launchRunForm.name.trim() || launchRunForm.selectedTestSetIds.size === 0) return;
    setError(null);
    try {
      await api.createEvalRun(selected.slug, {
        name: launchRunForm.name,
        test_set_ids: Array.from(launchRunForm.selectedTestSetIds),
        thresholds: launchRunForm.thresholds,
      });
      setShowLaunchRunModal(false);
      setEvalSubTab("runs");
      loadEvalData(selected.slug);
      try {
        const agents = await api.listAgentSettings();
        const updated = agents.find((a) => a.slug === selected.slug);
        if (updated) {
          setSelected(updated);
          baselineRef.current = updated;
        }
      } catch { /* ignore */ }
    } catch (e) {
      setError((e as Error).message || t("page.failedToLaunchRun"));
    }
  };

  const handleViewRun = async (run: AgentEvalRun) => {
    if (!selected) return;
    setError(null);
    try {
      const detail = await api.getEvalRunDetail(selected.slug, run.id);
      setSelectedEvalRun(detail);
    } catch (e) {
      setError((e as Error).message || t("page.failedToLoadRunDetails"));
    }
  };

  const handleDeleteRun = async (run: AgentEvalRun) => {
    if (!selected) return;
    if (!confirm(t("page.deleteRunConfirm"))) return;
    setError(null);
    try {
      await api.deleteEvalRun(selected.slug, run.id);
      loadEvalData(selected.slug);
      try {
        const agents = await api.listAgentSettings();
        const updated = agents.find((a) => a.slug === selected.slug);
        if (updated) {
          setSelected(updated);
          baselineRef.current = updated;
        }
      } catch { /* ignore */ }
    } catch (e) {
      setError((e as Error).message || t("page.failedToDeleteRun"));
    }
  };

  const publishedCount = agents.filter((a) => a.is_published).length;
  const draftCount = agents.filter((a) => hasDraftChanges(a)).length;

  return (
    <div className="flex min-h-[calc(100dvh-9rem)] min-w-0 flex-col lg:h-[calc(100dvh-4rem)]">
      {!selected && (
        <AdminPageHeader
          eyebrow={t("page.eyebrow")}
          title={t("page.title")}
          description={
            agents.length > 0
              ? t("page.statsSummary", { total: agents.length, published: publishedCount, draft: draftCount })
              : t("page.description")
          }
          icon={Bot}
        >
          <Button
            variant="primary"
            onClick={() => { setShowCreate(true); setError(null); setNewAgent(makeDefaultNewAgent(currentUser?.email || "")); }}
          >
            <Plus className="h-3.5 w-3.5" />
            {t("page.createAgent")}
          </Button>
          <Button variant="secondary" onClick={() => refresh()}>
            <RefreshCw className="h-3.5 w-3.5" />
            {t("page.refresh")}
          </Button>
        </AdminPageHeader>
      )}

      {error && (
        <div className="mb-4 flex items-center gap-2 border border-danger/30 bg-danger-soft px-4 py-3 text-sm text-danger">
          <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-danger" />
          {error}
        </div>
      )}

      <div className="flex gap-4 flex-1 min-h-0">
        <div className={selected ? "hidden" : "w-full"}>
          <AgentListTable
            agents={agents}
            users={users}
            loading={loading}
            selectedSlug={selected?.slug ?? null}
            onSelect={(slug: string) => {
              const a = agents.find((ag) => ag.slug === slug);
              if (a) {
                setSelected(a);
                baselineRef.current = a;
                setActiveTab("overview");
                setShowAnnouncePrompt(false);
                navigate(`/admin/agents/${slug}/overview`);
              }
            }}
            onDelete={(slug: string) => setDeleteConfirm(slug)}
          />
        </div>

        <div className={selected ? "flex-1 min-w-0 h-full" : "hidden"}>
          {selected ? (
            <AgentDetailPanel
              selected={selected}
              agents={agents}
              sources={sources}
              connectors={connectors}
              toolDefinitions={toolDefinitions}
              users={users}
              models={models}
              uploadSettings={uploadSettings}
              activeTab={activeTab}
              setActiveTab={handleTabChange}
              setSelected={setSelected}
              onClose={closeSelected}
              saving={saving}
              isDirty={hasUnsavedEdits(selected, baselineRef.current)}
              onSave={save}
              toggleTool={toggleTool}
              toggleRoute={toggleRoute}
              versions={versions}
              restoring={restoring}
              onViewVersion={handleViewVersion}
              onRestoreVersion={handleRestoreVersion}
              versionDetail={versionDetail}
              onCloseVersionDetail={() => setVersionDetail(null)}
              feedbackSummary={feedbackSummary}
              feedbackList={feedbackList}
              feedbackLoading={feedbackLoading}
              selectedFeedback={selectedFeedback}
              onSelectFeedback={setSelectedFeedback}
              onCloseFeedback={() => setSelectedFeedback(null)}
              showPublishModal={showPublishModal}
              publishNotes={publishNotes}
              setPublishNotes={setPublishNotes}
              publishing={publishing}
              onPublish={handlePublish}
              onPublishAnyway={handlePublishAnyway}
              evalGateFailure={evalGateFailure}
              onOpenPublishModal={() => {
                setShowPublishModal(true);
                if (selected) loadEvalData(selected.slug);
              }}
              onDiscardDraft={handleDiscardDraft}
              onClosePublishModal={() => {
                setShowPublishModal(false);
                setPublishNotes("");
                setEvalGateFailure(null);
              }}
              showDeployModal={showDeployModal}
              deploying={deploying}
              onOpenDeployModal={() => setShowDeployModal(true)}
              onCloseDeployModal={() => setShowDeployModal(false)}
              onDeploy={deployAgent}
              showAnnounceModal={showAnnounceModal}
              onOpenAnnounceModal={onOpenAnnounceModal}
              onCloseAnnounceModal={onCloseAnnounceModal}
              showAnnouncePrompt={showAnnouncePrompt}
              onDismissAnnouncePrompt={onDismissAnnouncePrompt}
              onTestDraft={handleTestDraft}
              evalTestSets={evalTestSets}
              evalRuns={evalRuns}
              evalLoading={evalLoading}
              evalSubTab={evalSubTab}
              setEvalSubTab={setEvalSubTab}
              evalSchedules={evalSchedules}
              onSchedulesChanged={() => selected && loadEvalData(selected.slug)}
              onTestDataChanged={() => selected && loadEvalData(selected.slug)}
              showLaunchRunModal={showLaunchRunModal}
              launchRunForm={launchRunForm}
              setLaunchRunForm={setLaunchRunForm}
              onLaunchRun={handleLaunchRun}
              onConfirmLaunchRun={handleConfirmLaunchRun}
              onCloseLaunchRunModal={() => setShowLaunchRunModal(false)}
              selectedEvalRun={selectedEvalRun}
              onViewRun={handleViewRun}
              onCloseRunDetail={() => setSelectedEvalRun(null)}
              onDeleteRun={handleDeleteRun}
              selectedContext={selectedContext}
              onSelectContext={setSelectedContext}
              onCloseContext={() => setSelectedContext(null)}
              agentSkills={agentSkills}
              sharedSkills={sharedSkills}
              assignedSkillIds={assignedSkillIds}
              skillsLoading={skillsLoading}
              onCreateAgentSkill={handleCreateAgentSkill}
              onUpdateAgentSkill={handleUpdateAgentSkill}
              onDeleteAgentSkill={handleDeleteAgentSkill}
              onToggleAgentSkill={handleToggleAgentSkill}
              onBatchAssignSkills={handleBatchAssignSkills}
            />
          ) : (
            <div className="flex flex-col items-center justify-center h-64 text-tertiary">
              <Bot className="h-10 w-10 text-tertiary mb-3" />
              <p className="text-sm">{t("page.selectAgentToConfigure")}</p>
            </div>
          )}
        </div>
      </div>

      <CreateAgentPanel
        open={showCreate}
        onClose={() => { setShowCreate(false); setError(null); }}
        agent={newAgent}
        onChange={setNewAgent}
        onCreate={create}
        creating={creating}
        users={users}
        models={models}
        currentUserEmail={currentUser?.email}
        error={error}
        onClearError={() => setError(null)}
      />

      {deleteConfirm && (
        <DeleteConfirmModal
          slug={deleteConfirm}
          referencedBy={agents.filter((a) => a.slug !== deleteConfirm && (a.routes_to || []).includes(deleteConfirm)).map((a) => a.slug)}
          deleting={deleting}
          onCancel={() => setDeleteConfirm(null)}
          onConfirm={() => remove(deleteConfirm)}
        />
      )}
    </div>
  );
}

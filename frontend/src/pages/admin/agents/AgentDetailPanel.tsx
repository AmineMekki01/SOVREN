import { useTranslation } from "react-i18next";
import type { TFunction } from "i18next";
import { Loader2, Save, ChevronLeft, Eye, RotateCcw, Rocket, Users, Megaphone, ShieldAlert, Sparkles } from "lucide-react";
import type {
  AgentSetting, AgentSettingCreate, AgentVersion, AgentVersionDetail,
  AgentFeedbackSummary, MessageFeedback, AgentEvalTestSetDetail, AgentEvalRun,
  AgentEvalRunDetail, AgentEvalSchedule, DbUser, KnowledgeSource, UploadSettings,
  ModelOption, Skill, SkillCreate, EvalGateFailureDetail, Connector, ToolDefinition,
} from "@/lib/api";
import { getAllTabs, getToolInfo, hasDraftChanges, type TabKey } from "./agentUtils";
import OverviewTab from "./tabs/OverviewTab";
import ToolsTab from "./tabs/ToolsTab";
import SkillsTab from "./tabs/SkillsTab";
import KnowledgeTab from "./tabs/KnowledgeTab";
import DeployTab from "./tabs/DeployTab";
import RoutingTab from "./tabs/RoutingTab";
import PromptsTab from "./tabs/PromptsTab";
import WorkflowTab from "./tabs/WorkflowTab";
import VersionsTab from "./tabs/VersionsTab";
import FeedbackTab from "./tabs/FeedbackTab";
import EvalTab from "./tabs/EvalTab";
import VersionDiffModal from "./modals/VersionDiffModal";
import FeedbackDetailModal from "./modals/FeedbackDetailModal";
import { DeployModal, PublishModal } from "./modals/SimpleModals";
import { LaunchRunModal, RunDetailModal, ContextModal } from "./modals/EvalModals";
import Button from "@/components/ui/Button";
import Tag from "@/components/ui/Tag";
import { cn } from "@/components/ui/cn";
import { useDesktopLayout } from "@/components/ui/ResponsiveNavigation";

interface Props {
  selected: AgentSetting;
  agents: AgentSetting[];
  sources: KnowledgeSource[];
  connectors?: Connector[];
  toolDefinitions?: ToolDefinition[];
  users: DbUser[];
  models: ModelOption[];
  uploadSettings: UploadSettings | null;
  activeTab: TabKey;
  setActiveTab: (t: TabKey) => void;
  setSelected: (a: AgentSetting) => void;
  onClose: () => void;
  saving: boolean;
  isDirty: boolean;
  onSave: () => void;

  toggleTool: (agent: AgentSetting | AgentSettingCreate, tool: string) => void;
  toggleRoute: (agent: AgentSetting | AgentSettingCreate, slug: string) => void;

  versions: AgentVersion[];
  restoring: boolean;
  onViewVersion: (versionId: string) => void;
  onRestoreVersion: (versionId: string) => void;
  versionDetail: AgentVersionDetail | null;
  onCloseVersionDetail: () => void;

  feedbackSummary: AgentFeedbackSummary | null;
  feedbackList: MessageFeedback[];
  feedbackLoading: boolean;
  selectedFeedback: MessageFeedback | null;
  onSelectFeedback: (f: MessageFeedback) => void;
  onCloseFeedback: () => void;

  showPublishModal: boolean;
  publishNotes: string;
  setPublishNotes: (v: string) => void;
  publishing: boolean;
  onPublish: () => void;
  onOpenPublishModal: () => void;
  onDiscardDraft: () => void;
  onClosePublishModal: () => void;
  evalGateFailure: EvalGateFailureDetail | null;
  onPublishAnyway: () => void;

  showDeployModal: boolean;
  deploying: boolean;
  onOpenDeployModal: () => void;
  onCloseDeployModal: () => void;
  onDeploy: (payload: { visibility: string; allowed_users: string[]; beta_users: string[] }) => void;

  showAnnounceModal: boolean;
  onOpenAnnounceModal: () => void;
  onCloseAnnounceModal: () => void;
  showAnnouncePrompt: boolean;
  onDismissAnnouncePrompt: () => void;

  onTestDraft: () => void;

  evalTestSets: AgentEvalTestSetDetail[];
  evalRuns: AgentEvalRun[];
  evalLoading: boolean;
  evalSubTab: "tests" | "runs" | "schedules";
  setEvalSubTab: (t: "tests" | "runs" | "schedules") => void;
  evalSchedules: AgentEvalSchedule[];
  onSchedulesChanged: () => void;
  onTestDataChanged: () => void;

  showLaunchRunModal: boolean;
  launchRunForm: { name: string; thresholds: Record<string, number>; selectedTestSetIds: Set<string> };
  setLaunchRunForm: (fn: (p: any) => any) => void;
  onLaunchRun: () => void;
  onConfirmLaunchRun: () => void;
  onCloseLaunchRunModal: () => void;

  selectedEvalRun: AgentEvalRunDetail | null;
  onViewRun: (run: AgentEvalRun) => void;
  onCloseRunDetail: () => void;
  onDeleteRun: (run: AgentEvalRun) => void;

  selectedContext: string | null;
  onSelectContext: (ctx: string) => void;
  onCloseContext: () => void;

  agentSkills: Skill[];
  sharedSkills: Skill[];
  assignedSkillIds: Set<string>;
  skillsLoading: boolean;
  onCreateAgentSkill: (body: SkillCreate) => Promise<void>;
  onUpdateAgentSkill: (skillId: string, body: Partial<SkillCreate>) => Promise<void>;
  onDeleteAgentSkill: (skillId: string) => Promise<void>;
  onToggleAgentSkill: (skillId: string) => Promise<void>;
  onBatchAssignSkills: (assign: string[], unassign: string[]) => Promise<void>;
}

const GROUPS: { labelKey: string; tabs: TabKey[] }[] = [
  { labelKey: "detailPanel.groupDefine", tabs: ["overview", "knowledge", "skills"] },
  { labelKey: "detailPanel.groupCanDo", tabs: ["tools", "routing", "workflow"] },
  { labelKey: "detailPanel.groupMeetIt", tabs: ["prompts", "deploy", "versions"] },
  { labelKey: "detailPanel.groupDoing", tabs: ["evaluation", "feedback"] },
];

interface TabMeta {
  text: string;
  empty: boolean;
}

function tabMeta(
  key: TabKey,
  s: AgentSetting,
  t: TFunction,
  extra: { agentSkillsCount: number; versionsCount: number; evalTestsCount: number; feedbackTotal: number }
): TabMeta | null {
  switch (key) {
    case "overview": {
      const approxTok = s.system_prompt ? Math.max(1, Math.round(s.system_prompt.length / 4)) : 0;
      return approxTok > 0
        ? { text: t("detailPanel.metaTokens", { count: approxTok }), empty: false }
        : { text: t("detailPanel.metaEmpty"), empty: true };
    }
    case "knowledge": {
      const n = s.connected_sources?.length ?? 0;
      return n > 0
        ? { text: t("detailPanel.metaSources", { count: n }), empty: false }
        : { text: t("detailPanel.metaEmpty"), empty: true };
    }
    case "skills":
      return extra.agentSkillsCount > 0
        ? { text: String(extra.agentSkillsCount), empty: false }
        : { text: t("detailPanel.metaEmpty"), empty: true };
    case "tools": {
      const n = s.tools?.length ?? 0;
      return n > 0
        ? { text: t("detailPanel.metaTools", { count: n }), empty: false }
        : { text: t("detailPanel.metaEmpty"), empty: true };
    }
    case "routing":
      if (s.is_orchestrator) return { text: t("detailPanel.metaSupervising"), empty: false };
      if (s.is_router) return { text: t("detailPanel.metaRouting"), empty: false };
      return { text: t("detailPanel.metaOff"), empty: true };
    case "workflow":
      return null;
    case "prompts": {
      const n = s.suggested_prompts?.length ?? 0;
      return { text: t("detailPanel.metaOfSix", { count: n }), empty: n === 0 };
    }
    case "deploy": {
      const label =
        s.visibility === "admin_only"
          ? t("deployTab.visibilityAdminOnly")
          : s.visibility === "restricted"
          ? t("deployTab.visibilityRestricted")
          : t("deployTab.visibilityAll");
      return { text: label, empty: false };
    }
    case "versions":
      return extra.versionsCount > 0 ? { text: String(extra.versionsCount), empty: false } : null;
    case "evaluation":
      return extra.evalTestsCount > 0
        ? { text: t("detailPanel.metaTests", { count: extra.evalTestsCount }), empty: false }
        : null;
    case "feedback":
      return extra.feedbackTotal > 0
        ? { text: String(extra.feedbackTotal), empty: false }
        : { text: t("detailPanel.metaNoneYet"), empty: true };
    default:
      return null;
  }
}

export default function AgentDetailPanel(props: Props) {
  const { t } = useTranslation("adminAgents");
  const desktop = useDesktopLayout();
  const s = props.selected;
  const allTabs = getAllTabs(t);
  const toolInfo = getToolInfo(t);
  const assignedTools = (s.tools ?? []).map((slug) => {
    const definition = props.toolDefinitions?.find((tool) => tool.slug === slug);
    return { slug, label: definition?.name ?? toolInfo[slug]?.label ?? slug };
  });
  const connectedSources = props.sources.filter((source) => (s.connected_sources ?? []).includes(source.id));
  const visibleTabs = s.agent_type === "deep_research"
    ? allTabs.filter((tab) => ["overview", "knowledge", "deploy", "versions", "feedback"].includes(tab.key))
    : s.agent_type === "legal"
    ? allTabs.filter((tab) => ["overview", "tools", "skills", "knowledge", "deploy", "versions", "feedback"].includes(tab.key))
    : allTabs;
  const showDiscardAndTest = s.is_published && hasDraftChanges(s);
  const metaExtra = {
    agentSkillsCount: props.agentSkills.length + props.assignedSkillIds.size,
    versionsCount: props.versions.length,
    evalTestsCount: props.evalTestSets.length,
    feedbackTotal: props.feedbackSummary?.total ?? 0,
  };

  return (
    <div className="flex-1 min-w-0 h-full">
      <div className="flex h-full flex-col rounded-2xl border border-line bg-card shadow-sm">
        <div className="flex min-w-0 flex-wrap items-center justify-between gap-3 border-b border-line px-3 py-3 sm:px-5 sm:py-4">
          <div className="flex min-w-0 items-center gap-3">
            <button
              onClick={props.onClose}
              className="p-2 text-tertiary transition hover:bg-hover hover:text-primary"
              aria-label={t("detailPanel.backToList")}
              title={t("detailPanel.backToList")}
            >
              <ChevronLeft className="h-4 w-4" />
            </button>
            <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-md bg-ink text-[10px] font-bold text-white">
              {(s.name || s.slug).slice(0, 2).toUpperCase()}
            </div>
            <div className="min-w-0">
              <div className="flex items-center gap-2">
                <h2 className="truncate text-lg font-extrabold tracking-tight text-primary">{s.name || s.slug}</h2>
                {s.is_published ? (
                  hasDraftChanges(s) ? (
                    <Tag variant="warning" dot>{t("detailPanel.modified")}</Tag>
                  ) : (
                    <Tag variant="success" dot>{t("detailPanel.published")}</Tag>
                  )
                ) : (
                  <Tag variant="neutral">{t("detailPanel.draft")}</Tag>
                )}
              </div>
              <p className="eyebrow mt-0.5 truncate">
                {s.slug} · {s.agent_type}
                {s.created_by ? ` · ${t("detailPanel.ownedBy", { owner: s.created_by })}` : ""}
              </p>
            </div>
          </div>
          <div className="flex max-w-full flex-wrap items-center gap-2">
            <Button variant="secondary" onClick={props.onOpenDeployModal}>
              <Users className="h-3.5 w-3.5" />
              {t("deployModal.title")}
            </Button>
            {showDiscardAndTest && (
              <Button variant="secondary" onClick={props.onTestDraft}>
                <Eye className="h-3.5 w-3.5" />
                {t("detailPanel.testDraft")}
              </Button>
            )}
            <Button variant="primary" onClick={props.onOpenPublishModal}>
              <Rocket className="h-3.5 w-3.5" />
              {t("detailPanel.publish")}
            </Button>
          </div>
        </div>

        {s.sovereignty_status === "frontier_only" && (
          <div className="flex flex-wrap items-center gap-2 border-b border-line bg-danger-soft px-5 py-3 text-sm">
            <ShieldAlert className="h-4 w-4 shrink-0 text-danger" />
            <span className="font-medium text-danger">{t("sovereignty.frontierOnlyTitle")}</span>
            <span className="text-secondary">{t("sovereignty.frontierOnlyBody")}</span>
          </div>
        )}
        {s.sovereignty_status === "sovereign_only" && (
          <div className="flex flex-wrap items-center gap-2 border-b border-line bg-brand-soft px-5 py-3 text-sm">
            <Sparkles className="h-4 w-4 shrink-0 text-brand" />
            <span className="font-medium text-brand">{t("sovereignty.sovereignOnlyTitle")}</span>
            <span className="text-secondary">{t("sovereignty.sovereignOnlyBody")}</span>
          </div>
        )}

        {props.showAnnouncePrompt && (
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line bg-brand/5 px-3 py-3 sm:px-5">
            <div className="flex min-w-0 flex-wrap items-center gap-2 text-sm">
              <Megaphone className="h-4 w-4 shrink-0 text-brand" />
              <span className="font-medium text-primary">{t("detailPanel.announcePromptTitle", { name: s.name || s.slug })}</span>
              <span className="text-tertiary">{t("detailPanel.announcePromptBody")}</span>
            </div>
            <div className="flex max-w-full flex-wrap items-center gap-2">
              <Button variant="secondary" size="sm" onClick={props.onDismissAnnouncePrompt}>
                {t("detailPanel.announcePromptSkip")}
              </Button>
              <Button size="sm" onClick={props.onOpenAnnounceModal}>
                {t("detailPanel.announcePromptAction")}
              </Button>
            </div>
          </div>
        )}

        {!desktop && <div className="shrink-0 border-b border-line p-3">
          <label className="mb-1 block text-xs font-medium text-secondary" htmlFor="agent-section">{t("detailPanel.section")}</label>
          <select id="agent-section" value={props.activeTab} onChange={(event) => props.setActiveTab(event.target.value as TabKey)} className="h-11 w-full min-w-0 border border-line bg-card px-2 text-sm text-primary">
            {visibleTabs.map((tab) => <option key={tab.key} value={tab.key}>{tab.label}</option>)}
          </select>
        </div>}
        <div className="flex flex-1 min-h-0 min-w-0">
          {desktop && (
          <nav className="w-[230px] shrink-0 overflow-y-auto border-r border-line bg-card py-3">
            {GROUPS.map((group) => {
              const keysInGroup = group.tabs.filter((k) => visibleTabs.some((vt) => vt.key === k));
              if (keysInGroup.length === 0) return null;
              return (
                <div key={group.labelKey} className="mb-4">
                  <p className="eyebrow mb-1 px-4">{t(group.labelKey)}</p>
                  {keysInGroup.map((key) => {
                    const tab = visibleTabs.find((vt) => vt.key === key)!;
                    const Icon = tab.icon;
                    const active = props.activeTab === key;
                    const meta = tabMeta(key, s, t, metaExtra);
                    return (
                      <button
                        key={key}
                        onClick={() => props.setActiveTab(key)}
                        className={cn(
                          "flex w-full items-center gap-2 rounded-lg py-2 pl-3.5 pr-3 text-left text-[12.5px] transition",
                          active
                            ? "border-brand border-l-0 bg-hover font-medium text-primary"
                            : "border-transparent text-secondary hover:bg-hover hover:text-primary"
                        )}
                      >
                        <Icon className="hidden" />
                        <span className="min-w-0 flex-1 truncate">{tab.label}</span>
                        {meta && (
                          <span className={cn("shrink-0 text-[10.5px] tabular-nums", meta.empty ? "text-brand" : "text-tertiary")}>
                            {meta.text}
                          </span>
                        )}
                      </button>
                    );
                  })}
                </div>
              );
            })}
          </nav>
          )}

          <div className="min-w-0 flex-1 overflow-auto bg-app-surface p-3 space-y-4 sm:p-5">
            {props.activeTab === "overview" && (
              <OverviewTab selected={s} setSelected={props.setSelected} users={props.users} models={props.models} />
            )}
            {props.activeTab === "tools" && (
              <ToolsTab key={s.slug} selected={s} setSelected={props.setSelected} toggleTool={props.toggleTool} connectors={props.connectors} toolDefinitions={props.toolDefinitions} />
            )}
            {props.activeTab === "skills" && (
              <SkillsTab
                key={s.slug}
                agentSlug={s.slug}
                agentName={s.name || s.slug}
                isPublished={s.is_published}
                agentSkills={props.agentSkills}
                sharedSkills={props.sharedSkills}
                assignedSkillIds={props.assignedSkillIds}
                loading={props.skillsLoading}
                onCreateSkill={props.onCreateAgentSkill}
                onUpdateSkill={props.onUpdateAgentSkill}
                onDeleteSkill={props.onDeleteAgentSkill}
                onToggleSkill={props.onToggleAgentSkill}
                onBatchAssign={props.onBatchAssignSkills}
              />
            )}
            {props.activeTab === "knowledge" && (
              <KnowledgeTab key={s.slug} selected={s} setSelected={props.setSelected} sources={props.sources} uploadSettings={props.uploadSettings} />
            )}
            {props.activeTab === "deploy" && (
              <DeployTab
                selected={s}
                users={props.users}
                showAnnounceModal={props.showAnnounceModal}
                onOpenAnnounceModal={props.onOpenAnnounceModal}
                onCloseAnnounceModal={props.onCloseAnnounceModal}
              />
            )}
            {props.activeTab === "routing" && (
              <RoutingTab selected={s} setSelected={props.setSelected} agents={props.agents} toggleRoute={props.toggleRoute} />
            )}
            {props.activeTab === "workflow" && (
              <WorkflowTab selected={s} agents={props.agents} />
            )}
            {props.activeTab === "prompts" && (
              <PromptsTab selected={s} setSelected={props.setSelected} />
            )}
            {props.activeTab === "versions" && (
              <VersionsTab versions={props.versions} publishedVersionId={props.selected.published_version_id} restoring={props.restoring} onViewVersion={props.onViewVersion} onRestoreVersion={props.onRestoreVersion} />
            )}
            {props.activeTab === "feedback" && (
              <FeedbackTab feedbackSummary={props.feedbackSummary} feedbackList={props.feedbackList} feedbackLoading={props.feedbackLoading} onSelectFeedback={props.onSelectFeedback} />
            )}
            {props.activeTab === "evaluation" && (
              <EvalTab
                assignedTools={assignedTools}
                connectedSources={connectedSources}
                evalTestSets={props.evalTestSets}
                evalRuns={props.evalRuns}
                evalLoading={props.evalLoading}
                evalSubTab={props.evalSubTab}
                setEvalSubTab={props.setEvalSubTab}
                agentSlug={props.selected.slug}
                evalSchedules={props.evalSchedules}
                onSchedulesChanged={props.onSchedulesChanged}
                onTestDataChanged={props.onTestDataChanged}
                onLaunchRun={props.onLaunchRun}
                onViewRun={props.onViewRun}
                onDeleteRun={props.onDeleteRun}
              />
            )}
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-3 border-t border-line bg-card px-3 py-3 sm:px-5">
          <span className={cn("h-2 w-2 shrink-0", props.isDirty ? "bg-brand" : "bg-line")} />
          <p className="text-sm text-secondary">
            {props.isDirty ? t("detailPanel.unsavedChanges") : t("detailPanel.noUnsavedChanges")}
          </p>
          <div className="ml-auto flex max-w-full flex-wrap items-center gap-2">
            {showDiscardAndTest && (
              <Button variant="ghost" onClick={props.onDiscardDraft}>
                <RotateCcw className="h-3.5 w-3.5" />
                {t("detailPanel.discard")}
              </Button>
            )}
            <Button variant="secondary" onClick={props.onSave} disabled={props.saving || !props.isDirty}>
              {props.saving ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}
              {props.saving ? t("detailPanel.saving") : t("detailPanel.saveChanges")}
            </Button>
          </div>
        </div>
      </div>

      {props.showDeployModal && (
        <DeployModal
          initialVisibility={s.visibility || "all"}
          initialAllowedUsers={s.allowed_users || []}
          initialBetaUsers={s.beta_users || []}
          users={props.users}
          deploying={props.deploying}
          onCancel={props.onCloseDeployModal}
          onDeploy={props.onDeploy}
        />
      )}

      {props.showPublishModal && (
        <PublishModal
          isPublished={s.is_published}
          publishNotes={props.publishNotes}
          setPublishNotes={props.setPublishNotes}
          publishing={props.publishing}
          onCancel={props.onClosePublishModal}
          onPublish={props.onPublish}
          evalRuns={props.evalRuns}
          hasDraft={!!(s.draft_config && Object.keys(s.draft_config).length > 0)}
          evalGateFailure={props.evalGateFailure}
          onPublishAnyway={props.onPublishAnyway}
        />
      )}

      {props.versionDetail && (
        <VersionDiffModal versionDetail={props.versionDetail} selected={s} sources={props.sources} onClose={props.onCloseVersionDetail} />
      )}

      {props.selectedFeedback && (
        <FeedbackDetailModal feedback={props.selectedFeedback} onClose={props.onCloseFeedback} />
      )}

      {props.showLaunchRunModal && (
        <LaunchRunModal
          launchRunForm={props.launchRunForm}
          setLaunchRunForm={props.setLaunchRunForm}
          evalTestSets={props.evalTestSets}
          onClose={props.onCloseLaunchRunModal}
          onLaunch={props.onConfirmLaunchRun}
        />
      )}

      {props.selectedEvalRun && (
        <RunDetailModal
          run={props.selectedEvalRun}
          agentSlug={s.slug}
          onClose={props.onCloseRunDetail}
          onContextClick={props.onSelectContext}
        />
      )}

      {props.selectedContext && (
        <ContextModal context={props.selectedContext} onClose={props.onCloseContext} />
      )}
    </div>
  );
}

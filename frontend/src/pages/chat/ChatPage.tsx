import CommandApprovalCard from "./coding/CommandApprovalCard";
import { EvidenceProvider, useEvidence } from "./evidence/EvidenceContext";
import ActivityInspector from "./evidence/ActivityInspector";
import { restoreActivityHistory } from "./evidence/activityHistory";
import CodingWorkspacePanel from "./coding/CodingWorkspacePanel";
import { useLocalCodingBridge } from "./coding/useLocalCodingBridge";
import { ProjectFolderEditor } from "./projects/ProjectOrganization";
import ProjectEditor from "./projects/ProjectEditor";
import ProjectWorkspace from "./projects/ProjectWorkspace";
import type { Project, ProjectInput } from "./api";
import ChatAnnouncements from "./components/ChatAnnouncements";
import ResponsiveNavigation, { NavigationTrigger, useNavigationDrawer } from "@/components/ui/ResponsiveNavigation";
import { useWorkspaceViewport } from "@/hooks/useWorkspaceViewport";
import { useCallback, useEffect, useRef, useState, type Dispatch, type SetStateAction } from "react";
import { useParams, useNavigate, useLocation } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { Loader2, Brain, FlaskConical } from "lucide-react";

import AgentSwitcher from "@/pages/chat/components/AgentSwitcher";
import Composer from "@/pages/chat/components/Composer";
import JiraTicketButton from "@/pages/chat/components/JiraTicketButton";
import MemoryPanel from "@/pages/chat/components/MemoryPanel";
import MessageList, { type DisplayMessage } from "@/pages/chat/components/MessageList";
import ModeSelector, { type Mode } from "@/pages/chat/components/ModeSelector";
import Sidebar from "@/pages/chat/components/Sidebar";
import { useChatStream, type SourceInfo, type StepPayload } from "@/pages/chat/hooks/useChatStream";
import { useDeepResearchChat } from "@/pages/chat/hooks/useDeepResearchChat";
import { api, ApiError, type Agent, type Conversation, type ConversationFolder } from "@/lib/api";
import type { PublicErrorPayload } from "@/lib/errors";
import i18n from "@/lib/i18n";
import type { ChatUploadLimits, NewPendingQuestionPayload, PreparedAttachment } from "@/pages/chat/api";
import { useDraftAgentPreview } from "@/pages/chat/hooks/useDraftAgentPreview";
import { useAuth } from "@/stores/auth";

/** Appends an incoming step event to a message's step history instead of
 * overwriting it, so the UI can show a running list of what the agent has
 * done, not just the latest step. */
function appendStep(m: DisplayMessage, s: StepPayload): DisplayMessage {
  const history = [...(m.stepsHistory ?? [])];
  const index = s.id ? history.findIndex(entry => entry.id === s.id) : -1;
  if (index >= 0) history[index] = s;
  else history.push(s);
  return { ...m, step: s.step, stepTool: s.tool, stepDetail: s.detail, stepsHistory: history };
}

function localizedError(error: PublicErrorPayload): string {
  const key = error.code === "provider_unavailable" && !error.retryable
    ? "provider_configuration"
    : error.code;
  return i18n.t(`chat.errors.${key}`, { defaultValue: error.detail });
}

function placeholderStreamHandlers(
  placeholderId: string,
  setMessages: Dispatch<SetStateAction<DisplayMessage[]>>,
) {
  const patch = (fn: (m: DisplayMessage) => DisplayMessage) =>
    setMessages((ms) => ms.map((m) => (m.id === placeholderId ? fn(m) : m)));
  return {
    onAgent: (slug: string) => patch((m) => ({ ...m, agent_id: slug })),
    onToken: (delta: string) => patch((m) => ({ ...m, content: m.content + delta })),
    onStep: (s: StepPayload) => patch((m) => appendStep(m, s)),
    onSources: (sources: SourceInfo[]) => patch((m) => ({ ...m, sources })),
    onChart: (charts: Record<string, unknown>) => patch((m) => ({ ...m, chart_data: charts })),
    onError: (error: PublicErrorPayload) =>
      patch((m) => ({
        ...m,
        content: `${m.content ? `${m.content}\n\n` : ""}⚠️ ${localizedError(error)}`,
        status: "error" as const,
        error_category: error.code,
        error_retryable: error.retryable,
        streaming: false,
        step: undefined,
      })),
  };
}

export default function ChatPage() {
  return <EvidenceProvider><ChatWorkspace /></EvidenceProvider>;
}

function ChatWorkspace() {
  const evidence = useEvidence();
  const localCoding = useLocalCodingBridge();
  const { t } = useTranslation();
  const { conversationId: urlConversationId } = useParams();
  const navigate = useNavigate();
  const location = useLocation();
  const navigation = useNavigationDrawer(location.pathname);
  const viewportRef = useWorkspaceViewport();
  const presetRef = useRef(
    (location.state as { presetAgentSlug?: string; presetTestDraft?: boolean } | null) ?? null
  );
  const didInitAgentRef = useRef(false);
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [projects, setProjects] = useState<Project[]>([]);
  const [folderEditor, setFolderEditor] = useState<{ projectId: string; folder?: ConversationFolder } | null>(null);
  const [projectEditor, setProjectEditor] = useState<{ project?: Project; folder?: ConversationFolder } | null>(null);
  const [conversationProjectId, setConversationProjectId] = useState<string | null>(null);
  const [conversationMemoryEnabled, setConversationMemoryEnabled] = useState(true);
  const [readOnlyCoding, setReadOnlyCoding] = useState(false);
  const [projectError, setProjectError] = useState("");
  const queryFolderId = new URLSearchParams(location.search).get("folder");
  const queryProjectId = new URLSearchParams(location.search).get("project");
  const projectId = urlConversationId ? conversationProjectId : queryProjectId;
  const activeProject = projects.find(p => p.id === projectId);
  const projectOverview = !urlConversationId && !!queryProjectId && !new URLSearchParams(location.search).has("chat");
  const [folders, setFolders] = useState<ConversationFolder[]>([]);
  const [agents, setAgents] = useState<Agent[]>([]);
  const desktopCoding = typeof window !== "undefined" && Boolean(window.electronAPI?.localCoding);
  const selectableAgents = desktopCoding ? agents : agents.filter((agent) => agent.agent_type !== "coding");
  const [activeId, setActiveId] = useState<string | null>(null);
  const [messages, setMessages] = useState<DisplayMessage[]>([]);
  const [selectedAgent, setSelectedAgent] = useState("");
  const [mode, setMode] = useState<Mode>("auto");
  const [codingModel, setCodingModel] = useState("");
  const [codingReasoning, setCodingReasoning] = useState("");
  const [focusKey, setFocusKey] = useState(0);
  const chatDropTargetRef = useRef<HTMLElement>(null);
  const [hasLoaded, setHasLoaded] = useState(false);
  const [testDraft, setTestDraft] = useState(false);
  const [feedbackMap, setFeedbackMap] = useState<Record<string, { thumbs_up: boolean }>>({});
  const [showMemoryPanel, setShowMemoryPanel] = useState(false);
  useEffect(() => { if (evidence?.target) setShowMemoryPanel(false); }, [evidence?.target]);
  const [sharedByMe, setSharedByMe] = useState(false);
  const [sharedByName, setSharedByName] = useState<string | null>(null);
  const [sharedBaseMessageCount, setSharedBaseMessageCount] = useState<number | null>(null);
  const { send, stop, streaming, regenerate, editMessage, answerPendingQuestion } = useChatStream();
  const dr = useDeepResearchChat();
  // A response is in flight over either the SSE (streaming) or WebSocket
  // (dr.streaming) transport -- every "is something already running" guard
  // in this component should check this, not either flag alone.
  const isBusy = streaming || dr.streaming;
  const { isAdmin, isAIAdmin } = useAuth();
  // Deep research runs its own pipeline and has no draft preview; the toggle
  // must read as unavailable there rather than silently ignored.
  const selectedIsDeepResearch = agents.find((a) => a.slug === selectedAgent)?.agent_type === "deep_research";
  const selectedIsCoding = agents.find((a) => a.slug === selectedAgent)?.agent_type === "coding";
  const selectedCodingModel = agents.find((a) => a.slug === selectedAgent)?.model_id;
  useEffect(() => { setCodingModel(""); setCodingReasoning(""); }, [selectedAgent]);
  useEffect(() => {
    if (selectedIsDeepResearch && testDraft) setTestDraft(false);
  }, [selectedIsDeepResearch, testDraft]);
  const draftAgentPreview = useDraftAgentPreview(testDraft, selectedAgent, isAdmin() || isAIAdmin());
  const sendingRef = useRef(false);
  // Mirror of activeId for async send-time paths — Composer's upload pipeline
  // may create the conversation before handleSendImpl's render-stale copy
  // of activeId has caught up; reading the ref prevents a second create.
  const activeIdRef = useRef<string | null>(activeId);
  activeIdRef.current = activeId;
  // Bumped when the user switches conversations or starts a new chat, so the
  // composer drops files staged against the previous conversation. Deliberately
  // NOT bumped by ensureConversation: a send-created conversation keeps the
  // files that were just attached for it.
  const [composerEpoch, setComposerEpoch] = useState(0);
  // Coalesces concurrent ensureConversation calls: two attaches fired before
  // the first create resolves must share one conversation, not open two.
  const pendingConversationRef = useRef<Promise<string> | null>(null);
  const [uploadLimits, setUploadLimits] = useState<ChatUploadLimits>({
    enabled: true,
    max_file_size_mb: 25,
    max_files_per_message: 5,
  });
  const [resolution, setResolution] = useState<{
    id: string;
    state: "loading" | "not-found" | "unauthorized" | "error";
  } | null>(null);

  const appendNewPendingQuestion = useCallback((newQuestion?: NewPendingQuestionPayload) => {
    if (!newQuestion) return;
    setMessages((ms) => [
      ...ms,
      {
        id: newQuestion.message_id,
        serverId: newQuestion.message_id,
        role: "assistant" as const,
        content: newQuestion.pending_question.question,
        agent_id: newQuestion.agent_id,
        pending_question: newQuestion.pending_question,
      },
    ]);
  }, []);

  const loadFolders = useCallback(async () => {
    try {
      const data = await api.listConversationFolders();
      setFolders(data);
    } catch {
    }
  }, []);

  const loadConversations = useCallback(async () => {
    try {
      const data = await api.listConversations();
      setConversations(data);
    } catch {
      // ignore
    }
  }, []);

  useEffect(() => {
    loadConversations();
    loadFolders();
    api.listProjects().then(setProjects).catch(() => setProjectError(t("projects.failed")));
    api.getChatUploadLimits()
      .then(setUploadLimits)
      .catch(() => {});
    api.listAgents()
      .then((loaded) => {
        setAgents(loaded);
        const available = desktopCoding ? loaded : loaded.filter((agent) => agent.agent_type !== "coding");
        if (available.length && !didInitAgentRef.current) {
          didInitAgentRef.current = true;
          const preset = presetRef.current;
          presetRef.current = null;
          const codingSlug = new URLSearchParams(location.search).get("coding");
          const presetAgent = codingSlug ? available.find(a => a.slug === codingSlug && a.agent_type === "coding") : preset?.presetAgentSlug
            ? available.find((a) => a.slug === preset.presetAgentSlug)
            : undefined;
          if (presetAgent) {
            setSelectedAgent(presetAgent.slug);
            if (preset?.presetTestDraft) setTestDraft(true);
          } else {
            const chat = available.find((a) => a.slug === "chat");
            const router = available.find((a) => a.slug.includes("general") || a.name?.toLowerCase().includes("router"));
            const entry = chat ? chat.slug : (router ? router.slug : available[0].slug);
            setSelectedAgent(entry);
          }
        }
      })
      .catch(() => {})
      .finally(() => setHasLoaded(true));
  }, [loadConversations, loadFolders, desktopCoding]);

  useEffect(() => {
    if (!desktopCoding) return;
    const slug = new URLSearchParams(location.search).get("coding");
    if (slug && agents.some(a => a.slug === slug && a.agent_type === "coding")) setSelectedAgent(slug);
  }, [location.search, agents, desktopCoding]);

  // Electron desktop shell: listen for navigation requests from the tray
  // menu and overlay wheel (e.g. "New Chat" clears to "/").
  useEffect(() => {
    if (!window.electronAPI) return;
    window.electronAPI.onNavigate((path: string) => {
      navigate(path);
    });
  }, [navigate]);

  const openConversation = useCallback(async (id: string) => {
    setActiveId(id);
    setFocusKey((k) => k + 1);
    setComposerEpoch((e) => e + 1);
    setMessages([]);
    setFeedbackMap({});
    const detail = await api.getConversation(id);
    setConversationProjectId(detail.project_id ?? null);
    setConversationMemoryEnabled(detail.project_memory_enabled !== false);
    setSharedByMe(detail.shared_by_user_id != null);
    setSharedByName(detail.shared_by_name ?? null);
    setSharedBaseMessageCount(detail.shared_base_message_count ?? null);
    setActiveId((current) => {
      if (current === id) {
        setMessages(
          detail.messages.map((m) => ({
            id: m.id,
            role: m.role,
            content: m.content,
            agent_id: m.agent_id,
            agent_type: m.agent_type,
            stepsHistory: restoreActivityHistory(m.tool_calls_log),
            has_trace: m.has_trace,
            status: m.status,
            error_category: m.error_category,
            workflow_runs: m.workflow_runs,
            pending_question: m.pending_question,
            chart_data: m.chart_data,
            contract_review: m.contract_review,
            sources: (m.citations as SourceInfo[] | undefined) ?? undefined,
            attachments: m.attachments?.map((att) => ({
              filename: att.filename,
              extractedText: att.extracted_text,
              extractionStatus: att.extraction_status,
            })),
          }))
        );
        const hasCodingMessages = detail.messages.some((m) => m.agent_type === "coding");
        const codingEntry = agents.find((a) => a.slug === detail.entry_agent)?.agent_type === "coding";
        setReadOnlyCoding(!desktopCoding && (hasCodingMessages || codingEntry));
        const lastAgentMsg = [...detail.messages]
          .reverse()
          .find((m) => m.role === "assistant" && m.agent_id);
        const lastCodingMsg = [...detail.messages]
          .reverse()
          .find((m) => m.agent_type === "coding" && m.agent_id);
        const available = desktopCoding ? agents : agents.filter((a) => a.agent_type !== "coding");
        if (desktopCoding && lastCodingMsg?.agent_id && available.some((a) => a.slug === lastCodingMsg.agent_id)) {
          setSelectedAgent(lastCodingMsg.agent_id);
        } else if (detail.entry_agent && available.some((a) => a.slug === detail.entry_agent)) {
          setSelectedAgent(detail.entry_agent);
        } else if (lastAgentMsg?.agent_id && available.some((a) => a.slug === lastAgentMsg.agent_id)) {
          setSelectedAgent(lastAgentMsg.agent_id);
        } else if (available.length) {
          const chat = available.find((a) => a.slug === "chat");
          setSelectedAgent(chat ? chat.slug : available[0].slug);
        }
      }
      return current;
    });
  }, [agents, desktopCoding]);

  // The URL is the source of truth for which conversation is open: a param
  // change loads that conversation straight from the API, so deep links and
  // back/forward resolve instead of waiting on (or being stripped by) the
  // sidebar list. Programmatic opens push history entries instead. The
  // resolution is keyed by param so a rerun triggered by the load itself
  // (activeId syncing, agents arriving) never clobbers its outcome, and a
  // stale load is ignored when the param has moved on.
  const urlParamRef = useRef<string | undefined>(urlConversationId);
  urlParamRef.current = urlConversationId;
  const suppressParamRef = useRef<string | null>(null);
  useEffect(() => {
    if (!urlConversationId) {
      setResolution(null);
      suppressParamRef.current = null;
      return;
    }
    if (urlConversationId === suppressParamRef.current) return;
    // Guard on the ref, not state: ensureConversation sets the ref
    // synchronously before navigate(), while the activeId state update may
    // not be committed yet on the render this effect sees. Using state here
    // would re-open the just-created conversation and wipe the optimistic
    // messages an in-flight send is streaming into.
    if (urlConversationId === activeIdRef.current) return;
    suppressParamRef.current = null;
    const requested = urlConversationId;
    setResolution({ id: requested, state: "loading" });
    openConversation(requested)
      .then(() => {
        if (urlParamRef.current === requested) setResolution(null);
      })
      .catch((err) => {
        if (urlParamRef.current !== requested) return;
        setResolution({
          id: requested,
          state:
            err instanceof ApiError && err.status === 404
              ? "not-found"
              : err instanceof ApiError && (err.status === 401 || err.status === 403)
                ? "unauthorized"
                : "error",
        });
      });
  }, [urlConversationId, activeId, openConversation]);



  function newChat(project?: string, folder?: string) {
    suppressParamRef.current = urlConversationId ?? null;
    navigate(project ? `/?project=${project}&chat=1${folder ? `&folder=${folder}` : ""}` : "/");
    setConversationProjectId(project ?? null);
    setConversationMemoryEnabled(true);
    activeIdRef.current = null;
    setResolution(null);
    setActiveId(null);
    setComposerEpoch((e) => e + 1);
    setMessages([]);
    setReadOnlyCoding(false);
    setFocusKey((k) => k + 1);
    setSharedByMe(false);
    setSharedByName(null);
    setSharedBaseMessageCount(null);
  }

  async function handleDelete(id: string) {
    if (id === activeId) { stop(); dr.stop(); }
    await api.deleteConversation(id);
    setConversations((cs) => cs.filter((c) => c.id !== id));
    if (id === activeId) newChat();
  }

  async function handleCreateFolder(name: string, color: string | null) {
    try {
      const folder = await api.createConversationFolder({ name, color });
      setFolders((fs) => [...fs, folder]);
    } catch (e: any) {
      alert(e.message || t("chat.sidebar.createFolderFailed"));
      throw e;
    }
  }

  async function handleDeleteProject(id: string) {
    await api.deleteProject(id);
    setProjects(ps => ps.filter(project => project.id !== id));
    setFolders(fs => fs.filter(folder => folder.project_id !== id));
    setConversations(cs => cs.map(conversation => conversation.project_id === id ? { ...conversation, project_id: null, folder_id: null } : conversation));
    if (projectId === id) newChat();
  }

  async function handleDeleteFolder(id: string) {
    try {
      await api.deleteConversationFolder(id);
      setFolders((fs) => fs.filter((f) => f.id !== id));
      setConversations((cs) =>
        cs.map((c) => (c.folder_id === id ? { ...c, folder_id: null } : c))
      );
    } catch (e: any) {
      throw e;
    }
  }

  async function handleMoveConversation(conversationId: string, folderId: string | null) {
    try {
      const updated = await api.moveConversationToFolder(conversationId, folderId);
      if (activeId === conversationId) setConversationProjectId(updated.project_id ?? null);
      setConversations((cs) =>
        cs.map((c) => (c.id === conversationId ? updated : c))
      );
    } catch (e: any) {
      alert(e.message || t("chat.sidebar.moveConversationFailed"));
      throw e;
    }
  }

  async function handleTransferConversation(conversationId: string, destinationId: string) {
    const updated = await api.transferConversationProject(conversationId, destinationId);
    setConversations(cs => cs.map(conversation => conversation.id === conversationId ? updated : conversation));
    if (activeId === conversationId) setConversationProjectId(updated.project_id ?? null);
  }

  async function handleRename(conversationId: string, title: string) {
    try {
      const updated = await api.renameConversation(conversationId, title);
      setConversations((cs) =>
        cs.map((c) => (c.id === conversationId ? updated : c))
      );
    } catch (e: any) {
      alert(e.message || t("chat.sidebar.renameFailed"));
      throw e;
    }
  }

  async function ensureConversation(): Promise<string> {
    if (activeIdRef.current) return activeIdRef.current;
    pendingConversationRef.current ??= (async () => {
      try {
        const created = await api.createConversation(projectId, queryFolderId);
        setConversationProjectId(created.project_id ?? null);
        activeIdRef.current = created.id;
        // Set active before navigating so the URL-driven open effect sees
        // param === activeId and does not reload over the optimistic messages.
        setActiveId(created.id);
        setConversations((cs) => [created, ...cs]);
        navigate(`/${created.id}`);
        return created.id;
      } finally {
        pendingConversationRef.current = null;
      }
    })();
    return pendingConversationRef.current;
  }

  async function handleSend(content: string, forcedAgent: string | null, attachments: PreparedAttachment[] = []) {
    if (sendingRef.current) return;
    sendingRef.current = true;
    try {
      await handleSendImpl(content, forcedAgent, attachments);
    } finally {
      sendingRef.current = false;
    }
  }

  async function handleSendImpl(content: string, forcedAgent: string | null, attachments: PreparedAttachment[] = []) {
    const conversationId = await ensureConversation();

    const activeAgentSlug = forcedAgent ?? selectedAgent;
    const canUpload = agents.find((a) => a.slug === activeAgentSlug)?.allow_uploads !== false;
    const isDeepResearch = agents.find((a) => a.slug === activeAgentSlug)?.agent_type === "deep_research";

    // Attachments arrive already uploaded and extraction-verified by the
    // composer; anything that failed never reaches this list.
    const usable = canUpload && !isDeepResearch ? attachments : [];
    const attachmentIds = usable.map((a) => a.id);
    const uploadedAttachments = usable.map((a) => ({
      filename: a.filename,
      extractedText: a.extractedText,
      extractionStatus: a.extractionStatus,
    }));

    const agent = forcedAgent ?? selectedAgent;
    const isMentionForced = !!forcedAgent;
    const selectedAgentRow = agents.find((a) => a.slug === selectedAgent);
    // When a user explicitly picks a non-routing agent from the dropdown, force it
    // so the backend doesn't fall back to a previously routed agent (e.g. HR).
    const isSelectedRouter = selectedAgentRow?.is_router || selectedAgentRow?.is_orchestrator;
    const isForced = isMentionForced || (!isMentionForced && !!selectedAgent && !isSelectedRouter);
    const userMsg: DisplayMessage = {
      id: `local-user-${crypto.randomUUID()}`,
      role: "user",
      content: content.trim(),
      agent_id: null,
      attachments: uploadedAttachments.length > 0 ? uploadedAttachments : undefined,
    };
    const placeholderId = `local-assistant-${crypto.randomUUID()}`;
    setMessages((ms) => [
      ...ms,
      userMsg,
      { id: placeholderId, role: "assistant" as const, content: "", agent_id: agent, streaming: true, step: isDeepResearch ? "clarifying" : "routing", draft: testDraft },
    ]);

    if (isDeepResearch) {
      await dr.send(conversationId, content.trim(), agent, mode, {
        onStep: (stepInfo) => {
          setMessages((ms) =>
            ms.map((m) =>
              m.id === placeholderId ? appendStep(m, stepInfo) : m
            )
          );
        },
        onClarification: (question, messageId) => {
          setMessages((ms) =>
            ms.map((m) =>
              m.id === placeholderId ? { ...m, content: question, serverId: messageId, step: undefined, streaming: false, awaitingClarification: true } : m
            )
          );
        },
        onToken: (delta) =>
          setMessages((ms) =>
            ms.map((m) =>
              m.id === placeholderId ? { ...m, content: m.content + delta, awaitingClarification: false } : m
            )
          ),
        onSources: (sources) => {
          setMessages((ms) =>
            ms.map((m) =>
              m.id === placeholderId ? { ...m, sources } : m
            )
          );
        },
        onDone: (messageId, title, hasTrace) => {
          setMessages((ms) =>
            ms.map((m) =>
              m.id === placeholderId
                ? { ...m, serverId: messageId, streaming: false, step: undefined, awaitingClarification: false, has_trace: hasTrace }
                : m
            )
          );
          if (title) {
            setConversations((cs) =>
              cs.map((c) =>
                c.id === conversationId ? { ...c, title } : c
              )
            );
          }
          loadConversations();
        },
        onError: (error) => {
          setMessages((ms) =>
            ms.map((m) =>
              m.id === placeholderId
                ? {
                    ...m,
                    content: `⚠️ ${localizedError(error)}`,
                    status: "error",
                    error_category: error.code,
                    error_retryable: error.retryable,
                    streaming: false,
                    step: undefined,
                    awaitingClarification: false,
                  }
                : m
            )
          );
        },
      });
      return;
    }

    await send(conversationId, content.trim(), agent, isForced, mode, {
      ...placeholderStreamHandlers(placeholderId, setMessages),
      onContractReview: (review) =>
        setMessages((ms) =>
          ms.map((m) =>
            m.id === placeholderId ? { ...m, contract_review: review } : m
          )
        ),
      onDone: ({ message_id, title, user_message_id, has_trace, workflow_runs, new_pending_question }) => {
        setMessages((ms) =>
          ms.map((m) => {
            if (m.id === placeholderId) return { ...m, serverId: message_id, streaming: false, step: undefined, has_trace, workflow_runs };
            if (user_message_id && m.id === userMsg.id) return { ...m, serverId: user_message_id };
            return m;
          })
        );
        appendNewPendingQuestion(new_pending_question);
        setConversations((cs) =>
          cs.map((c) =>
            c.id === conversationId && title ? { ...c, title } : c
          )
        );
      },
      onTitle: (title) =>
        setConversations((cs) =>
          cs.map((c) =>
            c.id === conversationId ? { ...c, title } : c
          )
        ),
    }, attachmentIds, testDraft, codingModel || undefined, codingReasoning || undefined);
  }

  async function handleRegenerate() {
    if (!activeId || isBusy) return;

    const placeholderId = `local-assistant-${Date.now()}`;
    setMessages((ms) => {
      let truncated = ms;
      for (let i = ms.length - 1; i >= 0; i--) {
        if (ms[i].role === "assistant" && !ms[i].streaming) {
          truncated = ms.slice(0, i);
          break;
        }
      }
      return [
        ...truncated,
        { id: placeholderId, role: "assistant" as const, content: "", agent_id: null, streaming: true, step: "routing" },
      ];
    });

    await regenerate(activeId, mode, {
      ...placeholderStreamHandlers(placeholderId, setMessages),
      onDone: ({ message_id, title, has_trace, workflow_runs, new_pending_question }) => {
        setMessages((ms) =>
          ms.map((m) =>
            m.id === placeholderId ? { ...m, serverId: message_id, streaming: false, step: undefined, has_trace, workflow_runs } : m
          )
        );
        appendNewPendingQuestion(new_pending_question);
        if (title) {
          setConversations((cs) =>
            cs.map((c) =>
              c.id === activeId ? { ...c, title } : c
            )
          );
        }
      },
      onTitle: (title) =>
        setConversations((cs) =>
          cs.map((c) =>
            c.id === activeId ? { ...c, title } : c
          )
        ),
    });
  }

  async function handleEditMessage(messageId: string, newContent: string) {
    if (!activeId || isBusy) return;

    const placeholderId = `local-assistant-${Date.now()}`;
    setMessages((ms) => {
      let truncated = ms;
      const idx = ms.findIndex((m) => (m.serverId || m.id) === messageId);
      if (idx !== -1) {
        truncated = ms.slice(0, idx + 1).map((m, i) =>
          i === idx ? { ...m, content: newContent } : m
        );
      }
      return [
        ...truncated,
        { id: placeholderId, role: "assistant" as const, content: "", agent_id: null, streaming: true, step: "routing" },
      ];
    });

    await editMessage(activeId, messageId, newContent, mode, {
      ...placeholderStreamHandlers(placeholderId, setMessages),
      onDone: ({ message_id, title, has_trace, workflow_runs, new_pending_question }) => {
        setMessages((ms) =>
          ms.map((m) =>
            m.id === placeholderId ? { ...m, serverId: message_id, streaming: false, step: undefined, has_trace, workflow_runs } : m
          )
        );
        appendNewPendingQuestion(new_pending_question);
        if (title) {
          setConversations((cs) =>
            cs.map((c) =>
              c.id === activeId ? { ...c, title } : c
            )
          );
        }
      },
      onTitle: (title) =>
        setConversations((cs) =>
          cs.map((c) =>
            c.id === activeId ? { ...c, title } : c
          )
        ),
    });
  }

  async function handleAnswerPendingQuestion(messageId: string, answer: string) {
    if (!activeId || isBusy) return;

    setMessages((ms) =>
      ms.map((m) =>
        (m.serverId || m.id) === messageId && m.pending_question
          ? { ...m, pending_question: { ...m.pending_question, answer, answered_at: new Date().toISOString() } }
          : m
      )
    );

    const placeholderId = `local-assistant-${Date.now()}`;
    setMessages((ms) => [
      ...ms,
      { id: placeholderId, role: "assistant" as const, content: "", agent_id: null, streaming: true, step: "routing" },
    ]);

    await answerPendingQuestion(activeId, answer, {
      ...placeholderStreamHandlers(placeholderId, setMessages),
      onDone: ({ message_id, title, has_trace, workflow_runs, new_pending_question }) => {
        setMessages((ms) => {
          const placeholder = ms.find((m) => m.id === placeholderId);
          if (!message_id && placeholder && !placeholder.content) {
            return ms.filter((m) => m.id !== placeholderId);
          }
          return ms.map((m) =>
            m.id === placeholderId ? { ...m, serverId: message_id, streaming: false, step: undefined, has_trace, workflow_runs } : m
          );
        });
        appendNewPendingQuestion(new_pending_question);
        if (title) {
          setConversations((cs) =>
            cs.map((c) =>
              c.id === activeId ? { ...c, title } : c
            )
          );
        }
      },
      onTitle: (title) =>
        setConversations((cs) =>
          cs.map((c) =>
            c.id === activeId ? { ...c, title } : c
          )
        ),
    });
  }

  async function handleClarificationResponse(answer: string) {
    const agent = selectedAgent;
    const awaitingMsg = messages.find((m) => m.awaitingClarification);
    if (!awaitingMsg) return;

    const answerMsg: DisplayMessage = {
      id: `local-user-clar-${Date.now()}`,
      role: "user",
      content: answer.trim(),
      agent_id: null,
    };
    const placeholderId = `local-assistant-${Date.now()}`;
    setMessages((ms) => [
      ...ms.map((m) =>
        m.id === awaitingMsg.id ? { ...m, awaitingClarification: false } : m
      ),
      answerMsg,
      { id: placeholderId, role: "assistant" as const, content: "", agent_id: agent, streaming: true, step: "planning" },
    ]);

    await dr.sendClarificationResponse(answer.trim(), agent, {
      onStep: (stepInfo) => {
        setMessages((ms) =>
          ms.map((m) =>
            m.id === placeholderId ? appendStep(m, stepInfo) : m
          )
        );
      },
      onToken: (delta) =>
        setMessages((ms) =>
          ms.map((m) =>
            m.id === placeholderId ? { ...m, content: m.content + delta } : m
          )
        ),
      onSources: (sources) => {
        setMessages((ms) =>
          ms.map((m) =>
            m.id === placeholderId ? { ...m, sources } : m
          )
        );
      },
      onDone: (messageId, _title, hasTrace) => {
        setMessages((ms) =>
          ms.map((m) =>
            m.id === placeholderId
              ? { ...m, serverId: messageId, streaming: false, step: undefined, has_trace: hasTrace }
              : m
          )
        );
        loadConversations();
      },
      onError: (error) =>
        setMessages((ms) =>
          ms.map((m) =>
            m.id === placeholderId
              ? {
                  ...m,
                  content: `⚠️ ${localizedError(error)}`,
                  status: "error",
                  error_category: error.code,
                  error_retryable: error.retryable,
                  streaming: false,
                  step: undefined,
                }
              : m
          )
        ),
    });
  }

  function handleStop() {
    setMessages((ms) =>
      ms.map((m) =>
        m.role === "assistant" && m.streaming
          ? { ...m, streaming: false, stopped: true, step: undefined }
          : m
      )
    );
    if (dr.streaming) dr.stop();
    else stop();
  }

  if (!hasLoaded) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-canvas">
        <div className="flex flex-col items-center gap-3">
          <div className="relative flex h-10 w-10 items-center justify-center">
            <Loader2 className="h-8 w-8 animate-spin text-brand" />
          </div>
          <p className="text-sm text-tertiary">{t("chat.page.loading")}</p>
        </div>
      </div>
    );
  }

  const noAgents = selectableAgents.length === 0;

  return (
    <div ref={viewportRef} className="workspace-viewport flex overflow-hidden">
      <ChatAnnouncements busy={isBusy} conversationId={activeId} stopped={messages.at(-1)?.stopped}
        error={messages.at(-1)?.status === "error" ? t("a11y.responseFailed") : undefined} />
      <ResponsiveNavigation id="chat-navigation" label={t("navigation.chat")} open={navigation.open} desktop={navigation.desktop} onClose={() => navigation.setOpen(false)} className="lg:w-[260px]">
      <Sidebar
        projects={projects}
        onOpenProject={(id, folderId) => { navigation.setOpen(false); newChat(); navigate(`/?project=${id}${folderId ? `&folder=${folderId}` : ""}`); }}
        onNewProjectChat={(id, folderId) => { navigation.setOpen(false); newChat(id, folderId); }}
        onCreateProjectFolder={(id) => { navigation.setOpen(false); setFolderEditor({ projectId: id }); }}
        onRenameProjectFolder={(folder) => { navigation.setOpen(false); setFolderEditor({ projectId: folder.project_id!, folder }); }}
        onTransferConversation={handleTransferConversation}
        onProjectSettings={(project) => { navigation.setOpen(false); setProjectEditor({ project }); }}
        onDeleteProject={handleDeleteProject}
        onCreateProject={() => { navigation.setOpen(false); setProjectEditor({}); }}
        onConvertFolder={(folder) => { navigation.setOpen(false); setProjectEditor({ folder }); }}
        conversations={conversations}
        folders={folders}
        agents={agents}
        activeId={activeId}
        onSelect={(id) => {
          navigation.setOpen(false);
          // A sidebar click is a fresh user intent: retry even if this id
          setResolution(null);
          suppressParamRef.current = urlConversationId ?? null;
          void openConversation(id);
          navigate(`/${id}`);
        }}
        onNew={() => { navigation.setOpen(false); newChat(); }}
        onDelete={handleDelete}
        onCreateFolder={handleCreateFolder}
        onDeleteFolder={handleDeleteFolder}
        onMoveConversation={handleMoveConversation}
        onRename={handleRename}
        onSearch={(q, agentSlug) => api.searchConversations(q, agentSlug)}
      />

      </ResponsiveNavigation>
      <main ref={chatDropTargetRef} className="relative flex min-h-0 min-w-0 flex-1 flex-col bg-card">
        {noAgents && <div className="shrink-0 border-b border-line px-2 lg:hidden"><NavigationTrigger id="chat-navigation" open={navigation.open} onClick={() => navigation.setOpen(true)} /></div>}
        {noAgents ? (
          <div className="flex flex-1 items-center justify-center px-4 text-center">
            <div>
              <h1 className="text-xl font-semibold text-primary">{t("chat.page.noAccessTitle")}</h1>
              <p className="mt-2 max-w-sm text-sm text-tertiary">
                {t("chat.page.noAccessBody")}
              </p>
            </div>
          </div>
        ) : (
          <>
            {projectOverview ? <header className="flex min-h-14 shrink-0 items-center gap-2 border-b border-line bg-card px-2 sm:px-5">
              <NavigationTrigger id="chat-navigation" open={navigation.open} onClick={() => navigation.setOpen(true)} />
              <span className="text-sm font-medium text-secondary">{t("projects.workspace")}</span>
            </header> : <header
              className={`chat-header relative z-10 flex shrink-0 flex-wrap items-center gap-2 px-2 py-2 transition-colors sm:px-5 sm:py-3 ${
                testDraft
                  ? "border-b-2 border-accent-gold/30 bg-accent-gold-soft"
                  : "border-b border-line bg-card"
              }`}
            >
              {/* Left: Agent + Mode */}
              <div className="flex min-w-0 flex-1 flex-wrap items-center gap-2 lg:flex-none">
                <NavigationTrigger id="chat-navigation" open={navigation.open} onClick={() => navigation.setOpen(true)} />
                {readOnlyCoding ? <span className="rounded-lg border border-line bg-soft px-2.5 py-1.5 text-xs font-medium text-secondary">{t("coding.remoteAgent")}</span> : <AgentSwitcher
                  agents={selectableAgents}
                  selected={selectedAgent}
                  onSelect={(slug) => {
                    if (slug !== selectedAgent) {
                      setSelectedAgent(slug);
                      setTestDraft(false);
                      newChat(activeProject?.id, queryFolderId ?? conversations.find(conversation => conversation.id === activeId)?.folder_id ?? undefined);
                    }
                  }}
                />}
                {!selectedIsCoding && !readOnlyCoding && <><div className="hidden h-4 w-px bg-line lg:block" />
                <ModeSelector selected={mode} onSelect={setMode} /></>}
                {agents.find((a) => a.slug === selectedAgent)?.memory_enabled && (
                  <button
                    onClick={() => { evidence?.close(); setShowMemoryPanel(true); }}
                    title={t("chat.page.memoryTooltip")}
                    aria-label={t("chat.page.memoryTooltip")}
                    className="flex items-center gap-1.5 rounded-lg border border-line bg-card px-2.5 py-1.5 text-xs text-secondary transition hover:border-brand/40 hover:bg-hover hover:text-primary shrink-0"
                  >
                    <Brain className="h-3.5 w-3.5 text-brand" />
                    <span className="hidden sm:inline">{t("chat.page.memory")}</span>
                  </button>
                )}
              </div>

              {/* Center: Conversation title */}
              <div className="order-last flex w-full min-w-0 justify-start px-2 lg:order-none lg:w-auto lg:flex-1 lg:justify-center lg:px-4">
                <div className="flex min-w-0 items-center gap-2">
                  <div className={`h-1.5 w-1.5 shrink-0 rounded-full ${activeId ? "bg-success" : "bg-tertiary"}`} />
                  <h1 className="min-w-0 truncate text-sm font-medium text-secondary">
                    {activeId
                      ? (conversations.find((c) => c.id === activeId)?.title ?? t("chat.page.untitledConversation"))
                      : t("chat.page.newChat")}
                  </h1>
                </div>
              </div>

              {/* Right: Admin controls + Streaming */}
              <div className="flex shrink-0 flex-wrap items-center gap-2">
                {(isAdmin() || isAIAdmin()) && (
                  <div className="group relative shrink-0">
                    <button
                      onClick={() => setTestDraft((v) => !v)}
                      disabled={selectedIsDeepResearch}
                      aria-pressed={testDraft}
                      aria-label={t("chat.page.testDraft")}
                      className={`flex h-7 w-7 items-center justify-center rounded-lg transition ${
                        testDraft
                          ? "bg-accent-gold-soft text-accent-gold"
                          : "text-tertiary hover:bg-hover hover:text-secondary"
                      } disabled:opacity-40 disabled:hover:bg-transparent disabled:hover:text-tertiary`}
                    >
                      <FlaskConical className="h-3.5 w-3.5" />
                    </button>
                    <div className="pointer-events-none absolute right-0 top-full z-20 mt-1.5 max-w-[calc(100vw-2rem)] rounded-lg border border-line bg-popover px-2 py-1 text-xs text-secondary opacity-0 shadow-lg transition-opacity duration-100 group-hover:opacity-100 group-focus-within:opacity-100">
                      {selectedIsDeepResearch ? t("chat.page.testDraftUnavailableDeepResearch") : t("chat.page.testDraft")}
                    </div>
                  </div>
                )}
                {testDraft && <span className="rounded-md border border-accent-gold/30 bg-accent-gold-soft px-2 py-1 text-[11px] font-medium text-accent-gold">{t('chat.evidence.draftNext')}</span>}
                {isBusy && !dr.clarification && (
                  <div className="flex items-center gap-2 border border-brand-border bg-brand-soft px-3 py-1.5 shrink-0">
                    <span className="relative flex h-2 w-2">
                      <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-brand opacity-75" />
                      <span className="relative inline-flex h-2 w-2 rounded-full bg-brand" />
                    </span>
                    <span className="hidden text-xs font-medium text-brand sm:inline">{t("chat.page.agentResponding")}</span>
                  </div>
                )}
              </div>
            </header>}

            {projectError && <p role="alert" className="px-4 py-2 text-sm text-danger">{projectError}</p>}
            {localCoding.approvals.some(request => request.conversation_id !== activeId) && <div role="status" className="border-b border-line bg-card px-4 py-2 text-sm">{t("coding.approvalOtherChat")} <button className="text-brand underline" onClick={() => navigate(`/${localCoding.approvals.find(request => request.conversation_id !== activeId)!.conversation_id}`)}>{t("coding.openApprovalChat")}</button></div>}
            {localCoding.error && <p role="alert" className="px-4 py-2 text-sm text-danger">{t("coding.localBridgeError")} {localCoding.error}</p>}
            {activeProject && !projectOverview && <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line px-4 py-2 text-xs text-secondary">
              <button className="min-w-0 break-words text-brand underline" onClick={() => { newChat(); navigate(`/?project=${activeProject.id}`); }}>{activeProject.name}</button>
              {activeId && <label className="flex items-center gap-2"><input type="checkbox" checked={conversationMemoryEnabled} disabled={isBusy} onChange={async e => {
                try { const updated = await api.setProjectMemory(activeId, e.target.checked); setConversationMemoryEnabled(updated.project_memory_enabled !== false); }
                catch { setProjectError(t("projects.failed")); }
              }} />{t("projects.includeChat")}</label>}
            </div>}
            {projectOverview ? activeProject ? <ProjectWorkspace key={activeProject.id} project={activeProject} conversations={conversations} folders={folders.filter(folder => folder.project_id === activeProject.id)} folderId={queryFolderId}
              onFolderSelect={id => navigate(`/?project=${activeProject.id}${id ? `&folder=${id}` : ""}`)}
              onCreateFolder={() => setFolderEditor({ projectId: activeProject.id })}
              onRenameFolder={folder => setFolderEditor({ projectId: activeProject.id, folder })}
              onDeleteFolder={handleDeleteFolder}
              onNew={folderId => newChat(activeProject.id, folderId)} onSettings={() => setProjectEditor({ project: activeProject })} onDelete={() => handleDeleteProject(activeProject.id)} /> : <p role="status" className="p-4 text-sm text-secondary">{t("projects.unavailable")}</p> : resolution && resolution.id === urlConversationId ? (
              <div className="flex flex-1 items-center justify-center px-4 text-center">
                {resolution.state === "loading" ? (
                  <div className="flex items-center gap-2 text-sm text-tertiary">
                    <Loader2 className="h-4 w-4 animate-spin" />
                    {t("chat.page.conversationLoading")}
                  </div>
                ) : (
                  <div>
                    <h1 className="text-xl font-semibold text-primary">
                      {resolution.state === "not-found"
                        ? t("chat.page.conversationNotFound")
                        : resolution.state === "unauthorized"
                          ? t("chat.page.conversationUnauthorized")
                          : t("chat.page.conversationLoadFailed")}
                    </h1>
                    {resolution.state === "not-found" && (
                      <p className="mt-2 max-w-sm text-sm text-tertiary">
                        {t("chat.page.conversationNotFoundHint")}
                      </p>
                    )}
                  </div>
                )}
              </div>
            ) : (
              <>
            {desktopCoding && agents.find(a => a.slug === selectedAgent)?.agent_type === "coding" && <CodingWorkspacePanel key={selectedAgent} conversationId={activeId} agentSlug={selectedAgent} projectId={projectId} ensureConversation={ensureConversation} busy={isBusy} activityVersion={messages.length} preferredRepository={new URLSearchParams(location.search).get("repository")} onOpenConversation={id=>navigate(`/${id}`)} model={codingModel} reasoningLevel={codingReasoning} agentModel={selectedCodingModel || undefined} onModelChange={(nextModel, nextReasoning)=>{setCodingModel(nextModel);setCodingReasoning(nextReasoning);}} />}
            {readOnlyCoding && <div role="status" className="shrink-0 border-b border-line bg-soft px-4 py-2 text-xs text-secondary">{t("coding.remoteReadOnly")}</div>}
            <MessageList
              messages={messages}
              pendingActionKey={localCoding.approvals.filter(request => request.conversation_id === activeId).map(request => request.id).join(',')}
              pendingAction={localCoding.approvals.filter(request => request.conversation_id === activeId).map(request => <CommandApprovalCard key={request.id} request={request} deciding={localCoding.deciding === request.id} onDecision={(row, decision) => { void localCoding.decide(row, decision); }} />)}
              agents={agents}
              conversationId={activeId ?? undefined}
              feedbackMap={feedbackMap}
              onFeedbackSubmitted={(messageId, thumbsUp) => {
                setFeedbackMap((prev) => ({ ...prev, [messageId]: { thumbs_up: thumbsUp } }));
              }}
              onRegenerate={handleRegenerate}
              onEditMessage={handleEditMessage}
              onAnswerPendingQuestion={handleAnswerPendingQuestion}
              canRegenerate={!isBusy && !!activeId}
              canEdit={!isBusy && !!activeId}
              isAdmin={isAdmin() || isAIAdmin()}
              sharedByMe={sharedByMe}
              sharedByName={sharedByName}
              sharedBaseMessageCount={sharedBaseMessageCount}
              renderAction={(msg) => {
                if (!activeId || msg.role !== "assistant" || msg.streaming || !msg.agent_id) {
                  return null;
                }
                const isDraftPreview = testDraft && msg.agent_id === selectedAgent && draftAgentPreview !== null;
                const agent = agents.find((a) => a.slug === msg.agent_id);
                const effectiveTools = isDraftPreview ? draftAgentPreview.tools : agent?.tools;
                if (!effectiveTools?.includes("create_jira_ticket")) {
                  return null;
                }
                return <JiraTicketButton conversationId={activeId} />;
              }}
              emptyState={(() => {
                const activeAgent = agents.find((a) => a.slug === selectedAgent);
                const effectiveTools = testDraft && draftAgentPreview !== null ? draftAgentPreview.tools : activeAgent?.tools;
                const capability = effectiveTools?.includes("create_jira_ticket")
                  ? { label: t("chat.page.capabilityJira"), hint: t("chat.page.capabilityJiraHint") }
                  : effectiveTools?.includes("execute_code")
                  ? { label: t("chat.page.capabilityCode"), hint: t("chat.page.capabilityCodeHint") }
                  : effectiveTools?.includes("web_search")
                  ? { label: t("chat.page.capabilityWebSearch"), hint: t("chat.page.capabilityWebSearchHint") }
                  : { label: t("chat.page.capabilityDefault"), hint: t("chat.page.capabilityDefaultHint") };
                const memoryOn = activeAgent?.memory_enabled;

                const livePrompts = activeAgent?.suggested_prompts ?? [];
                const visiblePrompts = testDraft && draftAgentPreview !== null ? draftAgentPreview.suggested_prompts : livePrompts;

                return (
                  <div className="animate-fade-in-up">
                    <p className="eyebrow mb-2">{t("chat.page.eyebrowAgent")}</p>
                    <h2 className="text-3xl font-semibold tracking-tight text-primary">
                      {activeAgent?.name ?? t("chat.page.emptyStateTitle")}
                    </h2>
                    <p className="mt-2 max-w-lg text-sm leading-relaxed text-tertiary">
                      {activeAgent?.description || (
                        <>
                          {t("chat.page.askAnythingPrefix")} <span className="text-brand">@agent-name</span> {t("chat.page.askAnythingSuffix")}
                        </>
                      )}
                    </p>

                    {activeAgent && (
                      <div className="mt-6 grid grid-cols-1 divide-y divide-line border-y border-line sm:grid-cols-2 sm:divide-x sm:divide-y-0">
                        <div className="py-4 sm:pr-4">
                          <p className="eyebrow">{t("chat.page.whatItCanDo")}</p>
                          <p className="mt-1 text-lg font-extrabold tracking-tight text-primary">{capability.label}</p>
                          <p className="mt-0.5 text-xs text-tertiary">{capability.hint}</p>
                        </div>
                        <div className="py-4 sm:pl-4">
                          <p className="eyebrow">{t("chat.page.memory")}</p>
                          <p className="mt-1 text-lg font-extrabold tracking-tight text-primary">
                            {memoryOn ? t("chat.page.memoryOnHint") : t("chat.page.memoryOffHint")}
                          </p>
                        </div>
                      </div>
                    )}

                    {visiblePrompts.length > 0 && (
                      <div className="mt-8">
                        <p className="eyebrow mb-3">{t("chat.page.startHere")}</p>
                        <div className="flex flex-col gap-2">
                          {visiblePrompts.map((s, i) => (
                            <button
                              key={s}
                              onClick={() => handleSend(s, null)}
                              className="flex items-center gap-3 rounded-lg border border-line bg-card px-3 py-3 text-left text-sm text-secondary transition hover:border-brand/50 hover:bg-hover hover:text-primary"
                            >
                              <span className="w-5 shrink-0 text-[10px] tracking-widest text-brand">
                                {String(i + 1).padStart(2, "0")}
                              </span>
                              {s}
                            </button>
                          ))}
                        </div>
                      </div>
                    )}
                  </div>
                );
              })()}
            />

            {readOnlyCoding ? <div className="shrink-0 border-t border-line bg-card px-4 py-3 text-center text-sm text-secondary">
              <a className="text-brand underline" href={`sovren://conversation/${activeId}`}>{t("coding.openInDesktop")}</a>
            </div> : <Composer
              dropTargetRef={chatDropTargetRef}
              agents={selectableAgents}
              selectedAgent={selectedAgent}
              disabled={isBusy && !dr.clarification}
              streaming={isBusy}
              focusKey={focusKey}
              onSend={handleSend}
              onStop={handleStop}
              uploadLimits={uploadLimits}
              ensureConversation={ensureConversation}
              uploadFile={api.uploadChatFile}
              pollAttachment={api.getChatAttachment}
              conversationEpoch={composerEpoch}
              awaitingClarification={!!dr.clarification}
              onClarificationResponse={handleClarificationResponse}
              awaitingPendingQuestion={messages.some((m) => m.pending_question && m.pending_question.answer === null)}
            />}
              </>
            )}
          </>
        )}
      </main>

      <ActivityInspector messages={messages} agents={agents} conversationId={activeId} />
      {folderEditor && <ProjectFolderEditor folder={folderEditor.folder} onClose={() => setFolderEditor(null)} onSave={async name => {
        const folder = folderEditor.folder ? await api.updateConversationFolder(folderEditor.folder.id, { name }) : await api.createConversationFolder({ name, project_id: folderEditor.projectId });
        setFolders(fs => [...fs.filter(existing => existing.id !== folder.id), folder]);
      }} />}
      {projectEditor && <ProjectEditor initial={projectEditor.project ?? (projectEditor.folder ? { name: projectEditor.folder.name, instructions: "", context: "", memory_enabled: true } : undefined)} onClose={() => setProjectEditor(null)} onSave={async (value: ProjectInput) => {
        const saved = projectEditor.project ? await api.updateProject(projectEditor.project.id, value) : projectEditor.folder ? await api.convertFolderToProject(projectEditor.folder.id, value) : await api.createProject(value);
        setProjects(ps => [saved, ...ps.filter(p => p.id !== saved.id)]);
        if (projectEditor.folder) setFolders(fs => fs.filter(f => f.id !== projectEditor.folder?.id));
        if (!projectEditor.project) { newChat(); navigate(`/?project=${saved.id}`); }
      }} />}
      {showMemoryPanel && (
        <ResponsiveNavigation id="memory-navigation" label={t("chat.page.memory")} open desktop={navigation.desktop} side="right" onClose={() => setShowMemoryPanel(false)} className="lg:w-[300px]">
        <MemoryPanel
          agentSlug={selectedAgent}
          agentName={agents.find((a) => a.slug === selectedAgent)?.name ?? selectedAgent}
          onClose={() => setShowMemoryPanel(false)}
        />
        </ResponsiveNavigation>
      )}
    </div>
  );
}

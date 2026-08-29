import { useCallback, useEffect, useRef, useState } from "react";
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
import { api, type Agent, type Conversation, type ConversationFolder } from "@/lib/api";
import type { NewPendingQuestionPayload } from "@/pages/chat/api";
import { useDraftAgentPreview } from "@/pages/chat/hooks/useDraftAgentPreview";
import { useAuth } from "@/stores/auth";

/** Appends an incoming step event to a message's step history instead of
 * overwriting it, so the UI can show a running list of what the agent has
 * done, not just the latest step. */
function appendStep(m: DisplayMessage, s: StepPayload): DisplayMessage {
  return { ...m, step: s.step, stepTool: s.tool, stepDetail: s.detail, stepsHistory: [...(m.stepsHistory ?? []), s] };
}

export default function ChatPage() {
  const { t } = useTranslation();
  const { conversationId: urlConversationId } = useParams();
  const navigate = useNavigate();
  const location = useLocation();
  const presetRef = useRef(
    (location.state as { presetAgentSlug?: string; presetTestDraft?: boolean } | null) ?? null
  );
  const didInitAgentRef = useRef(false);
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [folders, setFolders] = useState<ConversationFolder[]>([]);
  const [agents, setAgents] = useState<Agent[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [messages, setMessages] = useState<DisplayMessage[]>([]);
  const [selectedAgent, setSelectedAgent] = useState("");
  const [mode, setMode] = useState<Mode>("auto");
  const [focusKey, setFocusKey] = useState(0);
  const [hasLoaded, setHasLoaded] = useState(false);
  const [testDraft, setTestDraft] = useState(false);
  const [feedbackMap, setFeedbackMap] = useState<Record<string, { thumbs_up: boolean }>>({});
  const [showMemoryPanel, setShowMemoryPanel] = useState(false);
  const { send, stop, streaming, regenerate, editMessage, answerPendingQuestion } = useChatStream();
  const dr = useDeepResearchChat();
  // A response is in flight over either the SSE (streaming) or WebSocket
  // (dr.streaming) transport -- every "is something already running" guard
  // in this component should check this, not either flag alone.
  const isBusy = streaming || dr.streaming;
  const { isAdmin, isAIAdmin } = useAuth();
  const draftAgentPreview = useDraftAgentPreview(testDraft, selectedAgent, isAdmin() || isAIAdmin());
  const didAutoOpen = useRef(false);
  const sendingRef = useRef(false);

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
    api.listAgents()
      .then((loaded) => {
        setAgents(loaded);
        if (loaded.length && !didInitAgentRef.current) {
          didInitAgentRef.current = true;
          const preset = presetRef.current;
          presetRef.current = null;
          const presetAgent = preset?.presetAgentSlug
            ? loaded.find((a) => a.slug === preset.presetAgentSlug)
            : undefined;
          if (presetAgent) {
            setSelectedAgent(presetAgent.slug);
            if (preset?.presetTestDraft) setTestDraft(true);
          } else {
            const chat = loaded.find((a) => a.slug === "chat");
            const router = loaded.find((a) => a.slug.includes("general") || a.name?.toLowerCase().includes("router"));
            const entry = chat ? chat.slug : (router ? router.slug : loaded[0].slug);
            setSelectedAgent(entry);
          }
        }
      })
      .catch(() => {})
      .finally(() => setHasLoaded(true));
  }, [loadConversations, loadFolders]);

  // Update URL when active conversation changes
  useEffect(() => {
    const target = activeId ? `/${activeId}` : "/";
    if (location.pathname !== target) {
      navigate(target, { replace: true });
    }
  }, [activeId, navigate, location.pathname]);

  const openConversation = useCallback(async (id: string) => {
    setActiveId(id);
    setFocusKey((k) => k + 1);
    setMessages([]);
    setFeedbackMap({});
    const detail = await api.getConversation(id);
    setActiveId((current) => {
      if (current === id) {
        setMessages(
          detail.messages.map((m) => ({
            id: m.id,
            role: m.role,
            content: m.content,
            agent_id: m.agent_id,
            agent_type: m.agent_type,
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
            })),
          }))
        );
        const lastAgentMsg = [...detail.messages]
          .reverse()
          .find((m) => m.role === "assistant" && m.agent_id);
        if (detail.entry_agent && agents.some((a) => a.slug === detail.entry_agent)) {
          setSelectedAgent(detail.entry_agent);
        } else if (lastAgentMsg?.agent_id && agents.some((a) => a.slug === lastAgentMsg.agent_id)) {
          setSelectedAgent(lastAgentMsg.agent_id);
        } else if (agents.length) {
          const chat = agents.find((a) => a.slug === "chat");
          setSelectedAgent(chat ? chat.slug : agents[0].slug);
        }
      }
      return current;
    });
  }, [agents]);

  // Auto-open conversation from URL param once on initial load
  useEffect(() => {
    if (didAutoOpen.current) {
      return;
    }
    if (urlConversationId && conversations.length) {
      const exists = conversations.some((c) => c.id === urlConversationId);
      if (exists) {
        didAutoOpen.current = true;
        openConversation(urlConversationId);
      }
    }
  }, [urlConversationId, conversations, openConversation]);

  function newChat() {
    setActiveId(null);
    setMessages([]);
    setFocusKey((k) => k + 1);
  }

  async function handleDelete(id: string) {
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

  async function handleDeleteFolder(id: string) {
    try {
      await api.deleteConversationFolder(id);
      setFolders((fs) => fs.filter((f) => f.id !== id));
      setConversations((cs) =>
        cs.map((c) => (c.folder_id === id ? { ...c, folder_id: null } : c))
      );
    } catch (e: any) {
      alert(e.message || t("chat.sidebar.deleteFolderFailed"));
      throw e;
    }
  }

  async function handleMoveConversation(conversationId: string, folderId: string | null) {
    try {
      const updated = await api.moveConversationToFolder(conversationId, folderId);
      setConversations((cs) =>
        cs.map((c) => (c.id === conversationId ? updated : c))
      );
    } catch (e: any) {
      alert(e.message || t("chat.sidebar.moveConversationFailed"));
      throw e;
    }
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

  async function handleSend(content: string, forcedAgent: string | null, files: File[] = []) {
    if (sendingRef.current) return;
    sendingRef.current = true;
    try {
      await handleSendImpl(content, forcedAgent, files);
    } finally {
      sendingRef.current = false;
    }
  }

  async function handleSendImpl(content: string, forcedAgent: string | null, files: File[] = []) {
    let conversationId = activeId;
    if (!conversationId) {
      const created = await api.createConversation();
      conversationId = created.id;
      // Mark auto-open as handled so the URL-driven auto-open effect does not
      // re-open this conversation and wipe the optimistic messages we add below.
      didAutoOpen.current = true;
      setActiveId(created.id);
      setConversations((cs) => [created, ...cs]);
    }

    const activeAgentSlug = forcedAgent ?? selectedAgent;
    const canUpload = agents.find((a) => a.slug === activeAgentSlug)?.allow_uploads !== false;
    const isDeepResearch = agents.find((a) => a.slug === activeAgentSlug)?.agent_type === "deep_research";

    const attachmentIds: string[] = [];
    const uploadedAttachments: { filename: string; extractedText: string | null }[] = [];
    for (const file of canUpload ? files : []) {
      try {
        const att = await api.uploadChatFile(conversationId, file);
        attachmentIds.push(att.id);
        uploadedAttachments.push({
          filename: att.filename,
          extractedText: att.extracted_text,
        });
      } catch (err: unknown) {
        const detail = err instanceof Error ? err.message : "Upload failed";
        uploadedAttachments.push({ filename: file.name, extractedText: null });
        console.warn("File upload failed:", detail);
      }
    }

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
        onError: (detail) => {
          setMessages((ms) =>
            ms.map((m) =>
              m.id === placeholderId
                ? { ...m, content: `⚠️ ${detail}`, status: "error", streaming: false, step: undefined, awaitingClarification: false }
                : m
            )
          );
        },
      });
      return;
    }

    await send(conversationId, content.trim(), agent, isForced, mode, {
      onAgent: (slug) => {
        setMessages((ms) =>
          ms.map((m) => (m.id === placeholderId ? { ...m, agent_id: slug } : m))
        );
      },
      onToken: (delta) =>
        setMessages((ms) =>
          ms.map((m) =>
            m.id === placeholderId ? { ...m, content: m.content + delta } : m
          )
        ),
      onStep: (stepPayload) =>
        setMessages((ms) =>
          ms.map((m) =>
            m.id === placeholderId ? appendStep(m, stepPayload) : m
          )
        ),
      onSources: (sources) =>
        setMessages((ms) =>
          ms.map((m) =>
            m.id === placeholderId ? { ...m, sources } : m
          )
        ),
      onChart: (charts) =>
        setMessages((ms) =>
          ms.map((m) =>
            m.id === placeholderId ? { ...m, chart_data: charts } : m
          )
        ),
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
      onError: (detail) =>
        setMessages((ms) =>
          ms.map((m) =>
            m.id === placeholderId
              ? { ...m, content: `⚠️ ${detail}`, status: "error", streaming: false, step: undefined }
              : m
          )
        ),
    }, attachmentIds, testDraft);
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
      onAgent: (slug) => {
        setMessages((ms) =>
          ms.map((m) => (m.id === placeholderId ? { ...m, agent_id: slug } : m))
        );
      },
      onToken: (delta) =>
        setMessages((ms) =>
          ms.map((m) =>
            m.id === placeholderId ? { ...m, content: m.content + delta } : m
          )
        ),
      onStep: (stepPayload) =>
        setMessages((ms) =>
          ms.map((m) =>
            m.id === placeholderId ? appendStep(m, stepPayload) : m
          )
        ),
      onSources: (sources) =>
        setMessages((ms) =>
          ms.map((m) =>
            m.id === placeholderId ? { ...m, sources } : m
          )
        ),
      onChart: (charts) =>
        setMessages((ms) =>
          ms.map((m) =>
            m.id === placeholderId ? { ...m, chart_data: charts } : m
          )
        ),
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
      onError: (detail) =>
        setMessages((ms) =>
          ms.map((m) =>
            m.id === placeholderId
              ? { ...m, content: `⚠️ ${detail}`, status: "error", streaming: false, step: undefined }
              : m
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
      onAgent: (slug) => {
        setMessages((ms) =>
          ms.map((m) => (m.id === placeholderId ? { ...m, agent_id: slug } : m))
        );
      },
      onToken: (delta) =>
        setMessages((ms) =>
          ms.map((m) =>
            m.id === placeholderId ? { ...m, content: m.content + delta } : m
          )
        ),
      onStep: (stepPayload) =>
        setMessages((ms) =>
          ms.map((m) =>
            m.id === placeholderId ? appendStep(m, stepPayload) : m
          )
        ),
      onSources: (sources) =>
        setMessages((ms) =>
          ms.map((m) =>
            m.id === placeholderId ? { ...m, sources } : m
          )
        ),
      onChart: (charts) =>
        setMessages((ms) =>
          ms.map((m) =>
            m.id === placeholderId ? { ...m, chart_data: charts } : m
          )
        ),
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
      onError: (detail) =>
        setMessages((ms) =>
          ms.map((m) =>
            m.id === placeholderId
              ? { ...m, content: `⚠️ ${detail}`, status: "error", streaming: false, step: undefined }
              : m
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
      onAgent: (slug) => {
        setMessages((ms) =>
          ms.map((m) => (m.id === placeholderId ? { ...m, agent_id: slug } : m))
        );
      },
      onToken: (delta) =>
        setMessages((ms) =>
          ms.map((m) =>
            m.id === placeholderId ? { ...m, content: m.content + delta } : m
          )
        ),
      onStep: (stepPayload) =>
        setMessages((ms) =>
          ms.map((m) =>
            m.id === placeholderId ? appendStep(m, stepPayload) : m
          )
        ),
      onSources: (sources) =>
        setMessages((ms) =>
          ms.map((m) =>
            m.id === placeholderId ? { ...m, sources } : m
          )
        ),
      onChart: (charts) =>
        setMessages((ms) =>
          ms.map((m) =>
            m.id === placeholderId ? { ...m, chart_data: charts } : m
          )
        ),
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
      onError: (detail) =>
        setMessages((ms) =>
          ms.map((m) =>
            m.id === placeholderId
              ? { ...m, content: `⚠️ ${detail}`, status: "error", streaming: false, step: undefined }
              : m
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
      onError: (detail) =>
        setMessages((ms) =>
          ms.map((m) =>
            m.id === placeholderId
              ? { ...m, content: `⚠️ ${detail}`, status: "error", streaming: false, step: undefined }
              : m
          )
        ),
    });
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

  const noAgents = agents.length === 0;

  return (
    <div className="flex h-screen overflow-hidden">
      <Sidebar
        conversations={conversations}
        folders={folders}
        activeId={activeId}
        onSelect={openConversation}
        onNew={newChat}
        onDelete={handleDelete}
        onCreateFolder={handleCreateFolder}
        onDeleteFolder={handleDeleteFolder}
        onMoveConversation={handleMoveConversation}
        onRename={handleRename}
        onSearch={(q) => api.searchConversations(q)}
      />

      <main className="flex min-w-0 flex-1 flex-col bg-app-surface">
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
            <header
              className={`flex items-center justify-between px-5 py-3 z-10 transition-colors ${
                testDraft
                  ? "border-b-2 border-accent-gold/30 bg-accent-gold-soft"
                  : "border-b border-line bg-card"
              }`}
            >
              {/* Left: Agent + Mode */}
              <div className="flex shrink-0 items-center gap-2.5">
                <AgentSwitcher
                  agents={agents}
                  selected={selectedAgent}
                  onSelect={(slug) => {
                    if (slug !== selectedAgent) {
                      setSelectedAgent(slug);
                      setTestDraft(false);
                      newChat();
                    }
                  }}
                />
                <div className="h-4 w-px bg-line" />
                <ModeSelector selected={mode} onSelect={setMode} />
                {agents.find((a) => a.slug === selectedAgent)?.memory_enabled && (
                  <button
                    onClick={() => setShowMemoryPanel(true)}
                    title={t("chat.page.memoryTooltip")}
                    className="flex items-center gap-1.5 rounded-lg border border-line bg-card px-2.5 py-1.5 text-xs text-secondary transition hover:border-brand/40 hover:bg-hover hover:text-primary shrink-0"
                  >
                    <Brain className="h-3.5 w-3.5 text-brand" />
                    <span className="hidden sm:inline">{t("chat.page.memory")}</span>
                  </button>
                )}
              </div>

              {/* Center: Conversation title */}
              <div className="flex min-w-0 flex-1 justify-center px-4">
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
              <div className="flex shrink-0 items-center gap-3">
                {(isAdmin() || isAIAdmin()) && (
                  <div className="group relative shrink-0">
                    <button
                      onClick={() => setTestDraft((v) => !v)}
                      aria-pressed={testDraft}
                      className={`flex h-7 w-7 items-center justify-center rounded-lg transition ${
                        testDraft
                          ? "bg-accent-gold-soft text-accent-gold"
                          : "text-tertiary hover:bg-hover hover:text-secondary"
                      }`}
                    >
                      <FlaskConical className="h-3.5 w-3.5" />
                    </button>
                    <div className="pointer-events-none absolute right-0 top-full z-20 mt-1.5 whitespace-nowrap rounded-lg border border-line bg-popover px-2 py-1 text-xs text-secondary opacity-0 shadow-lg transition-opacity duration-100 group-hover:opacity-100">
                      {t("chat.page.testDraft")}
                    </div>
                  </div>
                )}
                {streaming && (
                  <div className="flex items-center gap-2 border border-brand-border bg-brand-soft px-3 py-1.5 shrink-0">
                    <span className="relative flex h-2 w-2">
                      <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-brand opacity-75" />
                      <span className="relative inline-flex h-2 w-2 rounded-full bg-brand" />
                    </span>
                    <span className="text-xs font-medium text-brand">{t("chat.page.agentResponding")}</span>
                  </div>
                )}
              </div>
            </header>

            <MessageList
              messages={messages}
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
                      <div className="mt-6 grid grid-cols-2 divide-x divide-line border-y border-line">
                        <div className="py-4 pr-4">
                          <p className="eyebrow">{t("chat.page.whatItCanDo")}</p>
                          <p className="mt-1 text-lg font-extrabold tracking-tight text-primary">{capability.label}</p>
                          <p className="mt-0.5 text-xs text-tertiary">{capability.hint}</p>
                        </div>
                        <div className="py-4 pl-4">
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

            <Composer
              agents={agents}
              selectedAgent={selectedAgent}
              disabled={isBusy && !dr.clarification}
              streaming={isBusy}
              focusKey={focusKey}
              onSend={handleSend}
              onStop={dr.streaming ? dr.stop : stop}
              awaitingClarification={!!dr.clarification}
              onClarificationResponse={handleClarificationResponse}
              awaitingPendingQuestion={messages.some((m) => m.pending_question && m.pending_question.answer === null)}
            />
          </>
        )}
      </main>

      {showMemoryPanel && (
        <MemoryPanel
          agentSlug={selectedAgent}
          agentName={agents.find((a) => a.slug === selectedAgent)?.name ?? selectedAgent}
          onClose={() => setShowMemoryPanel(false)}
        />
      )}
    </div>
  );
}

import { useCallback, useEffect, useRef, useState } from "react";
import { useParams, useNavigate, useLocation } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { Loader2, Sparkles, AlertTriangle, Brain, FlaskConical } from "lucide-react";

import AgentSwitcher from "@/pages/chat/components/AgentSwitcher";
import Composer from "@/pages/chat/components/Composer";
import JiraTicketButton from "@/pages/chat/components/JiraTicketButton";
import MemoryPanel from "@/pages/chat/components/MemoryPanel";
import MessageList, { type DisplayMessage } from "@/pages/chat/components/MessageList";
import ModeSelector, { type Mode } from "@/pages/chat/components/ModeSelector";
import Sidebar from "@/pages/chat/components/Sidebar";
import { useChatStream, type SourceInfo } from "@/pages/chat/hooks/useChatStream";
import { useDeepResearchChat } from "@/pages/chat/hooks/useDeepResearchChat";
import { api, type Agent, type Conversation, type ConversationFolder } from "@/lib/api";
import { mergeAgentDraft } from "@/pages/admin/agents/agentUtils";
import { useAuth } from "@/stores/auth";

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
  const [draftSuggestedPrompts, setDraftSuggestedPrompts] = useState<string[] | null>(null);
  const [feedbackMap, setFeedbackMap] = useState<Record<string, { thumbs_up: boolean }>>({});
  const [budgetWarning, setBudgetWarning] = useState<string | null>(null);
  const [showMemoryPanel, setShowMemoryPanel] = useState(false);
  const { send, stop, streaming, regenerate, editMessage } = useChatStream();
  const dr = useDeepResearchChat();
  const { isAdmin, isAIAdmin } = useAuth();
  const didAutoOpen = useRef(false);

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

  // Test Draft previews the agent's unpublished draft_config server-side for
  // the actual LLM response, but GET /agents (the `agents` state above) only
  // ever returns live column values -- client-rendered UI driven by that
  // list (like these suggestion chips) would otherwise never reflect a draft
  // until Publish. Fetch and merge the draft here, scoped to the one
  // selected agent, only while Test Draft is on.
  useEffect(() => {
    if (!testDraft || !selectedAgent || !(isAdmin() || isAIAdmin())) {
      setDraftSuggestedPrompts(null);
      return;
    }
    let cancelled = false;
    api.getAgentSetting(selectedAgent)
      .then((raw) => {
        if (cancelled) return;
        setDraftSuggestedPrompts(mergeAgentDraft(raw).suggested_prompts ?? []);
      })
      .catch(() => {
        if (!cancelled) setDraftSuggestedPrompts(null);
      });
    return () => {
      cancelled = true;
    };
  }, [testDraft, selectedAgent, isAdmin, isAIAdmin]);

  // Update URL when active conversation changes
  useEffect(() => {
    const target = activeId ? `/${activeId}` : "/";
    if (location.pathname !== target) {
      navigate(target, { replace: true });
    }
  }, [activeId, navigate, location.pathname]);

  const openConversation = useCallback(async (id: string) => {
    console.log("[CHAT] openConversation START -> setMessages([]) (WIPE)", { id });
    setActiveId(id);
    setFocusKey((k) => k + 1);
    setMessages([]);
    setFeedbackMap({});
    const detail = await api.getConversation(id);
    console.log("[CHAT] openConversation loaded from server", { id, count: detail.messages.length });
    setActiveId((current) => {
      if (current === id) {
        setMessages(
          detail.messages.map((m) => ({
            id: m.id,
            role: m.role,
            content: m.content,
            agent_id: m.agent_id,
            has_trace: m.has_trace,
            chart_data: m.chart_data,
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
  }, []);

  // Auto-open conversation from URL param once on initial load
  useEffect(() => {
    if (didAutoOpen.current) {
      console.log("[CHAT] auto-open effect skipped (didAutoOpen=true)", { urlConversationId });
      return;
    }
    if (urlConversationId && conversations.length) {
      const exists = conversations.some((c) => c.id === urlConversationId);
      if (exists) {
        console.log("[CHAT] auto-open effect FIRING -> openConversation", { urlConversationId });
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
    const folder = await api.createConversationFolder({ name, color });
    setFolders((fs) => [...fs, folder]);
  }

  async function handleDeleteFolder(id: string) {
    await api.deleteConversationFolder(id);
    setFolders((fs) => fs.filter((f) => f.id !== id));
    setConversations((cs) =>
      cs.map((c) => (c.folder_id === id ? { ...c, folder_id: null } : c))
    );
  }

  async function handleMoveConversation(conversationId: string, folderId: string | null) {
    const updated = await api.moveConversationToFolder(conversationId, folderId);
    setConversations((cs) =>
      cs.map((c) => (c.id === conversationId ? updated : c))
    );
  }

  async function handleRename(conversationId: string, title: string) {
    const updated = await api.renameConversation(conversationId, title);
    setConversations((cs) =>
      cs.map((c) => (c.id === conversationId ? updated : c))
    );
  }

  async function handleSend(content: string, forcedAgent: string | null, files: File[] = []) {
    let conversationId = activeId;
    console.log("[CHAT] handleSend START", { activeId, hasActive: !!activeId });
    if (!conversationId) {
      const created = await api.createConversation();
      conversationId = created.id;
      // Mark auto-open as handled so the URL-driven auto-open effect does not
      // re-open this conversation and wipe the optimistic messages we add below.
      didAutoOpen.current = true;
      console.log("[CHAT] handleSend created NEW conversation, didAutoOpen=true", { conversationId });
      setActiveId(created.id);
      setConversations((cs) => [created, ...cs]);
    }

    const activeAgentSlug = forcedAgent ?? selectedAgent;
    const canUpload = agents.find((a) => a.slug === activeAgentSlug)?.allow_uploads !== false;
    const isDeepResearch = agents.find((a) => a.slug === activeAgentSlug)?.agent_type === "deep_research";
    setBudgetWarning(null);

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
      id: `local-user-${Date.now()}`,
      role: "user",
      content: content.trim(),
      agent_id: null,
      attachments: uploadedAttachments.length > 0 ? uploadedAttachments : undefined,
    };
    const placeholderId = `local-assistant-${Date.now()}`;
    console.log("[CHAT] handleSend inserting optimistic messages", { placeholderId, isDeepResearch });
    setMessages((ms) => {
      const next = [
        ...ms,
        userMsg,
        { id: placeholderId, role: "assistant" as const, content: "", agent_id: agent, streaming: true, step: isDeepResearch ? "clarifying" : "routing", draft: testDraft },
      ];
      console.log("[CHAT] messages after optimistic insert", { count: next.length, ids: next.map((m) => m.id) });
      return next;
    });

    if (isDeepResearch) {
      await dr.send(conversationId, content.trim(), agent, mode, {
        onStep: (stepInfo) => {
          console.log("[DR-CB] onStep", { step: stepInfo.step, placeholderId });
          setMessages((ms) =>
            ms.map((m) =>
              m.id === placeholderId ? { ...m, step: stepInfo.step } : m
            )
          );
        },
        onClarification: (question, messageId) => {
          console.log("[DR-CB] onClarification", { placeholderId, question, messageId });
          setMessages((ms) => {
            const found = ms.some((m) => m.id === placeholderId);
            console.log("[DR-CB] onClarification placeholder present?", found, { ids: ms.map((m) => m.id) });
            return ms.map((m) =>
              m.id === placeholderId ? { ...m, content: question, serverId: messageId, step: undefined, streaming: false, awaitingClarification: true } : m
            );
          });
        },
        onToken: (delta) =>
          setMessages((ms) =>
            ms.map((m) =>
              m.id === placeholderId ? { ...m, content: m.content + delta, awaitingClarification: false } : m
            )
          ),
        onSources: (sources) => {
          console.log("[DR-CB] onSources", { placeholderId, count: sources.length });
          setMessages((ms) =>
            ms.map((m) =>
              m.id === placeholderId ? { ...m, sources } : m
            )
          );
        },
        onDone: (messageId, title) => {
          console.log("[DR-CB] onDone", { placeholderId, messageId, title });
          setMessages((ms) =>
            ms.map((m) =>
              m.id === placeholderId ? { ...m, serverId: messageId, streaming: false, step: undefined, awaitingClarification: false } : m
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
          console.log("[DR-CB] onError", { placeholderId, detail });
          setMessages((ms) =>
            ms.map((m) =>
              m.id === placeholderId
                ? { ...m, content: `⚠️ ${detail}`, streaming: false, step: undefined, awaitingClarification: false }
                : m
            )
          );
        },
        onBudgetWarning: (msg) => setBudgetWarning(msg),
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
      onStep: (step) =>
        setMessages((ms) =>
          ms.map((m) =>
            m.id === placeholderId ? { ...m, step } : m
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
      onDone: ({ message_id, title, user_message_id, has_trace }) => {
        setMessages((ms) =>
          ms.map((m) => {
            if (m.id === placeholderId) return { ...m, serverId: message_id, streaming: false, step: undefined, has_trace };
            if (user_message_id && m.id === userMsg.id) return { ...m, serverId: user_message_id };
            return m;
          })
        );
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
              ? { ...m, content: `⚠️ ${detail}`, streaming: false, step: undefined }
              : m
          )
        ),
      onBudgetWarning: (msg) => setBudgetWarning(msg),
    }, attachmentIds, testDraft);
  }

  async function handleRegenerate() {
    if (!activeId || streaming) return;
    setBudgetWarning(null);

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
      onStep: (step) =>
        setMessages((ms) =>
          ms.map((m) =>
            m.id === placeholderId ? { ...m, step } : m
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
      onDone: ({ message_id, title, has_trace }) => {
        setMessages((ms) =>
          ms.map((m) =>
            m.id === placeholderId ? { ...m, serverId: message_id, streaming: false, step: undefined, has_trace } : m
          )
        );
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
              ? { ...m, content: `⚠️ ${detail}`, streaming: false, step: undefined }
              : m
          )
        ),
      onBudgetWarning: (msg) => setBudgetWarning(msg),
    });
  }

  async function handleEditMessage(messageId: string, newContent: string) {
    if (!activeId || streaming) return;
    setBudgetWarning(null);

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
      onStep: (step) =>
        setMessages((ms) =>
          ms.map((m) =>
            m.id === placeholderId ? { ...m, step } : m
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
      onDone: ({ message_id, title, has_trace }) => {
        setMessages((ms) =>
          ms.map((m) =>
            m.id === placeholderId ? { ...m, serverId: message_id, streaming: false, step: undefined, has_trace } : m
          )
        );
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
              ? { ...m, content: `⚠️ ${detail}`, streaming: false, step: undefined }
              : m
          )
        ),
      onBudgetWarning: (msg) => setBudgetWarning(msg),
    });
  }

  async function handleClarificationResponse(answer: string) {
    const agent = selectedAgent;
    const awaitingMsg = messages.find((m) => m.awaitingClarification);
    console.log("[CHAT] handleClarificationResponse START", { hasAwaiting: !!awaitingMsg, awaitingId: awaitingMsg?.id });
    if (!awaitingMsg) return;

    const answerMsg: DisplayMessage = {
      id: `local-user-clar-${Date.now()}`,
      role: "user",
      content: answer.trim(),
      agent_id: null,
    };
    const placeholderId = `local-assistant-${Date.now()}`;
    console.log("[CHAT] clarification: inserting answer + new placeholder", { placeholderId });
    setMessages((ms) => {
      const next = [
        ...ms.map((m) =>
          m.id === awaitingMsg.id ? { ...m, awaitingClarification: false } : m
        ),
        answerMsg,
        { id: placeholderId, role: "assistant" as const, content: "", agent_id: agent, streaming: true, step: "planning" },
      ];
      console.log("[CHAT] messages after clarification insert", { count: next.length, ids: next.map((m) => m.id) });
      return next;
    });

    await dr.sendClarificationResponse(answer.trim(), agent, {
      onStep: (stepInfo) => {
        console.log("[DR-CB] (resume) onStep", { step: stepInfo.step, placeholderId });
        setMessages((ms) =>
          ms.map((m) =>
            m.id === placeholderId ? { ...m, step: stepInfo.step } : m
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
        console.log("[DR-CB] (resume) onSources", { placeholderId, count: sources.length });
        setMessages((ms) =>
          ms.map((m) =>
            m.id === placeholderId ? { ...m, sources } : m
          )
        );
      },
      onDone: (messageId) => {
        setMessages((ms) =>
          ms.map((m) =>
            m.id === placeholderId ? { ...m, serverId: messageId, streaming: false, step: undefined } : m
          )
        );
        loadConversations();
      },
      onError: (detail) =>
        setMessages((ms) =>
          ms.map((m) =>
            m.id === placeholderId
              ? { ...m, content: `⚠️ ${detail}`, streaming: false, step: undefined }
              : m
          )
        ),
      onBudgetWarning: (msg) => setBudgetWarning(msg),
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

      <main className="flex min-w-0 flex-1 flex-col bg-card/70">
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
              className={`flex items-center justify-between px-4 py-2.5 backdrop-blur-sm z-10 transition-colors ${
                testDraft
                  ? "border-b border-accent-gold/30 bg-accent-gold-soft"
                  : "border-b border-line/60 bg-canvas"
              }`}
            >
              {/* Left: Agent + Mode */}
              <div className="flex items-center gap-2.5 min-w-0 flex-1">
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
                    className="flex items-center gap-1.5 rounded-xl border border-line/80 bg-card px-2.5 py-1.5 text-xs text-secondary transition hover:bg-hover hover:border-line hover:text-primary shrink-0"
                  >
                    <Brain className="h-3.5 w-3.5 text-brand" />
                    <span className="hidden sm:inline">{t("chat.page.memory")}</span>
                  </button>
                )}
              </div>

              {/* Center: Conversation title */}
              <div className="flex-1 flex justify-center min-w-0 px-4">
                <div className="flex items-center gap-2 max-w-md">
                  <div className={`h-1.5 w-1.5 rounded-full ${activeId ? "bg-success" : "bg-tertiary"}`} />
                  <h1 className="truncate text-sm font-medium text-secondary">
                    {activeId
                      ? (conversations.find((c) => c.id === activeId)?.title ?? t("chat.page.untitledConversation"))
                      : t("chat.page.newChat")}
                  </h1>
                </div>
              </div>

              {/* Right: Admin controls + Streaming */}
              <div className="flex items-center gap-3 flex-1 justify-end min-w-0">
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
                  <div className="flex items-center gap-2 rounded-full bg-brand/10 border border-brand/20 px-3 py-1.5 shrink-0">
                    <span className="relative flex h-2 w-2">
                      <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-brand opacity-75" />
                      <span className="relative inline-flex h-2 w-2 rounded-full bg-brand" />
                    </span>
                    <span className="text-xs font-medium text-brand">{t("chat.page.agentResponding")}</span>
                  </div>
                )}
              </div>
            </header>

            {budgetWarning && (
              <div className="flex items-center justify-between gap-3 border-b border-warning/30 bg-warning-soft px-4 py-2.5">
                <div className="flex items-center gap-2 text-sm text-warning">
                  <AlertTriangle className="h-4 w-4 shrink-0" />
                  <span>{budgetWarning}</span>
                </div>
                <button
                  onClick={() => setBudgetWarning(null)}
                  className="text-warning hover:text-brand transition text-xs"
                >
                  {t("chat.page.dismiss")}
                </button>
              </div>
            )}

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
              canRegenerate={!streaming && !!activeId}
              isAdmin={isAdmin() || isAIAdmin()}
              renderAction={(msg) => {
                if (!activeId || msg.role !== "assistant" || msg.streaming || !msg.agent_id) {
                  return null;
                }
                const agent = agents.find((a) => a.slug === msg.agent_id);
                if (!agent?.tools?.includes("create_jira_ticket")) {
                  return null;
                }
                return <JiraTicketButton conversationId={activeId} />;
              }}
              emptyState={
                <div className="animate-fade-in-up flex flex-col items-center justify-center h-full px-4">
                  <div className="relative mb-6">
                    <div className="absolute inset-0 bg-brand/20 rounded-3xl blur-xl" />
                    <div className="relative flex h-16 w-16 items-center justify-center rounded-2xl bg-gradient-to-br from-brand/20 to-violet-500/20 ring-1 ring-white/10">
                      <Sparkles className="h-8 w-8 text-brand" />
                    </div>
                  </div>
                  <h2 className="text-lg font-semibold text-primary">{t("chat.page.emptyStateTitle")}</h2>
                  <p className="mt-2 max-w-sm text-sm text-tertiary text-center leading-relaxed">
                    {t("chat.page.askAnythingPrefix")} <span className="font-mono text-brand bg-brand/10 px-1 py-0.5 rounded">@agent-name</span> {t("chat.page.askAnythingSuffix")}
                  </p>

                  {/* Agent-scoped suggested prompt chips -- draft-aware while Test Draft is on */}
                  {(() => {
                    const livePrompts = agents.find((a) => a.slug === selectedAgent)?.suggested_prompts ?? [];
                    const visiblePrompts = testDraft && draftSuggestedPrompts !== null ? draftSuggestedPrompts : livePrompts;
                    if (visiblePrompts.length === 0) return null;
                    return (
                      <div className="mt-8 flex flex-wrap justify-center gap-2 max-w-md">
                        {visiblePrompts.map((s) => (
                          <button
                            key={s}
                            onClick={() => handleSend(s, null)}
                            className="rounded-full border border-line bg-card px-3.5 py-1.5 text-xs text-secondary transition hover:border-line hover:text-primary hover:bg-hover"
                          >
                            {s}
                          </button>
                        ))}
                      </div>
                    );
                  })()}
                </div>
              }
            />

            <Composer
              agents={agents}
              selectedAgent={selectedAgent}
              disabled={(streaming || dr.streaming) && !dr.clarification}
              streaming={streaming || dr.streaming}
              focusKey={focusKey}
              onSend={handleSend}
              onStop={dr.streaming ? dr.stop : stop}
              awaitingClarification={!!dr.clarification}
              onClarificationResponse={handleClarificationResponse}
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

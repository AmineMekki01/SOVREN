import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useTranslation } from "react-i18next";
import ReactMarkdown, { defaultUrlTransform } from "react-markdown";
import Plot from "react-plotly.js";
import remarkGfm from "remark-gfm";
import { Bot, ChevronDown, ChevronRight, ExternalLink, FileText, Loader2, Paperclip, Pencil, RotateCcw, ThumbsUp, ThumbsDown, User as UserIcon, ArrowRight, Workflow, X, SendHorizonal } from "lucide-react";

import type { Agent } from "@/lib/api";
import type { WorkflowRunTrace } from "@/pages/chat/api";
import i18n from "@/lib/i18n";
import WorkflowStepTraceCard from "@/pages/admin/agents/WorkflowStepTraceCard";
import FeedbackModal from "./FeedbackModal";

export interface SourceInfo {
  rank: number;
  title: string;
  id: string;
  url: string | null;
}

export interface AttachmentInfo {
  filename: string;
  extractedText?: string | null;
}

export interface DisplayMessage {
  id: string;
  serverId?: string;
  role: "user" | "assistant";
  content: string;
  agent_id: string | null;
  streaming?: boolean;
  sources?: SourceInfo[];
  step?: string;
  attachments?: AttachmentInfo[];
  draft?: boolean;
  awaitingClarification?: boolean;
  has_trace?: boolean;
  workflow_runs?: WorkflowRunTrace[] | null;
  chart_data?: Record<string, unknown> | null;
}

interface MessageListProps {
  messages: DisplayMessage[];
  agents: Agent[];
  emptyState: React.ReactNode;
  renderAction?: (message: DisplayMessage) => React.ReactNode;
  conversationId?: string;
  feedbackMap?: Record<string, { thumbs_up: boolean }>;
  onFeedbackSubmitted?: (messageId: string, thumbsUp: boolean) => void;
  onRegenerate?: () => void;
  onEditMessage?: (messageId: string, newContent: string) => void;
  canRegenerate?: boolean;
  isAdmin?: boolean;
}

function agentName(agents: Agent[], slug: string | null): string {
  if (!slug) return i18n.t("chat.messages.assistantFallback");
  return agents.find((a) => a.slug === slug)?.name ?? slug;
}


function linkifyCitations(content: string, rankMap: Map<number, number>): string {
  return content.replace(/\[(\d+)\]/g, (_, n) => {
    const rank = parseInt(n, 10);
    const canonical = rankMap.get(rank);
    if (canonical !== undefined) return `[${canonical}](#cite-${canonical})`;
    return `[${n}]`;
  });
}

function AssistantMessage({
  m,
  renderAction,
  conversationId,
  hasFeedback,
  feedbackUp,
  onFeedbackSubmitted,
  onRegenerate,
  isLastAssistant,
  isAdmin,
}: {
  m: DisplayMessage;
  renderAction?: (message: DisplayMessage) => React.ReactNode;
  conversationId?: string;
  hasFeedback?: boolean;
  feedbackUp?: boolean;
  onFeedbackSubmitted?: (messageId: string, thumbsUp: boolean) => void;
  onRegenerate?: () => void;
  isLastAssistant?: boolean;
  isAdmin?: boolean;
}) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const [highlightedRank, setHighlightedRank] = useState<number | null>(null);
  const [showModal, setShowModal] = useState(false);
  const [modalInitialUp, setModalInitialUp] = useState(true);
  const [sourcesExpanded, setSourcesExpanded] = useState(false);
  const [workflowRunsExpanded, setWorkflowRunsExpanded] = useState<Record<string, boolean>>({});
  const sourceListRef = useRef<HTMLUListElement>(null);
  const sourceItemRefs = useRef<Map<number, HTMLLIElement>>(new Map());

  const handleCitationClick = (rank: number) => {
    setHighlightedRank(rank);
    setSourcesExpanded(true);
    requestAnimationFrame(() => {
      const el = sourceItemRefs.current.get(rank);
      el?.scrollIntoView({ behavior: "smooth", block: "nearest" });
    });
  };


  const seenTitles = new Set<string>();
  const dedupedSources: SourceInfo[] = [];
  const rankMap = new Map<number, number>(); 
  
  for (const s of m.sources ?? []) {
    if (!seenTitles.has(s.title)) {
      seenTitles.add(s.title);
      const canonicalRank = dedupedSources.length + 1;
      rankMap.set(s.rank, canonicalRank);
      dedupedSources.push({ ...s, rank: canonicalRank });
    } else {
      const canonical = dedupedSources.find((d) => d.title === s.title);
      if (canonical) {
        rankMap.set(s.rank, canonical.rank);
      }
    }
  }

  const processed = linkifyCitations(m.content, rankMap);

  return (
    <div className="prose-chat text-sm leading-relaxed text-primary">
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        urlTransform={(url) => (url.startsWith("chart:") ? url : defaultUrlTransform(url))}
        components={{
          a: ({ href, children }) => {
            const match = typeof href === "string" ? href.match(/^#cite-(\d+)$/) : null;
            if (match) {
              const rank = parseInt(match[1], 10);
              const canonical = rankMap.get(rank) ?? rank;
              return (
                <button
                  onClick={() => handleCitationClick(canonical)}
                  className="inline-flex items-center text-brand hover:text-brand-hover font-medium text-xs align-super cursor-pointer"
                  title={t("chat.messages.jumpToSource", { rank: canonical })}
                >
                  [{canonical}]
                </button>
              );
            }
            return <a href={href}>{children}</a>;
          },
          img: ({ src, alt }) => {
            const chartId = typeof src === "string" && src.startsWith("chart:") ? src.slice("chart:".length) : null;
            if (chartId) {
              const chart = m.chart_data?.[chartId] as { data: unknown[]; layout: Record<string, unknown> } | undefined;
              if (!chart) return null;
              return (
                <Plot
                  data={chart.data as any}
                  layout={{ ...chart.layout, autosize: true }}
                  useResizeHandler
                  style={{ width: "100%", height: "400px" }}
                  config={{ displaylogo: false }}
                />
              );
            }
            return <img src={src} alt={alt} />;
          },
        }}
      >
        {processed || (m.streaming ? "…" : "")}
      </ReactMarkdown>
      {m.streaming && (
        <span className="ml-1 inline-flex items-center gap-1.5 rounded-full bg-brand/10 px-2.5 py-1 text-[11px] font-medium text-brand border border-brand/20">
          <Loader2 className="h-3 w-3 animate-spin" />
          {m.step === "routing" && t("chat.messages.stepRouting")}
          {m.step === "clarifying" && t("chat.messages.stepClarifying")}
          {m.step === "planning" && t("chat.messages.stepPlanning")}
          {m.step === "supervising" && t("chat.messages.stepSupervising")}
          {m.step === "searching" && t("chat.messages.stepSearching")}
          {m.step === "compressing" && t("chat.messages.stepCompressing")}
          {m.step === "writing_report" && t("chat.messages.stepWritingReport")}
          {m.step === "resuming" && t("chat.messages.stepResuming")}
          {m.step === "thinking" && t("chat.messages.stepThinking")}
          {m.step === "verifying" && t("chat.messages.stepVerifying")}
          {(!m.step || m.step === "generating") && t("chat.messages.stepGenerating")}
        </span>
      )}
      {dedupedSources.length > 0 && (
        <div className="mt-3">
          <button
            onClick={() => setSourcesExpanded((v) => !v)}
            className="flex items-center gap-1.5 rounded-lg border border-line/60 bg-hover/70 px-2.5 py-1.5 text-[11px] font-medium text-secondary transition hover:bg-hover/70 hover:text-primary"
          >
            <FileText className="h-3.5 w-3.5" />
            {t(sourcesExpanded ? "chat.messages.hideSources" : "chat.messages.showSources", { count: dedupedSources.length })}
            {sourcesExpanded ? (
              <ChevronDown className="h-3 w-3" />
            ) : (
              <ChevronRight className="h-3 w-3" />
            )}
          </button>
          {sourcesExpanded && (
            <ul ref={sourceListRef} className="mt-2 space-y-0.5 rounded-xl border border-line/60 bg-hover/70 px-3 py-2.5">
              {dedupedSources.map((s) => {
                const content = (
                  <>
                    <span className="mr-1 text-brand">[{s.rank}]</span>
                    {s.title}
                  </>
                );
                return (
                  <li
                    key={s.id}
                    ref={(el) => {
                      if (el) sourceItemRefs.current.set(s.rank, el);
                      else sourceItemRefs.current.delete(s.rank);
                    }}
                    className={`text-xs rounded-md px-2 py-1 transition ${
                      highlightedRank === s.rank
                        ? "bg-brand/10 text-brand border border-brand/20"
                        : "text-tertiary border border-transparent hover:bg-hover/70"
                    }`}
                  >
                    {s.url ? (
                      <a
                        href={s.url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="hover:text-brand hover:underline"
                        title={s.url}
                      >
                        {content}
                      </a>
                    ) : (
                      <span>{content}</span>
                    )}
                  </li>
                );
              })}
            </ul>
          )}
        </div>
      )}
      {isAdmin && m.workflow_runs?.map((run) => {
        const expanded = workflowRunsExpanded[run.workflow_slug] ?? false;
        return (
          <div key={run.workflow_slug} className="mt-3">
            <button
              onClick={() => setWorkflowRunsExpanded((prev) => ({ ...prev, [run.workflow_slug]: !expanded }))}
              className="flex items-center gap-1.5 rounded-lg border border-line/60 bg-hover/70 px-2.5 py-1.5 text-[11px] font-medium text-secondary transition hover:bg-hover/70 hover:text-primary"
            >
              <Workflow className="h-3.5 w-3.5" />
              {t("chat.messages.ranWorkflow", { name: run.workflow_name })}
              {expanded ? <ChevronDown className="h-3 w-3" /> : <ChevronRight className="h-3 w-3" />}
            </button>
            {expanded && (
              <div className="mt-2 space-y-2">
                {run.steps.map((step) => (
                  <WorkflowStepTraceCard key={step.node_id} step={step} />
                ))}
              </div>
            )}
          </div>
        );
      })}
      {renderAction && !m.streaming && (
        <div className="mt-3">{renderAction(m)}</div>
      )}
      {!m.streaming && conversationId && (
        <div className="mt-2 flex items-center gap-2">
          <button
            onClick={() => {
              setModalInitialUp(true);
              setShowModal(true);
            }}
            className={`rounded-lg p-1.5 transition ${
              hasFeedback && feedbackUp
                ? "text-success bg-success-soft"
                : "text-tertiary opacity-40 hover:opacity-100 hover:text-secondary hover:bg-hover"
            }`}
            title={t("chat.messages.thumbsUp")}
          >
            <ThumbsUp className="h-4 w-4" />
          </button>
          <button
            onClick={() => {
              setModalInitialUp(false);
              setShowModal(true);
            }}
            className={`rounded-lg p-1.5 transition ${
              hasFeedback && !feedbackUp
                ? "text-danger bg-danger-soft"
                : "text-tertiary opacity-40 hover:opacity-100 hover:text-secondary hover:bg-hover"
            }`}
            title={t("chat.messages.thumbsDown")}
          >
            <ThumbsDown className="h-4 w-4" />
          </button>
          {isLastAssistant && onRegenerate && (
            <button
              onClick={onRegenerate}
              className="rounded-lg p-1.5 text-tertiary opacity-40 transition hover:opacity-100 hover:text-secondary hover:bg-hover"
              title={t("chat.messages.regenerateResponse")}
            >
              <RotateCcw className="h-4 w-4" />
            </button>
          )}
          {isAdmin && m.has_trace && (
            <button
              onClick={() => navigate(`/admin/traces/${m.serverId || m.id}`)}
              className="flex items-center gap-1 rounded-lg p-1.5 text-tertiary opacity-40 transition hover:opacity-100 hover:text-secondary hover:bg-hover"
              title={t("chat.messages.viewTrace")}
            >
              <ExternalLink className="h-4 w-4" />
            </button>
          )}
        </div>
      )}
      {showModal && conversationId && (
        <FeedbackModal
          conversationId={conversationId}
          messageId={m.serverId || m.id}
          initialThumbsUp={modalInitialUp}
          onClose={() => setShowModal(false)}
          onSubmitted={() => {
            setShowModal(false);
            onFeedbackSubmitted?.(m.serverId || m.id, modalInitialUp);
          }}
        />
      )}
    </div>
  );
}

export default function MessageList({
  messages,
  agents,
  emptyState,
  renderAction,
  conversationId,
  feedbackMap,
  onFeedbackSubmitted,
  onRegenerate,
  onEditMessage,
  canRegenerate,
  isAdmin,
}: MessageListProps) {
  const { t } = useTranslation();
  const bottomRef = useRef<HTMLDivElement>(null);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editContent, setEditContent] = useState("");
  const editTextareaRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  if (messages.length === 0) {
    return <div className="flex flex-1 items-center justify-center">{emptyState}</div>;
  }

  let lastAssistantIdx = -1;
  for (let i = messages.length - 1; i >= 0; i--) {
    if (messages[i].role === "assistant" && !messages[i].streaming) {
      lastAssistantIdx = i;
      break;
    }
  }

  function startEdit(msg: DisplayMessage) {
    setEditingId(msg.id);
    setEditContent(msg.content);
    setTimeout(() => editTextareaRef.current?.focus(), 0);
  }

  function cancelEdit() {
    setEditingId(null);
    setEditContent("");
  }

  function submitEdit(msg: DisplayMessage) {
    const trimmed = editContent.trim();
    if (!trimmed || !onEditMessage) return;
    onEditMessage(msg.serverId || msg.id, trimmed);
    setEditingId(null);
    setEditContent("");
  }

  const prevAssistantAgents: (string | null)[] = [];
  let lastAgent: string | null = null;
  for (const m of messages) {
    prevAssistantAgents.push(lastAgent);
    if (m.role === "assistant" && m.agent_id) {
      lastAgent = m.agent_id;
    }
  }

  return (
    <div className="flex-1 overflow-y-auto">
      <div className="mx-auto max-w-2xl space-y-6 px-4 py-8">
        {messages.map((m, idx) => {
          const prevAgent = prevAssistantAgents[idx];
          const isHandoff = m.role === "assistant" && !!m.agent_id && prevAgent !== null && prevAgent !== m.agent_id;
          return (
            <div key={m.id} className="group animate-fade-in-up">
              {isHandoff && (
                <div className="mb-3 flex w-full items-center gap-2">
                  <div className="h-px flex-1 bg-gradient-to-r from-transparent via-line to-transparent" />
                  <span className="inline-flex items-center gap-1.5 rounded-full bg-card border border-line/60 px-3 py-1 text-[10px] font-medium uppercase tracking-wide text-tertiary backdrop-blur-sm">
                    <ArrowRight className="h-3 w-3 text-brand" />
                    {t("chat.messages.handedOffTo", { agent: agentName(agents, m.agent_id) })}
                  </span>
                  <div className="h-px flex-1 bg-gradient-to-r from-transparent via-line to-transparent" />
                </div>
              )}
              {m.role === "user" ? (
                <div className="flex flex-row-reverse gap-3">
                  <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-brand/15 ring-1 ring-brand/20">
                    <UserIcon className="h-4 w-4 text-secondary" />
                  </div>
                  <div className={"min-w-0 pt-0.5 " + (editingId === m.id ? "w-full max-w-full" : "max-w-[80%]")}>
                    <div className="mb-1.5 flex items-baseline justify-end gap-2">
                      <span className="text-xs font-semibold text-secondary">{t("chat.messages.you")}</span>
                      {!m.streaming && onEditMessage && editingId !== m.id && (
                        <button
                          onClick={() => startEdit(m)}
                          className="rounded p-0.5 text-tertiary opacity-0 transition group-hover:opacity-100 hover:text-secondary hover:bg-hover"
                          title={t("chat.messages.editMessage")}
                        >
                          <Pencil className="h-3.5 w-3.5" />
                        </button>
                      )}
                    </div>
                    {editingId === m.id ? (
                      <div className="rounded-2xl rounded-tr-md border border-brand/40 bg-card shadow-sm">
                        <textarea
                          ref={editTextareaRef}
                          value={editContent}
                          onChange={(e) => setEditContent(e.target.value)}
                          onKeyDown={(e) => {
                            if (e.key === "Enter" && !e.shiftKey) {
                              e.preventDefault();
                              submitEdit(m);
                            }
                            if (e.key === "Escape") {
                              e.preventDefault();
                              cancelEdit();
                            }
                          }}
                          className="max-h-40 min-h-[60px] w-full resize-none bg-transparent px-4 py-3 text-sm leading-relaxed text-primary outline-none"
                          style={{ height: "auto" }}
                          onInput={(e) => {
                            const el = e.currentTarget;
                            el.style.height = "auto";
                            el.style.height = `${Math.min(el.scrollHeight, 160)}px`;
                          }}
                        />
                        <div className="flex items-center justify-between gap-2 border-t border-line/60 px-3 py-2">
                          <span className="text-[11px] text-tertiary">{t("chat.messages.enterToSendEscToCancel")}</span>
                          <div className="flex items-center gap-1">
                            <button
                              onClick={cancelEdit}
                              className="flex h-7 w-7 items-center justify-center rounded-lg text-tertiary transition hover:bg-hover hover:text-secondary"
                              title={t("chat.messages.cancel")}
                            >
                              <X className="h-3.5 w-3.5" />
                            </button>
                            <button
                              onClick={() => submitEdit(m)}
                              disabled={!editContent.trim()}
                              className="flex h-7 w-7 items-center justify-center rounded-lg bg-brand text-white transition hover:bg-brand-hover disabled:opacity-40"
                              title={t("chat.messages.sendEditedMessage")}
                            >
                              <SendHorizonal className="h-3.5 w-3.5" />
                            </button>
                          </div>
                        </div>
                      </div>
                    ) : (
                      <div className="rounded-2xl rounded-tr-md bg-brand/10 border border-brand/20 px-4 py-3 shadow-sm">
                        {m.attachments && m.attachments.length > 0 && (
                          <div className="mb-2 flex flex-wrap gap-2">
                            {m.attachments.map((att, i) => (
                              <span
                                key={i}
                                className="inline-flex items-center gap-1.5 rounded-md border border-brand/20 bg-brand/15 px-2 py-1 text-xs text-secondary"
                              >
                                <Paperclip className="h-3 w-3 text-tertiary" />
                                {att.filename}
                              </span>
                            ))}
                          </div>
                        )}
                        <p className="whitespace-pre-wrap text-sm leading-relaxed text-primary">
                          {m.content}
                        </p>
                      </div>
                    )}
                  </div>
                </div>
              ) : (
                <div className="flex gap-3">
                  <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-indigo-500 to-violet-600 shadow-lg shadow-indigo-500/15 ring-1 ring-white/5">
                    <Bot className="h-4 w-4 text-white" />
                  </div>
                  <div className="min-w-0 flex-1 pt-0.5">
                    <div className="mb-1.5 flex items-baseline gap-2">
                      <span className="text-xs font-semibold text-secondary">
                        {agentName(agents, m.agent_id)}
                      </span>
                      {m.agent_id && (
                        <span className="rounded-md bg-brand/10 border border-brand/20 px-1.5 py-0.5 text-[10px] font-medium uppercase tracking-wide text-brand">
                          @{m.agent_id}
                        </span>
                      )}
                      {m.draft && (
                        <span className="rounded-md bg-warning/10 border border-warning/20 px-1.5 py-0.5 text-[10px] font-medium uppercase tracking-wide text-warning">
                          {t("chat.messages.draft")}
                        </span>
                      )}
                    </div>
                    <div className="rounded-2xl rounded-tl-md bg-card border border-line px-4 py-3 shadow-sm">
                      <AssistantMessage
                        m={m}
                        renderAction={renderAction}
                        conversationId={conversationId}
                        hasFeedback={!!feedbackMap?.[m.serverId || m.id]}
                        feedbackUp={feedbackMap?.[m.serverId || m.id]?.thumbs_up}
                        onFeedbackSubmitted={onFeedbackSubmitted}
                        onRegenerate={onRegenerate}
                        isLastAssistant={idx === lastAssistantIdx && canRegenerate}
                        isAdmin={isAdmin}
                      />
                    </div>
                  </div>
                </div>
              )}
            </div>
          );
        })}
        <div ref={bottomRef} />
      </div>
    </div>
  );
}

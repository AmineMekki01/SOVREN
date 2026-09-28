import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useTranslation } from "react-i18next";
import ReactMarkdown, { defaultUrlTransform } from "react-markdown";
import Plot from "react-plotly.js";
import remarkGfm from "remark-gfm";
import { Check, ChevronDown, ChevronRight, Coins, Copy, Download, ExternalLink, Paperclip, Pencil, RotateCcw, ThumbsUp, ThumbsDown, ArrowRight, Share2, Workflow, X, SendHorizonal, Sparkles, Square } from "lucide-react";

import type { Agent } from "@/lib/api";
import { chatApi, type ContractReview, type MessageCostDetails as MessageCostData, type PendingQuestion, type WorkflowRunTrace } from "@/pages/chat/api";
import type { StepPayload as StepEntry } from "@/pages/chat/hooks/useChatStream";
import i18n from "@/lib/i18n";
import WorkflowStepTraceCard from "@/pages/admin/agents/WorkflowStepTraceCard";
import Tag from "@/components/ui/Tag";
import { dedupeSources, openSourceDocument, stripTrailingSourcesBlock, type SourceInfo } from "@/pages/chat/citations";
import { remarkCitations } from "@/pages/chat/remarkCitations";
import { downloadReportAsDocx, downloadReportAsHtml, buildExportMarkdown } from "@/pages/chat/reportExport";
import AskUserCard from "./AskUserCard";
import ContractReviewReport from "./ContractReviewReport";
import FeedbackModal from "./FeedbackModal";

export type { SourceInfo };

export interface AttachmentInfo {
  filename: string;
  extractedText?: string | null;
  extractionStatus?: string | null;
}

export interface DisplayMessage {
  id: string;
  serverId?: string;
  role: "user" | "assistant";
  content: string;
  agent_id: string | null;
  agent_type?: string | null;
  streaming?: boolean;
  stopped?: boolean;
  sources?: SourceInfo[];
  step?: string;
  stepTool?: string;
  stepDetail?: string | null;
  stepsHistory?: StepEntry[];
  attachments?: AttachmentInfo[];
  draft?: boolean;
  awaitingClarification?: boolean;
  has_trace?: boolean;
  status?: "success" | "error" | "blocked";
  error_category?: string | null;
  error_retryable?: boolean;
  workflow_runs?: WorkflowRunTrace[] | null;
  chart_data?: Record<string, unknown> | null;
  pending_question?: PendingQuestion | null;
  contract_review?: ContractReview | null;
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
  onAnswerPendingQuestion?: (messageId: string, answer: string) => void;
  canRegenerate?: boolean;
  canEdit?: boolean;
  isAdmin?: boolean;
  sharedByMe?: boolean;
  sharedByName?: string | null;
  sharedBaseMessageCount?: number | null;
}

function agentName(agents: Agent[], slug: string | null): string {
  if (!slug) return i18n.t("chat.messages.assistantFallback");
  return agents.find((a) => a.slug === slug)?.name ?? slug;
}

type SavedChart = { data: unknown[]; layout?: Record<string, unknown> };

function savedChartTitle(chart: SavedChart, alt: string | undefined, chartId: string): string {
  const title = chart.layout?.title;
  if (typeof title === "string" && title.trim()) return title.trim();
  if (title && typeof title === "object" && "text" in title) {
    const text = (title as { text?: unknown }).text;
    if (typeof text === "string" && text.trim()) return text.trim();
  }
  return alt?.trim() || chartId.replace(/[_-]+/g, " ");
}

const TOOL_STEP_KEYS: Record<string, string> = {
  web_search: "chat.messages.stepToolWebSearch",
  retrieve: "chat.messages.stepToolRetrieve",
  read_skill: "chat.messages.stepToolReadSkill",
  create_jira_ticket: "chat.messages.stepToolJiraCreate",
  get_jira_ticket: "chat.messages.stepToolJiraGet",
  get_my_jira_tickets: "chat.messages.stepToolJiraList",
  execute_code: "chat.messages.stepToolExecuteCode",
};

function humanizeToolName(tool: string): string {
  return tool.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
}

/** Resolves a tool name to its i18n step-label key. Most tools are matched
 * exactly, but Snowflake tool names are generated per-connector at agent
 * build time (e.g. "snowflake_acme_finance_describe_table"), so those are
 * matched by suffix instead. Workflow-as-tool names are admin-chosen and
 * arbitrary -- those fall through to the generic humanized-name label. */
function toolStepKey(tool: string): string | undefined {
  if (TOOL_STEP_KEYS[tool]) return TOOL_STEP_KEYS[tool];
  if (tool.endsWith("_describe_table")) return "chat.messages.stepToolSnowflakeDescribeTable";
  if (tool.endsWith("_list_tables")) return "chat.messages.stepToolSnowflakeListTables";
  if (tool.endsWith("_query") || tool.startsWith("snowflake_")) return "chat.messages.stepToolSnowflakeQuery";
  return undefined;
}

/** Step-label keys whose template has no {{detail}} placeholder to begin
 * with -- those are fine to show without one. Every other tool_call key
 * needs an actual detail value, or the template renders a dangling
 * "...: ..." with nothing filled in (e.g. when the model skipped an
 * optional-in-practice arg like execute_code's task description). */
const NO_DETAIL_NEEDED_KEYS = new Set([
  "chat.messages.stepToolJiraList",
  "chat.messages.stepToolSnowflakeListTables",
  "chat.messages.stepToolSnowflakeQuery",
]);

function rawStepEntryLabel(s: StepEntry, t: (key: string, opts?: Record<string, unknown>) => string): string {
  if (s.step === "tool_call" && s.tool) {
    const key = toolStepKey(s.tool);
    if (key && (s.detail || NO_DETAIL_NEEDED_KEYS.has(key))) return t(key, { detail: s.detail ?? "" });
    return t("chat.messages.stepToolGeneric", { detail: humanizeToolName(s.tool) });
  }
  if (s.step === "thinking" && s.detail) {
    return t("chat.messages.stepThinkingAgent", { agent: s.detail });
  }
  switch (s.step) {
    case "routing": return t("chat.messages.stepRouting");
    case "clarifying": return t("chat.messages.stepClarifying");
    case "planning": return t("chat.messages.stepPlanning");
    case "supervising": return t("chat.messages.stepSupervising");
    case "searching": return t("chat.messages.stepSearching");
    case "compressing": return t("chat.messages.stepCompressing");
    case "writing_report": return t("chat.messages.stepWritingReport");
    case "resuming": return t("chat.messages.stepResuming");
    case "thinking": return t("chat.messages.stepThinking");
    case "verifying": return t("chat.messages.stepVerifying");
    default: return t("chat.messages.stepGenerating");
  }
}

/** Label for one step entry (used for both the live "what's happening now"
 * chip and each row of the past-steps list). Prefers concrete detail (which
 * tool, which agent) over the generic step name when the backend sent it.
 *
 * Every label template ends in an in-progress "…", which is right for the
 * step currently running and wrong for one already ticked off -- and worse,
 * a finished detail sentence ending in a period rendered as "…charts.…",
 * which reads as truncated text even though nothing was cut. So the
 * trailing punctuation is normalized away and the "…" re-added only while
 * the step is actually running. */
function stepEntryLabel(
  s: StepEntry,
  t: (key: string, opts?: Record<string, unknown>) => string,
  running = false,
): string {
  const base = rawStepEntryLabel(s, t).replace(/[.…\s]+$/, "");
  return running ? `${base}…` : base;
}

function ReasoningTrace({
  steps,
  t,
  streaming,
}: {
  steps: StepEntry[];
  t: (key: string, opts?: Record<string, unknown>) => string;
  streaming: boolean;
}) {
  const [expanded, setExpanded] = useState(true);
  const startedAtRef = useRef<number | null>(null);
  const [elapsedMs, setElapsedMs] = useState(0);

  useEffect(() => {
    if (!streaming) {
      if (startedAtRef.current !== null) setElapsedMs(Date.now() - startedAtRef.current);
      return;
    }
    startedAtRef.current ??= Date.now();
    const tick = () => setElapsedMs(Date.now() - (startedAtRef.current ?? Date.now()));
    tick();
    const interval = window.setInterval(tick, 100);
    return () => window.clearInterval(interval);
  }, [streaming]);

  const displayTime = elapsedMs > 0 ? `${(elapsedMs / 1000).toFixed(1)}s` : (streaming ? "0.0s" : "—");

  const heading = streaming
    ? t("chat.messages.thinking")
    : t("chat.messages.thoughtFor", { duration: displayTime });

  return (
    <section className="mb-4 text-secondary" aria-label={t("chat.messages.reasoningTrace")}>
      <div className="flex items-center justify-between gap-4 px-5 pt-5 sm:px-8 sm:pt-7">
        <button
          type="button"
          onClick={() => setExpanded((value) => !value)}
          className="flex min-w-0 items-center gap-3 text-left"
          aria-expanded={expanded}
        >
          <Sparkles className="h-4 w-4 shrink-0 text-secondary" />
          <span className="text-sm font-medium text-secondary">{heading}</span>
          {streaming && <span className="tabular-nums text-sm text-tertiary">{displayTime}</span>}
          {expanded ? <ChevronDown className="h-3.5 w-3.5 text-tertiary" /> : <ChevronRight className="h-3.5 w-3.5 text-tertiary" />}
        </button>
      </div>
      {expanded && (
        <>
          <div className="px-5 pb-6 pt-5 sm:px-8 sm:pb-8 sm:pt-6">
            <div className="ml-[7px] mt-1 border-l border-line pb-1 pl-4 pt-1 sm:pl-5">
              <ol className="list-none space-y-2.5">
                {steps.map((step, i) => {
                  const current = streaming && i === steps.length - 1;
                  return (
                    <li key={`${step.step}-${i}`} className="relative flex gap-2.5 leading-[1.6] motion-safe:animate-fade-in-up">
                      <span className="shrink-0 font-mono text-sm leading-relaxed tabular-nums text-tertiary">{String(i + 1).padStart(2, "0")}</span>
                      {current && <span className="absolute -left-[1.2rem] top-[0.7rem] h-1.5 w-1.5 rounded-full bg-brand animate-pulse" />}
                      <span className="max-w-3xl whitespace-normal break-words text-sm leading-relaxed text-primary">{stepEntryLabel(step, t, current)}</span>
                    </li>
                  );
                })}
              </ol>
            </div>
          </div>
        </>
      )}
    </section>
  );
}


function MessageCostBreakdown({
  conversationId,
  messageId,
}: {
  conversationId: string;
  messageId: string;
}) {
  const { t } = useTranslation();
  const [expanded, setExpanded] = useState(false);
  const [details, setDetails] = useState<MessageCostData | null>(null);
  const [loading, setLoading] = useState(false);
  const [loadError, setLoadError] = useState(false);

  async function toggle() {
    if (expanded) {
      setExpanded(false);
      return;
    }
    setExpanded(true);
    if (details || loading) return;
    setLoading(true);
    setLoadError(false);
    try {
      setDetails(await chatApi.getMessageCost(conversationId, messageId));
    } catch {
      setLoadError(true);
    } finally {
      setLoading(false);
    }
  }

  function formatEur(value: number | null) {
    return value === null
      ? t("chat.messages.costUnavailable")
      : new Intl.NumberFormat(undefined, { style: "currency", currency: "EUR", maximumFractionDigits: 6 }).format(value);
  }

  function formatCredits(value: number | null) {
    return value === null
      ? t("chat.messages.costUnavailable")
      : `${new Intl.NumberFormat(undefined, { maximumFractionDigits: 3 }).format(value)} ${t("chat.messages.creditsUnit")}`;
  }

  function operationLabel(operation: string) {
    const key = `chat.messages.costOperations.${operation}`;
    const translated = t(key);
    return translated === key
      ? operation.split("_").map((part) => part.charAt(0).toUpperCase() + part.slice(1)).join(" ")
      : translated;
  }

  return (
    <section className="mt-2">
      <button
        type="button"
        onClick={() => void toggle()}
        disabled={loading}
        aria-expanded={expanded}
        className="inline-flex items-center gap-1.5 py-1 text-[11px] text-tertiary transition hover:text-secondary disabled:opacity-60"
      >
        <Coins className="h-3.5 w-3.5" />
        <span>{t("chat.messages.costDetails")}</span>
        {details?.has_usage_records && <span className="tabular-nums">· {formatCredits(details.billed_credits)}</span>}
        {expanded ? <ChevronDown className="h-3 w-3" /> : <ChevronRight className="h-3 w-3" />}
      </button>
      {expanded && (
        <div className="mt-1 max-w-2xl border border-line bg-card p-3">
          {loading && <p className="text-xs text-tertiary">{t("chat.messages.costLoading")}</p>}
          {loadError && <p role="alert" className="text-xs text-danger">{t("chat.messages.costLoadFailed")}</p>}
          {details && !details.has_usage_records && <p className="text-xs text-tertiary">{t("chat.messages.noCostDetails")}</p>}
          {details?.has_usage_records && (
            <>
              <div className="grid grid-cols-2 gap-3 border-b border-line pb-3">
                <div>
                  <p className="text-[10px] uppercase tracking-wide text-tertiary">{t("chat.messages.billedAmount")}</p>
                  <p className="mt-1 text-sm font-medium tabular-nums text-primary">{formatEur(details.billed_cost_eur)}</p>
                </div>
                <div>
                  <p className="text-[10px] uppercase tracking-wide text-tertiary">{t("chat.messages.creditsCharged")}</p>
                  <p className="mt-1 text-sm font-medium tabular-nums text-primary">{formatCredits(details.billed_credits)}</p>
                </div>
              </div>
              {details.unpriced_operation_count > 0 && (
                <p role="status" className="border-b border-line py-2 text-xs text-warning">
                  {t("chat.messages.unpricedOperations", { count: details.unpriced_operation_count })}
                </p>
              )}
              <ul className="divide-y divide-line">
                {details.calls.map((call) => (
                  <li key={call.id} className="flex flex-wrap items-start justify-between gap-x-4 gap-y-2 py-2.5">
                    <div className="min-w-0">
                      <p className="text-xs font-medium text-primary">{operationLabel(call.operation)}</p>
                      <p className="mt-0.5 break-words text-[11px] text-secondary">{call.model_name} · {call.provider}</p>
                      <p className="mt-0.5 text-[10px] text-tertiary">
                        {call.input_tokens || call.output_tokens
                          ? t("chat.messages.inputOutputTokens", { input: call.input_tokens, output: call.output_tokens })
                          : `${call.resource_units} ${call.resource_unit}`}
                      </p>
                      {call.billing_class === "customer_hosted" && <p className="mt-0.5 text-[10px] text-tertiary">{t("chat.messages.customerHostedCost")}</p>}
                    </div>
                    <div className="shrink-0 text-right text-[10px] text-secondary">
                      <p>{t("chat.messages.billedCredits")}: {formatEur(call.billed_cost_eur)}</p>
                      <p className="mt-0.5">{formatCredits(call.billed_credits)}</p>
                    </div>
                  </li>
                ))}
              </ul>
            </>
          )}
        </div>
      )}
    </section>
  );
}

function AssistantMessage({
  m,
  agents,
  renderAction,
  conversationId,
  canViewCost,
  hasFeedback,
  feedbackUp,
  onFeedbackSubmitted,
  onRegenerate,
  onAnswerPendingQuestion,
  isLastAssistant,
  isAdmin,
}: {
  m: DisplayMessage;
  agents: Agent[];
  renderAction?: (message: DisplayMessage) => React.ReactNode;
  conversationId?: string;
  canViewCost?: boolean;
  hasFeedback?: boolean;
  feedbackUp?: boolean;
  onFeedbackSubmitted?: (messageId: string, thumbsUp: boolean) => void;
  onRegenerate?: () => void;
  onAnswerPendingQuestion?: (messageId: string, answer: string) => void;
  isLastAssistant?: boolean;
  isAdmin?: boolean;
}) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const [highlightedRank, setHighlightedRank] = useState<number | null>(null);
  const [showModal, setShowModal] = useState(false);
  const [modalInitialUp, setModalInitialUp] = useState(true);
  const [messageCopied, setMessageCopied] = useState(false);
  const [sourcesExpanded, setSourcesExpanded] = useState(false);
  const [workflowRunsExpanded, setWorkflowRunsExpanded] = useState<Record<string, boolean>>({});
  const [downloadMenuOpen, setDownloadMenuOpen] = useState(false);
  const [downloadError, setDownloadError] = useState<string | null>(null);
  const sourceListRef = useRef<HTMLDivElement>(null);
  const sourceItemRefs = useRef<Map<number, HTMLAnchorElement | HTMLDivElement>>(new Map());

  const isDeepResearchReport =
    m.agent_type === "deep_research" ||
    (m.agent_type == null && agents.find((a) => a.slug === m.agent_id)?.agent_type === "deep_research");

  const handleDownload = async (format: "html" | "docx") => {
    setDownloadMenuOpen(false);
    setDownloadError(null);
    try {
      const { title, markdown } = buildExportMarkdown(m.content, m.sources);
      if (format === "html") {
        downloadReportAsHtml(title, markdown);
      } else {
        await downloadReportAsDocx(title, markdown);
      }
    } catch {
      setDownloadError(t("chat.messages.downloadFailed"));
    }
  };

  const handleCitationClick = (rank: number) => {
    setHighlightedRank(rank);
    setSourcesExpanded(true);
    requestAnimationFrame(() => {
      const el = sourceItemRefs.current.get(rank);
      el?.scrollIntoView({ behavior: "smooth", block: "nearest" });
    });
  };


  const { dedupedSources, rankMap } = dedupeSources(m.sources);

  const trimmedContent = stripTrailingSourcesBlock(m.content, dedupedSources.length > 0);
  const validRanks = new Set(dedupedSources.map((s) => s.rank));
  const contentDuplicatesPendingQuestion = !!m.pending_question;
  const contentDuplicatesContractReview = !!m.contract_review;

  async function copyMessage() {
    try {
      if (navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(trimmedContent);
      } else {
        const textarea = document.createElement("textarea");
        textarea.value = trimmedContent;
        textarea.setAttribute("readonly", "");
        textarea.style.position = "fixed";
        textarea.style.opacity = "0";
        document.body.appendChild(textarea);
        textarea.select();
        document.execCommand("copy");
        textarea.remove();
      }
      setMessageCopied(true);
      window.setTimeout(() => setMessageCopied(false), 1400);
    } catch {
      // Clipboard access can be unavailable in embedded or restricted browsers.
    }
  }

  return (
    <div
      data-testid={
        m.status === "error" ? "assistant-error-message" : m.status === "blocked" ? "assistant-blocked-message" : undefined
      }
      className={
        m.status === "error"
          ? "prose-chat text-sm leading-relaxed text-warning"
          : m.status === "blocked"
          ? "prose-chat text-sm leading-relaxed text-primary border-l-2 border-warning bg-warning-soft px-3 py-2"
          : "prose-chat text-sm leading-relaxed text-primary"
      }
    >
      {((m.stepsHistory?.length ?? 0) > 0 || (m.streaming && m.step)) && (
        <ReasoningTrace
          steps={m.stepsHistory?.length ? m.stepsHistory : [{ step: m.step!, tool: m.stepTool, detail: m.stepDetail }]}
          t={t}
          streaming={!!m.streaming}
        />
      )}
      {m.stopped && (
        <div
          role="status"
          data-testid="generation-stopped-notice"
          className="mb-4 inline-flex items-center gap-2 rounded-md border border-line bg-hover px-2.5 py-1.5 text-xs text-secondary"
        >
          <Square className="h-2.5 w-2.5 fill-current" aria-hidden="true" />
          {t("chat.messages.generationStopped")}
        </div>
      )}
      {m.status === "error" && m.error_category && (
        <div
          role="status"
          data-testid="assistant-error-state"
          data-error-code={m.error_category}
          data-retryable={m.error_retryable ? "true" : "false"}
          className="mb-3 text-xs font-medium text-secondary"
        >
          {m.error_category === "authentication_required"
            ? t("chat.errors.actionReauthenticate")
            : m.error_category === "permission_denied"
              ? t("chat.errors.actionPermission")
              : m.error_retryable
                ? t("chat.errors.actionRetry")
                : ["agent_unavailable", "provider_unavailable", "tenant_context_missing"].includes(m.error_category)
                  ? t("chat.errors.actionConfiguration")
                  : t("chat.errors.actionReview")}
        </div>
      )}
      {!contentDuplicatesPendingQuestion && !contentDuplicatesContractReview && (
      <ReactMarkdown
        remarkPlugins={[remarkGfm, remarkCitations(validRanks)]}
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
              const chart = m.chart_data?.[chartId] as SavedChart | undefined;
              if (!chart) return null;
              const title = savedChartTitle(chart, alt, chartId);
              const savedMargin = chart.layout?.margin;
              return (
                <div className="my-5 overflow-hidden rounded-xl border border-line bg-card" data-testid={`chat-chart-${chartId}`}>
                  <div className="border-b border-line px-4 py-3">
                    <p className="eyebrow">Chart</p>
                    <p className="mt-1 text-sm font-semibold text-primary">{title}</p>
                  </div>
                  <div className="p-2 sm:p-4">
                    <Plot
                      data={chart.data as any}
                      layout={{
                        ...chart.layout,
                        autosize: true,
                        paper_bgcolor: "transparent",
                        plot_bgcolor: "transparent",
                        margin: {
                          l: 48,
                          r: 24,
                          t: 36,
                          b: 48,
                          ...(savedMargin && typeof savedMargin === "object" ? savedMargin : {}),
                        },
                      }}
                      useResizeHandler
                      style={{ width: "100%", height: "400px" }}
                      config={{ displaylogo: false, responsive: true }}
                    />
                  </div>
                </div>
              );
            }
            return <img src={src} alt={alt} />;
          },
        }}
      >
        {trimmedContent}
      </ReactMarkdown>
      )}
      {dedupedSources.length > 0 && (
        <div className="mt-4 border-t border-line pt-3">
          <div className="flex items-center gap-3">
            <p className="eyebrow shrink-0">
              {t("chat.messages.showSources", { count: dedupedSources.length })}
            </p>
            <button
              onClick={() => setSourcesExpanded((v) => !v)}
              className="flex items-center gap-1 text-[11px] font-medium text-secondary transition hover:text-primary"
            >
              {t(sourcesExpanded ? "chat.messages.hideSources" : "chat.messages.showSources", { count: dedupedSources.length })}
              {sourcesExpanded ? <ChevronDown className="h-3 w-3" /> : <ChevronRight className="h-3 w-3" />}
            </button>
          </div>
          {sourcesExpanded && (
            <div ref={sourceListRef} className="mt-2 grid grid-cols-1 gap-2 sm:grid-cols-3">
              {dedupedSources.map((s) => {
                const isHighlighted = highlightedRank === s.rank;
                const inner = (
                  <>
                    <span className="text-[10px] tracking-[0.1em] text-brand">[{s.rank}]</span>
                    <span className="line-clamp-2 text-xs font-medium leading-tight text-primary">{s.title}</span>
                  </>
                );
                const className = `flex flex-col gap-1 border px-3 py-2 transition ${
                  isHighlighted ? "border-brand bg-brand-soft" : "border-line bg-soft hover:border-brand/50"
                }`;
                const href = s.download_url ?? s.url;
                const onClick = s.download_url
                  ? (e: React.MouseEvent) => {
                      e.preventDefault();
                      void openSourceDocument(s.download_url!);
                    }
                  : undefined;
                return href ? (
                  <a
                    key={s.id}
                    ref={(el) => {
                      if (el) sourceItemRefs.current.set(s.rank, el);
                      else sourceItemRefs.current.delete(s.rank);
                    }}
                    href={href}
                    onClick={onClick}
                    target="_blank"
                    rel="noopener noreferrer"
                    title={s.url ?? href}
                    className={className}
                  >
                    {inner}
                  </a>
                ) : (
                  <div
                    key={s.id}
                    ref={(el) => {
                      if (el) sourceItemRefs.current.set(s.rank, el);
                      else sourceItemRefs.current.delete(s.rank);
                    }}
                    className={className}
                  >
                    {inner}
                  </div>
                );
              })}
            </div>
          )}
        </div>
      )}
      {isAdmin && m.workflow_runs?.map((run) => {
        const expanded = workflowRunsExpanded[run.workflow_slug] ?? false;
        return (
          <div key={run.workflow_slug} className="mt-3">
            <button
              onClick={() => setWorkflowRunsExpanded((prev) => ({ ...prev, [run.workflow_slug]: !expanded }))}
              className="flex items-center gap-1.5 border border-line bg-soft px-2.5 py-1.5 text-[11px] font-medium text-secondary transition hover:text-primary"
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
      {m.pending_question && (
        <div className="mt-3">
          <AskUserCard
            question={m.pending_question.question}
            answerType={m.pending_question.answer_type}
            options={m.pending_question.options}
            answer={m.pending_question.answer}
            disabled={false}
            onSubmit={(answer) => onAnswerPendingQuestion?.(m.serverId || m.id, answer)}
          />
        </div>
      )}
      {m.contract_review && (
        <div className="mt-3">
          <ContractReviewReport review={m.contract_review} />
        </div>
      )}
      {renderAction && !m.streaming && (
        <div className="mt-3">{renderAction(m)}</div>
      )}
      {!m.streaming && conversationId && (
        <div className="mt-2 flex items-center gap-2">
          <button
            onClick={() => void copyMessage()}
            className={`p-1.5 transition ${messageCopied ? "text-success" : "text-tertiary opacity-40 hover:bg-hover hover:text-secondary hover:opacity-100"}`}
            title={t(messageCopied ? "chat.messages.copiedMessage" : "chat.messages.copyMessage")}
            aria-label={t(messageCopied ? "chat.messages.copiedMessage" : "chat.messages.copyMessage")}
          >
            {messageCopied ? <Check className="h-4 w-4" /> : <Copy className="h-4 w-4" />}
          </button>
          <button
            onClick={() => {
              setModalInitialUp(true);
              setShowModal(true);
            }}
            className={`p-1.5 transition ${
              hasFeedback && feedbackUp
                ? "bg-success-soft text-success"
                : "text-tertiary opacity-40 hover:bg-hover hover:text-secondary hover:opacity-100"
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
            className={`p-1.5 transition ${
              hasFeedback && !feedbackUp
                ? "bg-danger-soft text-danger"
                : "text-tertiary opacity-40 hover:bg-hover hover:text-secondary hover:opacity-100"
            }`}
            title={t("chat.messages.thumbsDown")}
          >
            <ThumbsDown className="h-4 w-4" />
          </button>
          {isLastAssistant && onRegenerate && (
            <button
              onClick={onRegenerate}
              className="p-1.5 text-tertiary opacity-40 transition hover:bg-hover hover:text-secondary hover:opacity-100"
              title={t("chat.messages.regenerateResponse")}
            >
              <RotateCcw className="h-4 w-4" />
            </button>
          )}
          {isAdmin && m.has_trace && (
            <button
              onClick={() => navigate(`/admin/traces/${m.serverId || m.id}`)}
              className="flex items-center gap-1 p-1.5 text-tertiary opacity-40 transition hover:bg-hover hover:text-secondary hover:opacity-100"
              title={t("chat.messages.viewTrace")}
            >
              <ExternalLink className="h-4 w-4" />
            </button>
          )}
          {isDeepResearchReport && (
            <div className="relative">
              <button
                onClick={() => setDownloadMenuOpen((v) => !v)}
                className="p-1.5 text-tertiary opacity-40 transition hover:bg-hover hover:text-secondary hover:opacity-100"
                title={t("chat.messages.downloadReport")}
              >
                <Download className="h-4 w-4" />
              </button>
              {downloadMenuOpen && (
                <div className="absolute bottom-full left-0 z-10 mb-1 min-w-[160px] border border-line bg-canvas shadow-lg">
                  <button
                    onClick={() => handleDownload("html")}
                    className="block w-full px-3 py-2 text-left text-xs text-secondary transition hover:bg-hover hover:text-primary"
                  >
                    {t("chat.messages.downloadAsHtml")}
                  </button>
                  <button
                    onClick={() => handleDownload("docx")}
                    className="block w-full px-3 py-2 text-left text-xs text-secondary transition hover:bg-hover hover:text-primary"
                  >
                    {t("chat.messages.downloadAsWord")}
                  </button>
                </div>
              )}
            </div>
          )}
          {downloadError && <span className="text-[11px] text-danger">{downloadError}</span>}
        </div>
      )}
      {canViewCost && conversationId && !m.streaming && !m.draft && m.status !== "blocked" && (
        <MessageCostBreakdown conversationId={conversationId} messageId={m.serverId || m.id} />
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
  onAnswerPendingQuestion,
  canRegenerate,
  canEdit,
  isAdmin,
  sharedByMe,
  sharedByName,
  sharedBaseMessageCount,
}: MessageListProps) {
  const { t } = useTranslation();
  const bottomRef = useRef<HTMLDivElement>(null);
  const lastMessageRef = useRef<HTMLDivElement>(null);
  const wasStreamingRef = useRef(false);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editContent, setEditContent] = useState("");
  const editTextareaRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    const last = messages[messages.length - 1];
    const isStreaming = last?.streaming ?? false;
    if (isStreaming) {
      // Follow along while steps/content are still coming in.
      bottomRef.current?.scrollIntoView({ behavior: "smooth" });
    } else if (wasStreamingRef.current) {
      // The final answer lands as one single block, not token-by-token --
      // jumping to the very bottom would skip straight past all of it, so
      // show the top of the just-finished message instead of its end.
      lastMessageRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
    }
    wasStreamingRef.current = isStreaming;
  }, [messages]);

  if (messages.length === 0) {
    return (
      <div className="flex-1 overflow-y-auto">
        <div className="mx-auto max-w-[940px] px-5 py-8 sm:px-8">{emptyState}</div>
      </div>
    );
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
      <div className="mx-auto max-w-[940px] space-y-7 px-5 py-8 sm:px-8">
        {sharedByMe && (
          <div className="flex items-center gap-2 rounded-xl border border-brand/20 bg-brand-soft px-3 py-2 text-xs text-secondary">
            <Share2 className="h-3.5 w-3.5 shrink-0 text-brand" />
            <span>
              {t("chat.messages.sharedBy", { name: sharedByName ?? t("chat.messages.sharedByFallback") })}
            </span>
          </div>
        )}
        {messages.map((m, idx) => {
          const prevAgent = prevAssistantAgents[idx];
          const isHandoff = m.role === "assistant" && !!m.agent_id && prevAgent !== null && prevAgent !== m.agent_id;
          const isForkPoint =
            sharedByMe &&
            sharedBaseMessageCount != null &&
            sharedBaseMessageCount > 0 &&
            idx === sharedBaseMessageCount &&
            idx < messages.length;
          return (
            <div key={m.id} ref={idx === messages.length - 1 ? lastMessageRef : undefined} className="group animate-fade-in-up">
              {isForkPoint && (
                <div className="mb-4 flex w-full items-center gap-3">
                  <div className="h-px flex-1 bg-line" />
                  <span className="eyebrow flex shrink-0 items-center gap-1.5 text-tertiary">
                    {t("chat.messages.forkPoint")}
                  </span>
                  <div className="h-px flex-1 bg-line" />
                </div>
              )}
              {isHandoff && (
                <div className="mb-4 flex w-full items-center gap-3">
                  <div className="h-px flex-1 bg-line" />
                  <span className="eyebrow flex shrink-0 items-center gap-1.5">
                    <ArrowRight className="h-3 w-3 text-brand" />
                    {t("chat.messages.handedOffTo", { agent: agentName(agents, m.agent_id) })}
                  </span>
                  <div className="h-px flex-1 bg-line" />
                </div>
              )}
              {m.role === "user" ? (
                <div className="flex flex-col items-end gap-1.5">
                  <div className="flex items-center gap-2">
                    {!m.streaming && canEdit && onEditMessage && editingId !== m.id && (
                      <button
                        onClick={() => startEdit(m)}
                        className="p-0.5 text-tertiary opacity-0 transition group-hover:opacity-100 hover:bg-hover hover:text-secondary"
                        title={t("chat.messages.editMessage")}
                      >
                        <Pencil className="h-3.5 w-3.5" />
                      </button>
                    )}
                    <span className="eyebrow">{t("chat.messages.you")}</span>
                  </div>
                  {editingId === m.id ? (
                    <div className="w-full max-w-full border border-brand/50 bg-card">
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
                      <div className="flex items-center justify-between gap-2 border-t border-line px-3 py-2">
                        <span className="text-[11px] text-tertiary">{t("chat.messages.enterToSendEscToCancel")}</span>
                        <div className="flex items-center gap-1">
                          <button
                            onClick={cancelEdit}
                            className="flex h-7 w-7 items-center justify-center text-tertiary transition hover:bg-hover hover:text-secondary"
                            title={t("chat.messages.cancel")}
                          >
                            <X className="h-3.5 w-3.5" />
                          </button>
                          <button
                            onClick={() => submitEdit(m)}
                            disabled={!editContent.trim()}
                            className="flex h-7 w-7 items-center justify-center bg-brand text-white transition hover:bg-brand-hover disabled:opacity-40"
                            title={t("chat.messages.sendEditedMessage")}
                          >
                            <SendHorizonal className="h-3.5 w-3.5" />
                          </button>
                        </div>
                      </div>
                    </div>
                  ) : (
                    <div className="max-w-[80%] rounded-xl bg-ink px-4 py-2.5 text-right text-white shadow-sm">
                      {m.attachments && m.attachments.length > 0 && (
                        <div className="mb-2 flex flex-wrap justify-end gap-2">
                          {m.attachments.map((att, i) => (
                            <span
                              key={i}
                              className="inline-flex items-center gap-1.5 rounded-md border border-white/20 bg-white/10 px-2 py-1 text-xs text-white/80"
                            >
                              <Paperclip className="h-3 w-3 text-tertiary" />
                              {att.filename}
                              {att.extractionStatus === "extracting" && (
                                <span className="text-white/60">(processing…)</span>
                              )}
                              {att.extractionStatus === "failed" && (
                                <span className="text-red-300">(extraction failed)</span>
                              )}
                            </span>
                          ))}
                        </div>
                      )}
                      <p className="whitespace-pre-wrap text-sm leading-relaxed text-white">
                        {m.content}
                      </p>
                    </div>
                  )}
                </div>
              ) : (
                <div className="flex flex-col gap-2.5">
                  <div className="flex items-center gap-2.5">
                    <span className="text-xs font-semibold uppercase tracking-wide text-secondary">
                      {agentName(agents, m.agent_id)}
                    </span>
                    {m.agent_id && <span className="text-[11px] text-tertiary">@{m.agent_id}</span>}
                    {m.draft && (
                      <Tag variant="warning" className="uppercase tracking-wide">
                        {t("chat.messages.draft")}
                      </Tag>
                    )}
                    <span className="h-px flex-1 bg-line" />
                  </div>
                  <AssistantMessage
                    m={m}
                    agents={agents}
                    renderAction={renderAction}
                    conversationId={conversationId}
                    canViewCost={!!conversationId && (!sharedByName || sharedByMe)}
                    hasFeedback={!!feedbackMap?.[m.serverId || m.id]}
                    feedbackUp={feedbackMap?.[m.serverId || m.id]?.thumbs_up}
                    onFeedbackSubmitted={onFeedbackSubmitted}
                    onRegenerate={onRegenerate}
                    onAnswerPendingQuestion={onAnswerPendingQuestion}
                    isLastAssistant={idx === lastAssistantIdx && canRegenerate}
                    isAdmin={isAdmin}
                  />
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

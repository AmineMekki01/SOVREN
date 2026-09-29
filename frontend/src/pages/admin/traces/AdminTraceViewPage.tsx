import { Fragment, useEffect, useState } from "react";
import { useParams, useNavigate } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { ArrowLeft, Bot, CheckCircle2, ChevronDown, ChevronUp, Clock, Loader2, Activity, Flag, MoonStar } from "lucide-react";

import { api, ApiError, type AgentSetting, type TraceDetail, type TraceObservation } from "@/lib/api";
import AdminPageHeader from "@/pages/admin/shared/AdminPageHeader";

const MASK_PLACEHOLDER = "[redacted: tenant tracing_mode=masked]";

function isRedacted(value: unknown): boolean {
  return value === MASK_PLACEHOLDER;
}

/** A LangChain-style chat transcript: list of {role|type, content, ...}. */
function isMessageList(value: unknown): value is Array<Record<string, unknown>> {
  return (
    Array.isArray(value) &&
    value.length > 0 &&
    value.every((v) => {
      if (v === null || typeof v !== "object") return false;
      const rec = v as Record<string, unknown>;
      return "content" in rec && ("role" in rec || "type" in rec);
    })
  );
}

/** A plain object whose values are all primitives (or short primitive arrays) -
 * e.g. tool call args - worth a label:value list instead of a JSON dump. */
function isFlatObject(value: unknown): value is Record<string, unknown> {
  if (value === null || typeof value !== "object" || Array.isArray(value)) return false;
  const isPrimitive = (v: unknown) => v === null || v === undefined || typeof v === "string" || typeof v === "number" || typeof v === "boolean";
  return Object.values(value as Record<string, unknown>).every(
    (v) => isPrimitive(v) || (Array.isArray(v) && v.every(isPrimitive))
  );
}

function ContentBlock({ label, value }: { label: string; value: unknown }) {
  const { t } = useTranslation("admin");
  const [view, setView] = useState<"pretty" | "raw">("pretty");
  if (value === null || value === undefined) return null;

  if (isRedacted(value)) {
    return (
      <div>
        <div className="mb-1 text-[10px] font-semibold uppercase tracking-wide text-tertiary">{label}</div>
        <span className="inline-block rounded px-1.5 py-0.5 text-[10px] font-medium uppercase tracking-wide text-warning bg-warning-soft">
          {t("traceView.redacted")}
        </span>
      </div>
    );
  }

  const messageList = isMessageList(value) ? value : null;
  const flatObject = !messageList && isFlatObject(value) ? (value as Record<string, unknown>) : null;
  const hasPrettyView = messageList !== null || flatObject !== null;

  return (
    <div>
      <div className="mb-1 flex items-center justify-between gap-2">
        <div className="text-[10px] font-semibold uppercase tracking-wide text-tertiary">{label}</div>
        {hasPrettyView && (
          <div className="flex items-center gap-1.5 text-[10px]">
            <button
              onClick={() => setView("pretty")}
              className={view === "pretty" ? "font-medium text-brand" : "text-tertiary hover:text-secondary"}
            >
              {t("traceView.prettyView")}
            </button>
            <span className="text-tertiary">·</span>
            <button
              onClick={() => setView("raw")}
              className={view === "raw" ? "font-medium text-brand" : "text-tertiary hover:text-secondary"}
            >
              {t("traceView.rawView")}
            </button>
          </div>
        )}
      </div>
      {hasPrettyView && view === "pretty" ? (
        messageList ? (
          <div className="space-y-1.5">
            {messageList.map((m, i) => (
              <div key={i} className="rounded-lg border border-line/60 bg-canvas px-2.5 py-1.5">
                <div className="mb-0.5 text-[10px] font-semibold uppercase tracking-wide text-brand">
                  {String(m.role ?? m.type ?? "")}
                </div>
                <div className="whitespace-pre-wrap text-[11px] text-secondary">
                  {typeof m.content === "string" ? m.content : JSON.stringify(m.content)}
                </div>
              </div>
            ))}
          </div>
        ) : (
          <div className="space-y-1 rounded-lg border border-line/60 bg-canvas px-2.5 py-2 text-[11px]">
            {Object.entries(flatObject as Record<string, unknown>).map(([k, v]) => (
              typeof v === "string" && v.includes("\n") ? (
                <div key={k}>
                  <div className="font-medium text-tertiary">{k}:</div>
                  <pre className="mt-1 max-h-80 overflow-y-auto whitespace-pre-wrap break-words rounded-md border border-line/40 bg-card p-2 font-mono text-secondary">
                    {v}
                  </pre>
                </div>
              ) : (
                <div key={k} className="flex gap-1.5">
                  <span className="shrink-0 font-medium text-tertiary">{k}:</span>
                  <span className="break-all text-secondary">{Array.isArray(v) ? v.join(", ") : String(v)}</span>
                </div>
              )
            ))}
          </div>
        )
      ) : (
        <pre className="whitespace-pre-wrap rounded-lg border border-line/60 bg-canvas px-2.5 py-2 text-[11px] text-secondary font-mono overflow-x-auto">
          {typeof value === "string" ? value : JSON.stringify(value, null, 2)}
        </pre>
      )}
    </div>
  );
}

interface ObservationTreeNode {
  obs: TraceObservation;
  children: ObservationTreeNode[];
}

function buildObservationTree(observations: TraceObservation[]): ObservationTreeNode[] {
  const byId = new Map<string, ObservationTreeNode>();
  observations.forEach((obs) => byId.set(obs.id, { obs, children: [] }));

  const roots: ObservationTreeNode[] = [];
  byId.forEach((node) => {
    const parentId = node.obs.parent_observation_id;
    const parent = parentId ? byId.get(parentId) : undefined;
    (parent ? parent.children : roots).push(node);
  });

  const sortRec = (nodes: ObservationTreeNode[]) => {
    nodes.sort((a, b) => a.obs.start_time.localeCompare(b.obs.start_time));
    nodes.forEach((n) => sortRec(n.children));
  };
  sortRec(roots);
  return roots;
}

const MEMORY_POST_PATTERN = /^memory_post_/;

function findNodeByName(nodes: ObservationTreeNode[], pattern: RegExp): ObservationTreeNode | null {
  for (const n of nodes) {
    if (pattern.test(n.obs.name || "")) return n;
    const found = findNodeByName(n.children, pattern);
    if (found) return found;
  }
  return null;
}

/** Recursively pull every node (with its whole subtree) whose start_time is
 * at or after `cutoff` out of wherever it sits in the tree - whether it's a
 * root or nested several levels deep - collecting them into a flat list. */
function extractFromCutoff(
  nodes: ObservationTreeNode[],
  cutoff: string
): { kept: ObservationTreeNode[]; extracted: ObservationTreeNode[] } {
  const kept: ObservationTreeNode[] = [];
  const extracted: ObservationTreeNode[] = [];
  for (const node of nodes) {
    if (node.obs.start_time >= cutoff) {
      extracted.push(node);
      continue;
    }
    const nested = extractFromCutoff(node.children, cutoff);
    kept.push({ ...node, children: nested.kept });
    extracted.push(...nested.extracted);
  }
  return { kept, extracted };
}

/** memory_post_{slug} runs as a detached background task fired after the
 * graph has already produced its response. It (and its own LLM call, which
 * lands as a separate root observation rather than a child, since it uses
 * its own callback handler) can be nested anywhere in the tree depending on
 * how deep the graph invocation's own chain nesting goes - everything from
 * its start_time onward belongs to the "after the reply" phase rather than
 * the main flow, wherever in the tree it happens to sit. */
function splitFlow(roots: ObservationTreeNode[]): {
  main: ObservationTreeNode[];
  background: ObservationTreeNode[];
} {
  const postNode = findNodeByName(roots, MEMORY_POST_PATTERN);
  if (!postNode) return { main: roots, background: [] };
  const { kept, extracted } = extractFromCutoff(roots, postNode.obs.start_time);
  extracted.sort((a, b) => a.obs.start_time.localeCompare(b.obs.start_time));
  return { main: kept, background: extracted };
}

function FlowMarker({ icon: Icon, label }: { icon: typeof Flag; label: string }) {
  return (
    <div className="flex items-center gap-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-tertiary">
      <Icon className="h-3 w-3" />
      {label}
    </div>
  );
}

/** LangGraph stamps each node span with a graph:step:N tag; used to draw
 * a divider whenever a sibling list moves on to the next iteration. */
function graphStep(obs: TraceObservation): number | null {
  const tags = obs.metadata?.tags;
  if (!Array.isArray(tags)) return null;
  for (const tag of tags) {
    const m = /^graph:step:(\d+)$/.exec(String(tag));
    if (m) return Number(m[1]);
  }
  return null;
}

function ObservationNode({ node }: { node: ObservationTreeNode }) {
  const { t } = useTranslation("admin");
  const [expanded, setExpanded] = useState(false);
  const obs = node.obs;
  const meta = obs.metadata ?? {};
  const detail = typeof meta.detail === "string" ? meta.detail : null;
  const status = typeof meta.status === "string" ? meta.status : null;
  const durationMs = typeof meta.duration_ms === "number" ? meta.duration_ms : null;
  const tokenTotal = (obs.prompt_tokens ?? 0) + (obs.completion_tokens ?? 0) + (obs.total_tokens ?? 0);

  return (
    <div>
      <div className="bg-card border border-line/60 rounded-xl px-3 py-2">
        <div className="flex items-center justify-between gap-2 cursor-pointer" onClick={() => setExpanded((e) => !e)}>
          <div className="min-w-0 flex-1">
            <div className="flex items-center gap-2">
              <span className="text-xs font-semibold text-brand truncate">{obs.name || obs.type}</span>
              {obs.model && (
                <span className="text-[10px] text-tertiary font-mono truncate">{obs.model}</span>
              )}
              {detail && (
                <span className="truncate text-[10px] italic text-tertiary">“{detail}”</span>
              )}
              {node.children
                .map((c) => c.obs.metadata?.tool)
                .filter((n): n is string => typeof n === "string")
                .map((n) => (
                  <span key={n} className="rounded-md border border-line/60 bg-canvas px-1.5 py-0.5 text-[10px] font-mono text-secondary">
                    {n}
                  </span>
                ))}
            </div>
            <div className="mt-0.5 flex flex-wrap items-center gap-x-3 gap-y-0.5 text-[10px] text-tertiary">
              {tokenTotal > 0 && (
                <span>{t("traceView.tokens")}: {obs.prompt_tokens ?? 0}/{obs.completion_tokens ?? 0}/{obs.total_tokens}</span>
              )}
              {obs.latency != null ? (
                <span>{obs.latency.toFixed(2)}s</span>
              ) : durationMs != null ? (
                <span>{(durationMs / 1000).toFixed(2)}s</span>
              ) : null}
              {status && (
                <span className={status === "ok" ? "text-success" : status === "error" ? "text-danger" : "text-warning"}>
                  {status}
                </span>
              )}
              {(() => {
                const credits = obs.cost_credits ??
                  (typeof meta.billed_credits === "number" ? meta.billed_credits as number : null);
                return credits != null && <span>{credits} {t("traceView.credits")}</span>;
              })()}
            </div>
          </div>
          {expanded ? (
            <ChevronUp className="h-3.5 w-3.5 text-tertiary shrink-0" />
          ) : (
            <ChevronDown className="h-3.5 w-3.5 text-tertiary shrink-0" />
          )}
        </div>
        {expanded && (
          <div className="mt-2 space-y-2 border-t border-line/60 pt-2">
            <ContentBlock label={t("traceView.input")} value={obs.input} />
            <ContentBlock label={t("traceView.output")} value={obs.output} />
            <ContentBlock label={t("traceView.metadata")} value={obs.metadata} />
          </div>
        )}
      </div>
      {node.children.length > 0 && (
        <div className="mt-2 ml-4 space-y-2 border-l border-line/40 pl-3">
          {node.children.map((child, i) => {
            const step = graphStep(child.obs);
            const prev = i > 0 ? graphStep(node.children[i - 1].obs) : null;
            return (
              <Fragment key={child.obs.id}>
                {step !== null && step !== prev && (
                  <div className="pt-1 text-[10px] font-semibold uppercase tracking-wide text-tertiary">
                    {t("traceView.stepN", { n: step })}
                  </div>
                )}
                <ObservationNode node={child} />
              </Fragment>
            );
          })}
        </div>
      )}
    </div>
  );
}

function AgentCard({ agent }: { agent: AgentSetting }) {
  const { t } = useTranslation("admin");
  return (
    <div className="rounded-2xl border border-line/60 bg-card p-4 shadow-sm">
      <div className="flex items-center gap-3">
        <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-brand/10 border border-brand/20">
          <Bot className="h-5 w-5 text-brand" />
        </div>
        <div className="min-w-0">
          <p className="text-sm font-medium text-primary truncate">{agent.name || agent.slug}</p>
          <p className="text-[11px] text-tertiary font-mono truncate">@{agent.slug}</p>
        </div>
      </div>
      <div className="mt-3 space-y-2 text-xs">
        {agent.llm_model && (
          <div>
            <span className="text-tertiary">{t("traceView.modelLabel")}: </span>
            <span className="font-mono text-secondary">{agent.llm_model}</span>
          </div>
        )}
        {agent.description && (
          <div>
            <div className="mb-1 text-[10px] font-semibold uppercase tracking-wide text-tertiary">
              {t("traceView.descriptionLabel")}
            </div>
            <p className="text-secondary">{agent.description}</p>
          </div>
        )}
        {agent.tools && agent.tools.length > 0 && (
          <div>
            <div className="mb-1 text-[10px] font-semibold uppercase tracking-wide text-tertiary">
              {t("traceView.toolsLabel")}
            </div>
            <div className="flex flex-wrap gap-1.5">
              {agent.tools.map((tool) => (
                <span key={tool} className="rounded-md border border-line/60 bg-canvas px-1.5 py-0.5 text-[10px] font-mono text-secondary">
                  {tool}
                </span>
              ))}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

export default function AdminTraceView() {
  const { t } = useTranslation("admin");
  const { messageId, agentSlug, runId, resultId } = useParams<{
    messageId?: string; agentSlug?: string; runId?: string; resultId?: string;
  }>();
  const isEvalTrace = !!(agentSlug && runId && resultId);
  const navigate = useNavigate();
  const [trace, setTrace] = useState<TraceDetail | null>(null);
  const [agent, setAgent] = useState<AgentSetting | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!messageId && !isEvalTrace) return;
    let cancelled = false;
    setLoading(true);
    setError("");
    setTrace(null);
    setAgent(null);

    const fetchTrace = isEvalTrace
      ? api.getEvalResultTrace(agentSlug!, runId!, resultId!)
      : api.getMessageTrace(messageId!);

    fetchTrace
      .then(async (detail) => {
        if (cancelled) return;
        setTrace(detail);
        if (detail.agent_id) {
          try {
            const agentSetting = await api.getAgentSetting(detail.agent_id);
            if (!cancelled) setAgent(agentSetting);
          } catch {
          }
        }
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        setError(err instanceof ApiError ? err.message : t("traceView.loadFailed"));
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [messageId, agentSlug, runId, resultId, isEvalTrace, t]);

  return (
    <div className="mx-auto max-w-3xl">
      <AdminPageHeader
        title={t("traceView.title")}
        icon={Activity}
        iconColor="text-brand"
        iconBg="bg-brand/10"
      >
        {trace?.conversation_id && (
          <button
            onClick={() => navigate(`/${trace.conversation_id}`)}
            className="flex items-center gap-2 rounded-xl border border-line/60 bg-card px-3 py-2 text-sm text-secondary transition hover:bg-hover hover:text-primary"
          >
            <ArrowLeft className="h-4 w-4" />
            {t("traceView.backToConversation")}
          </button>
        )}
        {isEvalTrace && agentSlug && (
          <button
            onClick={() => navigate(`/admin/agents/${agentSlug}/evaluation`)}
            className="flex items-center gap-2 rounded-xl border border-line/60 bg-card px-3 py-2 text-sm text-secondary transition hover:bg-hover hover:text-primary"
          >
            <ArrowLeft className="h-4 w-4" />
            {t("traceView.backToEvalRun")}
          </button>
        )}
      </AdminPageHeader>

      {loading ? (
        <div className="flex items-center justify-center gap-2 py-16 text-secondary">
          <Loader2 className="h-4 w-4 animate-spin" />
          {t("traceView.loading")}
        </div>
      ) : error ? (
        <div className="rounded-lg border border-danger/30 bg-danger-soft px-4 py-3 text-sm text-danger">
          {error}
        </div>
      ) : trace ? (
        <div className="space-y-4">
          {trace.conversation_id && (
            <div className="text-xs text-tertiary">
              {t("traceView.conversationLabel")}: <span className="font-mono text-secondary">{trace.conversation_id}</span>
            </div>
          )}

          {agent ? (
            <AgentCard agent={agent} />
          ) : trace.agent_id ? null : (
            <div className="rounded-2xl border border-dashed border-line/60 px-4 py-3 text-xs text-tertiary">
              {t("traceView.noAgentInfo")}
            </div>
          )}

          <div className="rounded-2xl border border-line/60 bg-card p-4 shadow-sm">
            <div className="flex flex-wrap items-center gap-4 text-xs text-secondary">
              <span className="flex items-center gap-1.5">
                <Clock className="h-3.5 w-3.5 text-tertiary" />
                {new Date(trace.timestamp).toLocaleString()}
              </span>
              {trace.latency != null && (
                <span>{t("traceView.latency")}: {trace.latency.toFixed(2)}s</span>
              )}
              {trace.total_credits != null && (
                <span>{t("traceView.cost")}: {trace.total_credits} {t("traceView.credits")}</span>
              )}
            </div>
          </div>

          <div>
            <div className="mb-1.5 text-xs font-medium text-secondary">
              {t("traceView.steps")} ({trace.observations.length})
            </div>
            {(() => {
              const { main, background } = splitFlow(buildObservationTree(trace.observations));
              return (
                <>
                  <div className="ml-1.5 space-y-2 border-l-2 border-line/40 pl-4">
                    <FlowMarker icon={Flag} label={t("traceView.start")} />
                    {main.map((node) => (
                      <ObservationNode key={node.obs.id} node={node} />
                    ))}
                    <FlowMarker icon={CheckCircle2} label={t("traceView.responseSent")} />
                  </div>
                  {background.length > 0 && (
                    <div className="mt-4 rounded-2xl border border-dashed border-warning/40 bg-warning-soft/40 p-3">
                      <div className="mb-1 flex items-center gap-1.5 text-xs font-medium text-warning">
                        <MoonStar className="h-3.5 w-3.5" />
                        {t("traceView.backgroundSection")}
                      </div>
                      <p className="mb-2 text-[11px] text-tertiary">{t("traceView.backgroundHint")}</p>
                      <div className="space-y-2">
                        {background.map((node) => (
                          <ObservationNode key={node.obs.id} node={node} />
                        ))}
                      </div>
                    </div>
                  )}
                </>
              );
            })()}
          </div>
        </div>
      ) : null}
    </div>
  );
}

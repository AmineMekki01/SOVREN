import { useEffect, useState } from "react";
import { useParams, useNavigate } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { ArrowLeft, Bot, ChevronDown, ChevronUp, Clock, Coins, Loader2, Activity } from "lucide-react";

import { api, ApiError, type AgentSetting, type TraceDetail, type TraceObservation } from "@/lib/api";
import AdminPageHeader from "@/components/admin/AdminPageHeader";

const MASK_PLACEHOLDER = "[redacted: tenant tracing_mode=masked]";

function isRedacted(value: unknown): boolean {
  return value === MASK_PLACEHOLDER;
}

function ContentBlock({ label, value }: { label: string; value: unknown }) {
  const { t } = useTranslation("admin");
  if (value === null || value === undefined) return null;
  return (
    <div>
      <div className="mb-1 text-[10px] font-semibold uppercase tracking-wide text-tertiary">{label}</div>
      {isRedacted(value) ? (
        <span className="inline-block rounded px-1.5 py-0.5 text-[10px] font-medium uppercase tracking-wide text-warning bg-warning-soft">
          {t("traceView.redacted")}
        </span>
      ) : (
        <pre className="whitespace-pre-wrap rounded-lg border border-line/60 bg-canvas px-2.5 py-2 text-[11px] text-secondary font-mono overflow-x-auto">
          {typeof value === "string" ? value : JSON.stringify(value, null, 2)}
        </pre>
      )}
    </div>
  );
}

function ObservationRow({ obs }: { obs: TraceObservation }) {
  const { t } = useTranslation("admin");
  const [expanded, setExpanded] = useState(false);

  return (
    <div className="bg-card border border-line/60 rounded-xl px-3 py-2">
      <div className="flex items-center justify-between gap-2 cursor-pointer" onClick={() => setExpanded((e) => !e)}>
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2">
            <span className="text-xs font-semibold text-brand truncate">{obs.name || obs.type}</span>
            {obs.model && (
              <span className="text-[10px] text-tertiary font-mono truncate">{obs.model}</span>
            )}
          </div>
          <div className="mt-0.5 flex flex-wrap items-center gap-x-3 gap-y-0.5 text-[10px] text-tertiary">
            {obs.total_tokens != null && (
              <span>{t("traceView.tokens")}: {obs.prompt_tokens ?? 0}/{obs.completion_tokens ?? 0}/{obs.total_tokens}</span>
            )}
            {obs.latency != null && <span>{obs.latency.toFixed(2)}s</span>}
            {obs.cost != null && <span>${obs.cost.toFixed(4)}</span>}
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
  const { messageId } = useParams<{ messageId: string }>();
  const navigate = useNavigate();
  const [trace, setTrace] = useState<TraceDetail | null>(null);
  const [agent, setAgent] = useState<AgentSetting | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!messageId) return;
    let cancelled = false;
    setLoading(true);
    setError("");
    setTrace(null);
    setAgent(null);

    api
      .getMessageTrace(messageId)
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
  }, [messageId, t]);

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
              {trace.total_cost != null && (
                <span className="flex items-center gap-1.5">
                  <Coins className="h-3.5 w-3.5 text-tertiary" />
                  {t("traceView.cost")}: ${trace.total_cost.toFixed(4)}
                </span>
              )}
            </div>
          </div>

          <div>
            <div className="mb-1.5 text-xs font-medium text-secondary">
              {t("traceView.steps")} ({trace.observations.length})
            </div>
            <div className="space-y-2">
              {trace.observations.map((obs) => (
                <ObservationRow key={obs.id} obs={obs} />
              ))}
            </div>
          </div>
        </div>
      ) : null}
    </div>
  );
}

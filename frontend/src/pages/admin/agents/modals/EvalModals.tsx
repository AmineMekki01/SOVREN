import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { useTranslation } from "react-i18next";
import type { TFunction } from "i18next";
import { X, Rocket, Activity, CheckCircle2, XCircle, AlertTriangle, ChevronDown } from "lucide-react";
import type { AgentEvalAssertions, AgentEvalTestSetDetail, AgentEvalRun, AgentEvalRunDetail, AgentEvalResult } from "@/lib/api";
import Modal from "@/components/ui/Modal";
import { formatElapsedDuration } from "../agentUtils";

interface LaunchRunModalProps {
  launchRunForm: {
    name: string;
    thresholds: Record<string, number>;
    selectedTestSetIds: Set<string>;
  };
  setLaunchRunForm: (fn: (p: any) => any) => void;
  evalTestSets: AgentEvalTestSetDetail[];
  onClose: () => void;
  onLaunch: () => void;
}

export function LaunchRunModal({ launchRunForm, setLaunchRunForm, evalTestSets, onClose, onLaunch }: LaunchRunModalProps) {
  const { t } = useTranslation("adminAgents");
  return (
    <Modal open onClose={onClose} ariaLabel={t("evalModals.launchRunTitle")} className="max-w-lg">
      <div className="p-6 space-y-4">
        <div className="flex items-center justify-between pb-3 border-b border-line">
          <h2 className="font-semibold text-lg">{t("evalModals.launchRunTitle")}</h2>
          <button onClick={onClose} className="text-tertiary hover:text-secondary transition" aria-label="Close"><X className="h-5 w-5" /></button>
        </div>
        <div className="space-y-3">
          <label className="block">
            <span className="text-xs font-medium text-secondary">{t("evalModals.runName")}</span>
            <input
              value={launchRunForm.name}
              onChange={(e) => setLaunchRunForm((p) => ({ ...p, name: e.target.value }))}
              className="w-full bg-card border border-line/60 rounded-xl px-3 py-2 text-sm mt-1 text-primary focus:border-brand/50 outline-none transition"
            />
          </label>
          <div className="space-y-3">
            <span className="text-xs font-medium text-secondary block">{t("evalModals.perMetricThresholds")}</span>
            {Object.entries(launchRunForm.thresholds).map(([key, value]) => (
              <label key={key} className="block">
                <span className="text-xs text-secondary capitalize">{key.replace(/_/g, " ")}: {value.toFixed(2)}</span>
                <input
                  type="range"
                  min={0}
                  max={1}
                  step={0.05}
                  value={value}
                  onChange={(e) =>
                    setLaunchRunForm((p: any) => ({
                      ...p,
                      thresholds: { ...p.thresholds, [key]: parseFloat(e.target.value) },
                    }))
                  }
                  className="w-full mt-1 accent-brand"
                />
              </label>
            ))}
          </div>
          <div>
            <span className="text-xs font-medium text-secondary block mb-2">{t("evalModals.testSetsToRun")}</span>
            <div className="max-h-48 overflow-y-auto space-y-1.5 border border-line rounded-lg p-2 bg-card/70">
              {evalTestSets.map((ts) => (
                <label key={ts.id} className="flex items-center gap-2 cursor-pointer hover:bg-hover/70 rounded px-1.5 py-1 transition">
                  <input
                    type="checkbox"
                    checked={launchRunForm.selectedTestSetIds.has(ts.id)}
                    onChange={(e) => {
                      setLaunchRunForm((p: any) => {
                        const next = new Set(p.selectedTestSetIds);
                        if (e.target.checked) next.add(ts.id);
                        else next.delete(ts.id);
                        return { ...p, selectedTestSetIds: next };
                      });
                    }}
                    className="accent-brand"
                  />
                  <span className="text-xs text-secondary">{ts.name} <span className="text-tertiary">({t("evalModals.testsCount", { count: ts.tests.length })})</span></span>
                </label>
              ))}
            </div>
          </div>
        </div>
        <div className="flex justify-end gap-2 pt-2 border-t border-line">
          <button onClick={onClose} className="px-4 py-2 rounded-lg text-sm bg-card hover:bg-hover border border-line/60 transition">{t("evalModals.cancel")}</button>
          <button
            onClick={onLaunch}
            disabled={!launchRunForm.name.trim() || launchRunForm.selectedTestSetIds.size === 0}
            className="flex items-center gap-1.5 bg-gradient-to-br from-action to-violet-600 hover:from-action-hover hover:to-violet-600 disabled:opacity-50 px-4 py-2 rounded-lg text-sm font-medium text-white transition"
          >
            <Rocket className="h-4 w-4" /> {t("evalModals.launch")}
          </button>
        </div>
      </div>
    </Modal>
  );
}

interface RunDetailModalProps {
  run: AgentEvalRunDetail;
  agentSlug: string;
  onClose: () => void;
  onContextClick: (ctx: string) => void;
}

interface ParsedContext {
  source: string;
  text: string;
}

const RETRIEVED_CONTENT_RE = /<retrieved_content source="([^"]*)">([\s\S]*?)(?:<\/retrieved_content>|$)/g;

function parseContexts(raw: string): ParsedContext[] {
  const parts: ParsedContext[] = [];
  let m: RegExpExecArray | null;
  RETRIEVED_CONTENT_RE.lastIndex = 0;
  while ((m = RETRIEVED_CONTENT_RE.exec(raw))) {
    const text = m[2].trim();
    if (text) parts.push({ source: m[1], text });
  }
  if (!parts.length && raw.trim()) parts.push({ source: "", text: raw.trim() });
  return parts;
}

function verdict(res: AgentEvalResult): "pass" | "fail" | "error" | "pending" {
  if (res.passed === true) return "pass";
  if (res.passed === false) return "fail";
  if (res.status && res.status !== "completed") return "error";
  return "pending";
}

const VERDICT_STYLE = {
  pass: { icon: CheckCircle2, chip: "bg-success-soft text-success", segment: "bg-success" },
  fail: { icon: XCircle, chip: "bg-danger-soft text-danger", segment: "bg-danger" },
  error: { icon: AlertTriangle, chip: "bg-warning-soft text-warning", segment: "bg-warning" },
  pending: { icon: Activity, chip: "bg-canvas text-tertiary", segment: "bg-line" },
} as const;

function resultStatusLabel(t: TFunction, status?: string): string {
  switch (status) {
    case "judge_failed":
      return t("evalModals.statusJudgeFailed");
    case "dependency_failed":
      return t("evalModals.statusDependencyFailed");
    case "generation_failed":
      return t("evalModals.statusGenerationFailed");
    default:
      return status || "";
  }
}

function MetricBar({ name, value, threshold, passed }: { name: string; value: number; threshold: number | null; passed: boolean }) {
  const pct = Math.max(0, Math.min(1, value)) * 100;
  const tickPct = threshold !== null ? Math.max(0, Math.min(1, threshold)) * 100 : null;
  return (
    <div className="grid grid-cols-[140px_1fr_48px] items-center gap-3 text-xs">
      <div className="min-w-0">
        <span className="truncate capitalize text-tertiary">{name.replace(/_/g, " ")}</span>
        {threshold !== null && <span className="ml-1 text-[10px] tabular-nums text-tertiary">≥ {threshold.toFixed(2)}</span>}
      </div>
      <div className="relative h-1.5 rounded-full bg-canvas">
        <div
          className={`h-full rounded-full ${passed ? "bg-success" : "bg-danger"}`}
          style={{ width: `${pct}%` }}
        />
        {tickPct !== null && (
          <div
            className="absolute -top-0.5 -bottom-0.5 w-px bg-secondary"
            style={{ left: `${tickPct}%` }}
            title={`${name} ≥ ${threshold}`}
          />
        )}
      </div>
      <span className={`text-right font-mono tabular-nums ${passed ? "text-success" : "text-danger"}`}>
        {value.toFixed(2)}
      </span>
    </div>
  );
}

interface StatementReason {
  statement: string;
  reason: string;
}

interface ClaimReason {
  statement: string;
  supported: boolean;
  reason: string;
}

function StatementList({ items, tone }: { items: StatementReason[]; tone: "danger" | "warning" | "neutral" }) {
  const { t } = useTranslation("adminAgents");
  const [showAll, setShowAll] = useState(false);
  const toneCls = tone === "danger" ? "border-danger/50" : tone === "warning" ? "border-warning/50" : "border-line";
  const visible = showAll ? items : items.slice(0, 3);
  return (
    <div>
      <ul className="space-y-2">
        {visible.map((item, i) => (
          <li key={i} className={`border-l-2 pl-2.5 text-xs leading-relaxed ${toneCls}`}>
            <p className="font-medium text-secondary">{item.statement}</p>
            {item.reason && <p className="mt-0.5 line-clamp-2 text-tertiary">{item.reason}</p>}
          </li>
        ))}
      </ul>
      {items.length > 3 && (
        <button
          onClick={() => setShowAll((s) => !s)}
          className="mt-2 text-[11px] font-medium text-brand hover:underline"
          aria-expanded={showAll}
        >
          {showAll
            ? t("evalModals.showFewer")
            : t("evalModals.showMoreClaims", { count: items.length - 3 })}
        </button>
      )}
    </div>
  );
}

function MetricDetails({ metric, detail }: { metric: string; detail: unknown }) {
  const { t } = useTranslation("adminAgents");
  const [open, setOpen] = useState(false);
  const d = detail as Record<string, unknown> | null | undefined;
  if (!d || typeof d !== "object") return null;

  const fn = (d.FN ?? []) as StatementReason[];
  const fp = (d.FP ?? []) as StatementReason[];
  const tp = (d.TP ?? []) as StatementReason[];
  const claims = (d.claims ?? []) as ClaimReason[];
  const unsupported = claims.filter((c) => !c.supported);
  const inferred = (d.inferred_questions ?? []) as string[];
  const noncommittal = Boolean(d.noncommittal);

  let summary = "";
  if (metric === "answer_correctness") {
    const bits: string[] = [];
    if (fn.length) bits.push(t("evalModals.missingClaims", { count: fn.length }));
    if (fp.length) bits.push(t("evalModals.unsupportedClaims", { count: fp.length }));
    if (tp.length) bits.push(t("evalModals.coveredClaims", { count: tp.length }));
    summary = bits.join(" · ");
  } else if (metric === "faithfulness") {
    summary = unsupported.length
      ? t("evalModals.unsupportedClaims", { count: unsupported.length })
      : t("evalModals.allClaimsSupported");
  } else if (metric === "answer_relevancy") {
    summary = noncommittal
      ? t("evalModals.evasiveAnswer")
      : t("evalModals.inferredQuestion", { count: inferred.length });
  }
  if (!summary) return null;

  return (
    <div className="-mt-0.5">
      <button
        onClick={() => setOpen((s) => !s)}
        className="flex flex-wrap items-center gap-x-2 gap-y-1 rounded text-left text-[11px] text-tertiary transition hover:text-secondary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand"
        aria-expanded={open}
      >
        <ChevronDown className={`h-3 w-3 transition-transform ${open ? "" : "-rotate-90"}`} />
        <span className="font-medium text-secondary">{t("evalModals.whyThisScore")}</span>
        <span>{summary}</span>
      </button>
      {open && (
        <div className="mt-2 space-y-3 border-l border-line pl-3">
          {metric === "answer_correctness" && (
            <>
              {fn.length > 0 && (
                <div>
                  <span className="mb-1 block text-[10px] font-medium uppercase tracking-wide text-danger">{t("evalModals.missingLabel")}</span>
                  <StatementList items={fn} tone="danger" />
                </div>
              )}
              {fp.length > 0 && (
                <div>
                  <span className="mb-1 block text-[10px] font-medium uppercase tracking-wide text-warning">{t("evalModals.unsupportedLabel")}</span>
                  <StatementList items={fp} tone="warning" />
                </div>
              )}
              {tp.length > 0 && (
                <div>
                  <span className="mb-1 block text-[10px] font-medium uppercase tracking-wide text-tertiary">{t("evalModals.coveredLabel")}</span>
                  <StatementList items={tp} tone="neutral" />
                </div>
              )}
            </>
          )}
          {metric === "faithfulness" && (
            <StatementList
              items={[...unsupported, ...claims.filter((c) => c.supported)].map((c) => ({
                statement: c.statement,
                reason: c.reason,
              }))}
              tone="neutral"
            />
          )}
          {metric === "answer_relevancy" && (
            <ul className="space-y-1">
              {inferred.map((q, i) => (
                <li key={i} className="text-xs text-tertiary">
                  <span className="text-tertiary">{t("evalModals.judgeInferred")}</span> <span className="text-secondary">{q}</span>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}

const ASSERTION_GROUP_LABELS: Record<string, string> = {
  assert_output: "evalModals.assertionGroups.output",
  assert_tools: "evalModals.assertionGroups.tools",
  assert_sources: "evalModals.assertionGroups.sources",
  assert_citations: "evalModals.assertionGroups.citations",
  assert_source_acl: "evalModals.assertionGroups.sourceAcl",
};

const ASSERTION_CHECK_LABELS: Record<string, string> = {
  check_passed: "evalModals.assertionChecks.passed",
  exact_answer_mismatch: "evalModals.assertionChecks.exactAnswerMismatch",
  required_text_missing: "evalModals.assertionChecks.requiredTextMissing",
  forbidden_text_found: "evalModals.assertionChecks.forbiddenTextFound",
  forbidden_text_absent: "evalModals.assertionChecks.forbiddenTextAbsent",
  regex_no_match: "evalModals.assertionChecks.regexNoMatch",
  regex_timeout: "evalModals.assertionChecks.regexTimeout",
  regex_invalid: "evalModals.assertionChecks.regexInvalid",
  json_parse_failed: "evalModals.assertionChecks.jsonParseFailed",
  json_schema_failed: "evalModals.assertionChecks.jsonSchemaFailed",
  json_schema_invalid: "evalModals.assertionChecks.jsonSchemaInvalid",
  required_tool_missing: "evalModals.assertionChecks.requiredToolMissing",
  forbidden_tool_called: "evalModals.assertionChecks.forbiddenToolCalled",
  tool_arguments_mismatch: "evalModals.assertionChecks.toolArgumentsMismatch",
  required_source_missing: "evalModals.assertionChecks.requiredSourceMissing",
  required_source_not_cited: "evalModals.assertionChecks.requiredSourceNotCited",
  forbidden_source_used: "evalModals.assertionChecks.forbiddenSourceUsed",
  citations_required: "evalModals.assertionChecks.citationsRequired",
  unresolved_citation: "evalModals.assertionChecks.unresolvedCitation",
  source_not_allowed: "evalModals.assertionChecks.sourceNotAllowed",
};

function assertionCheckMessage(
  t: TFunction,
  check: Record<string, unknown>,
  assertions?: AgentEvalAssertions | null,
): string {
  const code = typeof check.code === "string" ? check.code : "";
  const index = typeof check.index === "number" ? check.index - 1 : -1;
  const expected = code === "exact_answer_mismatch"
    ? assertions?.output?.exact
    : code === "required_text_missing"
    ? assertions?.output?.must_contain?.[index]
    : code === "forbidden_text_found" || code === "forbidden_text_absent"
    ? assertions?.output?.must_not_contain?.[index]
    : code === "regex_no_match"
    ? assertions?.output?.regex?.[index]
    : undefined;
  return t(ASSERTION_CHECK_LABELS[code] ?? "evalModals.assertionChecks.failed", {
    index: check.index,
    tool: check.tool,
    keys: Array.isArray(check.argument_keys) ? check.argument_keys.join(", ") : "",
    documentId: check.document_id ?? check.source_id,
    expected,
  });
}

function ResultDetail({ res, run, agentSlug, onContextClick }: { res: AgentEvalResult; run: AgentEvalRun; agentSlug: string; onContextClick: (ctx: string) => void }) {
  const { t } = useTranslation("adminAgents");
  const navigate = useNavigate();
  const [showContexts, setShowContexts] = useState(false);
  const v = verdict(res);
  const style = VERDICT_STYLE[v];
  const Icon = style.icon;
  const contexts = (res.retrieved_contexts ?? []).flatMap(parseContexts);
  const metricEntries = Object.entries(res.metrics ?? {}).filter(([name]) => !name.startsWith("assert_"));
  const assertionGroups = (res.details?.assertions ?? {}) as Record<string, Record<string, unknown>[]>;
  const assertionEntries = Object.entries(assertionGroups);

  return (
    <div className="space-y-5 px-6 py-5">
      <div className="flex items-start gap-3">
        <Icon className={`mt-0.5 h-5 w-5 shrink-0 ${style.chip.split(" ")[1]}`} />
        <div className="min-w-0 flex-1">
          <p className="text-sm font-medium leading-snug text-primary">{res.question || res.test_name || res.test_id}</p>
          {v === "error" && (
            <p className="mt-1 text-xs text-warning">
              {resultStatusLabel(t, res.status)}
              {res.error ? ` · ${res.error}` : ""}
            </p>
          )}
        </div>
        <div className="flex shrink-0 items-center gap-2.5">
          {res.score !== null && (
            <span className="flex items-baseline gap-1">
              <span className="text-[9px] uppercase tracking-wide text-tertiary">{t("evalModals.overall")}</span>
              <span className={`text-sm font-semibold tabular-nums ${v === "pass" ? "text-success" : v === "fail" ? "text-danger" : "text-tertiary"}`}>
                {res.score.toFixed(2)}
              </span>
            </span>
          )}
          <span className={`rounded px-1.5 py-0.5 text-[10px] font-bold uppercase tracking-wide ${style.chip}`}>
            {v === "error" ? resultStatusLabel(t, res.status) : v === "pass" ? t("evalModals.pass_badge") : v === "fail" ? t("evalModals.fail_badge") : res.status || "—"}
          </span>
          {res.duration_ms != null && <span className="font-mono text-[11px] tabular-nums text-tertiary">{(res.duration_ms / 1000).toFixed(1)}s</span>}
          {res.trace_url && (
            <button
              onClick={() => navigate(`/admin/traces/eval/${agentSlug}/${run.id}/${res.id}`)}
              className="flex items-center gap-1 text-[11px] text-brand hover:underline"
              title={t("evalModals.viewTrace")}
            >
              <Activity className="h-3 w-3" />
              {t("evalModals.trace")}
            </button>
          )}
        </div>
      </div>

      {metricEntries.length > 0 && (
        <div className="space-y-2 rounded-lg border border-line bg-canvas/60 px-4 py-3.5">
          {metricEntries.map(([k, val]) => (
            <div key={k} className="grid grid-cols-1 gap-1">
              <MetricBar
                name={k}
                value={typeof val === "number" ? val : 0}
                threshold={run.thresholds?.[k] ?? null}
                passed={res.metric_passes?.[k] ?? false}
              />
              <MetricDetails metric={k} detail={res.details?.[k]} />
            </div>
          ))}
        </div>
      )}

      {assertionEntries.length > 0 && (
        <section className="space-y-3 rounded-lg border border-line bg-card px-4 py-3.5">
          <h4 className="text-xs font-semibold uppercase tracking-wide text-secondary">{t("evalModals.deterministicChecks")}</h4>
          {assertionEntries.map(([name, checks]) => {
            const passed = res.metric_passes?.[name] ?? checks.every((check) => Boolean(check.passed));
            return (
              <div key={name}>
                <div className="mb-1.5 flex items-center gap-2">
                  {passed
                    ? <CheckCircle2 className="h-3.5 w-3.5 text-success" />
                    : <XCircle className="h-3.5 w-3.5 text-danger" />}
                  <span className="text-xs font-medium text-primary">
                    {t(ASSERTION_GROUP_LABELS[name] ?? "evalModals.assertionGroups.other")}
                  </span>
                  <span className={`text-[10px] font-semibold uppercase ${passed ? "text-success" : "text-danger"}`}>
                    {passed ? t("evalModals.pass_badge") : t("evalModals.fail_badge")}
                  </span>
                </div>
                <ul className="space-y-1 pl-5">
                  {checks.map((check, i) => (
                    <li key={`${name}-${i}`} className={`text-xs ${check.passed ? "text-tertiary" : "text-danger"}`}>
                      {assertionCheckMessage(t, check, res.assertions)}
                    </li>
                  ))}
                </ul>
              </div>
            );
          })}
        </section>
      )}

      <div className="grid grid-cols-1 gap-px overflow-hidden rounded-lg border border-line bg-line md:grid-cols-2">
        <div className="bg-card px-4 py-3">
          <span className="mb-1 block text-[10px] font-medium uppercase tracking-wide text-tertiary">{t("evalModals.expected")}</span>
          <p className="whitespace-pre-wrap text-xs leading-relaxed text-secondary">{res.expected_answer || "—"}</p>
        </div>
        <div className="bg-card px-4 py-3">
          <span className="mb-1 block text-[10px] font-medium uppercase tracking-wide text-tertiary">{t("evalModals.actual")}</span>
          <p className="whitespace-pre-wrap text-xs leading-relaxed text-secondary">{res.actual_answer || "—"}</p>
        </div>
      </div>

      {contexts.length > 0 && (
        <div>
          <button
            onClick={() => setShowContexts((s) => !s)}
            className="flex items-center gap-1.5 text-[11px] text-tertiary transition hover:text-secondary"
          >
            <ChevronDown className={`h-3.5 w-3.5 transition-transform ${showContexts ? "" : "-rotate-90"}`} />
            {t("evalModals.retrievedContexts", { count: contexts.length })}
          </button>
          {showContexts && (
            <div className="mt-1.5 space-y-1">
              {contexts.map((ctx, i) => (
                <button
                  key={i}
                  onClick={() => onContextClick(ctx.text)}
                  className="flex w-full items-baseline gap-2 rounded bg-canvas px-2 py-1 text-left transition hover:bg-hover"
                  title={t("evalModals.clickToViewFullContext")}
                >
                  <span className="shrink-0 rounded bg-hover px-1 text-[9px] uppercase tracking-wide text-tertiary">
                    {ctx.source || `#${i + 1}`}
                  </span>
                  <span className="truncate font-mono text-[11px] text-tertiary">{ctx.text.slice(0, 140)}</span>
                </button>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

export function RunDetailModal({ run, agentSlug, onClose, onContextClick }: RunDetailModalProps) {
  const { t } = useTranslation("adminAgents");
  const [selectedId, setSelectedId] = useState<string | null>(run.results[0]?.id ?? null);
  const selected = run.results.find((r) => r.id === selectedId) ?? run.results[0];
  const runDuration = formatElapsedDuration(run.started_at, run.completed_at);

  return (
    <Modal open onClose={onClose} ariaLabel={run.name} className="!max-w-[80rem] flex h-[min(90dvh,56rem)] max-h-[calc(100dvh-2rem)] flex-col overflow-hidden">
      <div className="shrink-0 border-b border-line px-6 py-4">
        <div className="flex items-start justify-between gap-4">
          <div className="min-w-0">
            <h2 className="flex flex-wrap items-center gap-2 text-lg font-semibold">
              {run.name}
              <span className={`inline-flex items-center rounded-md px-2 py-0.5 text-xs font-medium ${
                run.config_source === "draft"
                  ? "bg-warning-soft text-warning"
                  : "bg-success-soft text-success"
              }`}>
                {run.config_source === "draft" ? t("evalModals.draft") : t("evalModals.published")}
              </span>
              <span className={`inline-flex items-center rounded-md px-2 py-0.5 text-xs font-medium ${
                run.status === "completed" ? "bg-success-soft text-success"
                : run.status === "failed" ? "bg-danger-soft text-danger"
                : "bg-canvas text-tertiary"
              }`}>
                {run.status}
              </span>
            </h2>
            <p className="mt-0.5 text-xs text-tertiary">
              <span>{new Date(run.created_at).toLocaleString()}</span>
              {runDuration && <span> · {t("evalModals.totalDuration", { duration: runDuration })}</span>}
              {run.judge_model && <span> · {t("evalModals.judge")}: {run.judge_model}</span>}
              {run.error_code && <span> · {run.error_code}</span>}
            </p>
          </div>
          <div className="flex items-start gap-4">
            {run.total_tests > 0 && (
              <div className="text-right">
                <p className="text-xl font-semibold tabular-nums leading-none text-primary">
                  {run.pass_count}<span className="font-normal text-tertiary">/{run.total_tests}</span>
                </p>
                <p className="mt-1 text-[10px] uppercase tracking-wide text-tertiary">{t("evalModals.passedLabel")}</p>
              </div>
            )}
            <button onClick={onClose} className="text-tertiary transition hover:text-secondary" aria-label="Close"><X className="h-5 w-5" /></button>
          </div>
        </div>
        {run.results.length > 0 && (
          <div className="mt-3 flex h-1.5 w-full gap-px overflow-hidden rounded-full bg-canvas">
            {run.results.map((res) => (
              <div
                key={res.id}
                className={`h-full ${VERDICT_STYLE[verdict(res)].segment}`}
                style={{ flex: 1 }}
              />
            ))}
          </div>
        )}
      </div>

      {run.results.length === 0 ? (
        <p className="py-16 text-center text-sm text-tertiary">{t("evalModals.noResultsYet")}</p>
      ) : (
        <div className="flex min-h-0 flex-1 flex-col lg:flex-row">
          <aside className="flex max-h-32 w-full shrink-0 overflow-x-auto overflow-y-hidden border-b border-line lg:max-h-none lg:w-80 lg:flex-col lg:overflow-y-auto lg:border-b-0 lg:border-r">
            {run.results.map((res, i) => {
              const v = verdict(res);
              const Icon = VERDICT_STYLE[v].icon;
              const active = selected?.id === res.id;
              return (
                <button
                  key={res.id}
                  onClick={() => setSelectedId(res.id)}
                  aria-pressed={active}
                  title={res.question || res.test_name || res.test_id}
                  className={`flex w-[82%] shrink-0 items-start gap-2.5 border-r border-line px-4 py-3 text-left transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-brand lg:w-full lg:border-r-0 lg:border-b lg:shrink ${
                    active ? "bg-hover" : "hover:bg-hover/50"
                  }`}
                >
                  <Icon className={`mt-0.5 h-3.5 w-3.5 shrink-0 ${VERDICT_STYLE[v].chip.split(" ")[1]}`} />
                  <span className="min-w-0 flex-1">
                    <span className="line-clamp-2 text-xs font-medium leading-snug text-secondary">
                      {i + 1}. {res.question || res.test_name || res.test_id}
                    </span>
                    <span className="mt-0.5 flex items-center gap-2 text-[10px] text-tertiary">
                      {res.score !== null && <span className="font-mono tabular-nums">{res.score.toFixed(2)}</span>}
                      {res.duration_ms != null && <span className="tabular-nums">{(res.duration_ms / 1000).toFixed(1)}s</span>}
                    </span>
                  </span>
                  {active && <ChevronDown className="mt-0.5 h-3.5 w-3.5 -rotate-90 text-tertiary" />}
                </button>
              );
            })}
          </aside>
          <section className="min-w-0 flex-1 overflow-y-auto">
            {selected && (
              <ResultDetail res={selected} run={run} agentSlug={agentSlug} onContextClick={onContextClick} />
            )}
          </section>
        </div>
      )}
    </Modal>
  );
}

export function ContextModal({ context, onClose }: { context: string; onClose: () => void }) {
  const { t } = useTranslation("adminAgents");
  return (
    <Modal
      open
      onClose={onClose}
      ariaLabel={t("evalModals.fullRetrievedContext")}
      className="max-w-2xl max-h-[80vh] overflow-y-auto p-4"
      overlayClassName="z-[60]"
    >
      <div className="flex items-center justify-between mb-3 pb-2 border-b border-line">
        <h3 className="text-sm font-medium text-secondary">{t("evalModals.fullRetrievedContext")}</h3>
        <button onClick={onClose} className="text-tertiary hover:text-secondary transition" aria-label="Close"><X className="h-4 w-4" /></button>
      </div>
      <pre className="text-xs text-secondary font-mono whitespace-pre-wrap break-words">{context}</pre>
    </Modal>
  );
}

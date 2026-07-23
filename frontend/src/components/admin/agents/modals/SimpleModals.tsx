import { useTranslation } from "react-i18next";
import { AlertTriangle, CheckCircle2, ExternalLink, Loader2, Rocket, Trash2 } from "lucide-react";

import type { AgentEvalRun, EvalGateFailureDetail } from "@/lib/api";

interface DeleteConfirmProps {
  slug: string;
  onCancel: () => void;
  onConfirm: () => void;
}

export function DeleteConfirmModal({ slug, onCancel, onConfirm }: DeleteConfirmProps) {
  const { t } = useTranslation("adminAgents");
  return (
    <div className="animate-fade-in fixed inset-0 bg-black/70 backdrop-blur-sm flex items-center justify-center z-50 p-4">
      <div className="animate-scale-in bg-canvas border border-line rounded-2xl p-6 w-full max-w-sm space-y-4 shadow-2xl">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-full bg-danger-soft">
            <Trash2 className="h-5 w-5 text-danger" />
          </div>
          <h2 className="font-semibold text-lg">{t("simpleModals.deleteAgentTitle")}</h2>
        </div>
        <p className="text-sm text-secondary">
          {t("simpleModals.deleteAgentConfirmPrefix")} <strong className="text-primary">{slug}</strong>{t("simpleModals.deleteAgentConfirmSuffix")}
        </p>
        <div className="flex justify-end gap-2 pt-2">
          <button
            onClick={onCancel}
            className="px-4 py-2 rounded-lg text-sm bg-card hover:bg-hover border border-line/60 transition"
          >
            {t("simpleModals.cancel")}
          </button>
          <button
            onClick={onConfirm}
            className="bg-danger hover:bg-danger-hover px-4 py-2 rounded-lg text-sm font-medium text-white transition shadow-lg shadow-danger/15"
          >
            {t("simpleModals.delete")}
          </button>
        </div>
      </div>
    </div>
  );
}

interface PublishModalProps {
  isPublished: boolean;
  publishNotes: string;
  setPublishNotes: (v: string) => void;
  publishing: boolean;
  onCancel: () => void;
  onPublish: () => void;
  evalRuns: AgentEvalRun[];
  hasDraft: boolean;
  evalGateFailure: EvalGateFailureDetail | null;
  onPublishAnyway: () => void;
}

function latestRelevantEvalRun(evalRuns: AgentEvalRun[], hasDraft: boolean): AgentEvalRun | null {
  const configSource = hasDraft ? "draft" : "published";
  const candidates = evalRuns
    .filter((r) => r.config_source === configSource && r.status === "completed" && r.total_tests > 0)
    .sort((a, b) => new Date(b.completed_at || 0).getTime() - new Date(a.completed_at || 0).getTime());
  return candidates[0] || null;
}

export function PublishModal({
  isPublished, publishNotes, setPublishNotes, publishing, onCancel, onPublish,
  evalRuns, hasDraft, evalGateFailure, onPublishAnyway,
}: PublishModalProps) {
  const { t } = useTranslation("adminAgents");
  const latestRun = latestRelevantEvalRun(evalRuns, hasDraft);
  const latestRunPassed = latestRun ? latestRun.fail_count === 0 : null;

  return (
    <div className="animate-fade-in fixed inset-0 bg-black/70 backdrop-blur-sm flex items-center justify-center z-50 p-4">
      <div className="animate-scale-in bg-canvas border border-line rounded-2xl p-6 w-full max-w-sm space-y-4 shadow-2xl">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-full bg-brand/10">
            <Rocket className="h-5 w-5 text-brand" />
          </div>
          <div>
            <h2 className="font-semibold text-lg">
              {isPublished ? t("simpleModals.publishChanges") : t("simpleModals.publishAgent")}
            </h2>
            <p className="text-xs text-tertiary">
              {isPublished
                ? t("simpleModals.publishChangesHint")
                : t("simpleModals.publishAgentHint")}
            </p>
          </div>
        </div>

        {latestRun && (
          <div
            className={`flex items-start gap-2 rounded-lg border px-3 py-2 text-xs ${
              latestRunPassed
                ? "border-success/30 bg-success-soft text-success"
                : "border-warning/30 bg-warning-soft text-warning"
            }`}
          >
            {latestRunPassed ? (
              <CheckCircle2 className="h-3.5 w-3.5 shrink-0 mt-0.5" />
            ) : (
              <AlertTriangle className="h-3.5 w-3.5 shrink-0 mt-0.5" />
            )}
            <span>
              {latestRunPassed
                ? t("simpleModals.evalStatusPassed", { count: latestRun.total_tests })
                : t("simpleModals.evalStatusFailed", {
                    failed: latestRun.fail_count, total: latestRun.total_tests,
                  })}
            </span>
          </div>
        )}

        {evalGateFailure && (
          <div className="space-y-2 rounded-lg border border-danger/30 bg-danger-soft px-3 py-2 text-xs text-danger">
            <p className="font-medium">{t("simpleModals.evalGateBlockedTitle")}</p>
            <p>{t("simpleModals.evalGateBlockedHint")}</p>
          </div>
        )}

        <label className="block">
          <span className="text-xs font-medium text-secondary">{t("simpleModals.notesOptional")}</span>
          <textarea
            value={publishNotes}
            onChange={(e) => setPublishNotes(e.target.value)}
            placeholder={t("simpleModals.notesPlaceholder")}
            rows={2}
            className="w-full bg-card border border-line/60 rounded-xl px-3 py-2 text-sm mt-1 text-primary placeholder:text-tertiary focus:border-brand/50 focus:ring-2 focus:ring-brand/10 outline-none transition resize-y"
          />
        </label>

        <div className="flex justify-end gap-2 pt-2">
          <button
            onClick={onCancel}
            className="px-4 py-2 rounded-lg text-sm bg-card hover:bg-hover border border-line/60 transition"
          >
            {t("simpleModals.cancel")}
          </button>
          {evalGateFailure ? (
            <button
              onClick={onPublishAnyway}
              disabled={publishing}
              className="flex items-center gap-1.5 bg-danger hover:bg-danger-hover disabled:opacity-50 px-4 py-2 rounded-lg text-sm font-medium text-white transition shadow-lg shadow-danger/15"
            >
              {publishing ? <Loader2 className="h-4 w-4 animate-spin" /> : <AlertTriangle className="h-4 w-4" />}
              {publishing ? t("simpleModals.publishing") : t("simpleModals.publishAnyway")}
            </button>
          ) : (
            <button
              onClick={onPublish}
              disabled={publishing}
              className="flex items-center gap-1.5 bg-gradient-to-br from-brand to-violet-600 hover:from-brand-hover hover:to-violet-500 disabled:opacity-50 px-4 py-2 rounded-lg text-sm font-medium text-white transition shadow-lg shadow-brand/15"
            >
              {publishing ? <Loader2 className="h-4 w-4 animate-spin" /> : <Rocket className="h-4 w-4" />}
              {publishing ? t("simpleModals.publishing") : t("simpleModals.publish")}
            </button>
          )}
        </div>
      </div>
    </div>
  );
}

interface TestDraftModalProps {
  testDraftMessage: string;
  setTestDraftMessage: (v: string) => void;
  testDraftResponse: string;
  testDraftTraceUrl?: string | null;
  testingDraft: boolean;
  onCancel: () => void;
  onSend: () => void;
}

export function TestDraftModal({ testDraftMessage, setTestDraftMessage, testDraftResponse, testDraftTraceUrl, testingDraft, onCancel, onSend }: TestDraftModalProps) {
  const { t } = useTranslation("adminAgents");
  return (
    <div className="animate-fade-in fixed inset-0 bg-black/70 backdrop-blur-sm flex items-center justify-center z-50 p-4">
      <div className="bg-canvas border border-line rounded-2xl p-6 w-full max-w-lg space-y-4 shadow-2xl flex flex-col max-h-[80vh]">
        <div className="flex items-center justify-between">
          <div>
            <h2 className="font-semibold text-lg">{t("simpleModals.testDraftTitle")}</h2>
            <p className="text-xs text-tertiary">
              {t("simpleModals.testDraftDescription")}
            </p>
          </div>
          <button onClick={onCancel} className="text-tertiary hover:text-secondary transition">✕</button>
        </div>

        <div className="space-y-2 flex-1 overflow-y-auto">
          <label className="block">
            <span className="text-xs font-medium text-secondary">{t("simpleModals.yourMessage")}</span>
            <textarea
              value={testDraftMessage}
              onChange={(e) => setTestDraftMessage(e.target.value)}
              placeholder={t("simpleModals.testMessagePlaceholder")}
              rows={3}
              className="w-full bg-card border border-line/60 rounded-xl px-3 py-2 text-sm mt-1 text-primary placeholder:text-tertiary focus:border-brand/50 focus:ring-2 focus:ring-brand/10 outline-none transition resize-y"
            />
          </label>

          <div className="flex justify-end">
            <button
              onClick={onSend}
              disabled={testingDraft || !testDraftMessage.trim()}
              className="flex items-center gap-1.5 bg-gradient-to-br from-brand to-violet-600 hover:from-brand-hover hover:to-violet-500 disabled:opacity-50 px-3 py-2 rounded-lg text-sm font-medium text-white transition"
            >
              {testingDraft ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Rocket className="h-3.5 w-3.5" />}
              {testingDraft ? t("simpleModals.testing") : t("simpleModals.send")}
            </button>
          </div>

          {testDraftResponse && (
            <div className="mt-3">
              <div className="flex items-center justify-between">
                <span className="text-xs font-medium text-secondary">{t("simpleModals.response")}</span>
                {testDraftTraceUrl && (
                  <a
                    href={testDraftTraceUrl}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="flex items-center gap-1 text-[11px] text-brand hover:underline"
                    title={t("simpleModals.viewTraceInLangfuse")}
                  >
                    <ExternalLink className="h-3 w-3" />
                    {t("simpleModals.trace")}
                  </a>
                )}
              </div>
              <div className="mt-1 bg-card border border-line/60 rounded-xl px-3 py-2 text-sm text-secondary whitespace-pre-wrap max-h-64 overflow-y-auto">
                {testDraftResponse}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

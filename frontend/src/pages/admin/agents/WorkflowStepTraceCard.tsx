import { useTranslation } from "react-i18next";
import type { WorkflowStepTrace } from "./api";

export default function WorkflowStepTraceCard({ step }: { step: WorkflowStepTrace }) {
  const { t } = useTranslation("adminAgents");
  const statusLabel = {
    ok: t("workflowEditor.testRunStatusOk"),
    skipped: t("workflowEditor.testRunStatusSkipped"),
    failed: t("workflowEditor.testRunStatusFailed"),
  }[step.status];

  return (
    <div className="rounded-xl border border-line bg-card p-3">
      <div className="flex items-center justify-between gap-2">
        <span className="text-sm font-medium text-primary">{step.label}</span>
        <div className="flex items-center gap-2 text-[10px] uppercase tracking-wide text-tertiary">
          <span>{statusLabel}</span>
          <span>{t("workflowEditor.testRunDurationLabel", { ms: step.duration_ms })}</span>
        </div>
      </div>
      {step.status === "ok" ? (
        <div className="mt-2 space-y-2 text-xs">
          <div>
            <div className="font-medium text-tertiary">{t("workflowEditor.testRunPromptLabel")}</div>
            <pre className="mt-1 max-h-32 overflow-auto whitespace-pre-wrap rounded-lg bg-canvas p-2 text-secondary">{step.prompt}</pre>
          </div>
          <div>
            <div className="font-medium text-tertiary">{t("workflowEditor.testRunOutputLabel")}</div>
            <pre className="mt-1 max-h-32 overflow-auto whitespace-pre-wrap rounded-lg bg-canvas p-2 text-secondary">{step.output}</pre>
          </div>
        </div>
      ) : (
        <div className="mt-2 text-xs">
          <div className="font-medium text-tertiary">{t("workflowEditor.testRunReasonLabel")}</div>
          <p className="mt-1 text-secondary">{step.reason}</p>
        </div>
      )}
    </div>
  );
}

import { useTranslation } from "react-i18next";
import type { AgentSetting, AgentVersionDetail, KnowledgeSource } from "@/lib/api";
import { diffWords, resolveSourceNames, formatDateTime } from "../agentUtils";
import Modal from "@/components/ui/Modal";

interface Props {
  versionDetail: AgentVersionDetail;
  selected: AgentSetting;
  sources: KnowledgeSource[];
  onClose: () => void;
}

export default function VersionDiffModal({ versionDetail, selected, sources, onClose }: Props) {
  const { t } = useTranslation("adminAgents");
  const config = versionDetail.config as Record<string, unknown>;
  const live = selected;
  const fields = [
    { key: "name", label: t("versionDiffModal.fieldName") },
    { key: "description", label: t("versionDiffModal.fieldDescription"), textDiff: true },
    { key: "llm_model", label: t("versionDiffModal.fieldLlmModel") },
    { key: "system_prompt", label: t("versionDiffModal.fieldSystemPrompt"), textDiff: true },
    { key: "connected_sources", label: t("versionDiffModal.fieldKnowledgeSources"), sourceNames: true },
    { key: "tools", label: t("versionDiffModal.fieldTools") },
    { key: "is_orchestrator", label: t("versionDiffModal.fieldOrchestrator") },
    { key: "routes_to", label: t("versionDiffModal.fieldRoutesTo") },
    { key: "visibility", label: t("versionDiffModal.fieldVisibility") },
    { key: "memory_verification_policy", label: t("overviewTab.memoryVerification") },
  ];

  return (
    <Modal
      open
      onClose={onClose}
      ariaLabel={t("versionDiffModal.versionTitle", { number: versionDetail.version_number })}
      className="max-w-2xl max-h-[80vh] flex flex-col space-y-4 p-6"
    >
        <div className="flex items-center justify-between">
          <div>
            <h2 className="font-semibold text-lg">
              {t("versionDiffModal.versionTitle", { number: versionDetail.version_number })}
            </h2>
            <p className="text-xs text-tertiary">
              {versionDetail.notes || t("versionDiffModal.noNotes")} · {formatDateTime(versionDetail.created_at)}
            </p>
          </div>
          <button onClick={onClose} className="text-tertiary hover:text-secondary transition" aria-label="Close">✕</button>
        </div>

        <div className="flex-1 overflow-y-auto space-y-3">
          {fields.map(({ key, label, textDiff, sourceNames }) => {
            const rawV = config[key];
            const rawL = (live as unknown as Record<string, unknown>)[key];
            let vVal: unknown = rawV ?? "—";
            let lVal: unknown = rawL ?? "—";

            if (key === "memory_verification_policy") {
              const policyLabel = (value: unknown) => {
                if (value === "skip_quick") return t("overviewTab.memoryVerificationSkipQuick");
                if (value === "deep_only") return t("overviewTab.memoryVerificationDeepOnly");
                return t("overviewTab.memoryVerificationAlways");
              };
              vVal = policyLabel(rawV);
              lVal = policyLabel(rawL);
            }

            if (sourceNames && key === "connected_sources") {
              vVal = resolveSourceNames(rawV as string[] | null | undefined, sources);
              lVal = resolveSourceNames(rawL as string[] | null | undefined, sources);
            }

            const changed = JSON.stringify(vVal) !== JSON.stringify(lVal);
            const oldText = typeof vVal === "string" ? vVal : JSON.stringify(vVal);
            const newText = typeof lVal === "string" ? lVal : JSON.stringify(lVal);

            return (
              <div key={key} className={`rounded-lg border px-3 py-2 text-sm ${changed ? "border-warning/30 bg-warning-soft/50" : "border-line bg-card/70"}`}>
                <div className="flex items-center gap-2 mb-1">
                  <span className="font-medium text-secondary">{label}</span>
                  {changed && <span className="text-[10px] font-medium text-warning uppercase tracking-wide">{t("versionDiffModal.changed")}</span>}
                </div>
                {textDiff && changed ? (
                  <div className="text-xs leading-relaxed">
                    {diffWords(oldText, newText).map((seg, idx) => (
                      <span
                        key={idx}
                        className={
                          seg.type === "del"
                            ? "bg-danger/20 text-danger line-through decoration-danger px-0.5 rounded"
                            : seg.type === "ins"
                            ? "bg-success/20 text-success px-0.5 rounded"
                            : "text-secondary"
                        }
                      >
                        {seg.text}
                      </span>
                    ))}
                  </div>
                ) : (
                  <div className="grid grid-cols-2 gap-3 text-xs">
                    <div>
                      <span className="text-tertiary block mb-0.5">{t("versionDiffModal.version")}</span>
                      <span className="text-secondary font-mono break-all">{oldText}</span>
                    </div>
                    <div>
                      <span className="text-tertiary block mb-0.5">{t("versionDiffModal.currentLive")}</span>
                      <span className="text-secondary font-mono break-all">{newText}</span>
                    </div>
                  </div>
                )}
              </div>
            );
          })}
        </div>

        <div className="flex justify-end gap-2 pt-2 border-t border-line">
          <button
            onClick={onClose}
            className="px-4 py-2 rounded-lg text-sm bg-card hover:bg-hover border border-line/60 transition"
          >
            {t("versionDiffModal.close")}
          </button>
        </div>
    </Modal>
  );
}

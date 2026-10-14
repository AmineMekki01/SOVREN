import { useEffect } from "react";
import { useTranslation } from "react-i18next";
import { Bot, Loader2, Plus } from "lucide-react";
import type { AgentSettingCreate, DbUser, ModelOption } from "@/lib/api";

interface CreateAgentPanelProps {
  open: boolean;
  onClose: () => void;
  agent: AgentSettingCreate;
  onChange: (agent: AgentSettingCreate) => void;
  onCreate: () => void;
  creating: boolean;
  users: DbUser[];
  models: ModelOption[];
  currentUserEmail?: string;
  error: string | null;
  onClearError: () => void;
}

export default function CreateAgentPanel({
  open,
  onClose,
  agent,
  onChange,
  onCreate,
  creating,
  users,
  models,
  currentUserEmail,
  error,
  onClearError,
}: CreateAgentPanelProps) {
  const { t } = useTranslation("adminAgents");
  useEffect(() => {
    if (!open) return;
    function onKey(e: KeyboardEvent) {
      if (e.key === "Escape") onClose();
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  if (!open) return null;

  return (
    <div className="animate-fade-in viewport-overlay fixed inset-0 bg-black/60 backdrop-blur-sm flex items-center justify-center z-50 p-4">
      <div className="animate-scale-in bg-card border border-line rounded-2xl p-3 sm:p-6 viewport-dialog min-w-0 w-full max-w-2xl space-y-4 max-h-[90vh] overflow-y-auto shadow-2xl">
        <div className="flex items-center gap-2 pb-3 border-b border-line">
          <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-brand/10">
            <Bot className="h-4 w-4 text-brand" />
          </div>
          <h2 className="font-semibold text-lg text-primary">{t("createAgentPanel.title")}</h2>
        </div>

        {error && (
          <div className="bg-danger-soft border border-danger/30 text-danger text-sm px-3 py-2 rounded-lg flex items-center gap-2">
            <span className="h-1.5 w-1.5 rounded-full bg-danger shrink-0" />
            {error}
          </div>
        )}

        <div className="grid grid-cols-2 gap-4">
          <label className="block">
            <span className="text-xs font-medium text-secondary">{t("createAgentPanel.slug")}</span>
            <input
              value={agent.slug}
              onChange={(e) => onChange({ ...agent, slug: e.target.value })}
              placeholder={t("createAgentPanel.slugPlaceholder")}
              className="w-full bg-canvas border border-line rounded-lg px-3 py-2 text-sm mt-1 text-primary placeholder:text-tertiary focus:border-brand/50 focus:ring-2 focus:ring-brand/10 outline-none transition"
            />
            <p className="text-xs text-tertiary mt-0.5">{t("createAgentPanel.slugHint")}</p>
          </label>
          <label className="block">
            <span className="text-xs font-medium text-secondary">{t("overviewTab.name")}</span>
            <input
              value={agent.name}
              onChange={(e) => onChange({ ...agent, name: e.target.value })}
              placeholder={t("createAgentPanel.namePlaceholder")}
              className="w-full bg-canvas border border-line rounded-lg px-3 py-2 text-sm mt-1 text-primary placeholder:text-tertiary focus:border-brand/50 focus:ring-2 focus:ring-brand/10 outline-none transition"
            />
          </label>
        </div>

        <label className="block">
          <span className="text-xs font-medium text-secondary">{t("overviewTab.description")}</span>
          <textarea
            value={agent.description}
            onChange={(e) => onChange({ ...agent, description: e.target.value })}
            rows={2}
            placeholder={t("createAgentPanel.descriptionPlaceholder")}
            className="w-full bg-canvas border border-line rounded-lg px-3 py-2 text-sm mt-1 text-primary placeholder:text-tertiary focus:border-brand/50 focus:ring-2 focus:ring-brand/10 outline-none transition resize-y"
          />
        </label>

        <label className="block">
          <span className="text-xs font-medium text-secondary">{t("overviewTab.owner")}</span>
          <select
            value={agent.created_by || ""}
            onChange={(e) => onChange({ ...agent, created_by: e.target.value })}
            className="w-full bg-canvas border border-line rounded-lg px-3 py-2 text-sm mt-1 text-primary focus:border-brand/50 focus:ring-2 focus:ring-brand/10 outline-none transition"
          >
            <option value="">{t("createAgentPanel.useCurrentAdminAsOwner", { email: currentUserEmail || t("createAgentPanel.unknown") })}</option>
            {users.map((u) => {
              const display = [u.first_name, u.last_name].filter(Boolean).join(" ") || u.email;
              return (
                <option key={u.id} value={u.email}>
                  {display} — {u.email}
                </option>
              );
            })}
          </select>
          <p className="text-xs text-tertiary mt-1">
            {t("createAgentPanel.ownerHint")}
          </p>
        </label>

        <label className="block">
          <span className="text-xs font-medium text-secondary">{t("overviewTab.llmModel")}</span>
          <select
            value={agent.llm_model || models[0]?.name || ""}
            onChange={(e) => onChange({ ...agent, llm_model: e.target.value })}
            className="w-full bg-canvas border border-line rounded-lg px-3 py-2 text-sm mt-1 text-primary focus:border-brand/50 focus:ring-2 focus:ring-brand/10 outline-none transition"
          >
            {[...new Set(models.map((m) => m.provider))].map((prov) => (
              <optgroup key={prov} label={prov.charAt(0).toUpperCase() + prov.slice(1)}>
                {models.filter((m) => m.provider === prov).map((m) => (
                  <option key={m.name} value={m.name}>{m.label}</option>
                ))}
              </optgroup>
            ))}
          </select>
        </label>

        <label className="block">
          <span className="text-xs font-medium text-secondary">{t("createAgentPanel.systemPrompt")}</span>
          <textarea
            value={agent.system_prompt}
            onChange={(e) => onChange({ ...agent, system_prompt: e.target.value })}
            rows={6}
            placeholder={t("createAgentPanel.systemPromptPlaceholder")}
            className="w-full bg-canvas border border-line rounded-lg px-3 py-2 text-sm mt-1 text-primary placeholder:text-tertiary focus:border-brand/50 focus:ring-2 focus:ring-brand/10 outline-none transition resize-y"
          />
        </label>

        <p className="text-xs text-tertiary">
          {t("createAgentPanel.postCreateHint")}
        </p>

        <div className="flex flex-wrap justify-end gap-2 pt-3 border-t border-line">
          <button
            onClick={() => { onClose(); onClearError(); }}
            className="px-4 py-2 rounded-lg text-sm bg-canvas hover:bg-hover border border-line text-secondary transition"
          >
            {t("simpleModals.cancel")}
          </button>
          <button
            onClick={onCreate}
            disabled={creating}
            className="flex items-center gap-1.5 bg-brand hover:bg-brand-hover disabled:opacity-50 px-4 py-2 rounded-lg text-sm font-medium text-white transition shadow-lg shadow-brand/15"
          >
            {creating ? <Loader2 className="h-4 w-4 animate-spin" /> : <Plus className="h-4 w-4" />}
            {creating ? t("createAgentPanel.creating") : t("createAgentPanel.createAgent")}
          </button>
        </div>
      </div>
    </div>
  );
}

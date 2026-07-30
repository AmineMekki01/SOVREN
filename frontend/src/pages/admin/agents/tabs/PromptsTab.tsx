import { useState } from "react";
import { useTranslation } from "react-i18next";
import { X } from "lucide-react";
import type { AgentSetting } from "@/lib/api";

interface Props {
  selected: AgentSetting;
  setSelected: (a: AgentSetting) => void;
}

const MAX_PROMPTS = 6;
const MAX_LENGTH = 300;

export default function PromptsTab({ selected, setSelected }: Props) {
  const { t } = useTranslation("adminAgents");
  const [draft, setDraft] = useState("");
  const prompts = selected.suggested_prompts || [];
  const atCap = prompts.length >= MAX_PROMPTS;

  const addPrompt = () => {
    const trimmed = draft.trim();
    if (!trimmed || atCap) return;
    setSelected({ ...selected, suggested_prompts: [...prompts, trimmed] });
    setDraft("");
  };

  const removePrompt = (index: number) => {
    setSelected({ ...selected, suggested_prompts: prompts.filter((_, i) => i !== index) });
  };

  return (
    <div className="space-y-4">
      <p className="text-xs text-tertiary">{t("promptsTab.description")}</p>

      <div className="flex items-start gap-2">
        <div className="flex-1">
          <input
            type="text"
            value={draft}
            onChange={(e) => setDraft(e.target.value.slice(0, MAX_LENGTH))}
            onKeyDown={(e) => {
              if (e.key === "Enter") {
                e.preventDefault();
                addPrompt();
              }
            }}
            placeholder={t("promptsTab.inputPlaceholder")}
            disabled={atCap}
            className="w-full rounded-lg border border-line bg-canvas px-3 py-2 text-sm text-primary placeholder:text-tertiary disabled:opacity-50"
          />
          <span className="mt-1 block text-xs text-tertiary">
            {t("promptsTab.charCountHint", { count: draft.length })}
          </span>
        </div>
        <button
          type="button"
          onClick={addPrompt}
          disabled={atCap || !draft.trim()}
          className="rounded-lg border border-line bg-card px-3 py-2 text-sm text-primary transition hover:bg-hover disabled:opacity-50"
        >
          {t("promptsTab.addButton")}
        </button>
      </div>

      {atCap && <p className="text-xs text-warning">{t("promptsTab.capReachedHint")}</p>}

      {prompts.length === 0 ? (
        <p className="text-xs text-tertiary">{t("promptsTab.emptyState")}</p>
      ) : (
        <ul className="space-y-2">
          {prompts.map((p, i) => (
            <li
              key={i}
              className="flex items-center justify-between gap-2 rounded-lg border border-line bg-canvas px-3 py-2 text-sm text-secondary"
            >
              <span>{p}</span>
              <button
                type="button"
                onClick={() => removePrompt(i)}
                aria-label={t("promptsTab.removeButton")}
                className="shrink-0 rounded p-1 text-tertiary transition hover:bg-hover hover:text-primary"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

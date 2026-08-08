import { useState } from "react";
import { useTranslation } from "react-i18next";
import { X } from "lucide-react";
import type { AgentSetting } from "@/lib/api";
import Input from "@/components/ui/Input";
import Button from "@/components/ui/Button";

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
    <div className="max-w-[760px] space-y-4">
      <p className="text-xs text-tertiary">{t("promptsTab.description")}</p>

      <div className="flex items-start gap-2">
        <div className="flex-1">
          <Input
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
          />
        </div>
        <Button variant="secondary" onClick={addPrompt} disabled={atCap || !draft.trim()}>
          {t("promptsTab.addButton")}
        </Button>
      </div>
      <p className="eyebrow -mt-2">
        {t("promptsTab.charCountHint", { count: draft.length })} · {prompts.length} / {MAX_PROMPTS}
      </p>

      {atCap && <p className="text-xs text-warning">{t("promptsTab.capReachedHint")}</p>}

      {prompts.length === 0 ? (
        <p className="text-xs text-tertiary">{t("promptsTab.emptyState")}</p>
      ) : (
        <div className="border border-line">
          {prompts.map((p, i) => (
            <div
              key={i}
              className="flex items-start gap-3 border-t border-line px-3 py-2.5 text-sm first:border-t-0"
            >
              <span className="pt-0.5 text-[11px] font-extrabold tracking-widest text-brand">
                {String(i + 1).padStart(2, "0")}
              </span>
              <span className="flex-1 text-primary">{p}</span>
              <button
                type="button"
                onClick={() => removePrompt(i)}
                aria-label={t("promptsTab.removeButton")}
                className="shrink-0 p-1 text-tertiary transition hover:bg-hover hover:text-primary"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

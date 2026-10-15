import { useState } from "react";
import { useTranslation } from "react-i18next";

interface AskUserCardProps {
  question: string;
  answerType: "text" | "options";
  options: string[] | null;
  answer: string | null;
  onSubmit: (answer: string) => void;
  disabled: boolean;
}

export default function AskUserCard({ question, answerType, options, answer, onSubmit, disabled }: AskUserCardProps) {
  const { t } = useTranslation();
  const [textValue, setTextValue] = useState("");
  const [clickedOption, setClickedOption] = useState<string | null>(null);

  const answered = answer !== null;
  const locallySubmitting = clickedOption !== null && !answered;

  return (
    <div className="rounded-2xl border border-line bg-canvas/95 px-4 py-3 shadow-sm">
      <p className="text-sm font-medium text-primary">{question}</p>
      {answered ? (
        <p className="mt-2 text-sm text-secondary">{answer}</p>
      ) : answerType === "options" ? (
        <div className="mt-3 flex flex-wrap gap-2">
          {(options ?? []).map((option) => (
            <button
              key={option}
              type="button"
              disabled={disabled || locallySubmitting}
              onClick={() => {
                setClickedOption(option);
                onSubmit(option);
              }}
              className="rounded-full border border-line px-3 py-1.5 text-sm transition hover:bg-brand-soft disabled:opacity-50"
            >
              {option}
            </button>
          ))}
        </div>
      ) : (
        <div className="mt-3 flex items-center gap-2">
          <input
            type="text"
            value={textValue}
            onChange={(e) => setTextValue(e.target.value)}
            disabled={disabled || locallySubmitting}
            className="flex-1 rounded-lg border border-line bg-card px-3 py-1.5 text-sm text-primary outline-none"
            placeholder={t("chat.askUserCard.placeholder")}
          />
          <button
            type="button"
            disabled={disabled || locallySubmitting || !textValue.trim()}
            onClick={() => onSubmit(textValue.trim())}
            className="rounded-lg bg-action px-3 py-1.5 text-sm text-white transition hover:bg-action-hover disabled:opacity-50"
          >
            {t("chat.askUserCard.send")}
          </button>
        </div>
      )}
    </div>
  );
}

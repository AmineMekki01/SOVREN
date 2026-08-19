import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { AtSign, Paperclip, SendHorizonal, Square, X } from "lucide-react";

import type { Agent } from "@/lib/api";

interface ComposerProps {
  agents: Agent[];
  selectedAgent: string;
  disabled: boolean;
  streaming: boolean;
  focusKey: number;
  onSend: (content: string, agent: string | null, files: File[]) => void;
  onStop: () => void;
  awaitingClarification?: boolean;
  onClarificationResponse?: (answer: string) => void;
  /** A pending ask_user question is unanswered -- the composer is locked
   * except for the question card's own controls until it's resolved. */
  awaitingPendingQuestion?: boolean;
}

export default function Composer({
  agents,
  selectedAgent,
  disabled,
  streaming,
  focusKey,
  onSend,
  onStop,
  awaitingClarification,
  onClarificationResponse,
  awaitingPendingQuestion,
}: ComposerProps) {
  const { t } = useTranslation();
  const [value, setValue] = useState("");
  const [forcedAgent, setForcedAgent] = useState<string | null>(null);
  const [mentionQuery, setMentionQuery] = useState<string | null>(null);
  const [highlighted, setHighlighted] = useState(0);
  const [files, setFiles] = useState<File[]>([]);
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const activeAgentSlug = forcedAgent ?? selectedAgent;
  const activeAgent = agents.find((a) => a.slug === activeAgentSlug);
  const canUpload = activeAgent ? activeAgent.allow_uploads !== false : false;

  const suggestions =
    mentionQuery !== null
      ? agents.filter((a) =>
          a.slug.toLowerCase().startsWith(mentionQuery.toLowerCase())
        )
      : [];

  useEffect(() => {
    setHighlighted(0);
  }, [mentionQuery]);

  useEffect(() => {
    textareaRef.current?.focus();
  }, [focusKey]);

  // Keyboard shortcut: '/' focuses composer
  useEffect(() => {
    function handler(e: KeyboardEvent) {
      if (
        e.key === "/" &&
        !e.metaKey &&
        !e.ctrlKey &&
        !e.altKey &&
        document.activeElement !== textareaRef.current &&
        document.activeElement?.tagName !== "INPUT"
      ) {
        e.preventDefault();
        textareaRef.current?.focus();
      }
    }
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, []);

  useEffect(() => {
    if (!canUpload && files.length > 0) {
      setFiles([]);
      if (fileInputRef.current) fileInputRef.current.value = "";
    }
  }, [canUpload, files.length]);

  function detectMention(text: string, caret: number) {
    const upToCaret = text.slice(0, caret);
    const match = upToCaret.match(/(?:^|\s)@(\w*)$/);
    setMentionQuery(match ? match[1] : null);
  }

  function handleChange(e: React.ChangeEvent<HTMLTextAreaElement>) {
    setValue(e.target.value);
    detectMention(e.target.value, e.target.selectionStart);
  }

  function pickAgent(slug: string) {
    setForcedAgent(slug);
    setValue((v) => v.replace(/(^|\s)@\w*$/, "$1").trimEnd());
    setMentionQuery(null);
    textareaRef.current?.focus();
  }

  function handleFileChange(e: React.ChangeEvent<HTMLInputElement>) {
    const picked = e.target.files;
    if (!picked || picked.length === 0) return;
    setFiles((prev) => [...prev, ...Array.from(picked)]);
    if (fileInputRef.current) fileInputRef.current.value = "";
  }

  function removeFile(index: number) {
    setFiles((prev) => prev.filter((_, i) => i !== index));
  }

  function submit() {
    const content = value.trim();
    const allowedFiles = canUpload ? files : [];
    if ((!content && allowedFiles.length === 0) || disabled || awaitingPendingQuestion) return;
    if (awaitingClarification && onClarificationResponse) {
      onClarificationResponse(content);
      setValue("");
      setFiles([]);
      setMentionQuery(null);
      return;
    }
    onSend(content, forcedAgent, allowedFiles);
    setValue("");
    setFiles([]);
    setMentionQuery(null);
  }

  function handleKeyDown(e: React.KeyboardEvent<HTMLTextAreaElement>) {
    if (mentionQuery !== null && suggestions.length > 0) {
      if (e.key === "ArrowDown") {
        e.preventDefault();
        setHighlighted((h) => (h + 1) % suggestions.length);
        return;
      }
      if (e.key === "ArrowUp") {
        e.preventDefault();
        setHighlighted((h) => (h - 1 + suggestions.length) % suggestions.length);
        return;
      }
      if (e.key === "Enter" || e.key === "Tab") {
        e.preventDefault();
        pickAgent(suggestions[highlighted].slug);
        return;
      }
      if (e.key === "Escape") {
        setMentionQuery(null);
        return;
      }
    }

    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      submit();
    }
  }

  return (
    <div className="border-t border-line bg-app-surface px-5 py-4 sm:px-8">
      <div className="relative mx-auto max-w-[940px]">
        {mentionQuery !== null && suggestions.length > 0 && (
          <div className="absolute bottom-full left-0 mb-2 w-72 overflow-hidden rounded-xl border border-line bg-popover shadow-2xl">
            {suggestions.map((a, i) => (
              <button
                key={a.slug}
                onMouseDown={(e) => {
                  e.preventDefault();
                  pickAgent(a.slug);
                }}
                onMouseEnter={() => setHighlighted(i)}
                className={`flex w-full items-start gap-2 px-3 py-2 text-left ${
                  i === highlighted ? "bg-hover" : ""
                }`}
              >
                <AtSign className="mt-0.5 h-3.5 w-3.5 shrink-0 text-brand" />
                <span>
                  <span className="block text-sm font-medium text-primary">
                    {a.name}
                    <span className="ml-1.5 text-xs text-tertiary">@{a.slug}</span>
                  </span>
                  <span className="block truncate text-xs text-tertiary">
                    {a.description}
                  </span>
                </span>
              </button>
            ))}
          </div>
        )}

        <div className="rounded-xl border border-line bg-card shadow-sm transition focus-within:border-brand/60 focus-within:ring-2 focus-within:ring-brand/10">
          {forcedAgent && (
            <div className="flex items-center gap-1 px-3 pt-2.5">
              <span className="flex items-center gap-1 rounded-md bg-brand/20 px-2 py-0.5 text-xs font-medium text-brand">
                <AtSign className="h-3 w-3" />
                {forcedAgent}
                <button
                  onClick={() => setForcedAgent(null)}
                  className="ml-0.5 text-brand hover:text-brand-hover"
                  aria-label={t("chat.composer.clearForcedAgent")}
                >
                  <X className="h-3 w-3" />
                </button>
              </span>
            </div>
          )}

          {canUpload && files.length > 0 && (
            <div className="flex flex-wrap gap-2 px-3 pt-2.5">
              {files.map((file, i) => (
                <span
                  key={i}
                  className="inline-flex items-center gap-1.5 rounded-md border border-line bg-hover px-2 py-0.5 text-xs text-secondary"
                >
                  <Paperclip className="h-3 w-3 text-tertiary" />
                  {file.name}
                  <button
                    onClick={() => removeFile(i)}
                    className="ml-0.5 text-tertiary hover:text-secondary"
                    aria-label={t("chat.composer.removeFile")}
                  >
                    <X className="h-3 w-3" />
                  </button>
                </span>
              ))}
            </div>
          )}

          <div className="flex items-end gap-2 px-3 py-2.5">
            {canUpload && (
              <>
                <input
                  ref={fileInputRef}
                  type="file"
                  multiple
                  accept=".pdf,.docx,.doc,.txt,.md,.csv,.xlsx,.xls,.jpg,.jpeg,.png,.webp"
                  onChange={handleFileChange}
                  className="hidden"
                />
                <button
                  onClick={() => fileInputRef.current?.click()}
                  disabled={disabled || awaitingPendingQuestion}
                  className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg text-secondary transition hover:bg-hover hover:text-primary disabled:opacity-40"
                  aria-label={t("chat.composer.attachFile")}
                  title={t("chat.composer.attachFile")}
                >
                  <Paperclip className="h-4 w-4" />
                </button>
              </>
            )}

            <textarea
              ref={textareaRef}
              rows={1}
              value={value}
              onChange={handleChange}
              onKeyDown={handleKeyDown}
              disabled={awaitingPendingQuestion}
              placeholder={
                awaitingPendingQuestion
                  ? t("chat.askUserCard.composerDisabledHint")
                  : awaitingClarification
                    ? t("chat.composer.clarificationPlaceholder")
                    : t("chat.composer.messagePlaceholder")
              }
              className="max-h-40 min-h-[24px] flex-1 resize-none bg-transparent text-sm leading-6 outline-none placeholder:text-tertiary disabled:opacity-50"
              style={{ height: "auto" }}
              onInput={(e) => {
                const el = e.currentTarget;
                el.style.height = "auto";
                el.style.height = `${Math.min(el.scrollHeight, 160)}px`;
              }}
            />
            <button
              onClick={() => {
                setValue((v) => (v && !v.endsWith(" ") ? `${v} @` : `${v}@`));
                setMentionQuery("");
                requestAnimationFrame(() => textareaRef.current?.focus());
              }}
              disabled={disabled || awaitingPendingQuestion}
              className="flex h-8 w-8 shrink-0 items-center justify-center text-secondary transition hover:bg-hover hover:text-primary disabled:opacity-40"
              aria-label={t("chat.composer.callAgent")}
              title={t("chat.composer.callAgent")}
            >
              <AtSign className="h-4 w-4" />
            </button>
            {streaming ? (
              <button
                onClick={onStop}
                className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-hover text-primary transition hover:bg-tertiary/40"
                aria-label={t("chat.composer.stopStreaming")}
              >
                <Square className="h-3.5 w-3.5" />
              </button>
            ) : (
              <button
                onClick={submit}
                disabled={disabled || awaitingPendingQuestion || (!value.trim() && !awaitingClarification)}
                className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-lg text-white transition disabled:opacity-40 ${
                  awaitingClarification ? "bg-success hover:bg-success-hover" : "bg-ink hover:bg-ink/90"
                }`}
                aria-label={awaitingClarification ? t("chat.composer.sendClarification") : t("chat.composer.sendMessage")}
              >
                <SendHorizonal className="h-4 w-4" />
              </button>
            )}
          </div>
        </div>

        <div className="mt-2 flex items-center justify-between px-1">
          <p className="text-[11px] text-tertiary">
            {t("chat.composer.pressToFocus")} <kbd className="rounded-md border border-line bg-card px-1.5 py-0.5 font-mono text-[10px] text-tertiary">/</kbd> {t("chat.composer.toFocus")} · <kbd className="rounded-md border border-line bg-card px-1.5 py-0.5 font-mono text-[10px] text-tertiary">Enter</kbd> {t("chat.composer.toSend")}
          </p>
          <span className={`text-[11px] font-mono tabular-nums transition ${
            value.length > 3000 ? "text-warning" : "text-tertiary"
          }`}>
            {value.length.toLocaleString()}
          </span>
        </div>
        <p className="mt-1 text-center text-[11px] text-tertiary">
          {t("chat.composer.disclaimer")}
        </p>
      </div>
    </div>
  );
}

import { useEffect, useId, useRef, useState, type RefObject } from "react";
import { createPortal } from "react-dom";
import { useTranslation } from "react-i18next";
import { AlertTriangle, AtSign, Check, Loader2, Paperclip, RotateCw, SendHorizonal, Square, X } from "lucide-react";

import type { Agent } from "@/lib/api";
import type { ChatAttachment, ChatUploadLimits, PreparedAttachment } from "@/pages/chat/api";

type ComposerFileStatus = "uploading" | "processing" | "ready" | "failed";

interface ComposerFile {
  key: number;
  file: File;
  status: ComposerFileStatus;
  attachment?: PreparedAttachment;
  /** Set once the upload POST succeeded; lets a timed-out retry resume
   * polling the same attachment instead of uploading a duplicate. */
  attachmentId?: string;
  error?: string;
  retryable: boolean;
}

const POLL_INTERVAL_MS = 1_500;
const POLL_TIMEOUT_MS = 240_000;
const ACCEPTED_FILES = ".pdf,.docx,.doc,.txt,.md,.csv,.xlsx,.xls,.jpg,.jpeg,.png,.webp";

interface ComposerProps {
  agents: Agent[];
  selectedAgent: string;
  disabled: boolean;
  streaming: boolean;
  focusKey: number;
  onSend: (content: string, agent: string | null, attachments: PreparedAttachment[]) => void;
  onStop: () => void;
  uploadLimits: ChatUploadLimits;
  ensureConversation: () => Promise<string>;
  uploadFile: (conversationId: string, file: File) => Promise<ChatAttachment>;
  pollAttachment: (conversationId: string, attachmentId: string) => Promise<ChatAttachment>;
  /** Bumped by the parent when the user switches conversations or starts a
   * new chat. Staged files are dropped on change so attachments uploaded
   * under one conversation are never sent on another. */
  conversationEpoch: number;
  awaitingClarification?: boolean;
  onClarificationResponse?: (answer: string) => void;
  /** A pending ask_user question is unanswered -- the composer is locked
   * except for the question card's own controls until it's resolved. */
  awaitingPendingQuestion?: boolean;
  /** Limit drops to this chat pane; standalone composers use their own area. */
  dropTargetRef?: RefObject<HTMLElement | null>;
}

export default function Composer({
  agents,
  selectedAgent,
  disabled,
  streaming,
  focusKey,
  onSend,
  onStop,
  uploadLimits,
  ensureConversation,
  uploadFile,
  pollAttachment,
  conversationEpoch,
  awaitingClarification,
  onClarificationResponse,
  awaitingPendingQuestion,
  dropTargetRef,
}: ComposerProps) {
  const { t } = useTranslation();
  const mentionListId = useId();
  const [value, setValue] = useState("");
  const [forcedAgent, setForcedAgent] = useState<string | null>(null);
  const [mentionQuery, setMentionQuery] = useState<string | null>(null);
  const [highlighted, setHighlighted] = useState(0);
  const [files, setFiles] = useState<ComposerFile[]>([]);
  const [submitting, setSubmitting] = useState(false);
  const [draggingFiles, setDraggingFiles] = useState(false);
  const [dropError, setDropError] = useState("");
  const composerRef = useRef<HTMLDivElement>(null);
  const dragDepthRef = useRef(0);
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const nextKeyRef = useRef(0);
  // In-flight upload/extraction promise per chip key. Submit awaits these so
  // a file attached moments ago still lands on the message without blocking
  // the user while they type.
  const uploadsRef = useRef(new Map<number, Promise<PreparedAttachment | null>>());
  const activeAgentSlug = forcedAgent ?? selectedAgent;
  const activeAgent = agents.find((a) => a.slug === activeAgentSlug);
  const canUpload =
    !!activeAgent &&
    activeAgent.allow_uploads !== false &&
    activeAgent.agent_type !== "deep_research" &&
    uploadLimits.enabled;
  const canAttach = canUpload && !disabled && !submitting && !awaitingPendingQuestion && !awaitingClarification;

  useEffect(() => {
    setDropError("");
    setDraggingFiles(false);
    dragDepthRef.current = 0;
  }, [canAttach, conversationEpoch]);

  useEffect(() => {
    const target = dropTargetRef?.current ?? composerRef.current;
    if (!target) return;
    const hasFiles = (event: DragEvent) => Array.from(event.dataTransfer?.types ?? []).includes("Files");
    function enter(event: DragEvent) {
      if (!hasFiles(event)) return;
      event.preventDefault();
      dragDepthRef.current += 1;
      setDraggingFiles(true);
    }
    function over(event: DragEvent) {
      if (!hasFiles(event)) return;
      event.preventDefault();
      if (event.dataTransfer) event.dataTransfer.dropEffect = canAttach ? "copy" : "none";
    }
    function leave(event: DragEvent) {
      if (!hasFiles(event)) return;
      dragDepthRef.current = Math.max(0, dragDepthRef.current - 1);
      if (!dragDepthRef.current) setDraggingFiles(false);
    }
    function reset() {
      dragDepthRef.current = 0;
      setDraggingFiles(false);
    }
    function drop(event: DragEvent) {
      if (!hasFiles(event)) return;
      // Stop the browser from opening the document, including when uploads
      // are unavailable. Text and link drags retain their normal behavior.
      event.preventDefault();
      event.stopPropagation();
      reset();
      if (!canAttach) {
        setDropError(t("chat.composer.dropUnavailable"));
        return;
      }
      addFiles(Array.from(event.dataTransfer?.files ?? []));
      textareaRef.current?.focus();
    }
    target.addEventListener("dragenter", enter);
    target.addEventListener("dragover", over);
    target.addEventListener("dragleave", leave);
    target.addEventListener("drop", drop);
    window.addEventListener("dragend", reset);
    window.addEventListener("blur", reset);
    return () => {
      target.removeEventListener("dragenter", enter);
      target.removeEventListener("dragover", over);
      target.removeEventListener("dragleave", leave);
      target.removeEventListener("drop", drop);
      window.removeEventListener("dragend", reset);
      window.removeEventListener("blur", reset);
    };
  });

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
    if (!window.matchMedia?.("(pointer: coarse)").matches) textareaRef.current?.focus();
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
      uploadsRef.current.clear();
      if (fileInputRef.current) fileInputRef.current.value = "";
    }
  }, [canUpload, files.length]);

  // Drop staged files when the user opens a different conversation or starts
  // a new chat; their uploads are bound to the old conversation server-side.
  const epochRef = useRef(conversationEpoch);
  useEffect(() => {
    if (epochRef.current === conversationEpoch) return;
    epochRef.current = conversationEpoch;
    setFiles([]);
    uploadsRef.current.clear();
  }, [conversationEpoch]);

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

  function patchFile(key: number, patch: Partial<ComposerFile>) {
    setFiles((prev) => prev.map((f) => (f.key === key ? { ...f, ...patch } : f)));
  }

  function handleFileChange(e: React.ChangeEvent<HTMLInputElement>) {
    const picked = Array.from(e.currentTarget.files ?? []);
    e.currentTarget.value = "";
    if (canAttach) addFiles(picked);
  }

  function addFiles(picked: File[]) {
    if (picked.length === 0) return;
    setDropError("");
    const maxBytes = uploadLimits.max_file_size_mb * 1024 * 1024;
    // Chips and the accepted set are computed here, not inside the setFiles
    // updater: updaters are not guaranteed to run synchronously (and run
    // twice under StrictMode), so collecting side effects there can drop the
    // upload kickoff or double it.
    const chips: ComposerFile[] = [];
    const accepted: { key: number; file: File }[] = [];
    let count = files.length;
    for (const file of picked) {
      const key = nextKeyRef.current++;
      if (count >= uploadLimits.max_files_per_message) {
        chips.push({
          key,
          file,
          status: "failed",
          retryable: false,
          error: t("chat.composer.tooManyFiles", { max: uploadLimits.max_files_per_message }),
        });
      } else if (!ACCEPTED_FILES.split(",").some(extension => file.name.toLowerCase().endsWith(extension))) {
        chips.push({ key, file, status: "failed", retryable: false, error: t("chat.composer.unsupportedFile") });
      } else if (file.size > maxBytes) {
        chips.push({
          key,
          file,
          status: "failed",
          retryable: false,
          error: t("chat.composer.fileTooLarge", { max: uploadLimits.max_file_size_mb }),
        });
      } else {
        chips.push({ key, file, status: "uploading", retryable: true });
        accepted.push({ key, file });
      }
      count++;
    }
    setFiles((prev) => [...prev, ...chips]);
    if (accepted.length > 0) void startUploads(accepted);
  }

  // Kick off uploads immediately at attach time so the file is usually ready
  // before the user finishes typing. Uploads need a conversation id, so the
  // first attach on a fresh draft creates the conversation up front.
  async function startUploads(entries: { key: number; file: File }[]) {
    const convPromise = ensureConversation();
    for (const { key, file } of entries) {
      uploadsRef.current.set(
        key,
        convPromise
          .then((conversationId) => uploadOne(key, conversationId, file))
          .catch((err) => {
            patchFile(key, {
              status: "failed",
              error: err instanceof Error ? err.message : t("chat.composer.uploadFailed"),
              retryable: true,
            });
            return null;
          })
      );
    }
  }

  function removeFile(key: number) {
    uploadsRef.current.delete(key);
    setFiles((prev) => prev.filter((f) => f.key !== key));
  }

  async function pollUntilDone(conversationId: string, attachmentId: string): Promise<ChatAttachment> {
    const deadline = Date.now() + POLL_TIMEOUT_MS;
    while (Date.now() < deadline) {
      await new Promise((r) => setTimeout(r, POLL_INTERVAL_MS));
      const att = await pollAttachment(conversationId, attachmentId);
      if (att.extraction_status !== "extracting") return att;
    }
    throw new Error(t("chat.composer.extractionTimeout"));
  }

  function markReady(key: number, att: ChatAttachment): PreparedAttachment {
    const prepared: PreparedAttachment = {
      id: att.id,
      filename: att.filename,
      extractedText: att.extracted_text,
      extractionStatus: att.extraction_status ?? null,
    };
    patchFile(key, { status: "ready", attachment: prepared });
    return prepared;
  }

  async function uploadOne(key: number, conversationId: string, file: File): Promise<PreparedAttachment | null> {
    patchFile(key, { status: "uploading", error: undefined });
    try {
      let att = await uploadFile(conversationId, file);
      if (att.extraction_status === "extracting") {
        patchFile(key, { status: "processing", attachmentId: att.id });
        att = await pollUntilDone(conversationId, att.id);
      }
      if (att.extraction_status === "failed") {
        patchFile(key, {
          status: "failed",
          attachmentId: undefined,
          error: t("chat.composer.extractionFailed"),
          retryable: true,
        });
        return null;
      }
      return markReady(key, att);
    } catch (err) {
      patchFile(key, {
        status: "failed",
        error: err instanceof Error ? err.message : t("chat.composer.uploadFailed"),
        retryable: true,
      });
      return null;
    }
  }

  async function retryOne(key: number, item: ComposerFile): Promise<PreparedAttachment | null> {
    const conversationId = await ensureConversation();
    // A chip that already uploaded only needs its extraction polled again;
    // re-uploading would create a duplicate attachment and extraction job.
    if (!item.attachmentId) {
      return uploadOne(key, conversationId, item.file);
    }
    patchFile(key, { status: "processing", error: undefined });
    try {
      const att = await pollUntilDone(conversationId, item.attachmentId);
      if (att.extraction_status === "failed") {
        patchFile(key, {
          status: "failed",
          attachmentId: undefined,
          error: t("chat.composer.extractionFailed"),
          retryable: true,
        });
        return null;
      }
      return markReady(key, att);
    } catch (err) {
      patchFile(key, {
        status: "failed",
        error: err instanceof Error ? err.message : t("chat.composer.uploadFailed"),
        retryable: true,
      });
      return null;
    }
  }

  function retryFile(key: number) {
    const item = files.find((f) => f.key === key);
    if (!item?.retryable || submitting) return;
    uploadsRef.current.set(
      key,
      retryOne(key, item).catch((err) => {
        patchFile(key, {
          status: "failed",
          error: err instanceof Error ? err.message : t("chat.composer.uploadFailed"),
          retryable: true,
        });
        return null;
      })
    );
  }

  const hasFailed = files.some((f) => f.status === "failed");
  const filesOnlyNoText = files.length > 0 && !value.trim();

  async function submit() {
    const content = value.trim();
    const staged = canUpload ? files : [];
    if (!content || disabled || submitting || awaitingPendingQuestion || hasFailed) return;
    if (awaitingClarification && onClarificationResponse) {
      onClarificationResponse(content);
      setValue("");
      setFiles([]);
      setMentionQuery(null);
      return;
    }

    setSubmitting(true);
    try {
      // Uploads started at attach time; submit just awaits whatever is still
      // in flight. A null result means that chip already shows a failed state
      // with retry/remove controls, so the send simply holds.
      const results = await Promise.all(
        staged.map((f) =>
          f.attachment
            ? Promise.resolve(f.attachment)
            : (uploadsRef.current.get(f.key) ?? Promise.resolve(null))
        )
      );
      if (results.some((r) => r === null)) return;
      onSend(content, forcedAgent, results as PreparedAttachment[]);
      setValue("");
      setFiles([]);
      setMentionQuery(null);
      uploadsRef.current.clear();
    } finally {
      setSubmitting(false);
    }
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

    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing && !window.matchMedia?.("(pointer: coarse)").matches) {
      e.preventDefault();
      void submit();
    }
  }

  return (
    <div ref={composerRef} data-testid="chat-composer" className="chat-composer relative shrink-0 border-t border-line bg-app-surface px-2 py-2 sm:px-8 sm:py-4">
      {draggingFiles && createPortal(
        <div className="pointer-events-none absolute inset-0 z-30 flex items-center justify-center rounded-xl border-2 border-dashed border-brand bg-card/95 p-4 text-center" role="status">
          <div><Paperclip aria-hidden="true" className="mx-auto mb-3 h-8 w-8 text-brand" /><p className="text-base font-medium text-primary">{t(canAttach ? "chat.composer.dropFiles" : "chat.composer.dropUnavailable")}</p></div>
        </div>, dropTargetRef?.current ?? composerRef.current!
      )}
      <div className="relative mx-auto max-w-[940px]">
        {dropError && <p role="alert" className="mb-2 text-sm text-danger">{dropError}</p>}
        <p className="sr-only" role="status" aria-live="polite" aria-atomic="true">{files.map((file) => `${file.file.name}: ${t(`a11y.upload.${file.status}`)}`).join(". ")}</p>
        <p className="sr-only" role="alert" aria-atomic="true">{files.filter((file) => file.status === "failed").map((file) => `${file.file.name}: ${file.error ?? t("a11y.upload.failed")}`).join(". ")}</p>
        {mentionQuery !== null && suggestions.length > 0 && (
          <div id={mentionListId} role="listbox" aria-label={t("chat.composer.callAgent")} className="absolute bottom-full left-0 mb-2 max-h-[40dvh] w-72 max-w-full overflow-y-auto rounded-xl border border-line bg-popover shadow-2xl">
            {suggestions.map((a, i) => (
              <button
                key={a.slug}
                id={`${mentionListId}-${i}`} role="option" aria-selected={i === highlighted} tabIndex={-1}
                onClick={() => pickAgent(a.slug)}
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
              {files.map((item) => (
                <span
                  key={item.key}
                  title={item.error ?? item.file.name}
                  className={`inline-flex items-center gap-1.5 rounded-md border px-2 py-0.5 text-xs ${
                    item.status === "failed"
                      ? "border-red-300 bg-red-50 text-red-700 dark:border-red-800 dark:bg-red-950 dark:text-red-300"
                      : "border-line bg-hover text-secondary"
                  }`}
                >
                  {item.status === "failed" ? (
                    <AlertTriangle className="h-3 w-3" />
                  ) : item.status === "ready" ? (
                    <Check className="h-3 w-3 text-success" />
                  ) : (
                    <Loader2 className="h-3 w-3 animate-spin text-tertiary" />
                  )}
                  <span className="max-w-[120px] truncate sm:max-w-[240px]">{item.file.name}</span>
                  {item.status === "processing" && (
                    <span className="text-tertiary">{t("chat.composer.processing")}</span>
                  )}
                  {item.status === "failed" && item.retryable && (
                    <button
                      onClick={() => void retryFile(item.key)}
                      disabled={submitting}
                      className="ml-0.5 text-red-600 hover:text-red-800 disabled:opacity-40"
                      aria-label={t("chat.composer.retryUpload")}
                      title={t("chat.composer.retryUpload")}
                    >
                      <RotateCw className="h-3 w-3" />
                    </button>
                  )}
                  <button
                    onClick={() => removeFile(item.key)}
                    disabled={submitting}
                    className={`ml-0.5 disabled:opacity-40 ${
                      item.status === "failed" ? "text-red-600 hover:text-red-800" : "text-tertiary hover:text-secondary"
                    }`}
                    aria-label={t("chat.composer.removeFile")}
                  >
                    <X className="h-3 w-3" />
                  </button>
                </span>
              ))}
            </div>
          )}

          <div className="flex flex-wrap items-end gap-2 px-3 py-2.5 sm:flex-nowrap">
            {canUpload && (
              <>
                <input
                  ref={fileInputRef}
                  type="file"
                  aria-label={t("chat.composer.attachFile")}
                  multiple
                  accept={ACCEPTED_FILES}
                  onChange={handleFileChange}
                  className="hidden"
                />
                <button
                  onClick={() => fileInputRef.current?.click()}
                  disabled={!canAttach}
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
              aria-label={t("chat.composer.messagePlaceholder")}
              aria-autocomplete="list"
              aria-controls={mentionQuery !== null && suggestions.length > 0 ? mentionListId : undefined}
              aria-activedescendant={mentionQuery !== null && suggestions.length > 0 ? `${mentionListId}-${highlighted}` : undefined}
              rows={1}
              enterKeyHint="enter"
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
              className="order-first max-h-[min(10rem,30dvh)] min-h-[24px] min-w-0 w-full basis-full resize-none bg-transparent text-base leading-6 sm:order-none sm:w-auto sm:basis-auto sm:flex-1 sm:text-sm outline-none placeholder:text-tertiary disabled:opacity-50"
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
              className="ml-auto flex h-8 w-8 shrink-0 items-center justify-center text-secondary transition hover:bg-hover hover:text-primary disabled:opacity-40 sm:ml-0"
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
                onClick={() => void submit()}
                disabled={
                  disabled ||
                  submitting ||
                  awaitingPendingQuestion ||
                  hasFailed ||
                  (!value.trim() && !awaitingClarification)
                }
                className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-lg text-white transition disabled:opacity-40 ${
                  awaitingClarification ? "bg-success-action hover:bg-success-action" : "bg-ink hover:bg-ink/90"
                }`}
                aria-label={awaitingClarification ? t("chat.composer.sendClarification") : t("chat.composer.sendMessage")}
              >
                {submitting ? <Loader2 className="h-4 w-4 animate-spin" /> : <SendHorizonal className="h-4 w-4" />}
              </button>
            )}
          </div>
        </div>

        {hasFailed ? (
          <p className="mt-2 px-1 text-[11px] text-red-600 dark:text-red-400">
            {t("chat.composer.fixFailedAttachments")}
          </p>
        ) : filesOnlyNoText ? (
          <p className="mt-2 px-1 text-[11px] text-tertiary">
            {t("chat.composer.attachmentsNeedMessage")}
          </p>
        ) : null}
        <div className="mt-2 flex items-center justify-end px-1 sm:justify-between">
          <p className="hidden text-[11px] text-tertiary sm:block">
            {t("chat.composer.pressToFocus")} <kbd className="rounded-md border border-line bg-card px-1.5 py-0.5 font-mono text-[10px] text-tertiary">/</kbd> {t("chat.composer.toFocus")} · <kbd className="rounded-md border border-line bg-card px-1.5 py-0.5 font-mono text-[10px] text-tertiary">Enter</kbd> {t("chat.composer.toSend")}
          </p>
          <span className={`text-[11px] font-mono tabular-nums transition ${
            value.length > 3000 ? "text-warning" : "text-tertiary"
          }`}>
            {value.length.toLocaleString()}
          </span>
        </div>
        <p className="hidden mt-1 text-center text-[11px] text-tertiary sm:block">
          {t("chat.composer.disclaimer")}
        </p>
      </div>
    </div>
  );
}

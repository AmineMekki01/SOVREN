import ProjectCodingCard from "../coding/ProjectCodingCard";
import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { useTranslation } from "react-i18next";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import {
  ArrowUpRight,
  Bookmark,
  ChevronRight,
  FileText,
  Folder,
  LockKeyhole,
  MessageSquare,
  Pencil,
  Plus,
  Search,
  Settings2,
  Trash2,
} from "lucide-react";
import Button from "@/components/ui/Button";
import Input from "@/components/ui/Input";
import Textarea from "@/components/ui/Textarea";
import Modal from "@/components/ui/Modal";
import { api } from "@/lib/api";
import {
  chatUrlTransform,
  openContentWindow,
  safeDocumentUrl,
} from "../externalContent";
import type {
  ProjectFile,
  Conversation,
  ConversationFolder,
  Project,
  ProjectMemory,
} from "../api";

/** Keep collapsed excerpts readable without parsing or displaying whole reports. */
function preview(content: string): string {
  return content
    .replace(/```[\s\S]*?```/g, " ")
    .replace(/!?\[([^\]]*)\]\([^)]*\)/g, "$1")
    .replace(/^[\s#>|*-]+/gm, "")
    .replace(/[*_`~|]/g, "")
    .replace(/\s+/g, " ")
    .trim();
}

function ProjectText({ children }: { children: string }) {
  const { t } = useTranslation();
  return (
    <div className="space-y-3 break-words text-sm leading-relaxed text-secondary [&_h1]:font-semibold [&_h1]:text-primary [&_h2]:font-semibold [&_h2]:text-primary [&_h3]:font-medium [&_li]:my-1 [&_ol]:list-decimal [&_ol]:pl-5 [&_ul]:list-disc [&_ul]:pl-5 [&_strong]:font-semibold [&_strong]:text-primary [&_code]:rounded [&_code]:bg-hover [&_code]:px-1 [&_pre]:overflow-x-auto [&_pre]:rounded-lg [&_pre]:bg-hover [&_pre]:p-3">
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        urlTransform={chatUrlTransform}
        components={{
          img: () => null,
          a: ({ href, children }) => {
            const url = safeDocumentUrl(href);
            return url ? (
              <a
                href={url}
                target="_blank"
                rel="noopener noreferrer"
                referrerPolicy="no-referrer"
                className="text-brand underline underline-offset-2"
              >
                {children}
              </a>
            ) : (
              <span>{children}</span>
            );
          },
          table: ({ children }) => (
            <div
              role="region"
              aria-label={t("projects.dataTable")}
              tabIndex={0}
              className="max-w-full overflow-x-auto rounded-lg border border-line"
            >
              <table className="w-full text-left text-xs [&_th]:whitespace-nowrap [&_th]:bg-hover [&_th]:px-3 [&_th]:py-2 [&_td]:border-t [&_td]:border-line [&_td]:px-3 [&_td]:py-2">
                {children}
              </table>
            </div>
          ),
        }}
      >
        {children}
      </ReactMarkdown>
    </div>
  );
}

function ContextSection({
  title,
  content,
}: {
  title: string;
  content: string;
}) {
  const { t } = useTranslation();
  const [expanded, setExpanded] = useState(false);
  const contentId = useId();
  const text = preview(content);
  return (
    <section className="space-y-2.5 border-t border-line px-4 py-4 first:border-t-0 sm:px-5">
      <h3 className="text-sm font-semibold text-primary">{title}</h3>
      {expanded ? (
        <div
          id={contentId}
          role="region"
          aria-label={title}
          tabIndex={0}
          className="max-h-80 overflow-y-auto pr-1"
        >
          <ProjectText>{content}</ProjectText>
        </div>
      ) : (
        <p
          id={contentId}
          className="break-words text-sm leading-relaxed text-secondary"
        >
          {text
            ? text.length > 240
              ? `${text.slice(0, 240).trimEnd()}…`
              : text
            : t("projects.none")}
        </p>
      )}
      {content && (
        <button
          onClick={() => setExpanded(!expanded)}
          aria-expanded={expanded}
          aria-controls={contentId}
          aria-label={`${t(expanded ? "projects.showLess" : "projects.readFull")} ${title}`}
          className="min-h-9 text-xs font-medium text-brand hover:underline"
        >
          {t(expanded ? "projects.showLess" : "projects.readFull")}
        </button>
      )}
    </section>
  );
}

function MemoryExcerpt({
  memory,
  busy,
  onEdit,
  onRemove,
}: {
  memory: ProjectMemory;
  busy: boolean;
  onEdit: () => void;
  onRemove: () => void;
}) {
  const { t } = useTranslation();
  const [expanded, setExpanded] = useState(false);
  const text = preview(memory.content);
  const title =
    memory.source_title ||
    t(
      memory.source_conversation_id
        ? "projects.sourceChat"
        : "projects.curated",
    );
  return (
    <li className="min-w-0 space-y-2.5 py-4 first:pt-0 last:pb-0">
      <div className="flex min-w-0 items-start gap-2">
        {memory.source_conversation_id ? (
          <MessageSquare
            aria-hidden="true"
            className="mt-0.5 h-4 w-4 shrink-0 text-secondary"
          />
        ) : (
          <Bookmark
            aria-hidden="true"
            className="mt-0.5 h-4 w-4 shrink-0 text-brand"
          />
        )}
        <div className="min-w-0 flex-1">
          <p className="break-words text-sm font-medium text-primary">
            {title}
          </p>
          <p className="mt-0.5 text-xs text-secondary">
            {t(
              memory.source_conversation_id
                ? "projects.chatExcerpt"
                : "projects.savedDecision",
            )}
          </p>
        </div>
      </div>
      {expanded ? (
        <div className="min-w-0 rounded-lg border border-line bg-hover/40 p-3">
          <ProjectText>{memory.content}</ProjectText>
        </div>
      ) : (
        <p className="break-words text-sm leading-relaxed text-secondary">
          {text.length > 190 ? `${text.slice(0, 190).trimEnd()}…` : text}
        </p>
      )}
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs">
        <button
          onClick={() => setExpanded(!expanded)}
          aria-expanded={expanded}
          className="min-h-9 text-secondary hover:text-primary"
        >
          {t(expanded ? "projects.showLess" : "projects.viewExcerpt")}
        </button>
        {memory.source_conversation_id && (
          <Link
            to={`/${memory.source_conversation_id}`}
            className="inline-flex min-h-9 items-center gap-1 text-secondary hover:text-primary"
          >
            {t("projects.sourceChat")}
            <ArrowUpRight aria-hidden="true" className="h-3 w-3" />
          </Link>
        )}
        <button
          onClick={onEdit}
          className="inline-flex min-h-9 items-center gap-1 text-secondary hover:text-primary"
        >
          <Pencil aria-hidden="true" className="h-3 w-3" />
          {t("projects.edit")}
        </button>
        <button
          disabled={busy}
          onClick={onRemove}
          className="ml-auto inline-flex min-h-9 items-center gap-1 text-secondary hover:text-danger disabled:opacity-50"
        >
          <Trash2 aria-hidden="true" className="h-3 w-3" />
          {t("projects.remove")}
        </button>
      </div>
    </li>
  );
}

function PanelHeading({
  children,
  count,
  action,
}: {
  children: ReactNode;
  count?: number;
  action?: ReactNode;
}) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-4 sm:px-5">
      <h2 className="flex items-center gap-2 text-sm font-semibold text-primary">
        {children}
        {count !== undefined && (
          <span className="rounded-md bg-hover px-1.5 py-0.5 text-xs font-normal text-secondary">
            {count}
          </span>
        )}
      </h2>
      {action}
    </div>
  );
}

export default function ProjectWorkspace({
  project,
  conversations,
  onNew,
  onSettings,
  onDelete,
  folders = [],
  folderId,
  onFolderSelect,
  onCreateFolder,
  onRenameFolder,
  onDeleteFolder,
}: {
  project: Project;
  conversations: Conversation[];
  onNew: (folderId?: string) => void;
  onSettings: () => void;
  onDelete: () => Promise<void>;
  folders?: ConversationFolder[];
  folderId?: string | null;
  onFolderSelect?: (folderId: string | null) => void;
  onCreateFolder?: () => void;
  onRenameFolder?: (folder: ConversationFolder) => void;
  onDeleteFolder?: (id: string) => Promise<void>;
}) {
  const { t, i18n } = useTranslation();
  const [files, setFiles] = useState<ProjectFile[]>([]);
  const [memories, setMemories] = useState<ProjectMemory[]>([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [loaded, setLoaded] = useState(false);
  const [memoryQuery, setMemoryQuery] = useState("");
  const [filter, setFilter] = useState<"all" | "saved" | "chats">("all");
  const [visibleCount, setVisibleCount] = useState(5);
  const [editor, setEditor] = useState<{ id?: string; content: string } | null>(
    null,
  );
  const editorRef = useRef<HTMLTextAreaElement>(null);
  const [confirmation, setConfirmation] = useState<{
    text: string;
    action: () => Promise<void>;
    refreshAfter?: boolean;
  } | null>(null);
  const allChats = conversations.filter(
    (conversation) => conversation.project_id === project.id,
  );
  const projectFolders = folders.filter(
    (folder) => folder.project_id === project.id,
  );
  const selectedFolder = projectFolders.find(
    (folder) => folder.id === folderId,
  );
  const view = selectedFolder?.id ?? (folderId === "none" ? "none" : "all");
  const projectChats = allChats.filter(
    (conversation) =>
      view === "all" ||
      (view === "none"
        ? !conversation.folder_id
        : conversation.folder_id === view),
  );
  const filtered = memories.filter(
    (memory) =>
      filter === "all" ||
      (filter === "saved"
        ? !memory.source_conversation_id
        : !!memory.source_conversation_id),
  );
  const visibleMemories = filtered.slice(0, visibleCount);
  const date = (value: string) => {
    const parsed = new Date(value);
    return Number.isNaN(parsed.getTime())
      ? ""
      : new Intl.DateTimeFormat(i18n.language || "en", {
          month: "short",
          day: "numeric",
        }).format(parsed);
  };
  async function refresh() {
    const [f, m] = await Promise.all([
      api.listProjectFiles(project.id),
      api.listProjectMemory(project.id, memoryQuery || undefined),
    ]);
    setFiles(f);
    setMemories(m);
    setLoaded(true);
  }
  async function perform(action: () => Promise<void>, refreshAfter = true) {
    setBusy(true);
    setError("");
    try {
      await action();
      if (refreshAfter) await refresh();
      return true;
    } catch (e) {
      setError(e instanceof Error ? e.message : t("projects.failed"));
      return false;
    } finally {
      setBusy(false);
    }
  }
  useEffect(() => {
    let disposed = false;
    Promise.all([
      api.listProjectFiles(project.id),
      api.listProjectMemory(project.id),
    ])
      .then(([f, m]) => {
        if (!disposed) {
          setFiles(f);
          setMemories(m);
          setLoaded(true);
        }
      })
      .catch((e) => {
        if (!disposed)
          setError(e instanceof Error ? e.message : t("projects.failed"));
      });
    return () => {
      disposed = true;
    };
  }, [project.id]);
  const extracting = files.some((file) =>
    ["pending", "extracting", "processing"].includes(
      file.extraction_status ?? "",
    ),
  );
  useEffect(() => {
    if (!extracting) return;
    let disposed = false;
    const timer = setTimeout(() => {
      api
        .listProjectFiles(project.id)
        .then((rows) => {
          if (!disposed) setFiles(rows);
        })
        .catch((e) => {
          if (!disposed)
            setError(e instanceof Error ? e.message : t("projects.failed"));
        });
    }, 3000);
    return () => {
      disposed = true;
      clearTimeout(timer);
    };
  }, [project.id, files, extracting]);
  async function download(file: ProjectFile) {
    let target: Window | undefined;
    try {
      target = openContentWindow(t("projects.opening"));
      const result = await api.downloadProjectFile(project.id, file.id);
      const url = safeDocumentUrl(result.url);
      if (!url) throw new Error(t("projects.failed"));
      target.location.replace(url);
    } catch (e) {
      target?.close();
      setError(e instanceof Error ? e.message : t("projects.failed"));
    }
  }
  const upload = (
    <label className="inline-flex min-h-10 cursor-pointer items-center gap-1.5 rounded-lg border border-line bg-card px-2.5 text-xs font-medium text-primary hover:bg-hover focus-within:ring-2 focus-within:ring-brand sm:min-h-8">
      <Plus aria-hidden="true" className="h-3.5 w-3.5" />
      {t("projects.upload")}
      <input
        type="file"
        multiple
        disabled={busy}
        className="sr-only"
        onChange={(e) => {
          const selected = Array.from(e.target.files ?? []);
          e.target.value = "";
          void perform(async () => {
            for (const file of selected)
              await api.uploadProjectFile(project.id, file);
          });
        }}
      />
    </label>
  );

  return (
    <section
      className="min-h-0 min-w-0 flex-1 overflow-y-auto px-4 py-6 sm:px-6 sm:py-8 lg:px-8"
      aria-label={t("projects.workspace")}
    >
      <div className="mx-auto max-w-6xl space-y-6">
        <header className="flex flex-wrap items-start justify-between gap-4">
          <div className="min-w-0 max-w-3xl">
            <div className="mb-2 flex items-center gap-2 text-xs text-secondary">
              <Folder aria-hidden="true" className="h-4 w-4" />
              {t("projects.workspace")}
              <span aria-hidden="true">/</span>
              <LockKeyhole aria-hidden="true" className="h-3 w-3" />
              {t("projects.privateLabel")}
            </div>
            <h1 className="break-words text-2xl font-semibold tracking-tight text-primary sm:text-3xl">
              {project.name}
            </h1>
            <p className="mt-2 text-sm text-secondary">
              {t("projects.overviewHint")}
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            <Button onClick={onSettings} className="min-h-10">
              <Settings2 aria-hidden="true" className="h-4 w-4" />
              {t("projects.settings")}
            </Button>
            <Button
              onClick={() => onNew(selectedFolder?.id)}
              variant="primary"
              className="min-h-10"
            >
              <Plus aria-hidden="true" className="h-4 w-4" />
              {t("projects.newChat")}
            </Button>
          </div>
        </header>
        {error && !editor && !confirmation && (
          <p
            role="alert"
            className="rounded-lg bg-danger-soft px-4 py-3 text-sm text-danger"
          >
            {error}
          </p>
        )}
        <p role="status" className="sr-only">
          {busy ? t("projects.working") : !loaded ? t("projects.loading") : ""}
        </p>
        <div className="grid min-w-0 items-start gap-5 xl:grid-cols-[minmax(0,1fr)_360px]">
          <section className="min-w-0 rounded-xl border border-line bg-card xl:col-start-1 xl:row-start-1">
            <PanelHeading
              count={projectChats.length}
              action={
                onCreateFolder && (
                  <Button
                    onClick={onCreateFolder}
                    size="sm"
                    className="min-h-10 sm:min-h-8"
                  >
                    <Plus aria-hidden="true" className="h-3.5 w-3.5" />
                    {t("projects.createFolder")}
                  </Button>
                )
              }
            >
              {selectedFolder?.name || t("projects.chats")}
            </PanelHeading>
            {onFolderSelect && (
              <div className="flex flex-wrap items-center gap-2 border-t border-line px-4 py-3 sm:px-5">
                <label className="min-w-0 flex-1">
                  <span className="sr-only">{t("projects.chatView")}</span>
                  <select
                    value={view}
                    onChange={(event) =>
                      onFolderSelect(
                        event.target.value === "all"
                          ? null
                          : event.target.value,
                      )
                    }
                    className="min-h-10 w-full min-w-0 rounded-lg border border-line bg-card px-3 text-sm text-primary"
                  >
                    <option value="all">{t("projects.allChats")}</option>
                    <option value="none">{t("projects.otherChats")}</option>
                    {projectFolders.map((folder) => (
                      <option key={folder.id} value={folder.id}>
                        {folder.name}
                      </option>
                    ))}
                  </select>
                </label>
                {selectedFolder && onRenameFolder && (
                  <Button
                    icon
                    onClick={() => onRenameFolder(selectedFolder)}
                    aria-label={t("projects.renameFolder")}
                  >
                    <Pencil aria-hidden="true" className="h-3.5 w-3.5" />
                  </Button>
                )}
                {selectedFolder && onDeleteFolder && (
                  <Button
                    icon
                    variant="danger"
                    aria-label={t("chat.sidebar.deleteFolder")}
                    onClick={() =>
                      setConfirmation({
                        text: t("projects.deleteFolderHint"),
                        action: async () => {
                          await onDeleteFolder(selectedFolder.id);
                          onFolderSelect(null);
                        },
                      })
                    }
                  >
                    <Trash2 aria-hidden="true" className="h-3.5 w-3.5" />
                  </Button>
                )}
              </div>
            )}
            {projectChats.length ? (
              <ul className="divide-y divide-line border-t border-line">
                {projectChats.map((chat) => (
                  <li key={chat.id}>
                    <Link
                      to={`/${chat.id}`}
                      className="group flex min-w-0 items-center gap-3 px-4 py-4 transition-colors hover:bg-hover sm:px-5"
                    >
                      <MessageSquare
                        aria-hidden="true"
                        className="h-4 w-4 shrink-0 text-secondary"
                      />
                      <div className="min-w-0 flex-1">
                        <p className="break-words text-sm font-medium text-primary">
                          {chat.title || t("projects.untitled")}
                        </p>
                        <p className="mt-1 text-xs text-secondary">
                          {view === "all" && chat.folder_id && (
                            <span>
                              {
                                projectFolders.find(
                                  (folder) => folder.id === chat.folder_id,
                                )?.name
                              }{" "}
                              ·{" "}
                            </span>
                          )}
                          {t("projects.updated")}{" "}
                          <time dateTime={chat.updated_at}>
                            {date(chat.updated_at)}
                          </time>
                        </p>
                      </div>
                      <ChevronRight
                        aria-hidden="true"
                        className="h-4 w-4 shrink-0 text-secondary group-hover:text-primary"
                      />
                    </Link>
                  </li>
                ))}
              </ul>
            ) : (
              <div className="border-t border-line px-5 py-8 text-center">
                <MessageSquare
                  aria-hidden="true"
                  className="mx-auto mb-3 h-6 w-6 text-secondary"
                />
                <p className="text-sm font-medium text-primary">
                  {t("projects.noChats")}
                </p>
                <p className="mt-1 text-xs text-secondary">
                  {t("projects.noChatsHint")}
                </p>
              </div>
            )}
          </section>
          <aside
            aria-label={t("projects.resources")}
            className="min-w-0 space-y-5 xl:col-start-2 xl:row-start-1 xl:row-span-2"
          >
            <ProjectCodingCard key={project.id} projectId={project.id} />
            <section className="min-w-0 rounded-xl border border-line bg-card">
              <PanelHeading
                action={
                  <Button
                    variant="ghost"
                    icon
                    size="sm"
                    onClick={onSettings}
                    aria-label={t("projects.settings")}
                  >
                    <Pencil aria-hidden="true" className="h-3.5 w-3.5" />
                  </Button>
                }
              >
                {t("projects.contextHeading")}
              </PanelHeading>
              <div className="border-t border-line">
                <ContextSection
                  title={t("projects.instructions")}
                  content={project.instructions}
                />
                <ContextSection
                  title={t("projects.context")}
                  content={project.context}
                />
              </div>
            </section>
            <section className="min-w-0 rounded-xl border border-line bg-card">
              <PanelHeading count={files.length} action={upload}>
                {t("projects.files")}
              </PanelHeading>
              <p className="px-4 pb-3 text-xs leading-relaxed text-secondary sm:px-5">
                {t("projects.filesHintShort")}
              </p>
              {files.length ? (
                <ul className="divide-y divide-line border-t border-line">
                  {files.map((file) => (
                    <li
                      key={file.id}
                      className="flex min-w-0 items-start gap-2 px-4 py-3 sm:px-5"
                    >
                      <FileText
                        aria-hidden="true"
                        className="mt-2 h-4 w-4 shrink-0 text-secondary"
                      />
                      <button
                        onClick={() => void download(file)}
                        className="min-h-10 min-w-0 flex-1 text-left"
                        title={t("projects.open")}
                      >
                        <span className="block break-words text-sm font-medium text-primary">
                          {file.filename}
                        </span>
                        <span className="mt-0.5 block text-xs text-secondary">
                          {Math.ceil(file.file_size / 1024)} KB{" "}
                          <span aria-hidden="true">·</span>{" "}
                          {t(
                            `projects.extraction.${file.extraction_status ?? "pending"}`,
                            {
                              defaultValue: file.extraction_status ?? "pending",
                            },
                          )}
                        </span>
                      </button>
                      <button
                        disabled={busy}
                        onClick={() =>
                          setConfirmation({
                            text: t("projects.removeFile"),
                            action: async () => {
                              await api.removeProjectFile(project.id, file.id);
                            },
                          })
                        }
                        aria-label={`${t("projects.remove")} ${file.filename}`}
                        className="flex h-10 w-8 shrink-0 items-center justify-center rounded-md text-secondary hover:bg-hover hover:text-danger disabled:opacity-50"
                      >
                        <Trash2 aria-hidden="true" className="h-3.5 w-3.5" />
                      </button>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="border-t border-line px-5 py-5 text-sm text-secondary">
                  {t("projects.noFiles")}
                </p>
              )}
            </section>
          </aside>
          <section className="min-w-0 rounded-xl border border-line bg-card xl:col-start-1 xl:row-start-2">
            <PanelHeading
              count={memories.length}
              action={
                <Button
                  onClick={() => {
                    setError("");
                    setEditor({ content: "" });
                  }}
                  size="sm"
                  className="min-h-10 sm:min-h-8"
                >
                  <Plus aria-hidden="true" className="h-3.5 w-3.5" />
                  {t("projects.add")}
                </Button>
              }
            >
              {t("projects.memory")}
            </PanelHeading>
            <div className="px-4 pb-4 sm:px-5 sm:pb-5">
              <p className="text-xs leading-relaxed text-secondary">
                {t(
                  project.memory_enabled
                    ? "projects.memoryHint"
                    : "projects.memoryOff",
                )}
              </p>
              <form
                className="mt-4 flex min-w-0 gap-2"
                onSubmit={(e) => {
                  e.preventDefault();
                  setVisibleCount(5);
                  void perform(async () => {});
                }}
              >
                <label className="relative min-w-0 flex-1">
                  <span className="sr-only">{t("projects.searchMemory")}</span>
                  <Search
                    aria-hidden="true"
                    className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-secondary"
                  />
                  <Input
                    type="search"
                    maxLength={200}
                    value={memoryQuery}
                    onChange={(e) => setMemoryQuery(e.target.value)}
                    placeholder={t("projects.searchMemory")}
                    className="h-10 pl-9"
                  />
                </label>
                <Button type="submit" disabled={busy} className="min-h-10">
                  {t("projects.search")}
                </Button>
              </form>
              <div
                role="group"
                aria-label={t("projects.memoryFilter")}
                className="mt-3 flex flex-wrap gap-1 border-b border-line pb-3"
              >
                {(["all", "saved", "chats"] as const).map((value) => (
                  <button
                    key={value}
                    aria-pressed={filter === value}
                    onClick={() => {
                      setFilter(value);
                      setVisibleCount(5);
                    }}
                    className={`min-h-10 rounded-md px-2.5 text-xs transition-colors sm:min-h-8 ${filter === value ? "bg-hover font-medium text-primary" : "text-secondary hover:bg-hover"}`}
                  >
                    {t(`projects.filter.${value}`)}
                  </button>
                ))}
              </div>
              {filtered.length ? (
                <ul className="mt-4 divide-y divide-line">
                  {visibleMemories.map((memory) => (
                    <MemoryExcerpt
                      key={memory.id}
                      memory={memory}
                      busy={busy}
                      onEdit={() => {
                        setError("");
                        setEditor({ id: memory.id, content: memory.content });
                      }}
                      onRemove={() =>
                        void perform(() =>
                          api.removeProjectMemory(project.id, memory.id),
                        )
                      }
                    />
                  ))}
                </ul>
              ) : (
                <p className="py-6 text-center text-sm text-secondary">
                  {t(loaded ? "projects.noMemory" : "projects.loading")}
                </p>
              )}
              {filtered.length > visibleCount && (
                <Button
                  onClick={() => setVisibleCount((count) => count + 5)}
                  className="mt-4 min-h-10 w-full"
                >
                  {t("projects.showMore")}
                </Button>
              )}
            </div>
          </section>
        </div>
        <footer className="flex flex-wrap items-center justify-between gap-2 border-t border-line pt-3 text-xs text-secondary">
          <span className="flex items-center gap-1.5">
            <LockKeyhole aria-hidden="true" className="h-3.5 w-3.5" />
            {t("projects.privateLabel")}
          </span>
          <button
            onClick={() =>
              setConfirmation({
                text: t("projects.deleteHint"),
                action: onDelete,
                refreshAfter: false,
              })
            }
            className="min-h-10 rounded-lg px-2 text-secondary hover:bg-danger-soft hover:text-danger"
          >
            {t("projects.delete")}
          </button>
        </footer>
      </div>
      {editor && (
        <Modal
          open
          initialFocusRef={editorRef}
          onClose={() => {
            if (!busy) setEditor(null);
          }}
          title={t(editor.id ? "projects.editMemory" : "projects.add")}
        >
          <form
            onSubmit={async (e) => {
              e.preventDefault();
              const success = await perform(async () => {
                if (editor.id)
                  await api.editProjectMemory(
                    project.id,
                    editor.id,
                    editor.content,
                  );
                else await api.addProjectMemory(project.id, editor.content);
              });
              if (success) setEditor(null);
            }}
          >
            <div className="space-y-3 p-5">
              <label className="block text-sm font-medium text-primary">
                {t("projects.fact")}
                <Textarea
                  ref={editorRef}
                  autoFocus
                  required
                  maxLength={2000}
                  rows={6}
                  value={editor.content}
                  onChange={(e) =>
                    setEditor({ ...editor, content: e.target.value })
                  }
                  className="mt-2 resize-y"
                />
              </label>
              {error && (
                <p role="alert" className="text-sm text-danger">
                  {error}
                </p>
              )}
            </div>
            <div className="flex justify-end gap-2 border-t border-line px-5 py-3">
              <Button
                type="button"
                disabled={busy}
                onClick={() => setEditor(null)}
                className="min-h-10"
              >
                {t("projects.cancel")}
              </Button>
              <Button
                type="submit"
                variant="primary"
                disabled={busy || !editor.content.trim()}
                className="min-h-10"
              >
                {t("projects.save")}
              </Button>
            </div>
          </form>
        </Modal>
      )}
      {confirmation && (
        <Modal
          open
          onClose={() => {
            if (!busy) setConfirmation(null);
          }}
          title={t("projects.confirm")}
        >
          <div className="space-y-3 p-5">
            <p className="text-sm leading-relaxed text-primary">
              {confirmation.text}
            </p>
            {error && (
              <p role="alert" className="text-sm text-danger">
                {error}
              </p>
            )}
          </div>
          <div className="flex flex-wrap justify-end gap-2 border-t border-line px-5 py-3">
            <Button
              autoFocus
              disabled={busy}
              onClick={() => setConfirmation(null)}
              className="min-h-10"
            >
              {t("projects.cancel")}
            </Button>
            <Button
              variant="danger"
              disabled={busy}
              onClick={async () => {
                const success = await perform(
                  confirmation.action,
                  confirmation.refreshAfter !== false,
                );
                if (success) setConfirmation(null);
              }}
              className="min-h-10"
            >
              {t("projects.remove")}
            </Button>
          </div>
        </Modal>
      )}
    </section>
  );
}

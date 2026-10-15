import ViewportPopover from "@/components/ui/ViewportPopover";
import Modal from "@/components/ui/Modal";
import { useState, useRef, useId } from "react";
import { useTranslation } from "react-i18next";
import { ChevronDown, ChevronRight, Folder, FolderPlus, HelpCircle, MessageSquare, MoreHorizontal, Pencil, Plus, Search, Settings, Share2, Trash2, X } from "lucide-react";
import { Link } from "react-router-dom";

import AccountMenu from "@/components/AccountMenu";
import NotificationBell from "@/components/NotificationBell";
import SovrenMark from "@/components/SovrenMark";
import type { Agent, Conversation, ConversationFolder, Project } from "@/lib/api";
import { isElectron, openExternal } from "@/lib/electron";
import { useAuth } from "@/stores/auth";
import { ProjectTransferDialog } from "../projects/ProjectOrganization";
import ShareConversationModal from "./ShareConversationModal";

const FOLDER_COLORS = [
  "#ef4444",
  "#f97316",
  "#eab308",
  "#22c55e",
  "#06b6d4",
  "#3b82f6",
  "#8b5cf6",
  "#ec4899",
  "#f43f5e",
];

interface SidebarProps {
  projects?: Project[];
  onOpenProject?: (id: string, folderId?: string) => void;
  onNewProjectChat?: (id: string, folderId?: string) => void;
  onCreateProjectFolder?: (id: string) => void;
  onRenameProjectFolder?: (folder: ConversationFolder) => void;
  onTransferConversation?: (conversationId: string, projectId: string) => Promise<void>;
  onProjectSettings?: (project: Project) => void;
  onDeleteProject?: (id: string) => Promise<void>;
  onCreateProject?: () => void;
  onConvertFolder?: (folder: ConversationFolder) => void;
  conversations: Conversation[];
  folders: ConversationFolder[];
  agents: Agent[];
  activeId: string | null;
  onSelect: (id: string) => void;
  onNew: () => void;
  onDelete: (id: string) => void;
  onCreateFolder: (name: string, color: string | null) => void;
  onDeleteFolder: (id: string) => void | Promise<void>;
  onMoveConversation: (conversationId: string, folderId: string | null) => void;
  onRename: (conversationId: string, title: string) => Promise<void>;
  onSearch: (query: string, agentSlug?: string) => Promise<Conversation[]>;
}

function parseAgentSearch(value: string, agents: Agent[]) {
  const match = value.match(/^@([A-Za-z0-9_-]+)(?:\s+(.*))?$/);
  const agent = match ? agents.find((candidate) => candidate.slug === match[1]) : undefined;
  return {
    agentSlug: agent?.slug,
    query: agent ? (match?.[2] ?? "").trim() : value.trim(),
  };
}

export default function Sidebar({
  projects = [], onOpenProject, onNewProjectChat, onCreateProjectFolder, onRenameProjectFolder, onTransferConversation, onProjectSettings, onDeleteProject, onCreateProject, onConvertFolder,
  conversations,
  folders,
  agents,
  activeId,
  onSelect,
  onNew,
  onDelete,
  onCreateFolder,
  onDeleteFolder,
  onMoveConversation,
  onRename,
  onSearch,
}: SidebarProps) {
  const { t } = useTranslation();
  const { user, isAdmin, isAIAdmin, isAnalyst } = useAuth();
  const [collapsedProjects, setCollapsedProjects] = useState<Set<string>>(new Set());
  const [expandedFolders, setExpandedFolders] = useState<Set<string>>(new Set());
  const [creatingFolder, setCreatingFolder] = useState(false);
  const [newFolderName, setNewFolderName] = useState("");
  const [newFolderColor, setNewFolderColor] = useState<string | null>(FOLDER_COLORS[5]);
  const [menuOpen, setMenuOpen] = useState<string | null>(null);
  const [moveMenuOpen, setMoveMenuOpen] = useState<string | null>(null);
  const [searchQuery, setSearchQuery] = useState("");
  const [searchSuggestion, setSearchSuggestion] = useState(0);
  const [suggestionsDismissed, setSuggestionsDismissed] = useState(false);
  const searchListId = useId();
  const deleteDescriptionId = useId();
  const [searchResults, setSearchResults] = useState<Conversation[] | null>(null);
  const [searching, setSearching] = useState(false);
  const [renamingId, setRenamingId] = useState<string | null>(null);
  const [renameValue, setRenameValue] = useState("");
  const [transferChat, setTransferChat] = useState<Conversation | null>(null);
  const [sharing, setSharing] = useState<{ id: string; title: string | null } | null>(null);
  const [projectToDelete, setProjectToDelete] = useState<Project | null>(null);
  const [deletingProject, setDeletingProject] = useState(false);
  const [projectDeleteError, setProjectDeleteError] = useState("");
  const [folderToDelete, setFolderToDelete] = useState<ConversationFolder | null>(null);
  const [deletingFolder, setDeletingFolder] = useState(false);
  const [deleteFolderError, setDeleteFolderError] = useState("");
  const cancelDeleteRef = useRef<HTMLButtonElement>(null);
  const newChatRef = useRef<HTMLButtonElement>(null);
  const menuRef = useRef<HTMLDivElement>(null);
  const menuAnchorRef = useRef<HTMLButtonElement>(null);
  const searchTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const toggleFolder = (id: string) => {
    setExpandedFolders((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  async function confirmDeleteFolder() {
    if (!folderToDelete || deletingFolder) return;
    setDeletingFolder(true);
    setDeleteFolderError("");
    try {
      await onDeleteFolder(folderToDelete.id);
      setFolderToDelete(null);
    } catch (error) {
      setDeleteFolderError(error instanceof Error ? error.message : t("chat.sidebar.deleteFolderFailed"));
    } finally {
      setDeletingFolder(false);
    }
  }

  const startRename = (c: Conversation) => {
    setRenamingId(c.id);
    setRenameValue(c.title ?? "");
    setMenuOpen(null);
  };

  const submitRename = async () => {
    if (!renamingId || !renameValue.trim()) {
      setRenamingId(null);
      setRenameValue("");
      return;
    }
    try {
      await onRename(renamingId, renameValue.trim());
      setRenamingId(null);
      setRenameValue("");
    } catch {
      // Keep the input open so the user can retry
    }
  };

  const cancelRename = () => {
    setRenamingId(null);
    setRenameValue("");
  };

  const handleSearchChange = (value: string) => {
    setSearchSuggestion(0);
    setSuggestionsDismissed(false);
    setSearchQuery(value);
    if (searchTimerRef.current) clearTimeout(searchTimerRef.current);
    if (!value.trim()) {
      setSearchResults(null);
      setSearching(false);
      return;
    }
    setSearching(true);
    searchTimerRef.current = setTimeout(async () => {
      try {
        const search = parseAgentSearch(value, agents);
        const results = search.agentSlug
          ? await onSearch(search.query, search.agentSlug)
          : await onSearch(search.query);
        setSearchResults(results);
      } catch {
        setSearchResults([]);
      } finally {
        setSearching(false);
      }
    }, 300);
  };

  const agentMention = searchQuery.match(/^@([^\s]*)$/)?.[1]?.toLowerCase();
  const agentSuggestions = agentMention === undefined || suggestionsDismissed
    ? []
    : agents.filter((agent) =>
      agent.slug.toLowerCase().includes(agentMention) || agent.name.toLowerCase().includes(agentMention)
    );

  const displayedConversations = searchResults ?? conversations;

  const isSearching = searchResults !== null;
  const unfiled = displayedConversations.filter((c) => !c.folder_id && !c.project_id);
  const unfiledGroups = groupConversationsByDate(unfiled);
  const byFolder = (folderId: string) => displayedConversations.filter((c) => c.folder_id === folderId);

  function groupConversationsByDate(items: Conversation[]) {
    const now = new Date();
    const startOfToday = new Date(now.getFullYear(), now.getMonth(), now.getDate());
    const startOfYesterday = new Date(startOfToday);
    startOfYesterday.setDate(startOfYesterday.getDate() - 1);
    const startOfLast7Days = new Date(startOfToday);
    startOfLast7Days.setDate(startOfLast7Days.getDate() - 7);

    const buckets: { label: string; items: Conversation[] }[] = [
      { label: t("chat.sidebar.today"), items: [] },
      { label: t("chat.sidebar.yesterday"), items: [] },
      { label: t("chat.sidebar.last7Days"), items: [] },
      { label: t("chat.sidebar.older"), items: [] },
    ];

    for (const c of items) {
      const updated = new Date(c.updated_at);
      if (updated >= startOfToday) {
        buckets[0].items.push(c);
      } else if (updated >= startOfYesterday) {
        buckets[1].items.push(c);
      } else if (updated >= startOfLast7Days) {
        buckets[2].items.push(c);
      } else {
        buckets[3].items.push(c);
      }
    }

    return buckets.filter((b) => b.items.length > 0);
  }

  const handleCreateFolder = () => {
    const name = newFolderName.trim();
    if (!name) return;
    onCreateFolder(name, newFolderColor);
    setNewFolderName("");
    setCreatingFolder(false);
    setNewFolderColor(FOLDER_COLORS[5]);
  };

  const renderConversation = (c: Conversation) => {
    const eligibleFolders = folders.filter(folder => (folder.project_id ?? null) === (c.project_id ?? null));
    if (renamingId === c.id) {
      return (
        <div
          key={c.id}
          className="group flex items-center gap-1.5 rounded-lg px-2 py-2 text-sm"
        >
          <MessageSquare className="h-3.5 w-3.5 shrink-0 text-tertiary" />
          <input
            autoFocus
            type="text"
            value={renameValue}
            onChange={(e) => setRenameValue(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") submitRename();
              if (e.key === "Escape") cancelRename();
            }}
            onBlur={submitRename}
            placeholder={t("chat.sidebar.conversationTitlePlaceholder")}
            className="flex-1 rounded-md bg-hover px-2 py-1 text-xs text-primary placeholder-tertiary outline-none ring-1 ring-line focus:ring-brand"
          />
        </div>
      );
    }
    return (
    <div
      key={c.id}
      className={`chat-sidebar-row group flex min-h-9 cursor-pointer items-center gap-1.5 pl-2 pr-1 text-[12.5px] transition ${
        c.id === activeId
          ? "border-brand border-l-0 bg-brand-soft text-primary"
          : "border-transparent text-secondary hover:bg-hover hover:text-primary"
      }`}
    >
      <button type="button" onClick={() => onSelect(c.id)} aria-current={c.id === activeId ? "page" : undefined} className="flex min-h-9 min-w-0 flex-1 items-center gap-1.5 text-left">
      <MessageSquare className="h-3.5 w-3.5 shrink-0 text-tertiary" />
      <span className="flex-1 truncate">{c.title ?? t("chat.sidebar.newConversationTitle")}</span>
      {c.shared_by_user_id && (
        <Share2 className="h-3 w-3 shrink-0 text-brand" aria-label={t("chat.sidebar.sharedBadge")} />
      )}
      </button>
      <div className="relative">
        <button
          onClick={(e) => {
            e.stopPropagation();
            menuAnchorRef.current = e.currentTarget;
            setMenuOpen(menuOpen === c.id ? null : c.id);
            setMoveMenuOpen(null);
          }}
          className="chat-sidebar-action flex h-9 w-9 shrink-0 items-center justify-center rounded text-secondary hover:bg-hover hover:text-primary"
          aria-label={t("chat.sidebar.conversationOptions")}
          aria-expanded={menuOpen === c.id || moveMenuOpen === c.id}
          aria-haspopup="menu"
        >
          <MoreHorizontal className="h-3.5 w-3.5" />
        </button>
        {menuOpen === c.id && (
          <ViewportPopover
            ref={menuRef} anchorRef={menuAnchorRef} width={192}
            onClose={() => setMenuOpen(null)} role="menu" aria-label={t("chat.sidebar.conversationOptions")}
            className="rounded-xl border border-line bg-popover py-1 shadow-2xl"
          >
            <button role="menuitem"
              onClick={(e) => {
                e.stopPropagation();
                startRename(c);
              }}
              className="flex w-full items-center gap-2.5 px-3 py-2 text-left text-xs text-secondary hover:bg-hover"
            >
              <Pencil className="h-3.5 w-3.5 text-tertiary" />
              {t("chat.sidebar.rename")}
            </button>
            <button role="menuitem"
              onClick={(e) => {
                e.stopPropagation();
                setSharing({ id: c.id, title: c.title });
                setMenuOpen(null);
              }}
              className="flex w-full items-center gap-2.5 px-3 py-2 text-left text-xs text-secondary hover:bg-hover"
            >
              <Share2 className="h-3.5 w-3.5 text-tertiary" />
              {t("chat.sidebar.share")}
            </button>
            <button role="menuitem"
              onClick={(e) => {
                e.stopPropagation();
                setMoveMenuOpen(c.id);
                setMenuOpen(null);
              }}
              className="flex w-full items-center gap-2.5 px-3 py-2 text-left text-xs text-secondary hover:bg-hover"
            >
              <Folder className="h-3.5 w-3.5 text-tertiary" />
              {t(c.project_id ? "projects.organize" : "chat.sidebar.moveToFolder")}
            </button>
            {c.folder_id && <button role="menuitem" onClick={() => { setMenuOpen(null); onMoveConversation(c.id, null); }} className="flex w-full items-center gap-2.5 px-3 py-2 text-left text-xs text-secondary hover:bg-hover"><MessageSquare aria-hidden="true" className="h-3.5 w-3.5" />{t("projects.moveOutFolder")}</button>}
            {onTransferConversation && projects.some(project => project.id !== c.project_id) && <button role="menuitem" onClick={() => { setMenuOpen(null); setTransferChat(c); }} className="flex w-full items-center gap-2.5 px-3 py-2 text-left text-xs text-secondary hover:bg-hover"><FolderPlus aria-hidden="true" className="h-3.5 w-3.5" />{t(c.project_id ? "projects.moveProject" : "projects.addToProject")}</button>}
            <div role="separator" className="my-1 h-px bg-line" />
            <button role="menuitem"
              onClick={(e) => {
                e.stopPropagation();
                setMenuOpen(null);
                if (confirm(t("chat.sidebar.deleteConfirm", { title: c.title ?? t("chat.sidebar.newConversationTitle") }))) {
                  onDelete(c.id);
                }
              }}
              className="flex w-full items-center gap-2.5 px-3 py-2 text-left text-xs text-danger hover:bg-danger-soft"
            >
              <Trash2 className="h-3.5 w-3.5" />
              {t("chat.sidebar.delete")}
            </button>
          </ViewportPopover>
        )}
        {moveMenuOpen === c.id && (
          <ViewportPopover
            ref={menuRef} anchorRef={menuAnchorRef} width={208}
            onClose={() => setMoveMenuOpen(null)} role="menu" aria-label={t(c.project_id ? "projects.organize" : "chat.sidebar.moveToFolder")}
            className="rounded-xl border border-line bg-popover py-1 shadow-2xl"
          >
            {eligibleFolders.length === 0 && (
              <p className="px-3 py-2 text-xs text-tertiary">{t("chat.sidebar.noFoldersYet")}</p>
            )}
            {c.folder_id && (
              <button role="menuitem"
                onClick={(e) => {
                  e.stopPropagation();
                  onMoveConversation(c.id, null);
                  setMoveMenuOpen(null);
                }}
                className="flex w-full items-center gap-2 px-3 py-2 text-left text-xs text-secondary hover:bg-hover"
              >
                <MessageSquare className="h-3.5 w-3.5" />
                {t(c.project_id ? "projects.otherChats" : "chat.sidebar.unfiled")}
              </button>
            )}
            {c.project_id && onCreateProjectFolder && <button role="menuitem" onClick={() => { setMoveMenuOpen(null); onCreateProjectFolder(c.project_id!); }} className="flex w-full items-center gap-2 px-3 py-2 text-left text-xs text-secondary hover:bg-hover"><FolderPlus aria-hidden="true" className="h-3.5 w-3.5" />{t("projects.createFolder")}</button>}
            {eligibleFolders.map((f) => (
              <button role="menuitem"
                key={f.id}
                onClick={(e) => {
                  e.stopPropagation();
                  onMoveConversation(c.id, f.id);
                  setMoveMenuOpen(null);
                }}
                className="flex w-full items-center gap-2 px-3 py-2 text-left text-xs text-secondary hover:bg-hover"
              >
                <span
                  className="h-2.5 w-2.5 shrink-0"
                  style={{ backgroundColor: f.color ?? "#3b82f6" }}
                />
                {f.name}
              </button>
            ))}
          </ViewportPopover>
        )}
      </div>
    </div>
    );
  };

  const renderProjectFolder = (folder: ConversationFolder) => {
    const expanded = expandedFolders.has(folder.id);
    const children = conversations.filter(conversation => conversation.project_id === folder.project_id && conversation.folder_id === folder.id);
    return <div key={folder.id} className="ml-3 border-l border-line pl-1">
      <div className="flex min-w-0 items-center gap-0.5">
        <button type="button" onClick={() => toggleFolder(folder.id)} aria-expanded={expanded} aria-controls={`folder-chats-${folder.id}`} aria-label={`${t(expanded ? "projects.collapseChats" : "projects.expandChats")} ${folder.name}`} className="chat-sidebar-action flex h-9 w-7 shrink-0 items-center justify-center rounded text-secondary hover:bg-hover">{expanded ? <ChevronDown aria-hidden="true" className="h-3 w-3" /> : <ChevronRight aria-hidden="true" className="h-3 w-3" />}</button>
        <button type="button" onClick={() => onOpenProject?.(folder.project_id!, folder.id)} className="flex min-h-9 min-w-0 flex-1 items-center gap-1.5 text-left text-xs text-secondary"><Folder aria-hidden="true" className="h-3.5 w-3.5 shrink-0" /><span className="truncate">{folder.name}</span><span aria-hidden="true" className="text-[10px]">{children.length}</span></button>
        <button type="button" aria-label={`${t("projects.folderOptions")} ${folder.name}`} aria-expanded={menuOpen === folder.id} aria-haspopup="menu" onClick={event => { menuAnchorRef.current = event.currentTarget; setMenuOpen(menuOpen === folder.id ? null : folder.id); setMoveMenuOpen(null); }} className="chat-sidebar-action flex h-9 w-9 shrink-0 items-center justify-center rounded text-secondary hover:bg-hover"><MoreHorizontal aria-hidden="true" className="h-3.5 w-3.5" /></button>
        {menuOpen === folder.id && <ViewportPopover ref={menuRef} anchorRef={menuAnchorRef} width={208} onClose={() => setMenuOpen(null)} role="menu" aria-label={`${t("projects.folderOptions")} ${folder.name}`} className="rounded-xl border border-line bg-popover py-1 shadow-2xl">
          {onNewProjectChat && <button role="menuitem" onClick={() => { setMenuOpen(null); onNewProjectChat(folder.project_id!, folder.id); }} className="flex w-full items-center gap-2 px-3 py-2 text-left text-xs text-secondary hover:bg-hover"><Plus aria-hidden="true" className="h-3.5 w-3.5" />{t("projects.newChat")}</button>}
          {onRenameProjectFolder && <button role="menuitem" onClick={() => { setMenuOpen(null); onRenameProjectFolder(folder); }} className="flex w-full items-center gap-2 px-3 py-2 text-left text-xs text-secondary hover:bg-hover"><Pencil aria-hidden="true" className="h-3.5 w-3.5" />{t("projects.renameFolder")}</button>}
          <button role="menuitem" onClick={() => { setMenuOpen(null); setDeleteFolderError(""); setFolderToDelete(folder); }} className="flex w-full items-center gap-2 px-3 py-2 text-left text-xs text-danger hover:bg-danger-soft"><Trash2 aria-hidden="true" className="h-3.5 w-3.5" />{t("chat.sidebar.deleteFolder")}</button>
        </ViewportPopover>}
      </div>
      <div id={`folder-chats-${folder.id}`} hidden={!expanded}>{expanded && children.map(renderConversation)}</div>
    </div>;
  };

  return (
    <aside className="flex min-h-0 w-full flex-1 flex-col bg-card">
      <div className="border-b border-line p-2">
        <div className="flex items-center gap-2.5 rounded-lg border border-line px-2 py-1.5">
          <SovrenMark className="h-6 w-6 shrink-0" />
          <div className="min-w-0 flex-1">
            <span className="block truncate text-sm font-semibold tracking-tight text-primary">
              {user?.tenant_name ?? t("chat.sidebar.workspaceFallback")}
            </span>
            <span className="hidden text-[10px] text-tertiary">Sovren workspace</span>
          </div>
        </div>
      </div>

      <div className="px-2 pt-2">
        <button
          ref={newChatRef}
          onClick={onNew}
          className="flex min-h-10 w-full items-center justify-center gap-2 rounded-lg border border-ink bg-ink px-3 py-2 text-[13px] font-medium text-white transition hover:bg-ink/90"
        >
          <Plus className="h-4 w-4" />
          {t("chat.sidebar.newChat")}
        </button>
      </div>

      <div className="px-2 pt-2">
        <div className="relative">
          <Search className="absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-tertiary" />
          <input
            type="text"
            aria-label={t("chat.sidebar.searchPlaceholder")}
            role="combobox" aria-autocomplete="list" aria-expanded={agentSuggestions.length > 0}
            aria-controls={agentSuggestions.length > 0 ? searchListId : undefined}
            aria-activedescendant={agentSuggestions.length > 0 ? `${searchListId}-${searchSuggestion}` : undefined}
            onKeyDown={(event) => {
              if (!agentSuggestions.length) return;
              if (event.key === "ArrowDown" || event.key === "ArrowUp") {
                event.preventDefault();
                setSearchSuggestion((index) => (index + (event.key === "ArrowDown" ? 1 : -1) + agentSuggestions.length) % agentSuggestions.length);
              } else if (event.key === "Enter") {
                event.preventDefault(); handleSearchChange(`@${agentSuggestions[searchSuggestion].slug} `);
              } else if (event.key === "Escape") { event.preventDefault(); setSuggestionsDismissed(true); }
            }}
            value={searchQuery}
            onChange={(e) => handleSearchChange(e.target.value)}
            placeholder={t("chat.sidebar.searchPlaceholder")}
            className="w-full rounded-lg border border-transparent bg-soft py-2 pl-8 pr-7 text-xs text-primary placeholder-tertiary outline-none transition focus:border-brand/30 focus:bg-card focus:ring-2 focus:ring-brand/10"
          />
          {agentMention !== undefined && agentSuggestions.length > 0 && (
            <div id={searchListId} role="listbox" aria-label={t("chat.composer.callAgent")} className="absolute z-20 mt-1 w-full overflow-hidden rounded-lg border border-line bg-card py-1 shadow-lg">
              {agentSuggestions.map((agent, index) => (
                <button
                  key={agent.slug}
                  id={`${searchListId}-${index}`} role="option" aria-selected={index === searchSuggestion} tabIndex={-1}
                  onMouseEnter={() => setSearchSuggestion(index)}
                  type="button"
                  onMouseDown={(event) => event.preventDefault()}
                  onClick={() => handleSearchChange(`@${agent.slug} `)}
                  className="flex w-full items-center gap-2 px-3 py-2 text-left text-xs text-secondary hover:bg-hover"
                >
                  <span className="font-medium text-primary">@{agent.slug}</span>
                  <span className="truncate text-tertiary">{agent.name}</span>
                </button>
              ))}
            </div>
          )}
          {searchQuery && (
            <button
              onClick={() => handleSearchChange("")}
              className="absolute right-2 top-1/2 -translate-y-1/2 rounded p-0.5 text-tertiary hover:text-secondary"
              aria-label={t("chat.sidebar.clearSearch")}
            >
              <X className="h-3.5 w-3.5" />
            </button>
          )}
        </div>
      </div>

      <nav className="mt-2 min-h-0 flex-1 space-y-1 overflow-y-auto px-2 pb-2">
        {onCreateProject && <button onClick={onCreateProject} className="flex min-h-9 w-full items-center gap-2 rounded-lg px-2 text-xs text-primary hover:bg-hover"><Plus className="h-4 w-4" />{t("projects.create")}</button>}
        {projects.map((project) => {
          const projectChats = conversations.filter(conversation => conversation.project_id === project.id);
          const projectFolders = folders.filter(folder => folder.project_id === project.id);
          const expanded = !collapsedProjects.has(project.id);
          const listId = `project-chats-${project.id}`;
          return <div key={project.id} className="rounded-lg border border-line">
          <div className="flex min-w-0 items-center gap-0.5 pl-1 pr-1">
            <button type="button" aria-label={`${t(expanded ? "projects.collapseChats" : "projects.expandChats")} ${project.name}`} aria-expanded={expanded} aria-controls={listId}
              onClick={() => {
                setCollapsedProjects(previous => { const next = new Set(previous); if (next.has(project.id)) next.delete(project.id); else next.add(project.id); return next; });
                setMenuOpen(null); setMoveMenuOpen(null);
              }} className="chat-sidebar-action flex h-9 w-7 shrink-0 items-center justify-center rounded text-secondary hover:bg-hover hover:text-primary">
              {expanded ? <ChevronDown aria-hidden="true" className="h-3.5 w-3.5" /> : <ChevronRight aria-hidden="true" className="h-3.5 w-3.5" />}
            </button>
            <button type="button" onClick={() => onOpenProject?.(project.id)} className="flex min-h-10 min-w-0 flex-1 items-center gap-1.5 text-left text-sm hover:text-primary"><Folder aria-hidden="true" className="h-4 w-4 shrink-0" /><span className="truncate">{project.name}</span><span aria-hidden="true" className="shrink-0 text-[10px] text-secondary">{projectChats.length}</span></button>
            <button type="button" onClick={event => {
              event.stopPropagation(); menuAnchorRef.current = event.currentTarget;
              setMenuOpen(menuOpen === project.id ? null : project.id); setMoveMenuOpen(null);
            }} aria-label={`${t("projects.options")} ${project.name}`} aria-haspopup="menu" aria-expanded={menuOpen === project.id}
              className="chat-sidebar-action flex h-9 w-9 shrink-0 items-center justify-center rounded text-secondary hover:bg-hover hover:text-primary">
              <MoreHorizontal aria-hidden="true" className="h-3.5 w-3.5" />
            </button>
            {menuOpen === project.id && <ViewportPopover ref={menuRef} anchorRef={menuAnchorRef} width={208} onClose={() => setMenuOpen(null)} role="menu" aria-label={`${t("projects.options")} ${project.name}`} className="rounded-xl border border-line bg-popover py-1 shadow-2xl">
              <button role="menuitem" onClick={() => { setMenuOpen(null); onOpenProject?.(project.id); }} className="flex w-full items-center gap-2.5 px-3 py-2 text-left text-xs text-secondary hover:bg-hover"><Folder aria-hidden="true" className="h-3.5 w-3.5" />{t("projects.openProject")}</button>
              {onNewProjectChat && <button role="menuitem" onClick={() => { setMenuOpen(null); onNewProjectChat(project.id); }} className="flex w-full items-center gap-2.5 px-3 py-2 text-left text-xs text-secondary hover:bg-hover"><Plus aria-hidden="true" className="h-3.5 w-3.5" />{t("projects.newChat")}</button>}
              {onCreateProjectFolder && <button role="menuitem" onClick={() => { setMenuOpen(null); onCreateProjectFolder(project.id); }} className="flex w-full items-center gap-2.5 px-3 py-2 text-left text-xs text-secondary hover:bg-hover"><FolderPlus aria-hidden="true" className="h-3.5 w-3.5" />{t("projects.createFolder")}</button>}
              {onProjectSettings && <button role="menuitem" onClick={() => { setMenuOpen(null); onProjectSettings(project); }} className="flex w-full items-center gap-2.5 px-3 py-2 text-left text-xs text-secondary hover:bg-hover"><Settings aria-hidden="true" className="h-3.5 w-3.5" />{t("projects.settings")}</button>}
              {onDeleteProject && <><div role="separator" className="my-1 h-px bg-line" /><button role="menuitem" onClick={() => { setMenuOpen(null); setProjectDeleteError(""); setProjectToDelete(project); }} className="flex w-full items-center gap-2.5 px-3 py-2 text-left text-xs text-danger hover:bg-danger-soft"><Trash2 aria-hidden="true" className="h-3.5 w-3.5" />{t("projects.delete")}</button></>}
            </ViewportPopover>}
          </div>
          <div id={listId} role="group" aria-label={`${t("projects.chats")} ${project.name}`} hidden={!expanded || isSearching}>
            {expanded && !isSearching && <>
              {projectFolders.length > 0 && <button onClick={() => onOpenProject?.(project.id)} className="min-h-9 w-full px-3 text-left text-xs font-medium text-secondary hover:bg-hover">{t("projects.allChats")}</button>}
              {projectFolders.map(renderProjectFolder)}
              {projectFolders.length > 0 && projectChats.some(chat => !chat.folder_id) && <p className="px-3 pt-2 text-[10px] font-medium text-secondary">{t("projects.otherChats")}</p>}
              {projectChats.filter(chat => !chat.folder_id).map(renderConversation)}
            </>}
          </div>
        </div>;
        })}
        {/* New folder button / form */}
        {!creatingFolder ? (
          <button
            onClick={() => setCreatingFolder(true)}
            className="mb-1 flex w-full items-center gap-2 rounded-lg px-2 py-1.5 text-xs font-medium text-tertiary transition hover:bg-hover hover:text-secondary"
          >
            <FolderPlus className="h-3.5 w-3.5" />
            {t("chat.sidebar.newFolder")}
          </button>
        ) : (
          <div className="mb-2 rounded-lg border border-line bg-card p-2">
            <div className="flex items-center gap-2">
              <input
                autoFocus
                type="text"
                value={newFolderName}
                onChange={(e) => setNewFolderName(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") handleCreateFolder();
                  if (e.key === "Escape") {
                    setCreatingFolder(false);
                    setNewFolderName("");
                  }
                }}
                placeholder={t("chat.sidebar.folderNamePlaceholder")}
                className="flex-1 rounded-md bg-hover px-2 py-1 text-xs text-primary placeholder-tertiary outline-none ring-1 ring-line focus:ring-brand"
              />
              <button aria-label={t("common:actions.close")}
                onClick={() => {
                  setCreatingFolder(false);
                  setNewFolderName("");
                }}
                className="rounded p-1 text-tertiary hover:text-secondary"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            </div>
            <div className="mt-2 flex flex-wrap gap-1.5">
              {FOLDER_COLORS.map((c) => (
                <button
                  key={c}
                  onClick={() => setNewFolderColor(c)}
                  aria-label={t(`a11y.colors.${FOLDER_COLORS.indexOf(c)}`)}
                  aria-pressed={newFolderColor === c}
                  className={`h-5 w-5 transition ${newFolderColor === c ? "ring-2 ring-primary" : ""}`}
                  style={{ backgroundColor: c }}
                />
              ))}
            </div>
            <button
              onClick={handleCreateFolder}
              disabled={!newFolderName.trim()}
              className="mt-2 w-full rounded-md bg-action px-2 py-1 text-xs font-medium text-white transition hover:bg-action-hover disabled:cursor-not-allowed disabled:opacity-40"
            >
              {t("chat.sidebar.createFolder")}
            </button>
          </div>
        )}

        {/* Search results (flat list) */}
        {isSearching ? (
          <div className="space-y-0.5">
            {searching && (
              <p className="px-2 py-3 text-xs text-tertiary">{t("chat.sidebar.searching")}</p>
            )}
            {!searching && displayedConversations.length === 0 && (
              <div className="px-3 py-10 text-center">
                <div className="mx-auto mb-3 flex h-11 w-11 items-center justify-center rounded-2xl bg-card ring-1 ring-line/60">
                  <Search className="h-5 w-5 text-tertiary" />
                </div>
                <p className="text-xs font-medium text-tertiary">{t("chat.sidebar.noResults")}</p>
                <p className="mt-1 text-[11px] text-tertiary">{t("chat.sidebar.tryDifferentSearch")}</p>
              </div>
            )}
            {!searching && displayedConversations.map((c) => (
              renderConversation(c)
            ))}
          </div>
        ) : (
          <>
            {/* Folders */}
            {folders.filter(folder => !folder.project_id).map((folder) => {
              const items = byFolder(folder.id);
              const isExpanded = expandedFolders.has(folder.id);
              return (
                <div key={folder.id} className="pt-1">
                  <div className="chat-sidebar-row group flex min-h-9 items-center gap-1.5 pl-2 pr-1">
                    <button
                      onClick={() => toggleFolder(folder.id)}
                      className="flex min-h-9 min-w-0 flex-1 items-center gap-1.5 text-xs font-medium text-tertiary transition hover:text-secondary"
                    >
                      {isExpanded ? (
                        <ChevronDown className="h-3.5 w-3.5" />
                      ) : (
                        <ChevronRight className="h-3.5 w-3.5" />
                      )}
                      <span
                        className="h-2.5 w-2.5 shrink-0"
                        style={{ backgroundColor: folder.color ?? "#3b82f6" }}
                      />
                      <span className="truncate">{folder.name}</span>
                      <span className="ml-1 text-[10px] font-semibold text-tertiary">
                        {items.length}
                      </span>
                    </button>
                    {onConvertFolder && <button onClick={() => onConvertFolder(folder)} aria-label={t("projects.convert")} title={t("projects.convert")} className="flex h-9 w-9 shrink-0 items-center justify-center rounded text-secondary hover:bg-hover"><FolderPlus className="h-3.5 w-3.5" /></button>}
                    <button
                      onClick={() => { setDeleteFolderError(""); setFolderToDelete(folder); }}
                      className="chat-sidebar-action ml-auto flex h-9 w-9 shrink-0 items-center justify-center rounded text-secondary hover:bg-hover hover:text-danger"
                      aria-label={t("chat.sidebar.deleteFolder")}
                    >
                      <Trash2 className="h-3 w-3" />
                    </button>
                  </div>
                  {isExpanded && (
                    <div className="ml-4 space-y-0.5 border-l border-line pl-2">
                      {items.length === 0 && (
                        <p className="px-3 py-2 text-xs text-tertiary">{t("chat.sidebar.emptyFolder")}</p>
                      )}
                      {items.map((c) => (
                        renderConversation(c)
                      ))}
                    </div>
                  )}
                </div>
              );
            })}

            {/* Unfiled conversations, grouped by recency */}
            {unfiled.length > 0 && (
              <div className="space-y-1.5 pt-1">
                {folders.length > 0 && (
                  <div className="px-2 py-1 text-[10px] font-semibold uppercase tracking-wider text-tertiary">
                    {t("chat.sidebar.unfiled")}
                  </div>
                )}
                {unfiledGroups.map((group) => (
                  <div key={group.label} className="space-y-0.5">
                    <div className="px-2 py-1 text-[10px] font-semibold uppercase tracking-wider text-tertiary">
                      {group.label}
                    </div>
                    {group.items.map((c) => (
                      renderConversation(c)
                    ))}
                  </div>
                ))}
              </div>
            )}

            {conversations.length === 0 && (
              <div className="px-3 py-10 text-center">
                <div className="mx-auto mb-3 flex h-11 w-11 items-center justify-center rounded-2xl bg-card ring-1 ring-line/60">
                  <MessageSquare className="h-5 w-5 text-tertiary" />
                </div>
                <p className="text-xs font-medium text-tertiary">{t("chat.sidebar.noConversationsYet")}</p>
                <p className="mt-1 text-[11px] text-tertiary">{t("chat.sidebar.startNewChat")}</p>
              </div>
            )}
          </>
        )}
      </nav>

      <div className="chat-sidebar-shortcuts flex shrink-0 flex-wrap items-center justify-between gap-1 border-t border-line px-2 py-1">
        {(isAdmin() || isAIAdmin() || isAnalyst()) && (
          isElectron() ? (
            <button
              onClick={() => openExternal(`${window.location.origin}/admin`)}
              className="flex items-center gap-2 whitespace-nowrap rounded-lg px-2 py-2 text-xs text-secondary transition hover:bg-hover hover:text-primary"
            >
              <Settings className="h-4 w-4 text-tertiary" />
              {t("chat.sidebar.adminPanel")}
            </button>
          ) : (
            <Link
              to="/admin"
              className="flex items-center gap-2 whitespace-nowrap rounded-lg px-2 py-2 text-xs text-secondary transition hover:bg-hover hover:text-primary"
            >
              <Settings className="h-4 w-4 text-tertiary" />
              {t("chat.sidebar.adminPanel")}
            </Link>
          )
        )}
        <Link
          to="/docs/user/getting-started"
          className="flex items-center gap-2 whitespace-nowrap rounded-lg px-2 py-2 text-xs text-secondary transition hover:bg-hover hover:text-primary"
        >
          <HelpCircle className="h-4 w-4 text-tertiary" />
          {t("chat.sidebar.help")}
        </Link>
      </div>
      <div className="relative">
        <NotificationBell category="user" viewAllPath="/notifications" compact />
        <AccountMenu />
      </div>
      {transferChat && onTransferConversation && <ProjectTransferDialog conversation={transferChat} projects={projects} onClose={() => setTransferChat(null)} onConfirm={id => onTransferConversation(transferChat.id, id)} />}
      {sharing && (
        <ShareConversationModal
          conversationId={sharing.id}
          conversationTitle={sharing.title}
          onClose={() => setSharing(null)}
          onShared={() => setSharing(null)}
        />
      )}
      {projectToDelete && <Modal open title={t("projects.delete")} initialFocusRef={cancelDeleteRef} fallbackFocusRef={newChatRef} onClose={() => { if (!deletingProject) setProjectToDelete(null); }}>
        <div className="space-y-3 p-5"><p className="break-words text-sm font-medium text-primary">{projectToDelete.name}</p><p className="text-sm leading-relaxed text-secondary">{t("projects.deleteHint")}</p>{projectDeleteError && <p role="alert" className="text-sm text-danger">{projectDeleteError}</p>}</div>
        <div className="flex justify-end gap-2 border-t border-line px-5 py-3"><button ref={cancelDeleteRef} disabled={deletingProject} onClick={() => setProjectToDelete(null)} className="min-h-10 rounded-lg border border-line px-3 text-sm text-primary disabled:opacity-50">{t("projects.cancel")}</button><button disabled={deletingProject} onClick={async () => {
          if (!onDeleteProject || deletingProject) return;
          setDeletingProject(true); setProjectDeleteError("");
          try { await onDeleteProject(projectToDelete.id); setProjectToDelete(null); }
          catch (error) { setProjectDeleteError(error instanceof Error ? error.message : t("projects.failed")); }
          finally { setDeletingProject(false); }
        }} className="min-h-10 rounded-lg bg-danger-action px-3 text-sm text-white disabled:opacity-50">{t(deletingProject ? "projects.working" : "projects.delete")}</button></div>
      </Modal>}
      {folderToDelete && <Modal open ariaLabel={t("chat.sidebar.deleteFolderConfirm", { name: folderToDelete.name })} descriptionId={deleteDescriptionId} className="max-w-md p-5"
        initialFocusRef={cancelDeleteRef} fallbackFocusRef={newChatRef}
        onClose={() => { if (!deletingFolder) setFolderToDelete(null); }}>
        <h2 className="text-base font-semibold text-primary">{t("chat.sidebar.deleteFolder")}</h2>
        <p className="mt-3 text-sm text-secondary">{t("chat.sidebar.deleteFolderConfirm", { name: folderToDelete.name })}</p>
        <p id={deleteDescriptionId} className="mt-2 text-sm text-secondary">{t(folderToDelete.project_id ? "projects.deleteFolderHint" : "chat.sidebar.deleteFolderConversationsKept")}</p>
        {deleteFolderError && <p role="alert" className="mt-3 text-sm text-danger">{deleteFolderError}</p>}
        <p role="status" aria-live="polite" className="sr-only">{deletingFolder ? t("chat.sidebar.deletingFolder") : ""}</p>
        <div className="mt-5 flex flex-wrap justify-end gap-2">
          <button ref={cancelDeleteRef} type="button" disabled={deletingFolder} onClick={() => setFolderToDelete(null)}
            className="rounded-lg border border-line px-3 py-2 text-sm text-primary hover:bg-hover disabled:opacity-50">{t("actions.cancel")}</button>
          <button type="button" disabled={deletingFolder} onClick={() => void confirmDeleteFolder()}
            className="rounded-lg bg-danger-action px-3 py-2 text-sm font-medium text-white disabled:opacity-50">
            {t(deletingFolder ? "chat.sidebar.deletingFolder" : "chat.sidebar.confirmDeleteFolder")}
          </button>
        </div>
      </Modal>}
    </aside>
  );
}

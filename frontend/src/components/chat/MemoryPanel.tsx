import { useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { Brain, Search, Trash2, X } from "lucide-react";
import { api, type AgentMemoryOut } from "@/lib/api";

interface MemoryPanelProps {
  agentSlug: string;
  agentName: string;
  onClose: () => void;
}

export default function MemoryPanel({ agentSlug, agentName, onClose }: MemoryPanelProps) {
  const { t } = useTranslation();
  const [memories, setMemories] = useState<AgentMemoryOut[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const [search, setSearch] = useState("");

  const filteredMemories = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return memories;
    return memories.filter(
      (m) =>
        m.content.toLowerCase().includes(q) ||
        m.category.toLowerCase().includes(q) ||
        (m.tags ?? []).some((tag) => tag.toLowerCase().includes(q))
    );
  }, [memories, search]);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    api
      .getAgentMemories(agentSlug)
      .then((data) => {
        if (!cancelled) setMemories(data);
      })
      .catch(() => {
        if (!cancelled) setError(t("chat.memoryPanel.loadFailed"));
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [agentSlug]);

  const handleDelete = async (memoryId: string) => {
    setDeletingId(memoryId);
    try {
      await api.deleteAgentMemory(agentSlug, memoryId);
      setMemories((prev) => prev.filter((m) => m.id !== memoryId));
    } catch {
      setError(t("chat.memoryPanel.deleteFailed"));
    } finally {
      setDeletingId(null);
    }
  };

  return (
    <div className="animate-fade-in fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-sm p-4">
      <div className="animate-scale-in flex max-h-[80vh] w-full max-w-lg flex-col rounded-2xl border border-line/80 bg-card p-6 shadow-2xl">
        <div className="mb-4 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Brain className="h-5 w-5 text-brand" />
            <h3 className="text-lg font-semibold text-primary">{t("chat.memoryPanel.title", { agent: agentName })}</h3>
          </div>
          <button
            onClick={onClose}
            className="rounded-lg p-1 text-tertiary hover:bg-hover hover:text-secondary"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <p className="mb-4 text-sm text-secondary">
          {t("chat.memoryPanel.description")}
        </p>

        {error && (
          <div className="mb-3 rounded-lg bg-danger-soft px-3 py-2 text-sm text-danger">{error}</div>
        )}

        {memories.length > 0 && (
          <div className="mb-3 flex items-center gap-2 rounded-xl border border-line bg-hover/70 px-3 py-2">
            <Search className="h-4 w-4 shrink-0 text-tertiary" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder={t("chat.memoryPanel.searchPlaceholder")}
              className="w-full bg-transparent text-sm text-primary placeholder:text-tertiary focus:outline-none"
            />
          </div>
        )}

        <div className="flex-1 overflow-y-auto">
          {loading ? (
            <div className="py-8 text-center text-sm text-tertiary">{t("chat.memoryPanel.loading")}</div>
          ) : memories.length === 0 ? (
            <div className="py-8 text-center text-sm text-tertiary">{t("chat.memoryPanel.nothingRemembered")}</div>
          ) : filteredMemories.length === 0 ? (
            <div className="py-8 text-center text-sm text-tertiary">{t("chat.memoryPanel.noMatches", { query: search })}</div>
          ) : (
            <ul className="space-y-2">
              {filteredMemories.map((m) => (
                <li
                  key={m.id}
                  className="flex items-start justify-between gap-3 rounded-xl border border-line bg-hover/70 px-3 py-2.5"
                >
                  <div className="min-w-0">
                    <p className="text-sm text-primary">{m.content}</p>
                    <div className="mt-1 flex flex-wrap gap-1.5 text-xs text-tertiary">
                      <span className="rounded-full bg-canvas px-2 py-0.5">{m.category}</span>
                      {m.status === "superseded" && (
                        <span className="rounded-full bg-canvas px-2 py-0.5" title={t("chat.memoryPanel.pastTagTitle")}>
                          {t("chat.memoryPanel.pastTag")}
                        </span>
                      )}
                      {(m.tags ?? []).map((tag) => (
                        <span key={tag} className="rounded-full bg-canvas px-2 py-0.5">
                          {tag}
                        </span>
                      ))}
                    </div>
                  </div>
                  <button
                    onClick={() => handleDelete(m.id)}
                    disabled={deletingId === m.id}
                    className="shrink-0 rounded-lg p-1.5 text-tertiary hover:bg-danger-soft hover:text-danger disabled:opacity-50"
                    aria-label={t("chat.memoryPanel.forgetThis")}
                  >
                    <Trash2 className="h-4 w-4" />
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
    </div>
  );
}

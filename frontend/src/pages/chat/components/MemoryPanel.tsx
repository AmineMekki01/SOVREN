import { useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { Search, Trash2, X } from "lucide-react";
import { api, type AgentMemoryOut } from "@/lib/api";
import Input from "@/components/ui/Input";
import Button from "@/components/ui/Button";

interface MemoryPanelProps {
  agentSlug: string;
  agentName: string;
  onClose: () => void;
}

function formatLearned(iso: string) {
  return new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "short" });
}

export default function MemoryPanel({ agentSlug, agentName, onClose }: MemoryPanelProps) {
  const { t } = useTranslation();
  const [memories, setMemories] = useState<AgentMemoryOut[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const [clearingAll, setClearingAll] = useState(false);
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

  const current = filteredMemories.filter((m) => m.status !== "superseded");
  const superseded = filteredMemories.filter((m) => m.status === "superseded");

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

  const handleClearAll = async () => {
    if (!confirm(t("chat.memoryPanel.forgetEverythingConfirm"))) return;
    setClearingAll(true);
    try {
      for (const m of memories) {
        await api.deleteAgentMemory(agentSlug, m.id);
        setMemories((prev) => prev.filter((mem) => mem.id !== m.id));
      }
    } catch {
      setError(t("chat.memoryPanel.deleteFailed"));
    } finally {
      setClearingAll(false);
    }
  };

  return (
    <aside className="flex h-full w-[300px] shrink-0 flex-col border-l border-line bg-card">
      <div className="flex items-start justify-between gap-2 border-b border-line px-4 py-3">
        <div>
          <p className="eyebrow text-brand">{t("chat.memoryPanel.eyebrow")}</p>
          <h3 className="mt-0.5 text-base font-semibold text-primary">
            {t("chat.memoryPanel.title", { agent: agentName })}
          </h3>
        </div>
        <button onClick={onClose} aria-label="Close" className="p-1 text-tertiary transition hover:bg-hover hover:text-secondary">
          <X className="h-4 w-4" />
        </button>
      </div>

      {memories.length > 0 && (
        <div className="border-b border-line px-4 py-3">
          <div className="relative">
            <Search className="absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-tertiary" />
            <Input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder={t("chat.memoryPanel.searchPlaceholder")}
              className="bg-card pl-8 text-sm"
            />
          </div>
        </div>
      )}

      <div className="flex-1 overflow-y-auto px-4">
        {error && (
          <div className="mt-3 border border-danger/30 bg-danger-soft px-3 py-2 text-sm text-danger">{error}</div>
        )}

        {loading ? (
          <div className="py-8 text-center text-sm text-tertiary">{t("chat.memoryPanel.loading")}</div>
        ) : memories.length === 0 ? (
          <div className="py-8 text-center text-sm text-tertiary">{t("chat.memoryPanel.nothingRemembered")}</div>
        ) : filteredMemories.length === 0 ? (
          <div className="py-8 text-center text-sm text-tertiary">{t("chat.memoryPanel.noMatches", { query: search })}</div>
        ) : (
          <>
            {current.length > 0 && (
              <>
                <p className="eyebrow mb-2 mt-3">{t("chat.memoryPanel.currentSection")}</p>
                <ul className="space-y-2">
                  {current.map((m) => (
                    <li key={m.id} className="rounded-lg border border-line bg-app-surface p-3">
                      <p className="text-sm leading-relaxed text-primary">{m.content}</p>
                      <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
                        <span className="text-[11px] text-tertiary">{m.category}</span>
                        {(m.tags ?? []).map((tag) => (
                          <span key={tag} className="border border-line px-1.5 py-0.5 text-[10px] text-tertiary">
                            {tag}
                          </span>
                        ))}
                      </div>
                      <div className="mt-1.5 flex items-center gap-2 text-[11px] text-tertiary">
                        <span>{t("chat.memoryPanel.learned", { date: formatLearned(m.created_at) })}</span>
                        <button
                          onClick={() => handleDelete(m.id)}
                          disabled={deletingId === m.id}
                          className="ml-auto flex items-center gap-1 text-brand transition hover:text-brand-hover disabled:opacity-50"
                          aria-label={t("chat.memoryPanel.forgetThis")}
                        >
                          <Trash2 className="h-3 w-3" />
                          {t("chat.memoryPanel.forgetThis")}
                        </button>
                      </div>
                    </li>
                  ))}
                </ul>
              </>
            )}

            {superseded.length > 0 && (
              <>
                <p className="eyebrow mb-2 mt-4">{t("chat.memoryPanel.supersededSection")}</p>
                <ul className="space-y-2">
                  {superseded.map((m) => (
                    <li key={m.id} className="rounded-lg border border-line bg-app-surface p-3 opacity-60">
                      <p className="text-sm leading-relaxed text-primary line-through">{m.content}</p>
                      <p className="mt-1 text-[11px] text-tertiary">
                        {t("chat.memoryPanel.replaced", { date: formatLearned(m.updated_at) })}
                      </p>
                    </li>
                  ))}
                </ul>
              </>
            )}
          </>
        )}
      </div>

      {memories.length > 0 && (
        <div className="border-t border-line px-4 py-3">
          <Button variant="secondary" onClick={handleClearAll} disabled={clearingAll} className="w-full justify-center">
            {clearingAll ? t("chat.memoryPanel.forgetting") : t("chat.memoryPanel.forgetEverything")}
          </Button>
        </div>
      )}
    </aside>
  );
}

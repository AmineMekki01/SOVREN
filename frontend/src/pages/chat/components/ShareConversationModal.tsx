import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Loader2, Search, Share2, X } from "lucide-react";

import { api, type ShareableUser } from "@/lib/api";

interface ShareConversationModalProps {
  conversationId: string;
  conversationTitle: string | null;
  onClose: () => void;
  onShared: () => void;
}

export default function ShareConversationModal({
  conversationId,
  conversationTitle,
  onClose,
  onShared,
}: ShareConversationModalProps) {
  const { t } = useTranslation();
  const [users, setUsers] = useState<ShareableUser[]>([]);
  const [loading, setLoading] = useState(true);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [query, setQuery] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    api.listShareableUsers()
      .then((data) => {
        if (!cancelled) setUsers(data);
      })
      .catch(() => {
        if (!cancelled) setError(t("chat.share.loadFailed"));
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [t]);

  const filtered = users.filter((u) => {
    const q = query.trim().toLowerCase();
    if (!q) return true;
    const name = [u.first_name, u.last_name].filter(Boolean).join(" ").toLowerCase();
    return u.email.toLowerCase().includes(q) || name.includes(q);
  });

  function toggle(id: string) {
    setSelected((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }

  async function submit() {
    if (selected.size === 0) return;
    setSubmitting(true);
    setError(null);
    try {
      await api.shareConversation(conversationId, [...selected]);
      onShared();
      onClose();
    } catch {
      setError(t("chat.share.shareFailed"));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div
      className="viewport-overlay fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4"
      onClick={onClose}
    >
      <div role="dialog" aria-modal="true" aria-label={t("chat.share.title")}
        className="viewport-dialog min-w-0 w-full max-w-md overflow-y-auto rounded-2xl border border-line bg-card shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between border-b border-line px-4 py-3">
          <div className="flex items-center gap-2">
            <Share2 className="h-4 w-4 text-brand" />
            <h2 className="text-sm font-semibold text-primary">{t("chat.share.title")}</h2>
          </div>
          <button onClick={onClose} className="rounded p-1 text-tertiary hover:bg-hover hover:text-primary">
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="px-4 py-3">
          <p className="mb-3 text-xs text-tertiary">
            {t("chat.share.description", { title: conversationTitle ?? t("chat.sidebar.newConversationTitle") })}
          </p>

          <div className="relative mb-2">
            <Search className="absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-tertiary" />
            <input
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder={t("chat.share.searchUsers")}
              className="w-full rounded-lg border border-transparent bg-soft py-2 pl-8 pr-3 text-xs text-primary placeholder-tertiary outline-none focus:border-brand/30 focus:bg-card focus:ring-2 focus:ring-brand/10"
            />
          </div>

          <div className="max-h-64 overflow-y-auto rounded-lg border border-line">
            {loading && (
              <div className="flex items-center justify-center gap-2 px-3 py-6 text-xs text-tertiary">
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
                {t("chat.share.loading")}
              </div>
            )}
            {!loading && filtered.length === 0 && (
              <p className="px-3 py-6 text-center text-xs text-tertiary">{t("chat.share.noUsers")}</p>
            )}
            {!loading &&
              filtered.map((u) => {
                const name = [u.first_name, u.last_name].filter(Boolean).join(" ");
                const checked = selected.has(u.id);
                return (
                  <button
                    key={u.id}
                    onClick={() => toggle(u.id)}
                    className={`flex w-full items-center gap-2.5 px-3 py-2 text-left text-xs transition hover:bg-hover ${
                      checked ? "bg-brand-soft" : ""
                    }`}
                  >
                    <span
                      className={`flex h-4 w-4 shrink-0 items-center justify-center rounded border ${
                        checked ? "border-brand bg-brand" : "border-line"
                      }`}
                    >
                      {checked && <span className="h-1.5 w-1.5 rounded-sm bg-white" />}
                    </span>
                    <span className="min-w-0 flex-1">
                      {name && <span className="block truncate font-medium text-primary">{name}</span>}
                      <span className={`block truncate ${name ? "text-tertiary" : "text-primary"}`}>{u.email}</span>
                    </span>
                  </button>
                );
              })}
          </div>

          {error && <p className="mt-2 text-xs text-danger">{error}</p>}
        </div>

        <div className="flex justify-end gap-2 border-t border-line px-4 py-3">
          <button
            onClick={onClose}
            className="rounded-lg px-3 py-1.5 text-xs font-medium text-secondary transition hover:bg-hover"
          >
            {t("chat.share.cancel")}
          </button>
          <button
            onClick={submit}
            disabled={selected.size === 0 || submitting}
            className="flex items-center gap-1.5 rounded-lg bg-brand px-3 py-1.5 text-xs font-medium text-white transition hover:bg-brand-hover disabled:cursor-not-allowed disabled:opacity-40"
          >
            {submitting && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
            {t("chat.share.submit", { count: selected.size })}
          </button>
        </div>
      </div>
    </div>
  );
}

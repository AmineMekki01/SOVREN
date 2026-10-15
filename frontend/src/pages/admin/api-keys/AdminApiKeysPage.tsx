import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { KeyRound, Loader2, Plus, RefreshCw, Copy, Check, Ban, Trash2, X } from "lucide-react";
import { api, type AgentApiKey, type AgentSetting } from "@/lib/api";
import AdminPageHeader from "@/pages/admin/shared/AdminPageHeader";

const inputClass =
  "w-full bg-canvas border border-line rounded-lg px-3 py-2 text-sm text-primary placeholder:text-tertiary focus:border-brand/50 focus:ring-2 focus:ring-brand/10 outline-none transition";

export default function AdminApiKeysPage() {
  const { t } = useTranslation("admin");
  const [keys, setKeys] = useState<AgentApiKey[]>([]);
  const [agents, setAgents] = useState<AgentSetting[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const [showForm, setShowForm] = useState(false);
  const [form, setForm] = useState({ agent_slug: "", name: "" });
  const [newKey, setNewKey] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  const refresh = async () => {
    setLoading(true);
    setError(null);
    try {
      const [keyList, agentList] = await Promise.all([
        api.listApiKeys(),
        api.listAgentSettings(),
      ]);
      setKeys(keyList);
      setAgents(agentList.filter((a) => a.is_published));
    } catch (e: any) {
      setError(e.message || t("apiKeys.loadFailed"));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    refresh();
  }, []);

  const create = async () => {
    if (!form.agent_slug.trim() || !form.name.trim()) return;
    setSaving(true);
    setError(null);
    try {
      const created = await api.createApiKey({
        agent_slug: form.agent_slug,
        name: form.name,
      });
      setNewKey(created.key);
      setCopied(false);
      setShowForm(false);
      setForm({ agent_slug: "", name: "" });
      await refresh();
    } catch (e: any) {
      setError(e.message || t("apiKeys.createFailed"));
    } finally {
      setSaving(false);
    }
  };

  const revoke = async (id: string) => {
    if (!confirm(t("apiKeys.revokeConfirm"))) return;
    setError(null);
    try {
      await api.revokeApiKey(id);
      await refresh();
    } catch (e: any) {
      setError(e.message || t("apiKeys.revokeFailed"));
    }
  };

  const remove = async (id: string) => {
    if (!confirm(t("apiKeys.deleteConfirm"))) return;
    setError(null);
    try {
      await api.deleteApiKey(id);
      await refresh();
    } catch (e: any) {
      setError(e.message || t("apiKeys.deleteFailed"));
    }
  };

  const copyKey = () => {
    if (newKey) {
      navigator.clipboard.writeText(newKey);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    }
  };

  return (
    <div>
      <AdminPageHeader
        title={t("apiKeys.title")}
        description={t("apiKeys.description")}
        icon={KeyRound}
        iconColor="text-violet-400"
        iconBg="bg-violet-500/10"
      >
        <button
          onClick={() => {
            setShowForm((s) => !s);
            setNewKey(null);
          }}
          className="flex items-center gap-1.5 text-sm bg-action from-action to-violet-600 hover:from-action-hover hover:to-violet-600 px-3 py-2 rounded-lg font-medium text-white transition shadow-lg shadow-brand/15"
        >
          <Plus className="h-3.5 w-3.5" />
          {showForm ? t("apiKeys.cancel") : t("apiKeys.addKey")}
        </button>
        <button
          onClick={refresh}
          className="flex items-center gap-1.5 text-sm bg-card hover:bg-hover border border-line/60 px-3 py-2 rounded-lg transition"
        >
          <RefreshCw className="h-3.5 w-3.5" />
          {t("apiKeys.refresh")}
        </button>
      </AdminPageHeader>

      {error && (
        <div className="flex items-center gap-3 rounded-lg border border-danger/30 bg-danger-soft text-danger text-sm px-4 py-2.5 mb-4">
          <span className="flex-1">{error}</span>
          <button
            onClick={refresh}
            className="shrink-0 rounded-md border border-danger/30 px-2.5 py-1 text-xs font-medium transition hover:bg-danger/10"
          >
            {t("apiKeys.retry")}
          </button>
        </div>
      )}

      {newKey && (
        <div className="rounded-2xl border border-brand/30 bg-brand-soft p-5 mb-6 max-w-2xl">
          <div className="flex items-start gap-3">
            <div className="flex-1">
              <h3 className="font-medium text-primary mb-1">{t("apiKeys.keyCreated")}</h3>
              <p className="text-xs text-secondary mb-3">{t("apiKeys.keyWarning")}</p>
              <div className="flex items-center gap-2">
                <code className="flex-1 bg-canvas border border-line rounded-lg px-3 py-2 text-xs text-primary font-mono break-all">
                  {newKey}
                </code>
                <button aria-label={t("common:a11y.copy")}
                  onClick={copyKey}
                  className="shrink-0 rounded-lg border border-line bg-card hover:bg-hover px-3 py-2 text-sm transition"
                >
                  {copied ? <Check className="h-4 w-4 text-success" /> : <Copy className="h-4 w-4" />}
                </button>
              </div>
            </div>
            <button aria-label={t("common:actions.close")}
              onClick={() => setNewKey(null)}
              className="shrink-0 rounded-md p-1.5 text-tertiary hover:bg-hover transition"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        </div>
      )}

      {showForm && (
        <div className="rounded-2xl border border-line/60 bg-card p-5 mb-6 space-y-3 max-w-lg shadow-sm">
          <h2 className="font-medium text-primary">{t("apiKeys.newKey")}</h2>
          <select
            value={form.agent_slug}
            onChange={(e) => setForm({ ...form, agent_slug: e.target.value })}
            className={inputClass}
          >
            <option value="">{t("apiKeys.selectAgent")}</option>
            {agents.map((a) => (
              <option key={a.slug} value={a.slug}>
                {a.name || a.slug}
              </option>
            ))}
          </select>
          <input
            value={form.name}
            onChange={(e) => setForm({ ...form, name: e.target.value })}
            placeholder={t("apiKeys.namePlaceholder")}
            className={inputClass}
          />
          <button
            onClick={create}
            disabled={saving || !form.agent_slug || !form.name}
            className="flex items-center gap-1.5 bg-success-action hover:bg-success-action disabled:opacity-50 px-4 py-2 rounded-lg text-sm font-medium text-white transition shadow-lg shadow-success/15"
          >
            {saving ? <Loader2 className="h-4 w-4 animate-spin" /> : <KeyRound className="h-4 w-4" />}
            {t("apiKeys.createKey")}
          </button>
        </div>
      )}

      {loading && (
        <div className="flex items-center gap-2 text-tertiary text-sm py-2">
          <Loader2 className="h-4 w-4 animate-spin" />
          {t("apiKeys.loading")}
        </div>
      )}

      <div className="space-y-2">
        {keys.map((k) => (
          <div
            key={k.id}
            className={`bg-card border rounded-xl px-4 py-3 transition hover:border-line ${
              k.revoked_at ? "border-danger/20" : "border-line"
            }`}
          >
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-3">
                <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-canvas border border-line">
                  <KeyRound className="h-5 w-5 text-tertiary" />
                </div>
                <div>
                  <div className="font-medium text-primary flex items-center gap-2">
                    {k.name}
                    {k.revoked_at && (
                      <span className="text-[10px] uppercase font-semibold tracking-wide rounded-md px-2 py-0.5 border bg-danger-soft text-danger border-danger/20">
                        {t("apiKeys.revoked")}
                      </span>
                    )}
                  </div>
                  <div className="text-xs text-tertiary">
                    {k.agent_slug}
                    {k.last_used_at && ` · ${t("apiKeys.lastUsed")}: ${new Date(k.last_used_at).toLocaleDateString()}`}
                  </div>
                </div>
              </div>
              {!k.revoked_at && (
                <div className="flex items-center gap-1">
                  <button aria-label={t("apiKeys.revoke")}
                    onClick={() => revoke(k.id)}
                    className="rounded-md p-2 text-tertiary hover:text-warning hover:bg-warning-soft transition"
                    title={t("apiKeys.revoke")}
                  >
                    <Ban className="h-4 w-4" />
                  </button>
                  <button aria-label={t("apiKeys.delete")}
                    onClick={() => remove(k.id)}
                    className="rounded-md p-2 text-tertiary hover:text-danger hover:bg-danger-soft transition"
                    title={t("apiKeys.delete")}
                  >
                    <Trash2 className="h-4 w-4" />
                  </button>
                </div>
              )}
            </div>
          </div>
        ))}
        {!loading && !error && keys.length === 0 && (
          <div className="flex flex-col items-center justify-center py-12 text-tertiary">
            <KeyRound className="h-10 w-10 text-tertiary mb-3" />
            <p className="text-sm">{t("apiKeys.noKeys")}</p>
          </div>
        )}
      </div>
    </div>
  );
}

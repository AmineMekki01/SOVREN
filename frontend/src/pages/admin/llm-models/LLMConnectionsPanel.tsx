import { useEffect, useState, type FormEvent } from "react";
import type { TFunction } from "i18next";
import { Check, Loader2, Plus, RefreshCw, Server, Trash2 } from "lucide-react";
import Button from "@/components/ui/Button";
import { api, type LLMConnection } from "@/lib/api";

export default function LLMConnectionsPanel({ t, onModelsChanged }: { t: TFunction; onModelsChanged: () => void }) {
  const [connections, setConnections] = useState<LLMConnection[]>([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const [modelsByConnection, setModelsByConnection] = useState<Record<string, string[]>>({});
  const [form, setForm] = useState({ name: "", base_url: "", api_key: "" });
  const [modelDrafts, setModelDrafts] = useState<Record<string, { model: string; label: string; context: string }>>({});

  const refresh = async () => setConnections(await api.listLLMConnections());
  useEffect(() => {
    api.listLLMConnections().then(setConnections).catch((e: unknown) => {
      setError(e instanceof Error ? e.message : t("llmModels.connectionsLoadFailed"));
    }).finally(() => setLoading(false));
  }, []);

  async function createConnection(event: FormEvent) {
    event.preventDefault();
    setSaving(true); setError(""); setSuccess("");
    try {
      const created = await api.createLLMConnection(form);
      setForm({ name: "", base_url: "", api_key: "" });
      await refresh();
      const result = await api.testLLMConnection(created.id);
      setModelsByConnection((previous) => ({ ...previous, [created.id]: result.models }));
      setSuccess(t("llmModels.connectionTestSuccess", { count: result.models.length }));
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : t("llmModels.connectionSaveFailed"));
    } finally { setSaving(false); }
  }

  async function testConnection(id: string) {
    setBusyId(id); setError(""); setSuccess("");
    try {
      const result = await api.testLLMConnection(id);
      setModelsByConnection((previous) => ({ ...previous, [id]: result.models }));
      setModelDrafts((previous) => ({ ...previous, [id]: { model: result.models[0] ?? "", label: result.models[0] ?? "", context: previous[id]?.context ?? "32768" } }));
      setSuccess(t("llmModels.connectionTestSuccess", { count: result.models.length }));
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : t("llmModels.connectionTestFailed"));
    } finally { setBusyId(null); }
  }

  async function addModel(id: string) {
    const draft = modelDrafts[id];
    if (!draft?.model || !draft.label) return;
    setBusyId(id); setError(""); setSuccess("");
    try {
      await api.addLLMConnectionModel(id, {
        external_model_id: draft.model,
        label: draft.label,
        context_window: Number(draft.context) || 32768,
        supports_tools: true,
      });
      await refresh();
      onModelsChanged();
      setSuccess(t("llmModels.connectionModelAdded"));
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : t("llmModels.connectionModelAddFailed"));
    } finally { setBusyId(null); }
  }

  async function deleteConnection(id: string) {
    setBusyId(id); setError(""); setSuccess("");
    try {
      await api.deleteLLMConnection(id);
      setConnections((previous) => previous.filter((connection) => connection.id !== id));
      onModelsChanged();
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : t("llmModels.connectionDeleteFailed"));
    } finally { setBusyId(null); }
  }

  return (
    <section className="mb-6 rounded-xl border border-line bg-card p-4 sm:p-5">
      <div className="mb-3 flex items-start gap-3">
        <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-brand/10"><Server className="h-4 w-4 text-brand" /></div>
        <div>
          <h2 className="text-sm font-semibold text-primary">{t("llmModels.yourModelsTitle")}</h2>
          <p className="mt-1 max-w-3xl text-xs leading-relaxed text-tertiary">{t("llmModels.yourModelsHint")}</p>
        </div>
      </div>
      {error && <p role="alert" className="mb-3 rounded-lg bg-danger-soft px-3 py-2 text-xs text-danger">{error}</p>}
      {success && <p role="status" className="mb-3 rounded-lg bg-success-soft px-3 py-2 text-xs text-success">{success}</p>}
      {loading ? <p className="text-xs text-tertiary">{t("llmModels.loading")}</p> : (
        <div className="mb-4 space-y-3">
          {connections.map((connection) => {
            const modelOptions = modelsByConnection[connection.id];
            const draft = modelDrafts[connection.id] ?? { model: "", label: "", context: "32768" };
            return (
              <div key={connection.id} className="border border-line/70 bg-canvas p-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="min-w-0">
                    <p className="text-sm font-medium text-primary">{connection.name}</p>
                    <p className="max-w-full break-all text-[11px] text-tertiary">{connection.base_url}{connection.has_api_key ? " · " + t("llmModels.credentialsSaved") : ""}</p>
                    <p className="mt-1 text-[11px] text-secondary">{t("llmModels.connectionModelCount", { count: connection.models.length })}</p>
                  </div>
                  <div className="flex items-center gap-2">
                    <Button size="sm" onClick={() => void testConnection(connection.id)} disabled={busyId === connection.id}>
                      {busyId === connection.id ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <RefreshCw className="h-3.5 w-3.5" />}{t("llmModels.testConnection")}
                    </Button>
                    <Button size="sm" variant="danger" onClick={() => void deleteConnection(connection.id)} disabled={busyId === connection.id} aria-label={t("llmModels.deleteConnection")}>
                      <Trash2 className="h-3.5 w-3.5" />
                    </Button>
                  </div>
                </div>
                {connection.models.length > 0 && <ul className="mt-2 flex flex-wrap gap-2">{connection.models.map((model) => <li key={model.id} className="inline-flex items-center gap-1 rounded-md border border-line bg-card px-2 py-1 text-xs text-secondary"><Check className="h-3 w-3 text-success" />{model.label} <span className="text-tertiary">({model.external_model_id})</span></li>)}</ul>}
                {modelOptions && modelOptions.length > 0 && <div className="mt-3 grid gap-2 sm:grid-cols-[minmax(0,1fr)_minmax(0,1fr)_120px_auto]">
                  <select className="h-8 min-w-0 border border-line bg-card px-2 text-xs text-primary" value={draft.model} onChange={(e) => setModelDrafts((prev) => ({ ...prev, [connection.id]: { ...draft, model: e.target.value, label: draft.label || e.target.value } }))} aria-label={t("llmModels.modelId")}>
                    {modelOptions.map((model) => <option key={model} value={model}>{model}</option>)}
                  </select>
                  <input className="h-8 min-w-0 border border-line bg-card px-2 text-xs text-primary" value={draft.label} placeholder={t("llmModels.modelLabel")} onChange={(e) => setModelDrafts((prev) => ({ ...prev, [connection.id]: { ...draft, label: e.target.value } }))} aria-label={t("llmModels.modelLabel")} />
                  <input className="h-8 border border-line bg-card px-2 text-xs text-primary" type="number" min="1024" max="2000000" value={draft.context} onChange={(e) => setModelDrafts((prev) => ({ ...prev, [connection.id]: { ...draft, context: e.target.value } }))} aria-label={t("llmModels.contextWindow")} />
                  <Button size="sm" onClick={() => void addModel(connection.id)} disabled={busyId === connection.id || !draft.model || !draft.label}><Plus className="h-3.5 w-3.5" />{t("llmModels.addModel")}</Button>
                </div>}
              </div>
            );
          })}
        </div>
      )}
      <form onSubmit={createConnection} className="grid gap-2 border-t border-line pt-4 sm:grid-cols-2">
        <input required maxLength={100} className="h-9 border border-line bg-canvas px-3 text-sm text-primary" placeholder={t("llmModels.connectionName")} aria-label={t("llmModels.connectionName")} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
        <input required type="url" className="h-9 border border-line bg-canvas px-3 text-sm text-primary" placeholder={t("llmModels.endpointUrl")} aria-label={t("llmModels.endpointUrl")} value={form.base_url} onChange={(e) => setForm({ ...form, base_url: e.target.value })} />
        <input required type="password" autoComplete="new-password" className="h-9 border border-line bg-canvas px-3 text-sm text-primary sm:col-span-2" placeholder={t("llmModels.endpointApiKey")} aria-label={t("llmModels.endpointApiKey")} value={form.api_key} onChange={(e) => setForm({ ...form, api_key: e.target.value })} />
        <div className="sm:col-span-2"><Button type="submit" disabled={saving || !form.name || !form.base_url}>{saving ? <Loader2 className="h-4 w-4 animate-spin" /> : <Plus className="h-4 w-4" />}{t("llmModels.connectModelEndpoint")}</Button></div>
      </form>
    </section>
  );
}

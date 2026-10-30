import {useEffect, useState} from "react";
import {useTranslation} from "react-i18next";
import Button from "@/components/ui/Button";
import Input from "@/components/ui/Input";
import Modal from "@/components/ui/Modal";
import {catalogueApi, type Catalogue, type CatalogueModel, type ModelDraft, type Provider} from "./catalogue-api";

const EMPTY: ModelDraft = {
  id: "", provider: "openai", provider_model_id: "", label: "", status: "pending",
  context_window: null, max_output_tokens: null, cost_per_1k_in: null, cost_per_1k_out: null,
  cost_per_1k_cache_read: null, cost_per_1k_cache_write: null, cache_write_rates: {},
  supports_tools: false, supports_images: false, supports_reasoning_effort: false,
  default_reasoning_effort: "omit", reasoning_efforts: [], use_responses_api: false, emits_reasoning: false,
  open_weight: false,
};
const statuses = ["pending", "active", "deprecated", "retired"] as const;
const providers: Provider[] = ["openai", "anthropic", "mistral", "scaleway"];

/** Staff controls for reviewed model definitions; discovery never enables inference. */
export default function ModelCataloguePanel({onChanged}: {onChanged: () => void}) {
  const {t} = useTranslation("platform");
  const [open, setOpen] = useState(false);
  const [data, setData] = useState<Catalogue | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState("");
  const [draft, setDraft] = useState<ModelDraft | null>(null);
  const [editing, setEditing] = useState(false);
  async function reload() { setData(await catalogueApi.list()); }
  useEffect(() => {
    if (!open) return;
    let active = true;
    catalogueApi.list().then(value => { if (active) setData(value); })
      .catch(reason => { if (active) setError(reason.message); });
    return () => {active = false;};
  }, [open]);
  async function act(action: () => Promise<unknown>) {
    setBusy(true); setError("");
    try { await action(); await reload(); onChanged(); }
    catch (reason) { setError((reason as Error).message); }
    finally { setBusy(false); }
  }
  function edit(row?: CatalogueModel) {
    const values = Object.fromEntries(Object.keys(EMPTY).map(key =>
      [key, row?.[key as keyof ModelDraft] ?? EMPTY[key as keyof ModelDraft]])) as unknown as ModelDraft;
    setDraft({...values, expected_revision: row?.revision});
    setEditing(!!row);
  }
  const matches = (data?.models || []).filter(row => (!filter || row.status === filter)
    && `${row.id} ${row.label} ${row.provider_model_id} ${row.provider}`.toLowerCase().includes(query.toLowerCase()));
  return <section className="rounded-xl border border-line bg-card p-5" aria-label={t("catalogue.title")}>
    <div className="flex flex-wrap items-center justify-between gap-3">
      <div><h2 className="font-semibold text-primary">{t("catalogue.title")}</h2>
        <p className="mt-1 max-w-3xl text-sm text-secondary">{t("catalogue.description")}</p></div>
      <Button onClick={() => setOpen(value => !value)} aria-expanded={open}>{t(open ? "catalogue.close" : "catalogue.manage")}</Button>
    </div>
    {open && <div className="mt-5 space-y-5">
      {error && !draft && <p role="alert" className="break-words text-sm text-danger">{error}</p>}
      {!data ? !error && <p role="status">{t("catalogue.loading")}</p> : <>
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">{data.providers.map(provider =>
          <div key={provider.id} className="rounded-lg border border-line bg-canvas p-3 text-sm">
            <div className="flex justify-between gap-2"><strong>{provider.id}</strong>
              <span className="text-xs text-secondary">{t(provider.configured ? "catalogue.configured" : "catalogue.noKey")}</span></div>
            <Button className="mt-3" disabled={busy || !provider.configured} onClick={() => void act(() => catalogueApi.discover(provider.id))}>
              {t("catalogue.discover")}
            </Button>
            <label className="mt-3 flex items-center gap-2 text-xs"><input type="checkbox" checked={!!provider.automatic_sync} disabled={busy}
              onChange={event => void act(() => catalogueApi.controls(data.generation, data.default_model_id,
                {[provider.id]: event.target.checked}))} />{t("catalogue.daily")}</label>
            <p className="mt-2 text-xs text-secondary">{provider.last_sync_at ? new Date(provider.last_sync_at).toLocaleString() : t("catalogue.neverSynced")}</p>
            {provider.last_error && <p className="mt-2 break-words text-xs text-danger">{provider.last_error}</p>}
          </div>)}</div>
        <p className="text-xs text-secondary">{t("catalogue.discoveryHint")}</p>
        <div className="flex flex-wrap items-end gap-3">
          <label className="min-w-40 flex-1 text-xs text-secondary">{t("catalogue.search")}<Input value={query} onChange={event => setQuery(event.target.value)} /></label>
          <label className="text-xs text-secondary">{t("catalogue.status")}<select className="mt-1 block rounded-lg border border-line bg-card p-2 text-sm"
            value={filter} onChange={event => setFilter(event.target.value)}>
            <option value="">{t("catalogue.allStatuses")}</option>{statuses.map(status => <option key={status} value={status}>{t(`catalogue.lifecycle.${status}`)}</option>)}
          </select></label>
          <Button disabled={busy} onClick={() => edit()}>{t("catalogue.add")}</Button>
          <Button disabled={busy} onClick={() => void act(async () => {})}>{t("catalogue.refresh")}</Button>
        </div>
        <label className="block max-w-lg text-xs text-secondary">{t("catalogue.defaultModel")}
          <select className="mt-1 block w-full rounded-lg border border-line bg-card p-2 text-sm" value={data.default_model_id} disabled={busy}
            onChange={event => void act(() => catalogueApi.controls(data.generation, event.target.value, {}))}>
            {data.models.filter(row => row.status === "active" && row.profile === "eu_sovereign").map(row => <option key={row.id} value={row.id}>{row.label}</option>)}
          </select></label>
        <p className="text-xs text-secondary">{t("catalogue.defaultHint")}</p>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm"><thead><tr className="border-b border-line text-xs text-secondary">
            <th className="p-2">{t("catalogue.model")}</th><th className="p-2">{t("catalogue.provider")}</th>
            <th className="p-2">{t("catalogue.status")}</th><th className="p-2">{t("catalogue.context")}</th><th className="p-2">{t("catalogue.actions")}</th>
          </tr></thead><tbody>{matches.slice(0, 100).map(row => <tr key={row.id} className="border-b border-line">
            <td className="p-2"><span className="font-medium">{row.label}</span><code className="block break-all text-xs text-secondary">{row.provider_model_id}</code></td>
            <td className="p-2">{row.provider}</td><td className="p-2">{t(`catalogue.lifecycle.${row.status}`)}</td>
            <td className="p-2 tabular-nums">{row.context_window?.toLocaleString() || t("catalogue.unknown")}</td>
            <td className="p-2"><Button disabled={busy} onClick={() => edit(row)} aria-label={`${t("catalogue.edit")} ${row.label}`}>{t("catalogue.edit")}</Button></td>
          </tr>)}</tbody></table>
        </div>
        <p className="text-xs text-secondary">{t("catalogue.count", {shown: Math.min(matches.length, 100), total: matches.length})}</p>
      </>}
    </div>}
    <Modal open={!!draft} onClose={() => {if (!busy) {setDraft(null); setError("");}}} title={t(editing ? "catalogue.edit" : "catalogue.add")} className="max-w-2xl">
      {draft && <form className="space-y-4 p-5" onSubmit={event => {event.preventDefault(); void act(async () => {
        await catalogueApi.save(draft, editing); setDraft(null);
      });}}>
        <p className="text-xs text-secondary">{t("catalogue.editHint")}</p>
        {error && <p role="alert" className="text-sm text-danger">{error}</p>}
        <div className="grid gap-3 sm:grid-cols-2">
          <label className="text-sm">{t("catalogue.id")}<Input required disabled={editing || busy} value={draft.id} onChange={event => setDraft({...draft, id: event.target.value})} /></label>
          <label className="text-sm">{t("catalogue.provider")}<select disabled={editing || busy} value={draft.provider} className="block w-full rounded-lg border border-line bg-card p-2 text-sm"
            onChange={event => setDraft({...draft, provider: event.target.value as Provider, use_responses_api: false})}>{providers.map(provider => <option key={provider}>{provider}</option>)}</select></label>
          <label className="text-sm">{t("catalogue.apiId")}<Input required disabled={editing || busy} value={draft.provider_model_id} onChange={event => setDraft({...draft, provider_model_id: event.target.value})} /></label>
          <label className="text-sm">{t("catalogue.label")}<Input required disabled={busy} value={draft.label} onChange={event => setDraft({...draft, label: event.target.value})} /></label>
          <label className="text-sm">{t("catalogue.status")}<select value={draft.status} disabled={busy} className="block w-full rounded-lg border border-line bg-card p-2 text-sm"
            onChange={event => setDraft({...draft, status: event.target.value as ModelDraft["status"]})}>
            {statuses.map(status => <option key={status} value={status}>{t(`catalogue.lifecycle.${status}`)}</option>)}</select></label>
          {(["context_window", "max_output_tokens", "cost_per_1k_in", "cost_per_1k_out", "cost_per_1k_cache_read", "cost_per_1k_cache_write"] as const).map(key => {
            const price = key.startsWith("cost_"), factor = price ? 1000 : 1;
            return <label key={key} className="text-sm">{t(`catalogue.fields.${key}`)}<Input type="number" min="0" step={price ? "any" : "1"} disabled={busy}
              value={draft[key] == null ? "" : draft[key]! * factor}
              onChange={event => setDraft({...draft, [key]: event.target.value === "" ? null : Number(event.target.value) / factor})} /></label>;
          })}
          <label className="text-sm">{t("catalogue.reasoningDefault")}<select value={draft.default_reasoning_effort} disabled={busy || !draft.supports_reasoning_effort} className="block w-full rounded-lg border border-line bg-card p-2 text-sm"
            onChange={event => setDraft({...draft, default_reasoning_effort: event.target.value})}>
            <option value="omit">{t("catalogue.providerDefault")}</option>
            {(draft.reasoning_efforts?.length ? draft.reasoning_efforts : ["low", "medium", "high"]).map(value => <option key={value}>{value}</option>)}</select></label>
        </div>
        <fieldset className="space-y-2 rounded-lg border border-line p-3" disabled={busy || !draft.supports_reasoning_effort}>
          <legend className="px-1 text-sm font-medium">{t("catalogue.reasoningLevels")}</legend>
          <p className="text-xs text-secondary">{t("catalogue.reasoningLevelsHint")}</p>
          <div className="flex flex-wrap gap-4">{["low", "medium", "high", "xhigh", "max"].map(level =>
            <label key={level} className="flex items-center gap-2 text-sm"><input type="checkbox"
              checked={draft.reasoning_efforts?.includes(level) || false}
              onChange={event => {
                const levels = new Set(draft.reasoning_efforts || []);
                if (event.target.checked) levels.add(level); else levels.delete(level);
                setDraft({...draft, reasoning_efforts: [...levels]});
              }} />{level}</label>)}</div>
        </fieldset>
        <fieldset className="space-y-3 rounded-lg border border-line p-3">
          <legend className="px-1 text-sm font-medium">{t("catalogue.cacheRates")}</legend>
          <p className="text-xs text-secondary">{t("catalogue.cacheRatesHint")}</p>
          <div className="grid gap-3 sm:grid-cols-2">{(draft.provider === "openai" ? ["30m", "12h"] as const : ["5m", "1h"] as const).map(ttl =>
            <label key={ttl} className="text-sm">{t("catalogue.cacheWriteTtl", {ttl})}
              <Input type="number" min="0" step="any" disabled={busy}
                value={draft.cache_write_rates?.[ttl] == null ? "" : draft.cache_write_rates[ttl]! * 1000}
                onChange={event => {
                  const rates = {...draft.cache_write_rates};
                  if (event.target.value === "") delete rates[ttl];
                  else rates[ttl] = Number(event.target.value) / 1000;
                  setDraft({...draft, cache_write_rates: rates});
                }} />
            </label>)}</div>
        </fieldset>
        <div className="grid gap-3 sm:grid-cols-2">{(["supports_tools", "supports_images", "supports_reasoning_effort", "use_responses_api", "emits_reasoning", "open_weight"] as const).map(key =>
          <label key={key} className="flex items-center gap-2 text-sm"><input type="checkbox" checked={draft[key]} disabled={busy || (key === "use_responses_api" && draft.provider !== "openai")}
            onChange={event => setDraft({...draft, [key]: event.target.checked})} />{t(`catalogue.fields.${key}`)}</label>)}</div>
        {draft.status === "retired" && <p role="status" className="text-sm text-danger">{t("catalogue.retireWarning")}</p>}
        <Button type="submit" disabled={busy} variant="primary">{t(busy ? "catalogue.saving" : "catalogue.save")}</Button>
      </form>}
    </Modal>
  </section>;
}

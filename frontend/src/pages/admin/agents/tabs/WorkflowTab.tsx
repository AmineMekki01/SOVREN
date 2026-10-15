import Modal from "@/components/ui/Modal";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { GitBranch, Loader2, Plus, Search, X } from "lucide-react";
import { useTranslation } from "react-i18next";
import type { AgentSetting, AgentWorkflowSummary } from "@/lib/api";
import { api } from "@/lib/api";

interface Props {
  selected: AgentSetting;
  agents: AgentSetting[];
}

export default function WorkflowTab({ selected }: Props) {
  const { t } = useTranslation("adminAgents");
  const [workflows, setWorkflows] = useState<AgentWorkflowSummary[]>([]);
  const [selectedSlugs, setSelectedSlugs] = useState<string[]>([]);
  const [showPicker, setShowPicker] = useState(false);
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  const load = async () => {
    setLoading(true);
    setError("");
    try {
      const data = await api.listWorkflowCatalog();
      setWorkflows(data);
      setSelectedSlugs(data.filter((workflow) => workflow.assigned_agent_slugs?.includes(selected.slug)).map((workflow) => workflow.slug));
    } catch (e) {
      setError((e as Error).message || t("workflowTab.loadFailed"));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => { load(); }, [selected.slug]);

  const keyFor = (workflow: AgentWorkflowSummary) => workflow.slug;
  const attached = workflows.filter((workflow) => selectedSlugs.includes(keyFor(workflow)));
  const available = workflows.filter((workflow) => {
    const query = search.trim().toLowerCase();
    return !query || [workflow.name ?? "", workflow.slug].some((value) => value.toLowerCase().includes(query));
  });

  const save = async () => {
    setSaving(true);
    setError("");
    try {
      await Promise.all(workflows.map((workflow) => {
        const shouldAttach = selectedSlugs.includes(keyFor(workflow));
        const isAttached = workflow.assigned_agent_slugs?.includes(selected.slug) ?? false;
        return shouldAttach !== isAttached
          ? api.updateWorkflowAssignments(workflow.slug, shouldAttach ? [...(workflow.assigned_agent_slugs ?? []), selected.slug] : (workflow.assigned_agent_slugs ?? []).filter((slug) => slug !== selected.slug))
          : Promise.resolve();
      }));
      setShowPicker(false);
      await load();
    } catch (e) {
      setError((e as Error).message || t("workflowTab.saveFailed"));
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex items-start justify-between gap-3">
        <div>
          <p className="eyebrow">{t("workflowTab.title")}</p>
          <p className="mt-1 text-xs text-tertiary">{t("workflowTab.description")}</p>
        </div>
        <button type="button" onClick={() => { setSearch(""); setShowPicker(true); }} className="flex items-center gap-1.5 rounded-lg border border-line bg-card px-3 py-2 text-xs font-medium text-secondary hover:bg-hover hover:text-primary">
          <Plus className="h-3.5 w-3.5" />
          {t("workflowTab.attach")}
        </button>
      </div>
      {error && <div className="border border-danger/30 bg-danger-soft px-3 py-2 text-sm text-danger">{error}</div>}
      {loading ? <div className="flex justify-center py-10 text-tertiary"><Loader2 className="h-5 w-5 animate-spin" /></div> : attached.length === 0 ? <p className="border border-dashed border-line px-4 py-10 text-center text-sm text-tertiary">{t("workflowTab.empty")}</p> : (
        <div className="space-y-2">
          {attached.map((workflow) => (
            <div key={keyFor(workflow)} className="flex items-center justify-between gap-3 rounded-xl border border-line bg-card px-4 py-3">
              <div className="min-w-0"><div className="flex items-center gap-2"><GitBranch className="h-4 w-4 shrink-0 text-brand" /><span className="truncate text-sm font-medium text-primary">{workflow.name || workflow.slug}</span></div><p className="mt-1 text-xs text-tertiary">{t("workflowTab.attached")}</p></div>
              <Link to={`/admin/workflows/${encodeURIComponent(workflow.slug)}`} className="shrink-0 text-xs text-secondary hover:text-primary">{t("workflowTab.open")}</Link>
            </div>
          ))}
        </div>
      )}
      {showPicker && (
        <Modal open onClose={() => setShowPicker(false)} ariaLabel={t("workflowTab.attachTitle")} className="w-full max-w-xl rounded-2xl border border-line bg-card shadow-2xl">
            <div className="flex items-center justify-between border-b border-line px-5 py-4"><h2 className="text-sm font-semibold text-primary">{t("workflowTab.attachTitle")}</h2><button aria-label={t("common:actions.close")} type="button" onClick={() => setShowPicker(false)} className="p-1 text-tertiary hover:bg-hover"><X className="h-4 w-4" /></button></div>
            <div className="space-y-3 p-5"><div className="relative"><Search className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-tertiary" /><input aria-label={t("workflowTab.searchPlaceholder")} autoFocus value={search} onChange={(event) => setSearch(event.target.value)} placeholder={t("workflowTab.searchPlaceholder")} className="w-full rounded-lg border border-line bg-hover py-2 pl-9 pr-3 text-sm text-primary outline-none focus:border-brand/50" /></div><div className="max-h-72 space-y-1 overflow-y-auto">{available.map((workflow) => { const key = keyFor(workflow); const checked = selectedSlugs.includes(key); return <label key={key} className="flex cursor-pointer items-start gap-3 rounded-lg px-3 py-2.5 hover:bg-hover"><input type="checkbox" checked={checked} onChange={() => setSelectedSlugs((current) => checked ? current.filter((item) => item !== key) : [...current, key])} /><span><span className="block text-sm font-medium text-primary">{workflow.name || workflow.slug}</span><span className="block text-xs text-tertiary">{t("workflowTab.attachToAgent", { agent: selected.name || selected.slug })}</span></span></label>; })}{available.length === 0 && <p className="py-8 text-center text-sm text-tertiary">{t("workflowTab.noResults")}</p>}</div><div className="flex justify-end gap-2 border-t border-line pt-3"><button type="button" onClick={() => setShowPicker(false)} className="rounded-lg border border-line px-3 py-2 text-xs text-secondary hover:bg-hover">{t("workflowTab.cancel")}</button><button type="button" onClick={save} disabled={saving} className="rounded-lg bg-ink px-3 py-2 text-xs font-medium text-white hover:bg-ink/90 disabled:opacity-50">{saving ? t("workflowTab.saving") : t("workflowTab.save")}</button></div></div>
          </Modal>
      )}
    </div>
  );
}

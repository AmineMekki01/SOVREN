import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { AlertTriangle, ExternalLink, GitBranch, Loader2, Plus, RefreshCw, Trash2 } from "lucide-react";
import { useTranslation } from "react-i18next";

import Button from "@/components/ui/Button";
import Input from "@/components/ui/Input";
import Modal from "@/components/ui/Modal";
import AdminPageHeader from "@/pages/admin/shared/AdminPageHeader";
import { api, type AgentWorkflowSummary } from "@/lib/api";

export default function AdminWorkflowsPage() {
  const { t } = useTranslation("admin");
  const navigate = useNavigate();
  const [workflows, setWorkflows] = useState<AgentWorkflowSummary[]>([]);
  const [search, setSearch] = useState("");
  const [showCreate, setShowCreate] = useState(false);
  const [createSlug, setCreateSlug] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [deleteTarget, setDeleteTarget] = useState<AgentWorkflowSummary | null>(null);
  const [deleting, setDeleting] = useState(false);
  const [deleteError, setDeleteError] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      setWorkflows(await api.listWorkflowCatalog());
    } catch (e) {
      setError((e as Error).message || t("workflows.loadFailed"));
    } finally {
      setLoading(false);
    }
  }, [t]);

  useEffect(() => { load(); }, [load]);

  const openCreate = () => {
    setCreateSlug("");
    setShowCreate(true);
  };

  const createWorkflow = () => {
    if (!/^[a-z][a-z0-9_-]*$/.test(createSlug)) return;
    setShowCreate(false);
    navigate(`/admin/workflows/${encodeURIComponent(createSlug)}`);
  };

  const openDelete = (e: React.MouseEvent, workflow: AgentWorkflowSummary) => {
    e.preventDefault();
    e.stopPropagation();
    setDeleteError("");
    setDeleteTarget(workflow);
  };

  const confirmDelete = async () => {
    if (!deleteTarget) return;
    setDeleting(true);
    setDeleteError("");
    try {
      await api.deleteAgentWorkflow("__workspace__", deleteTarget.slug);
      setDeleteTarget(null);
      await load();
    } catch (e) {
      setDeleteError((e as Error).message || t("workflows.deleteFailed"));
    } finally {
      setDeleting(false);
    }
  };

  const visible = workflows.filter((workflow) => {
    const query = search.trim().toLowerCase();
    return !query || [workflow.name ?? "", workflow.slug].some((value) => value.toLowerCase().includes(query));
  });

  const attachedAgents = deleteTarget?.assigned_agent_slugs ?? [];

  return (
    <div>
      <AdminPageHeader title={t("workflows.title")} description={t("workflows.description")} icon={GitBranch}>
        <Button variant="primary" onClick={openCreate}><Plus className="h-3.5 w-3.5" />{t("workflows.newWorkflow")}</Button>
        <Button variant="secondary" onClick={load}><RefreshCw className="h-3.5 w-3.5" />{t("workflows.refresh")}</Button>
      </AdminPageHeader>
      {error && <div className="mb-4 border border-danger/30 bg-danger-soft px-4 py-2.5 text-sm text-danger">{error}</div>}
      <div className="mb-4 max-w-xl"><Input value={search} onChange={(e) => setSearch(e.target.value)} placeholder={t("workflows.searchPlaceholder")} /></div>
      {loading ? <div className="flex justify-center py-12 text-tertiary"><Loader2 className="h-5 w-5 animate-spin" /></div> : (
        <div className="overflow-hidden rounded-[14px] border border-line bg-card">
          {visible.map((workflow) => (
            <a
              key={workflow.slug}
              href={`/admin/workflows/${encodeURIComponent(workflow.slug)}`}
              className="flex items-center justify-between gap-4 border-b border-line px-4 py-3 last:border-b-0 hover:bg-hover"
            >
              <div className="min-w-0">
                <div className="flex items-center gap-2"><GitBranch className="h-4 w-4 shrink-0 text-brand" /><span className="truncate text-sm font-medium text-primary">{workflow.name || workflow.slug}</span></div>
                <p className="mt-1 text-xs text-tertiary">{workflow.assigned_agent_slugs?.length ?? 0} {t("workflows.assigned")}</p>
              </div>
              <div className="flex shrink-0 items-center gap-1">
                <button aria-label={t("workflows.delete")}
                  onClick={(e) => openDelete(e, workflow)}
                  className="rounded-lg p-2 text-tertiary hover:bg-danger-soft hover:text-danger"
                  title={t("workflows.delete")}
                >
                  <Trash2 className="h-4 w-4" />
                </button>
                <ExternalLink className="h-4 w-4 shrink-0 text-tertiary" />
              </div>
            </a>
          ))}
          {visible.length === 0 && <p className="px-4 py-12 text-center text-sm text-tertiary">{t("workflows.empty")}</p>}
        </div>
      )}
      <Modal open={showCreate} onClose={() => setShowCreate(false)} title={t("workflows.newWorkflow")}>
        <div className="space-y-4 p-5">
          <label className="block text-sm text-secondary">
            {t("workflows.slug")}
            <Input value={createSlug} onChange={(e) => setCreateSlug(e.target.value)} placeholder={t("workflows.slugPlaceholder")} />
          </label>
          <div className="flex justify-end gap-2"><Button variant="secondary" onClick={() => setShowCreate(false)}>{t("workflows.cancel")}</Button><Button variant="primary" onClick={createWorkflow} disabled={!/^[a-z][a-z0-9_-]*$/.test(createSlug)}>{t("workflows.openEditor")}</Button></div>
        </div>
      </Modal>
      <Modal open={!!deleteTarget} onClose={() => setDeleteTarget(null)} title={t("workflows.deleteConfirmTitle")}>
        <div className="space-y-4 p-5">
          <p className="text-sm text-secondary">{t("workflows.deleteConfirmBody", { name: deleteTarget?.name || deleteTarget?.slug })}</p>
          {attachedAgents.length > 0 && (
            <div className="flex items-start gap-2 rounded-lg border border-warning/30 bg-warning-soft px-3 py-2.5 text-sm text-warning">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
              <span>{t("workflows.deleteAttachedWarning", { agents: attachedAgents.join(", ") })}</span>
            </div>
          )}
          {deleteError && <p className="text-sm text-danger">{deleteError}</p>}
          <div className="flex justify-end gap-2">
            <Button variant="secondary" onClick={() => setDeleteTarget(null)}>{t("workflows.cancel")}</Button>
            <Button variant="danger" onClick={confirmDelete} disabled={deleting}>
              {deleting ? t("workflows.deleting") : attachedAgents.length > 0 ? t("workflows.forceDelete") : t("workflows.delete")}
            </Button>
          </div>
        </div>
      </Modal>
    </div>
  );
}

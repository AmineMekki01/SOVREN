import Modal from "@/components/ui/Modal";
import { useEffect, useState, useCallback } from "react";
import { useTranslation } from "react-i18next";
import { Sparkles, Plus, Pencil, Trash2, X, Save, Loader2, Eye } from "lucide-react";
import { api, type Skill, type SkillCreate } from "@/lib/api";
import AdminPageHeader from "@/pages/admin/shared/AdminPageHeader";
import {SkillBundleImport,SkillRevisionHistory} from './SkillBundles';

export default function AdminSkills() {
  const { t } = useTranslation("admin");
  const [skills, setSkills] = useState<Skill[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [showEditor, setShowEditor] = useState(false);
  const [editing, setEditing] = useState<Skill | null>(null);
  const [viewing, setViewing] = useState<Skill | null>(null);
  const [form, setForm] = useState<SkillCreate>({ name: "", description: "", content: "" });
  const [saving, setSaving] = useState(false);
  const [bundle,setBundle]=useState<{skill?:Skill}|null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const all = await api.listAllSkills();
      setSkills(all.filter((s) => s.scope === "shared"));
    } catch {
      setError(t("skills.loadFailed"));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const openCreate = () => {
    setEditing(null);
    setForm({ name: "", description: "", content: "" });
    setShowEditor(true);
  };

  const openEdit = (skill: Skill) => {
    setViewing(null);
    setEditing(skill);
    setForm({ name: skill.name, description: skill.description, content: skill.content });
    setShowEditor(true);
  };

  const handleSave = async () => {
    if (!form.name.trim() || !form.description.trim()) return;
    setSaving(true);
    try {
      if (editing) {
        await api.updateSkill(editing.id, form);
      } else {
        await api.createSkill({ ...form, scope: "shared" });
      }
      setShowEditor(false);
      setEditing(null);
      await load();
    } catch {
      setError(t("skills.saveFailed"));
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async (id: string) => {
    setError("");
    try {
      await api.deleteSkill(id);
      setViewing(null);
      await load();
    } catch {
      setError(t("skills.deleteFailed"));
    }
  };

  return (
    <div>
      <AdminPageHeader
        title={t("skills.title")}
        description={t("skills.description")}
        icon={Sparkles}
      >
        <button type="button" className="rounded-lg border border-line px-4 py-2 text-sm" onClick={()=>setBundle({})}>{t('skills.bundle.import')}</button>
        <button
          onClick={openCreate}
          className="flex items-center gap-1.5 text-sm bg-gradient-to-br from-action to-violet-600 hover:from-action-hover hover:to-violet-600 text-white px-4 py-2 rounded-lg font-medium transition shadow-lg shadow-brand/15"
        >
          <Plus className="h-4 w-4" />
          {t("skills.newSkill")}
        </button>
      </AdminPageHeader>

      {error && (
        <div className="mb-4 rounded-lg border border-danger/30 bg-danger-soft px-4 py-3 text-sm text-danger">
          {error}
        </div>
      )}

      {loading ? (
        <div className="flex items-center justify-center py-12 text-tertiary">
          <Loader2 className="h-5 w-5 animate-spin" />
        </div>
      ) : skills.length === 0 ? (
        <div className="text-center py-16 border border-dashed border-line rounded-xl">
          <Sparkles className="h-8 w-8 text-tertiary mx-auto mb-3" />
          <p className="text-sm text-tertiary">{t("skills.noSkillsYet")}</p>
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
          {skills.map((skill) => (
            <div
              key={skill.id}
              className="group relative cursor-pointer rounded-xl border border-line bg-card p-4 shadow-sm transition hover:border-brand/30 hover:shadow-md"
              onClick={() => setViewing(skill)}
              role="button" tabIndex={0}
              onKeyDown={(event) => { if (event.key === "Enter" || event.key === " ") { event.preventDefault(); setViewing(skill); } }}
            >
              <div className="flex items-start justify-between gap-2 mb-2">
                <div className="flex items-center gap-1.5 min-w-0">
                  <Sparkles className="h-4 w-4 text-brand shrink-0" />
                  <span className="font-medium text-primary truncate">{skill.name}</span>
                </div>
                {!skill.is_enabled && (
                  <span className="text-[9px] uppercase tracking-wide text-tertiary bg-hover px-1.5 py-0.5 rounded shrink-0">
                    {t("skills.disabled")}
                  </span>
                )}
              </div>
              <p className="text-sm text-tertiary line-clamp-2">{skill.description}</p>
              <div className="flex items-center gap-1 mt-3 opacity-100 transition">
                <span className="text-[10px] text-tertiary flex items-center gap-1">
                  <Eye className="h-3 w-3" /> {t("skills.clickToView")}
                </span>
              </div>
            </div>
          ))}
        </div>
      )}

      {/* Skill view popup */}
      {viewing && (
        <Modal open onClose={() => setViewing(null)} ariaLabel={viewing.name} className="flex max-h-[80vh] w-full max-w-lg flex-col rounded-2xl border border-line bg-card shadow-2xl">
            <div className="flex items-center justify-between px-5 py-4 border-b border-line">
              <div className="flex items-center gap-2 min-w-0">
                <Sparkles className="h-4 w-4 text-brand shrink-0" />
                <h3 className="font-semibold text-primary truncate">{viewing.name}</h3>
                {!viewing.is_enabled && (
                  <span className="text-[10px] uppercase tracking-wide text-tertiary bg-hover px-1.5 py-0.5 rounded shrink-0">{t("skills.disabled")}</span>
                )}
              </div>
              <button aria-label={t("common:actions.close")} onClick={() => setViewing(null)} className="p-1.5 rounded-lg hover:bg-hover text-tertiary shrink-0">
                <X className="h-4 w-4" />
              </button>
            </div>
            <div className="flex-1 overflow-y-auto p-5 space-y-4">
              <div>
                <span className="text-xs font-medium text-secondary">{t("skills.descriptionLabel")}</span>
                <p className="text-sm text-primary mt-1">{viewing.description}</p>
              </div>
              {viewing.content && (
                <div>
                  <span className="text-xs font-medium text-secondary">{t("skills.content")}</span>
                  <pre className="mt-1 text-xs font-mono text-secondary bg-canvas border border-line rounded-lg p-3 overflow-x-auto whitespace-pre-wrap max-h-60 overflow-y-auto">
                    {viewing.content}
                  </pre>
                </div>
              )}
              <SkillRevisionHistory skill={viewing} onSaved={async()=>{setViewing(null);await load();}}/>
              <button type="button" className="rounded-lg border border-line px-3 py-2 text-sm" onClick={()=>{setBundle({skill:viewing});setViewing(null);}}>{t('skills.bundle.newRevision')}</button>
            </div>
            <div className="flex justify-end gap-2 px-5 py-4 border-t border-line">
              <button
                onClick={() => {
                  if (confirm(t("skills.deleteSkillConfirm", { name: viewing.name }))) {
                    handleDelete(viewing.id);
                  }
                }}
                className="flex items-center gap-1.5 px-3 py-2 text-sm border border-danger/30 text-danger rounded-lg hover:bg-danger-soft transition"
              >
                <Trash2 className="h-3.5 w-3.5" />
                {t("skills.delete")}
              </button>
              <button
                onClick={() => openEdit(viewing)}
                className="flex items-center gap-1.5 px-3 py-2 text-sm bg-gradient-to-br from-action to-violet-600 hover:from-action-hover hover:to-violet-600 rounded-lg font-medium text-white transition shadow-lg shadow-brand/15"
              >
                <Pencil className="h-3.5 w-3.5" />
                {t("skills.edit")}
              </button>
            </div>
          </Modal>
      )}

      {showEditor && (
        <Modal open onClose={() => setShowEditor(false)} ariaLabel={editing ? t("skills.editSkill") : t("skills.newSharedSkill")} className="flex max-h-[80vh] w-full max-w-2xl flex-col rounded-2xl border border-line bg-card shadow-2xl">
            <div className="flex items-center justify-between px-5 py-4 border-b border-line">
              <h3 className="font-semibold text-primary">{editing ? t("skills.editSkill") : t("skills.newSharedSkill")}</h3>
              <button aria-label={t("common:actions.close")} onClick={() => setShowEditor(false)} className="p-1.5 rounded-lg hover:bg-hover text-tertiary">
                <X className="h-4 w-4" />
              </button>
            </div>
            <div className="flex-1 overflow-y-auto p-5 space-y-4">
              <div>
                <label className="block text-xs font-medium text-secondary mb-1">{t("skills.name")}</label>
                <input
                  type="text"
                  aria-label={t("skills.name")}
                  value={form.name}
                  onChange={(e) => setForm({ ...form, name: e.target.value })}
                  placeholder={t("skills.namePlaceholder")}
                  className="w-full px-3 py-2 text-sm bg-canvas border border-line rounded-lg focus:outline-none focus:border-brand"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-secondary mb-1">{t("skills.descriptionLabel")}</label>
                <textarea
                  aria-label={t("skills.descriptionLabel")}
                  value={form.description}
                  onChange={(e) => setForm({ ...form, description: e.target.value })}
                  placeholder={t("skills.descriptionPlaceholder")}
                  rows={2}
                  className="w-full px-3 py-2 text-sm bg-canvas border border-line rounded-lg focus:outline-none focus:border-brand resize-none"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-secondary mb-1">{t("skills.contentSkillMd")}</label>
                <textarea
                  aria-label={t("skills.contentSkillMd")}
                  value={form.content}
                  onChange={(e) => setForm({ ...form, content: e.target.value })}
                  placeholder={"# skill-name\n\n## Instructions\n1. Step one\n2. Step two\n..."}
                  rows={12}
                  className="w-full px-3 py-2 text-sm font-mono bg-canvas border border-line rounded-lg focus:outline-none focus:border-brand resize-y"
                />
                <p className="text-xs text-tertiary mt-1">
                  {t("skills.contentHint")}
                </p>
              </div>
            </div>
            <div className="flex justify-end gap-2 px-5 py-4 border-t border-line">
              <button
                onClick={() => setShowEditor(false)}
                className="px-4 py-2 text-sm border border-line rounded-lg hover:bg-hover transition"
              >
                {t("skills.cancel")}
              </button>
              <button
                onClick={handleSave}
                disabled={saving || !form.name.trim() || !form.description.trim()}
                className="flex items-center gap-1.5 px-4 py-2 text-sm bg-gradient-to-br from-action to-violet-600 hover:from-action-hover hover:to-violet-600 disabled:opacity-50 rounded-lg font-medium text-white transition shadow-lg shadow-brand/15"
              >
                {saving ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}
                {saving ? t("skills.saving") : t("skills.saveSkill")}
              </button>
            </div>
          </Modal>
      )}
      {bundle&&<SkillBundleImport skill={bundle.skill} onClose={()=>setBundle(null)} onSaved={load}/>}
    </div>
  );
}

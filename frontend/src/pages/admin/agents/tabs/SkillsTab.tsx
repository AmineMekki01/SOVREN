import { useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Plus, Pencil, Trash2, Save, Loader2, ExternalLink, Sparkles, X } from "lucide-react";
import type { Skill, SkillCreate } from "@/lib/api";
import Modal from "@/components/ui/Modal";
import Field from "@/components/ui/Field";
import Input from "@/components/ui/Input";
import Textarea from "@/components/ui/Textarea";
import Button from "@/components/ui/Button";
import Tag from "@/components/ui/Tag";
import {SkillRevisionPicker} from '@/pages/admin/skills/SkillBundles';

interface Props {
  agentSlug: string;
  agentName?: string;
  isPublished?: boolean;
  agentSkills: Skill[];
  sharedSkills: Skill[];
  assignedSkillIds: Set<string>;
  loading: boolean;
  onCreateSkill: (body: SkillCreate) => Promise<void>;
  onUpdateSkill: (skillId: string, body: Partial<SkillCreate>) => Promise<void>;
  onDeleteSkill: (skillId: string) => Promise<void>;
  onToggleSkill: (skillId: string) => Promise<void>;
  onBatchAssign: (assign: string[], unassign: string[]) => Promise<void>;
}

export default function SkillsTab({
  agentSlug,
  agentName,
  isPublished = false,
  agentSkills,
  sharedSkills,
  assignedSkillIds,
  loading,
  onCreateSkill,
  onUpdateSkill,
  onDeleteSkill,
  onToggleSkill,
  onBatchAssign,
}: Props) {
  const { t } = useTranslation("adminAgents");
  const [editing, setEditing] = useState<Skill | null>(null);
  const [showEditor, setShowEditor] = useState(false);
  const [viewing, setViewing] = useState<Skill | null>(null);
  const [form, setForm] = useState<SkillCreate>({ name: "", description: "", content: "" });
  const [saving, setSaving] = useState(false);
  const [showManagedPicker, setShowManagedPicker] = useState(false);
  const [pendingIds, setPendingIds] = useState<string[]>([]);
  const [search, setSearch] = useState("");
  const [review, setReview] = useState(false);
  const [pickerTarget, setPickerTarget] = useState({ slug: agentSlug, name: agentName || agentSlug, isPublished });
  const [batchSaving, setBatchSaving] = useState(false);
  const batchSavingRef = useRef(false);
  const [managedError, setManagedError] = useState(false);
  const librarySkills = sharedSkills.filter((skill) => skill.scope === "shared");
  const query = search.trim().toLowerCase();
  const filteredSkills = librarySkills.filter((skill) => !query || [skill.name, skill.description].some((value) => value.toLowerCase().includes(query)));
  const pendingSkills = [...new Set(pendingIds)].flatMap((id) => {
    const skill = librarySkills.find((item) => item.id === id);
    return skill?.is_enabled && !assignedSkillIds.has(id) ? [skill] : [];
  });

  const resetPicker = () => {
    setShowManagedPicker(false);
    setPendingIds([]);
    setSearch("");
    setReview(false);
    setManagedError(false);
  };

  const closePicker = () => {
    if (batchSavingRef.current) return;
    resetPicker();
  };

  const confirmManagedSkills = async () => {
    if (batchSavingRef.current || loading || pickerTarget.slug !== agentSlug) return;
    const validIds = [...new Set(pendingIds)].filter((id) => sharedSkills.some((skill) => skill.id === id && skill.scope === "shared" && skill.is_enabled) && !assignedSkillIds.has(id));
    if (validIds.length === 0) return;
    batchSavingRef.current = true;
    setBatchSaving(true);
    setManagedError(false);
    try {
      await onBatchAssign(validIds, []);
      resetPicker();
    } catch {
      setManagedError(true);
    } finally {
      batchSavingRef.current = false;
      setBatchSaving(false);
    }
  };

  const removeManagedSkill = async (id: string, name: string) => {
    if (batchSavingRef.current || !window.confirm(t("skillsTab.removeManagedConfirmation", { name }))) return;
    batchSavingRef.current = true;
    setBatchSaving(true);
    setManagedError(false);
    try {
      await onBatchAssign([], [id]);
    } catch {
      setManagedError(true);
    } finally {
      batchSavingRef.current = false;
      setBatchSaving(false);
    }
  };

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
        await onUpdateSkill(editing.id, form);
      } else {
        await onCreateSkill({ ...form, scope: "agent", agent_slug: agentSlug });
      }
      setShowEditor(false);
      setEditing(null);
    } finally {
      setSaving(false);
    }
  };

  if (loading && !showManagedPicker) {
    return (
      <div className="flex items-center justify-center py-12 text-tertiary">
        <Loader2 className="h-5 w-5 animate-spin" />
      </div>
    );
  }

  return (
    <div className="max-w-[920px] space-y-6">
      {/* Per-agent skills */}
      <div>
        <div className="mb-2 flex items-baseline gap-3">
          <p className="eyebrow">{t("skillsTab.agentSkills")} · {agentSkills.length}</p>
          <Button variant="secondary" size="sm" onClick={openCreate} className="ml-auto">
            <Plus className="h-3.5 w-3.5" />
            {t("skillsTab.createSkill")}
          </Button>
        </div>
        <p className="mb-2 text-xs text-tertiary">{t("skillsTab.agentSkillsHint")}</p>

        {agentSkills.length === 0 ? (
          <div className="border border-dashed border-line py-6 text-center text-sm text-tertiary">
            {t("skillsTab.noAgentSkills")}
          </div>
        ) : (
          <div className="border border-line">
            {agentSkills.map((skill) => (
              <div
                key={skill.id}
                className="group flex cursor-pointer items-center gap-3 border-t border-line px-3 py-2.5 text-sm transition first:border-t-0 hover:bg-hover"
                onClick={() => setViewing(skill)}
              >
                <button
                  onClick={async (e) => {
                    e.stopPropagation();
                    try {
                      await onToggleSkill(skill.id);
                    } catch {
                      // surfaced via the page-level error banner
                    }
                  }}
                  className={`h-4 w-4 shrink-0 border transition ${
                    skill.is_enabled ? "border-brand bg-brand" : "border-line bg-card hover:border-brand/50"
                  }`}
                />
                <Sparkles className="h-3.5 w-3.5 shrink-0 text-brand" />
                <div className="min-w-0 flex-1">
                  <p className="truncate font-medium text-primary">{skill.name}</p>
                  <p className="truncate text-xs text-tertiary">{skill.description}</p>
                </div>
                {!skill.is_enabled && <Tag variant="neutral">{t("skillsTab.disabled")}</Tag>}
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Shared library skills */}
      <div className="space-y-3 rounded-[14px] border border-line bg-card p-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <p className="eyebrow">{t("skillsTab.sharedLibrarySkills")} · {assignedSkillIds.size}</p>
            <p className="mt-0.5 text-xs text-tertiary">{t("skillsTab.sharedLibraryHint")}</p>
          </div>
          <Button type="button" disabled={batchSaving} onClick={() => {
            setPendingIds([]);
            setSearch("");
            setReview(false);
            setManagedError(false);
            setPickerTarget({ slug: agentSlug, name: agentName || agentSlug, isPublished });
            setShowManagedPicker(true);
          }}><Plus className="h-3.5 w-3.5" />{t("skillsTab.addManagedSkills")}</Button>
        </div>
        <a href="/admin/skills" className="flex w-fit items-center gap-1 text-xs text-brand hover:underline">
          {t("skillsTab.manageLibrary")}<ExternalLink className="h-3 w-3" />
        </a>
        <div className="space-y-2">
          {[...assignedSkillIds].map((id) => {
            const skill = librarySkills.find((item) => item.id === id);
            const name = skill?.name ?? id;
            return (
              <div key={id} className="flex cursor-pointer flex-wrap items-center gap-3 rounded-lg bg-hover px-3 py-2.5 text-sm" onClick={() => { if (skill) setViewing(skill); }}>
                <Sparkles className="h-3.5 w-3.5 shrink-0 text-brand" />
                <div className="min-w-0 flex-1">
                  <p className="break-words font-medium text-primary">{name}</p>
                  {skill && <p className="text-xs text-tertiary">{skill.description}</p>}
                </div>
                {!skill && <Tag>{t("attachmentPicker.unavailable")}</Tag>}
                {skill && !skill.is_enabled && <Tag>{t("skillsTab.disabled")}</Tag>}
                {skill?.source&&<SkillRevisionPicker slug={agentSlug} skill={{...skill,assigned_revision:agentSkills.find(row=>row.id===id)?.assigned_revision}}/>}
                <Button type="button" variant="ghost" size="sm" disabled={batchSaving} aria-label={`${t("skillsTab.removeManaged")} ${name}`} onClick={(e) => { e.stopPropagation(); void removeManagedSkill(id, name); }}>{t("skillsTab.removeManaged")}</Button>
              </div>
            );
          })}
          {assignedSkillIds.size === 0 && <p className="text-xs text-tertiary">{t("skillsTab.noManagedAttached")}</p>}
        </div>
        {batchSaving && !showManagedPicker && <p role="status" className="flex items-center gap-2 text-xs text-tertiary"><Loader2 className="h-3.5 w-3.5 animate-spin" />{t("skillsTab.saving")}</p>}
        {managedError && !showManagedPicker && <p role="alert" className="text-sm text-danger">{t("skillsTab.saveFailed")}</p>}
      </div>

      <Modal open={showManagedPicker} onClose={closePicker} ariaLabel={t(review ? "skillsTab.reviewTitle" : "skillsTab.pickerTitle")} className="flex max-h-[calc(100dvh-2rem)] max-w-2xl flex-col overflow-hidden">
        <div className="flex shrink-0 items-center justify-between gap-3 border-b border-line px-5 py-3.5">
          <h2 className="text-sm font-semibold text-primary">{t(review ? "skillsTab.reviewTitle" : "skillsTab.pickerTitle")}</h2>
          <button type="button" disabled={batchSaving} onClick={closePicker} aria-label={t("skillsTab.closePicker")} className="p-1 text-tertiary transition hover:bg-hover hover:text-secondary disabled:opacity-50"><X className="h-4 w-4" /></button>
        </div>
        <div className="flex min-h-0 flex-col" aria-busy={batchSaving}>
          <div className="space-y-3 overflow-y-auto p-5">
            {review ? (
              <>
                <div className="rounded-lg border border-line bg-hover p-3">
                  <p className="eyebrow">{t("attachmentPicker.targetAgent")}</p>
                  <p className="text-sm font-semibold text-primary">{pickerTarget.name}</p>
                  <p className="break-all font-mono text-xs text-tertiary">{pickerTarget.slug}</p>
                </div>
                <p className="text-sm text-secondary">{t("skillsTab.proceduralInstructionsNote")}</p>
                <div className="divide-y divide-line rounded-lg border border-line">
                  {pendingSkills.map((skill) => <div key={skill.id} className="space-y-1 px-3 py-2.5 text-sm">
                    <p className="break-words font-medium text-primary">{skill.name}</p>
                    <p className="text-xs text-tertiary">{skill.description}</p>
                    {skill.content && <details><summary className="cursor-pointer text-xs text-brand">{t("skillsTab.content")}</summary><pre className="mt-1 max-h-60 overflow-auto whitespace-pre-wrap border border-line bg-canvas p-3 font-mono text-xs text-secondary">{skill.content}</pre></details>}
                  </div>)}
                </div>
                {pendingSkills.length !== pendingIds.length && <p className="text-xs text-warning">{t("attachmentPicker.selectionChanged")}</p>}
                <p className="text-xs leading-relaxed text-tertiary">{t(pickerTarget.isPublished ? "skillsTab.publishedSaveNote" : "skillsTab.unpublishedSaveNote")}</p>
              </>
            ) : (
              <>
                <Input autoFocus aria-label={t("skillsTab.searchPlaceholder")} value={search} onChange={(e) => setSearch(e.target.value)} placeholder={t("skillsTab.searchPlaceholder")} disabled={batchSaving} />
                <p className="text-xs text-tertiary">{t("skillsTab.selectionHint")}</p>
                <div className="space-y-1">
                  {filteredSkills.map((skill) => {
                    const alreadyAdded = assignedSkillIds.has(skill.id);
                    const disabled = alreadyAdded || !skill.is_enabled || batchSaving;
                    return (
                      <label key={skill.id} className={`flex flex-wrap items-center gap-3 rounded-lg border border-line px-3 py-2.5 text-sm ${disabled ? "opacity-60" : "cursor-pointer hover:bg-hover"}`}>
                        <input type="checkbox" aria-label={skill.name} checked={alreadyAdded || pendingIds.includes(skill.id)} disabled={disabled} onChange={(e) => setPendingIds((current) => e.target.checked ? [...new Set([...current, skill.id])] : current.filter((id) => id !== skill.id))} className="h-[15px] w-[15px] accent-brand" />
                        <div className="min-w-0 flex-1"><p className="break-words font-medium text-primary">{skill.name}</p><p className="text-xs text-tertiary">{skill.description}</p></div>
                        {!skill.is_enabled && <Tag>{t("skillsTab.disabled")}</Tag>}
                        {alreadyAdded && <span className="text-xs text-tertiary">{t("attachmentPicker.alreadyAdded")}</span>}
                      </label>
                    );
                  })}
                  {filteredSkills.length === 0 && <p className="px-3 py-8 text-center text-sm text-tertiary">{t(librarySkills.length === 0 ? "skillsTab.noSharedSkills" : "skillsTab.noMatches")}</p>}
                </div>
              </>
            )}
            {managedError && <p role="alert" className="text-sm text-danger">{t("skillsTab.saveFailed")}</p>}
            {batchSaving && <p role="status" className="flex items-center gap-2 text-xs text-tertiary"><Loader2 className="h-3.5 w-3.5 animate-spin" />{t("skillsTab.saving")}</p>}
          </div>
          <div className="flex shrink-0 flex-wrap items-center justify-between gap-3 border-t border-line p-4">
            <p className="text-xs text-tertiary"><span className="font-semibold text-primary">{pendingSkills.length}</span> {t("attachmentPicker.selectedCount", { count: pendingSkills.length })}</p>
            <div className="flex flex-wrap gap-2">
              {review && <Button type="button" autoFocus disabled={batchSaving} onClick={() => { setReview(false); setManagedError(false); }}>{t("attachmentPicker.back")}</Button>}
              <Button type="button" variant="ghost" disabled={batchSaving} onClick={closePicker}>{t("attachmentPicker.cancel")}</Button>
              <Button type="button" variant="primary" disabled={batchSaving || loading || pendingSkills.length === 0} onClick={() => { if (!review) { setReview(true); return; } void confirmManagedSkills(); }}>{t(review ? "attachmentPicker.confirmAdd" : "attachmentPicker.addSelected")}</Button>
            </div>
          </div>
        </div>
      </Modal>

      {/* Skill view popup */}
      <Modal open={!!viewing} onClose={() => setViewing(null)} title={viewing?.name} className="w-full max-w-lg max-h-[80vh] flex flex-col">
        {viewing && (
          <>
            <div className="flex-1 space-y-4 overflow-y-auto p-5">
              {!viewing.is_enabled && <Tag variant="neutral">{t("skillsTab.disabled")}</Tag>}
              <div>
                <p className="eyebrow">{t("skillsTab.description")}</p>
                <p className="mt-1 text-sm text-primary">{viewing.description}</p>
              </div>
              {viewing.content && (
                <div>
                  <p className="eyebrow">{t("skillsTab.content")}</p>
                  <pre className="mt-1 max-h-60 overflow-x-auto overflow-y-auto whitespace-pre-wrap border border-line bg-canvas p-3 font-mono text-xs text-secondary">
                    {viewing.content}
                  </pre>
                </div>
              )}
            </div>
            {agentSkills.some((s) => s.id === viewing.id) && (
              <div className="flex justify-end gap-2 border-t border-line px-5 py-4">
                <Button
                  variant="danger"
                  onClick={async () => {
                    if (!confirm(t("skillsTab.deleteSkillConfirm", { name: viewing.name }))) return;
                    try {
                      await onDeleteSkill(viewing.id);
                      setViewing(null);
                    } catch {
                      // surfaced via the page-level error banner; keep the modal open
                    }
                  }}
                >
                  <Trash2 className="h-3.5 w-3.5" />
                  {t("skillsTab.delete")}
                </Button>
                <Button variant="primary" onClick={() => openEdit(viewing)}>
                  <Pencil className="h-3.5 w-3.5" />
                  {t("skillsTab.edit")}
                </Button>
              </div>
            )}
          </>
        )}
      </Modal>

      {/* Skill editor modal */}
      <Modal
        open={showEditor}
        onClose={() => setShowEditor(false)}
        title={editing ? t("skillsTab.editSkill") : t("skillsTab.createSkillTitle")}
        className="flex max-h-[80vh] w-full max-w-2xl flex-col"
      >
        <div className="flex-1 space-y-4 overflow-y-auto p-5">
          <Field label={t("skillsTab.name")}>
            <Input
              type="text"
              value={form.name}
              onChange={(e) => setForm({ ...form, name: e.target.value })}
              placeholder={t("skillsTab.namePlaceholder")}
            />
          </Field>
          <Field label={t("skillsTab.description")}>
            <Textarea
              value={form.description}
              onChange={(e) => setForm({ ...form, description: e.target.value })}
              placeholder={t("skillsTab.descriptionPlaceholder")}
              rows={2}
            />
          </Field>
          <Field label={t("skillsTab.contentSkillMd")} hint={t("skillsTab.contentHint")}>
            <Textarea
              value={form.content}
              onChange={(e) => setForm({ ...form, content: e.target.value })}
              placeholder={"# skill-name\n\n## Instructions\n1. Step one\n2. Step two\n..."}
              rows={12}
              className="resize-y font-mono"
            />
          </Field>
        </div>
        <div className="flex justify-end gap-2 border-t border-line px-5 py-4">
          <Button variant="secondary" onClick={() => setShowEditor(false)}>
            {t("skillsTab.cancel")}
          </Button>
          <Button variant="primary" onClick={handleSave} disabled={saving || !form.name.trim() || !form.description.trim()}>
            {saving ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}
            {saving ? t("skillsTab.saving") : t("skillsTab.saveSkill")}
          </Button>
        </div>
      </Modal>
    </div>
  );
}

import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Plus, Pencil, Trash2, Save, Loader2, ExternalLink, Sparkles } from "lucide-react";
import type { Skill, SkillCreate } from "@/lib/api";
import Modal from "@/components/ui/Modal";
import Field from "@/components/ui/Field";
import Input from "@/components/ui/Input";
import Textarea from "@/components/ui/Textarea";
import Button from "@/components/ui/Button";
import Tag from "@/components/ui/Tag";

interface Props {
  agentSlug: string;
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
  const [pendingChecks, setPendingChecks] = useState<Set<string>>(new Set());
  const [pendingUnchecks, setPendingUnchecks] = useState<Set<string>>(new Set());
  const [batchSaving, setBatchSaving] = useState(false);

  const hasPendingChanges = pendingChecks.size > 0 || pendingUnchecks.size > 0;

  const isChecked = (skillId: string) => {
    if (pendingChecks.has(skillId)) return true;
    if (pendingUnchecks.has(skillId)) return false;
    return assignedSkillIds.has(skillId);
  };

  const toggleCheck = (skillId: string) => {
    const wasAssigned = assignedSkillIds.has(skillId);
    if (wasAssigned) {
      if (pendingUnchecks.has(skillId)) {
        setPendingUnchecks((prev) => {
          const next = new Set(prev);
          next.delete(skillId);
          return next;
        });
      } else {
        setPendingUnchecks((prev) => new Set([...prev, skillId]));
        setPendingChecks((prev) => {
          const next = new Set(prev);
          next.delete(skillId);
          return next;
        });
      }
    } else {
      if (pendingChecks.has(skillId)) {
        setPendingChecks((prev) => {
          const next = new Set(prev);
          next.delete(skillId);
          return next;
        });
      } else {
        setPendingChecks((prev) => new Set([...prev, skillId]));
        setPendingUnchecks((prev) => {
          const next = new Set(prev);
          next.delete(skillId);
          return next;
        });
      }
    }
  };

  const handleBatchSave = async () => {
    setBatchSaving(true);
    try {
      await onBatchAssign([...pendingChecks], [...pendingUnchecks]);
      setPendingChecks(new Set());
      setPendingUnchecks(new Set());
    } finally {
      setBatchSaving(false);
    }
  };

  const handleDiscardChanges = () => {
    setPendingChecks(new Set());
    setPendingUnchecks(new Set());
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

  if (loading) {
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
      <div>
        <div className="mb-2 flex items-baseline gap-3">
          <p className="eyebrow">{t("skillsTab.sharedLibrarySkills")}</p>
          <a href="/admin/skills" className="ml-auto flex items-center gap-1 text-xs text-brand hover:underline">
            {t("skillsTab.manageLibrary")}
            <ExternalLink className="h-3 w-3" />
          </a>
        </div>
        <p className="mb-2 text-xs text-tertiary">{t("skillsTab.sharedLibraryHint")}</p>

        {sharedSkills.length === 0 ? (
          <div className="border border-dashed border-line py-6 text-center text-sm text-tertiary">
            {t("skillsTab.noSharedSkills")}
          </div>
        ) : (
          <>
            <div className="border border-line">
              {sharedSkills.map((skill) => {
                const checked = isChecked(skill.id);
                const isPending = pendingChecks.has(skill.id) || pendingUnchecks.has(skill.id);
                return (
                  <div
                    key={skill.id}
                    className={`flex cursor-pointer items-center gap-3 border-t border-line px-3 py-2.5 text-sm transition first:border-t-0 hover:bg-hover ${
                      isPending ? "bg-brand-soft" : ""
                    }`}
                    onClick={() => setViewing(skill)}
                  >
                    <input
                      type="checkbox"
                      checked={checked}
                      onChange={() => toggleCheck(skill.id)}
                      onClick={(e) => e.stopPropagation()}
                      className="h-[15px] w-[15px] shrink-0 cursor-pointer accent-brand"
                    />
                    <Sparkles className="h-3.5 w-3.5 shrink-0 text-brand" />
                    <div className="min-w-0 flex-1">
                      <p className="truncate font-medium text-primary">{skill.name}</p>
                      <p className="truncate text-xs text-tertiary">{skill.description}</p>
                    </div>
                    {isPending && <Tag variant="accent">{t("skillsTab.pending")}</Tag>}
                  </div>
                );
              })}
            </div>

            {hasPendingChanges && (
              <div className="mt-3 flex items-center justify-end gap-2 border-t border-line pt-3">
                <span className="mr-auto text-xs text-tertiary">
                  {t("skillsTab.pendingChanges", { count: pendingChecks.size + pendingUnchecks.size })}
                </span>
                <Button variant="secondary" size="sm" onClick={handleDiscardChanges} disabled={batchSaving}>
                  {t("skillsTab.discard")}
                </Button>
                <Button variant="primary" size="sm" onClick={handleBatchSave} disabled={batchSaving}>
                  {batchSaving ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Save className="h-3.5 w-3.5" />}
                  {batchSaving ? t("skillsTab.saving") : t("skillsTab.saveChanges")}
                </Button>
              </div>
            )}
          </>
        )}
      </div>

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

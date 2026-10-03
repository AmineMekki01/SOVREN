import { useState } from "react";
import { useTranslation } from "react-i18next";
import Button from "@/components/ui/Button";
import Modal from "@/components/ui/Modal";
import type { AgentSetting, KnowledgeSource, UploadSettings } from "@/lib/api";
import Field from "@/components/ui/Field";
import Input from "@/components/ui/Input";
import Tag from "@/components/ui/Tag";

interface Props {
  selected: AgentSetting;
  setSelected: (a: AgentSetting) => void;
  sources: KnowledgeSource[];
  uploadSettings: UploadSettings | null;
}

function timeAgo(iso: string | null): string | null {
  if (!iso) return null;
  const mins = Math.floor((Date.now() - new Date(iso).getTime()) / 60000);
  if (mins < 60) return `${Math.max(mins, 0)}m`;
  const hours = Math.floor(mins / 60);
  if (hours < 24) return `${hours}h`;
  return `${Math.floor(hours / 24)}d`;
}

export default function KnowledgeTab({ selected, setSelected, sources, uploadSettings }: Props) {
  const { t } = useTranslation("adminAgents");
  const connectedIds = selected.connected_sources || [];
  const connectedCount = connectedIds.length;
  const uploadsAvailable = !!(uploadSettings?.enabled && uploadSettings?.s3_connector_id && uploadSettings?.s3_bucket);
  const [showPicker, setShowPicker] = useState(false);
  const [search, setSearch] = useState("");
  const [pendingIds, setPendingIds] = useState<string[]>([]);
  const [review, setReview] = useState(false);
  const query = search.trim().toLowerCase();
  const filteredSources = sources.filter((source) => !query || [source.name, source.slug, source.source_type].some((value) => value.toLowerCase().includes(query)));
  const pendingSources = pendingIds.flatMap((id) => {
    const source = sources.find((item) => item.id === id);
    return source && !connectedIds.includes(id) ? [source] : [];
  });

  const closePicker = () => {
    setShowPicker(false);
    setPendingIds([]);
    setSearch("");
    setReview(false);
  };

  const sourceDetails = (source: KnowledgeSource) => {
    const synced = timeAgo(source.last_sync_at);
    return (
      <>
        <div className="min-w-0 flex-1">
          <p className="break-words font-medium text-primary">{source.name}</p>
          <p className="text-[11px] text-tertiary">
            {source.source_type} · {source.chunk_count.toLocaleString()} {t("knowledgeTab.chunksWord")}
            {synced ? ` · ${t("knowledgeTab.syncedAgo", { time: synced })}` : ""}
          </p>
        </div>
        <Tag variant={source.status === "ready" ? "success" : source.status === "error" ? "danger" : "neutral"}>
          {source.status}
        </Tag>
      </>
    );
  };

  return (
    <div className="max-w-[920px] space-y-6">
      <div className="space-y-3 rounded-[14px] border border-line bg-card p-4">
        <div className="flex items-start justify-between gap-3">
          <div>
            <p className="eyebrow">{t("knowledgeTab.connectedSources")} · {connectedCount}</p>
            <p className="mt-0.5 text-xs text-tertiary">{t("knowledgeTab.connectedSourcesHint")}</p>
          </div>
          <Button type="button" className="shrink-0" onClick={() => {
            setPendingIds([]);
            setSearch("");
            setReview(false);
            setShowPicker(true);
          }}>{t("knowledgeTab.addKnowledge")}</Button>
        </div>
        <div className="space-y-2">
          {connectedIds.map((id) => {
            const source = sources.find((item) => item.id === id);
            const name = source?.name ?? id;
            return (
              <div key={id} className="flex flex-wrap items-center gap-3 rounded-lg bg-hover px-3 py-2.5 text-sm">
                {source ? sourceDetails(source) : <><p className="min-w-0 flex-1 break-all font-mono text-primary">{id}</p><Tag>{t("attachmentPicker.unavailable")}</Tag></>}
                <Button type="button" variant="ghost" size="sm" aria-label={`${t("knowledgeTab.removeSource")} ${name}`} onClick={() => setSelected({ ...selected, connected_sources: connectedIds.filter((item) => item !== id) })}>
                  {t("knowledgeTab.removeSource")}
                </Button>
              </div>
            );
          })}
          {connectedCount === 0 && <p className="text-xs text-tertiary">{t("knowledgeTab.noSourcesConnected")}</p>}
        </div>
        {connectedCount > 0 && <p className="text-xs text-tertiary">{t("knowledgeTab.sourcesConnected", { count: connectedCount })}</p>}
      </div>

      <Modal open={showPicker} onClose={closePicker} title={t(review ? "knowledgeTab.reviewTitle" : "knowledgeTab.pickerTitle")} className="flex max-h-[calc(100dvh-2rem)] max-w-2xl flex-col overflow-hidden">
        <div className="flex min-h-0 flex-col">
          <div className="space-y-3 overflow-y-auto p-5">
            {review ? (
              <>
                <div className="rounded-lg border border-line bg-hover p-3">
                  <p className="eyebrow">{t("attachmentPicker.targetAgent")}</p>
                  <p className="text-sm font-semibold text-primary">{selected.name || selected.slug}</p>
                  <p className="break-all font-mono text-xs text-tertiary">{selected.slug}</p>
                </div>
                <p className="text-sm text-secondary">{t("knowledgeTab.accessNote")}</p>
                <div className="divide-y divide-line rounded-lg border border-line">
                  {pendingSources.map((source) => <div key={source.id} className="flex flex-wrap items-center gap-3 px-3 py-2.5 text-sm">{sourceDetails(source)}</div>)}
                </div>
                {pendingSources.length !== pendingIds.length && <p className="text-xs text-warning">{t("attachmentPicker.selectionChanged")}</p>}
                <p className="text-xs leading-relaxed text-tertiary">{t("attachmentPicker.editorSavePublishNote")}</p>
              </>
            ) : (
              <>
                <Input autoFocus aria-label={t("knowledgeTab.searchPlaceholder")} value={search} onChange={(e) => setSearch(e.target.value)} placeholder={t("knowledgeTab.searchPlaceholder")} />
                <p className="text-xs text-tertiary">{t("attachmentPicker.selectionHint")}</p>
                <div className="space-y-1">
                  {filteredSources.map((source) => {
                    const alreadyAdded = connectedIds.includes(source.id);
                    return (
                      <label key={source.id} className={`flex flex-wrap items-center gap-3 rounded-lg border border-line px-3 py-2.5 text-sm ${alreadyAdded ? "opacity-60" : "cursor-pointer hover:bg-hover"}`}>
                        <input type="checkbox" aria-label={source.name} checked={alreadyAdded || pendingIds.includes(source.id)} disabled={alreadyAdded} onChange={(e) => setPendingIds((current) => e.target.checked ? [...current, source.id] : current.filter((id) => id !== source.id))} className="h-[15px] w-[15px] accent-brand" />
                        {sourceDetails(source)}
                        {alreadyAdded && <span className="text-xs text-tertiary">{t("attachmentPicker.alreadyAdded")}</span>}
                      </label>
                    );
                  })}
                  {filteredSources.length === 0 && <p className="px-3 py-8 text-center text-sm text-tertiary">{t(sources.length === 0 ? "knowledgeTab.noSourcesConfigured" : "knowledgeTab.noSourcesFound")}</p>}
                </div>
              </>
            )}
          </div>
          <div className="flex shrink-0 flex-wrap items-center justify-between gap-3 border-t border-line p-4">
            <p className="text-xs text-tertiary"><span className="font-semibold text-primary">{pendingSources.length}</span> {t("attachmentPicker.selectedCount", { count: pendingSources.length })}</p>
            <div className="flex flex-wrap gap-2">
              {review && <Button type="button" autoFocus onClick={() => setReview(false)}>{t("attachmentPicker.back")}</Button>}
              <Button type="button" variant="ghost" onClick={closePicker}>{t("attachmentPicker.cancel")}</Button>
              <Button type="button" variant="primary" disabled={pendingSources.length === 0} onClick={() => {
                if (!review) { setReview(true); return; }
                if (pendingSources.length === 0) return;
                setSelected({ ...selected, connected_sources: [...new Set([...connectedIds, ...pendingSources.map((source) => source.id)])] });
                closePicker();
              }}>{t(review ? "attachmentPicker.confirmAdd" : "attachmentPicker.addSelected")}</Button>
            </div>
          </div>
        </div>
      </Modal>

      <div className="grid gap-6 border-t border-line pt-6 sm:grid-cols-2">
        <Field label={t("knowledgeTab.topKLabel")} hint={t("knowledgeTab.topKHint")}>
          <Input
            type="number"
            min={1}
            max={20}
            value={selected.retrieval_top_k}
            onChange={(e) =>
              setSelected({
                ...selected,
                retrieval_top_k: Math.min(20, Math.max(1, parseInt(e.target.value || "5", 10))),
              })
            }
          />
        </Field>

        <label
          className={`rounded-[14px] border border-line bg-card px-4 py-3.5 ${uploadsAvailable ? "cursor-pointer" : "cursor-not-allowed opacity-60"}`}
          title={uploadsAvailable ? "" : t("knowledgeTab.enableUploadsFirst")}
        >
          <div className="flex items-start gap-2">
            <input
              type="checkbox"
              checked={selected.allow_uploads !== false}
              onChange={(e) => setSelected({ ...selected, allow_uploads: e.target.checked })}
              disabled={!uploadsAvailable}
              className="mt-0.5 accent-brand"
            />
            <span>
              <span className="block text-sm font-semibold text-primary">{t("knowledgeTab.allowUploads")}</span>
              <span className="mt-0.5 block text-xs text-tertiary">
                {uploadsAvailable ? t("knowledgeTab.allowUploadsEnabledHint") : t("knowledgeTab.allowUploadsDisabledHint")}
              </span>
            </span>
          </div>
        </label>
      </div>
    </div>
  );
}

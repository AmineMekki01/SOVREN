import { useTranslation } from "react-i18next";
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
  const connectedCount = (selected.connected_sources || []).length;
  const uploadsAvailable = !!(uploadSettings?.enabled && uploadSettings?.s3_connector_id && uploadSettings?.s3_bucket);

  return (
    <div className="max-w-[920px] space-y-6">
      <div>
        <div className="mb-2 flex items-baseline gap-3">
          <p className="eyebrow">
            {t("knowledgeTab.connectedSources")} · {connectedCount} / {sources.length}
          </p>
        </div>
        <p className="mb-3 text-xs text-tertiary">{t("knowledgeTab.connectedSourcesHint")}</p>
        <div className="overflow-hidden rounded-[14px] border border-line bg-card">
          {sources.length === 0 && (
            <p className="p-3 text-xs text-tertiary">{t("knowledgeTab.noSourcesConfigured")}</p>
          )}
          {sources.map((s) => {
            const checked = (selected.connected_sources || []).includes(s.id);
            const synced = timeAgo(s.last_sync_at);
            return (
              <label
                key={s.id}
                className="flex cursor-pointer items-center gap-3 border-t border-line px-3 py-2.5 text-sm transition first:border-t-0 hover:bg-hover"
              >
                <input
                  type="checkbox"
                  checked={checked}
                  onChange={() => {
                    const current = selected.connected_sources || [];
                    const next = checked
                      ? current.filter((x) => x !== s.id)
                      : [...current, s.id];
                    setSelected({ ...selected, connected_sources: next });
                  }}
                  className="h-[15px] w-[15px] accent-brand"
                />
                <div className="min-w-0 flex-1">
                  <p className="truncate font-medium text-primary">{s.name}</p>
                  <p className="text-[11px] text-tertiary">
                    {s.source_type} · {s.chunk_count.toLocaleString()} {t("knowledgeTab.chunksWord")}
                    {synced ? ` · ${t("knowledgeTab.syncedAgo", { time: synced })}` : ""}
                  </p>
                </div>
                <Tag variant={s.status === "ready" ? "success" : s.status === "error" ? "danger" : "neutral"}>
                  {s.status}
                </Tag>
              </label>
            );
          })}
        </div>
        {connectedCount > 0 && (
          <p className="mt-3 text-xs text-brand">{t("knowledgeTab.sourcesConnected", { count: connectedCount })}</p>
        )}
      </div>

      <div className="grid grid-cols-2 gap-6 border-t border-line pt-6">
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

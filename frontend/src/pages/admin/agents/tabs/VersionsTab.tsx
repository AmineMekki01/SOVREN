import { useTranslation } from "react-i18next";
import { Loader2, History, Eye, RotateCcw } from "lucide-react";
import type { AgentVersion } from "@/lib/api";
import { formatDateTime } from "../agentUtils";
import { Table, THead, TH, TRow, TCell } from "@/components/ui/Table";
import Tag from "@/components/ui/Tag";

interface Props {
  versions: AgentVersion[];
  publishedVersionId: string | null;
  restoring: boolean;
  onViewVersion: (versionId: string) => void;
  onRestoreVersion: (versionId: string) => void;
}

export default function VersionsTab({ versions, publishedVersionId, restoring, onViewVersion, onRestoreVersion }: Props) {
  const { t } = useTranslation("adminAgents");
  return (
    <div className="max-w-[920px] space-y-4">
      <div className="flex items-center justify-between">
        <p className="eyebrow">{t("versionsTab.title")}</p>
        {restoring && <Loader2 className="h-4 w-4 animate-spin text-tertiary" />}
      </div>

      {versions.length === 0 ? (
        <div className="border border-dashed border-line py-10 text-center">
          <History className="mx-auto mb-2 h-8 w-8 text-tertiary" />
          <p className="text-sm text-tertiary">{t("versionsTab.noVersions")}</p>
          <p className="mt-1 text-xs text-tertiary">{t("versionsTab.publishHint")}</p>
        </div>
      ) : (
        <div className="border border-line bg-card">
          <Table>
            <THead>
              <TH>{t("versionsTab.colVersion")}</TH>
              <TH>{t("versionsTab.colDate")}</TH>
              <TH>{t("versionsTab.colAuthor")}</TH>
              <TH>{t("versionsTab.colNotes")}</TH>
              <TH align="right">{t("versionsTab.colActions")}</TH>
            </THead>
            <tbody>
              {versions.map((v) => (
                <TRow key={v.id} className="hover:bg-hover">
                  <TCell>
                    <div className="flex items-center gap-2">
                      <button onClick={() => onViewVersion(v.id)} className="font-mono text-xs text-secondary transition hover:text-brand">
                        v{v.version_number}
                      </button>
                      {v.id === publishedVersionId && (
                        <Tag variant="success" dot>{t("versionsTab.live")}</Tag>
                      )}
                    </div>
                  </TCell>
                  <TCell className="text-secondary">{formatDateTime(v.created_at)}</TCell>
                  <TCell className="text-secondary">{v.created_by || "—"}</TCell>
                  <TCell className="max-w-xs truncate text-secondary">{v.notes || "—"}</TCell>
                  <TCell align="right">
                    <button
                      onClick={() => onViewVersion(v.id)}
                      className="mr-2 inline-flex items-center gap-1 px-2 py-1 text-xs text-secondary transition hover:bg-hover hover:text-primary"
                    >
                      <Eye className="h-3 w-3" />
                      {t("versionsTab.view")}
                    </button>
                    <button
                      onClick={() => onRestoreVersion(v.id)}
                      disabled={restoring}
                      className="inline-flex items-center gap-1 px-2 py-1 text-xs text-secondary transition hover:bg-hover hover:text-primary disabled:opacity-40"
                    >
                      <RotateCcw className="h-3 w-3" />
                      {t("versionsTab.restore")}
                    </button>
                  </TCell>
                </TRow>
              ))}
            </tbody>
          </Table>
        </div>
      )}
    </div>
  );
}

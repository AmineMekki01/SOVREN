import { Fragment, useState } from "react";
import { useTranslation } from "react-i18next";
import { Eye, History, RotateCcw, X } from "lucide-react";
import type { AgentWorkflowVersion, AgentWorkflowVersionDetail } from "@/lib/api";
import { formatDateTime } from "./agentUtils";
import { Table } from "@/components/ui/Table";

interface Props {
  versions: AgentWorkflowVersion[];
  restoring: boolean;
  onClose: () => void;
  onRestore: (versionId: string) => void;
  onView: (versionId: string) => Promise<AgentWorkflowVersionDetail>;
}

export default function WorkflowVersionsPanel({ versions, restoring, onClose, onRestore, onView }: Props) {
  const { t } = useTranslation("adminAgents");
  const [expanded, setExpanded] = useState<Record<string, Record<string, unknown> | undefined>>({});

  const toggleView = async (versionId: string) => {
    if (expanded[versionId] !== undefined) {
      setExpanded((prev) => ({ ...prev, [versionId]: undefined }));
      return;
    }
    const detail = await onView(versionId);
    setExpanded((prev) => ({ ...prev, [versionId]: detail.definition }));
  };

  return (
    <div className="animate-fade-in fixed inset-0 z-[110] flex items-center justify-center bg-black/70 p-4 backdrop-blur-sm">
      <div className="animate-scale-in max-h-[80vh] w-full max-w-2xl overflow-y-auto rounded-2xl border border-line bg-canvas p-6 shadow-2xl">
        <div className="mb-4 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <History className="h-4 w-4 text-tertiary" />
            <h2 className="text-sm font-semibold text-primary">{t("workflowVersionsPanel.title")}</h2>
          </div>
          <button onClick={onClose} className="rounded-lg p-1.5 text-tertiary transition hover:bg-hover hover:text-secondary" aria-label={t("workflowVersionsPanel.close")}>
            <X className="h-4 w-4" />
          </button>
        </div>

        {versions.length === 0 ? (
          <div className="py-10 text-center">
            <History className="mx-auto mb-2 h-8 w-8 text-tertiary" />
            <p className="text-sm text-tertiary">{t("workflowVersionsPanel.noVersions")}</p>
            <p className="mt-1 text-xs text-tertiary">{t("workflowVersionsPanel.publishHint")}</p>
          </div>
        ) : (
          <div className="overflow-hidden rounded-lg border border-line">
            <Table className="text-left">
              <thead className="bg-canvas text-xs uppercase tracking-wide text-tertiary">
                <tr>
                  <th className="px-4 py-2 font-medium">{t("workflowVersionsPanel.colVersion")}</th>
                  <th className="px-4 py-2 font-medium">{t("workflowVersionsPanel.colDate")}</th>
                  <th className="px-4 py-2 font-medium">{t("workflowVersionsPanel.colAuthor")}</th>
                  <th className="px-4 py-2 font-medium">{t("workflowVersionsPanel.colNotes")}</th>
                  <th className="px-4 py-2 text-right font-medium">{t("workflowVersionsPanel.colActions")}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line bg-card">
                {versions.map((v) => (
                  <Fragment key={v.id}>
                    <tr className="transition hover:bg-hover/70">
                      <td className="px-4 py-2.5 font-mono text-xs text-secondary">v{v.version_number}</td>
                      <td className="px-4 py-2.5 text-secondary">{formatDateTime(v.created_at)}</td>
                      <td className="px-4 py-2.5 text-secondary">{v.created_by || "—"}</td>
                      <td className="max-w-xs truncate px-4 py-2.5 text-secondary">{v.notes || "—"}</td>
                      <td className="px-4 py-2.5 text-right">
                        <button
                          onClick={() => toggleView(v.id)}
                          className="mr-2 inline-flex items-center gap-1 rounded-md px-2 py-1 text-xs text-secondary transition hover:bg-hover hover:text-primary"
                        >
                          <Eye className="h-3 w-3" />
                          {t("workflowVersionsPanel.view")}
                        </button>
                        <button
                          onClick={() => onRestore(v.id)}
                          disabled={restoring}
                          className="inline-flex items-center gap-1 rounded-md px-2 py-1 text-xs text-secondary transition hover:bg-hover hover:text-primary disabled:opacity-40"
                        >
                          <RotateCcw className="h-3 w-3" />
                          {t("workflowVersionsPanel.restore")}
                        </button>
                      </td>
                    </tr>
                    {expanded[v.id] && (
                      <tr>
                        <td colSpan={5} className="bg-canvas px-4 py-3">
                          <pre className="max-h-64 overflow-auto whitespace-pre-wrap text-[11px] text-secondary">
                            {JSON.stringify(expanded[v.id], null, 2)}
                          </pre>
                        </td>
                      </tr>
                    )}
                  </Fragment>
                ))}
              </tbody>
            </Table>
          </div>
        )}
      </div>
    </div>
  );
}

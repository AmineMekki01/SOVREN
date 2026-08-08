import { useTranslation } from "react-i18next";
import { Loader2, ThumbsUp, ThumbsDown } from "lucide-react";
import type { AgentFeedbackSummary, MessageFeedback } from "@/lib/api";
import Tag from "@/components/ui/Tag";
import { Table, THead, TH, TRow, TCell } from "@/components/ui/Table";

interface Props {
  feedbackSummary: AgentFeedbackSummary | null;
  feedbackList: MessageFeedback[];
  feedbackLoading: boolean;
  onSelectFeedback: (f: MessageFeedback) => void;
}

export default function FeedbackTab({ feedbackSummary, feedbackList, feedbackLoading, onSelectFeedback }: Props) {
  const { t } = useTranslation("adminAgents");
  return (
    <div className="max-w-[920px] space-y-6">
      {feedbackSummary && (
        <div className="grid grid-cols-2 border border-line sm:grid-cols-4">
          <div className="border-b border-line px-4 py-3 sm:border-b-0 sm:border-r">
            <p className="eyebrow">{t("feedbackTab.total")}</p>
            <p className="mt-1 text-2xl font-extrabold tracking-tight text-primary tabular-nums">{feedbackSummary.total}</p>
          </div>
          <div className="border-b border-line px-4 py-3 sm:border-b-0 sm:border-r">
            <p className="eyebrow">{t("feedbackTab.thumbsUp")}</p>
            <p className="mt-1 text-2xl font-extrabold tracking-tight text-success tabular-nums">{feedbackSummary.thumbs_up}</p>
          </div>
          <div className="border-line px-4 py-3 sm:border-r">
            <p className="eyebrow">{t("feedbackTab.thumbsDown")}</p>
            <p className="mt-1 text-2xl font-extrabold tracking-tight text-danger tabular-nums">{feedbackSummary.thumbs_down}</p>
          </div>
          <div className="px-4 py-3">
            <p className="eyebrow">{t("feedbackTab.positiveRate")}</p>
            <p className="mt-1 text-2xl font-extrabold tracking-tight text-primary tabular-nums">{feedbackSummary.up_rate_pct}%</p>
          </div>
        </div>
      )}

      {feedbackLoading ? (
        <div className="flex items-center justify-center py-12">
          <Loader2 className="h-5 w-5 animate-spin text-tertiary" />
        </div>
      ) : feedbackList.length === 0 ? (
        <div className="border border-dashed border-line px-6 py-8 text-center">
          <p className="text-sm text-tertiary">{t("feedbackTab.noFeedback")}</p>
        </div>
      ) : (
        <div className="border border-line bg-card">
          <Table>
            <THead>
              <TH>{t("feedbackTab.colDate")}</TH>
              <TH>{t("feedbackTab.colUser")}</TH>
              <TH>{t("feedbackTab.colRating")}</TH>
              <TH>{t("feedbackTab.colComment")}</TH>
              <TH>{t("feedbackTab.colScreenshot")}</TH>
            </THead>
            <tbody>
              {feedbackList.map((f) => (
                <TRow key={f.id} className="cursor-pointer hover:bg-hover" onClick={() => onSelectFeedback(f)}>
                  <TCell className="whitespace-nowrap text-secondary">{new Date(f.created_at).toLocaleString()}</TCell>
                  <TCell className="text-secondary">{f.user_id.slice(0, 8)}…</TCell>
                  <TCell>
                    {f.thumbs_up ? (
                      <Tag variant="success">
                        <ThumbsUp className="h-3 w-3" /> {t("feedbackTab.up")}
                      </Tag>
                    ) : (
                      <Tag variant="danger">
                        <ThumbsDown className="h-3 w-3" /> {t("feedbackTab.down")}
                      </Tag>
                    )}
                  </TCell>
                  <TCell className="max-w-xs truncate text-secondary">{f.comment || "—"}</TCell>
                  <TCell>
                    {f.screenshot_attachment_id ? (
                      <span className="text-xs text-brand">{t("feedbackTab.yes")}</span>
                    ) : (
                      <span className="text-xs text-tertiary">{t("feedbackTab.no")}</span>
                    )}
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

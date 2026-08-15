import { useTranslation } from "react-i18next";

import type { ClauseFinding, ContractReview } from "@/pages/chat/api";
import Tag from "@/components/ui/Tag";
import { cn } from "@/components/ui/cn";

interface ContractReviewReportProps {
  review: ContractReview;
}

const VERDICT_BORDER: Record<ClauseFinding["verdict"], string> = {
  critical: "border-l-danger",
  moderate: "border-l-warning",
  compliant: "border-l-success",
};

const VERDICT_TAG_VARIANT: Record<ClauseFinding["verdict"], "danger" | "warning" | "success"> = {
  critical: "danger",
  moderate: "warning",
  compliant: "success",
};

function ClauseCard({ finding }: { finding: ClauseFinding }) {
  const { t } = useTranslation();
  return (
    <div
      className={cn(
        "rounded-lg border border-line border-l-4 bg-canvas px-4 py-3",
        VERDICT_BORDER[finding.verdict]
      )}
    >
      <div className="flex items-center gap-2">
        <Tag variant={VERDICT_TAG_VARIANT[finding.verdict]}>
          {t(`chat.contractReview.verdict.${finding.verdict}`)}
        </Tag>
        <span className="text-sm font-semibold text-primary">{finding.clause_title}</span>
      </div>
      <p className="mt-1.5 text-sm text-secondary">{finding.issue_explanation}</p>
      {finding.citations.length > 0 && (
        <div className="mt-2 flex flex-wrap gap-1.5">
          {finding.citations.map((citation, idx) => (
            <span
              key={idx}
              className="inline-block rounded-full bg-brand-soft px-2 py-0.5 text-[11px] text-brand-hover"
            >
              {citation.locator}
            </span>
          ))}
        </div>
      )}
      {finding.suggested_text && (
        <div className="mt-2 rounded-md border border-line bg-soft px-3 py-2">
          <p className="text-[11px] font-medium uppercase tracking-wide text-secondary">
            {t("chat.contractReview.suggestedText")}
          </p>
          <p className="mt-1 text-sm text-primary">{finding.suggested_text}</p>
        </div>
      )}
    </div>
  );
}

export default function ContractReviewReport({ review }: ContractReviewReportProps) {
  const { t } = useTranslation();
  return (
    <div className="rounded-2xl border border-line bg-card px-4 py-3 shadow-sm">
      <div className="flex flex-wrap gap-4 border-b border-line pb-3 text-sm font-semibold">
        <span className="text-danger">
          {t("chat.contractReview.criticalCount", { count: review.critical_count })}
        </span>
        <span className="text-warning">
          {t("chat.contractReview.moderateCount", { count: review.moderate_count })}
        </span>
        <span className="text-success">
          {t("chat.contractReview.compliantCount", { count: review.compliant_count })}
        </span>
      </div>
      <div className="mt-3 flex flex-col gap-2">
        {review.findings.map((finding) => (
          <ClauseCard key={finding.clause_id} finding={finding} />
        ))}
      </div>
    </div>
  );
}

import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import type { TFunction } from "i18next";
import { Eye, Flag, Loader2, RefreshCw } from "lucide-react";
import {
  api,
  type Conversation,
  type IssueReportOut,
  type IssueReportStatus,
  type PublicIssueReportOut,
} from "@/lib/api";
import AdminPageHeader from "@/pages/admin/shared/AdminPageHeader";

const ISSUE_STATUS_BADGE: Record<IssueReportStatus, string> = {
  open: "bg-brand/10 text-brand border-brand/20",
  investigating: "bg-warning-soft text-warning border-warning/20",
  resolved: "bg-success-soft text-success border-success/20",
  closed: "bg-hover text-tertiary border-line",
};

const ISSUE_STATUSES: IssueReportStatus[] = ["open", "investigating", "resolved", "closed"];

function statusLabel(t: TFunction, status: IssueReportStatus | "all"): string {
  const labels: Record<IssueReportStatus | "all", string> = {
    all: t("support.statusAll"),
    open: t("support.statusOpen"),
    investigating: t("support.statusInvestigating"),
    resolved: t("support.statusResolved"),
    closed: t("support.statusClosed"),
  };
  return labels[status];
}

function StatusFilterChips({
  value,
  onChange,
  t,
}: {
  value: IssueReportStatus | "all";
  onChange: (v: IssueReportStatus | "all") => void;
  t: TFunction;
}) {
  return (
    <div className="mb-3 flex flex-wrap items-center gap-2">
      {(["all", ...ISSUE_STATUSES] as const).map((s) => (
        <button
          key={s}
          onClick={() => onChange(s)}
          className={`rounded-full border px-3 py-1 text-xs capitalize transition-colors ${
            value === s
              ? "border-brand-border bg-brand-soft text-brand"
              : "border-line/60 text-secondary hover:text-primary"
          }`}
        >
          {statusLabel(t, s)}
        </button>
      ))}
    </div>
  );
}

function timeAgo(t: TFunction, iso: string | null): string {
  if (!iso) return t("support.never");
  const diff = Date.now() - new Date(iso).getTime();
  const mins = Math.floor(diff / 60000);
  if (mins < 1) return t("support.justNow");
  if (mins < 60) return t("support.minutesAgo", { count: mins });
  const hours = Math.floor(mins / 60);
  if (hours < 24) return t("support.hoursAgo", { count: hours });
  const days = Math.floor(hours / 24);
  return t("support.daysAgo", { count: days });
}

export default function AdminSupport() {
  const { t } = useTranslation("admin");
  const [issues, setIssues] = useState<IssueReportOut[]>([]);
  const [issuesLoading, setIssuesLoading] = useState(true);
  const [myFilter, setMyFilter] = useState<IssueReportStatus | "all">("all");
  const [subject, setSubject] = useState("");
  const [description, setDescription] = useState("");
  const [conversationId, setConversationId] = useState("");
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [submitting, setSubmitting] = useState(false);
  const [issueError, setIssueError] = useState("");

  const [knownIssues, setKnownIssues] = useState<PublicIssueReportOut[]>([]);
  const [knownLoading, setKnownLoading] = useState(true);
  const [knownFilter, setKnownFilter] = useState<IssueReportStatus | "all">("all");
  const [knownError, setKnownError] = useState("");

  const refreshIssues = useCallback(async (status?: IssueReportStatus) => {
    setIssuesLoading(true);
    try {
      setIssues(await api.listIssueReports(status));
      setIssueError("");
    } catch (err: unknown) {
      const detail = err instanceof Error ? err.message : t("support.loadIssuesFailed");
      setIssueError(detail);
    } finally {
      setIssuesLoading(false);
    }
  }, [t]);

  const refreshKnownIssues = useCallback(async (status?: IssueReportStatus) => {
    setKnownLoading(true);
    try {
      setKnownIssues(await api.listKnownIssues(status));
      setKnownError("");
    } catch (err: unknown) {
      const detail = err instanceof Error ? err.message : t("support.loadKnownIssuesFailed");
      setKnownError(detail);
    } finally {
      setKnownLoading(false);
    }
  }, [t]);

  useEffect(() => {
    refreshIssues(myFilter === "all" ? undefined : myFilter);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [myFilter]);

  useEffect(() => {
    refreshKnownIssues(knownFilter === "all" ? undefined : knownFilter);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [knownFilter]);

  useEffect(() => {
    api.listConversations().then(setConversations).catch(() => setConversations([]));
  }, []);

  async function submitIssue(e: React.FormEvent) {
    e.preventDefault();
    if (!subject.trim() || !description.trim()) return;
    setSubmitting(true);
    setIssueError("");
    try {
      const created = await api.createIssueReport({
        subject: subject.trim(),
        description: description.trim(),
        conversation_id: conversationId || null,
      });
      if (myFilter === "all" || myFilter === created.status) {
        setIssues((rows) => [created, ...rows]);
      }
      setSubject("");
      setDescription("");
      setConversationId("");
    } catch (err: unknown) {
      const detail = err instanceof Error ? err.message : t("support.submitIssueFailed");
      setIssueError(detail);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div>
      <AdminPageHeader
        title={t("support.title")}
        description={t("support.description")}
        icon={Flag}
        iconColor="text-brand"
        iconBg="bg-brand/10"
      />

      {/* Known Issues */}
      <h2 className="mb-3 text-xs font-semibold uppercase tracking-wider text-tertiary">
        {t("support.knownIssuesTitle")}
      </h2>
      <p className="mb-3 text-sm text-secondary">
        {t("support.knownIssuesDescription")}
      </p>
      <StatusFilterChips value={knownFilter} onChange={setKnownFilter} t={t} />
      {knownError && (
        <div className="mb-4 rounded-lg border border-danger/30 bg-danger-soft px-4 py-3 text-sm text-danger">
          {knownError}
        </div>
      )}
      {knownLoading ? (
        <div className="flex items-center justify-center py-8 text-secondary">
          <RefreshCw className="mr-2 h-4 w-4 animate-spin" />
          {t("support.loadingKnownIssues")}
        </div>
      ) : knownIssues.length > 0 ? (
        <div className="mb-8 space-y-2">
          {knownIssues.map((issue) => (
            <div key={issue.id} className="rounded-xl border border-line/60 bg-card p-4 shadow-sm">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="text-sm font-medium text-primary">{issue.subject}</p>
                <span
                  className={`rounded-md border px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide ${ISSUE_STATUS_BADGE[issue.status]}`}
                >
                  {statusLabel(t, issue.status)}
                </span>
              </div>
              <p className="mt-1 text-xs text-tertiary">{timeAgo(t, issue.created_at)}</p>
              <p className="mt-2 text-sm text-secondary">{issue.description}</p>
            </div>
          ))}
        </div>
      ) : (
        <div className="mb-8 rounded-2xl border border-line/60 bg-card p-8 text-center text-sm text-tertiary">
          {knownFilter === "all" ? t("support.noKnownIssues") : t("support.noKnownIssuesWithStatus", { status: statusLabel(t, knownFilter) })}
        </div>
      )}

      {/* Report an Issue */}
      <h2 className="mb-3 text-xs font-semibold uppercase tracking-wider text-tertiary">
        {t("support.reportIssueTitle")}
      </h2>
      <div className="mb-6 rounded-2xl border border-line/60 bg-card p-5 shadow-sm">
        <p className="mb-4 text-sm text-secondary">
          {t("support.reportIssueDescription")}
        </p>
        {issueError && (
          <div className="mb-4 rounded-lg border border-danger/30 bg-danger-soft px-4 py-3 text-sm text-danger">
            {issueError}
          </div>
        )}
        <form onSubmit={submitIssue} className="space-y-3">
          <input
            type="text"
            value={subject}
            onChange={(e) => setSubject(e.target.value)}
            placeholder={t("support.subjectPlaceholder")}
            maxLength={200}
            className="w-full rounded-lg border border-line/60 bg-canvas px-3 py-2 text-sm text-primary placeholder:text-tertiary focus:outline-none focus:ring-2 focus:ring-brand/30"
          />
          <textarea
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            placeholder={t("support.descriptionPlaceholder")}
            rows={3}
            maxLength={4000}
            className="w-full resize-none rounded-lg border border-line/60 bg-canvas px-3 py-2 text-sm text-primary placeholder:text-tertiary focus:outline-none focus:ring-2 focus:ring-brand/30"
          />
          {conversations.length > 0 && (
            <select
              value={conversationId}
              onChange={(e) => setConversationId(e.target.value)}
              className="w-full rounded-lg border border-line/60 bg-canvas px-3 py-2 text-sm text-primary focus:outline-none focus:ring-2 focus:ring-brand/30"
            >
              <option value="">{t("support.relatedConversationNone")}</option>
              {conversations.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.title || t("support.untitledConversation")}
                </option>
              ))}
            </select>
          )}
          <button
            type="submit"
            disabled={submitting || !subject.trim() || !description.trim()}
            className="flex items-center gap-1.5 rounded-lg bg-brand px-4 py-2 text-sm font-medium text-white transition hover:bg-brand/90 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {submitting ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Flag className="h-3.5 w-3.5" />}
            {t("support.submit")}
          </button>
        </form>
      </div>

      <h2 className="mb-3 text-xs font-semibold uppercase tracking-wider text-tertiary">
        {t("support.yourReportsTitle")}
      </h2>
      <StatusFilterChips value={myFilter} onChange={setMyFilter} t={t} />
      {issuesLoading ? (
        <div className="flex items-center justify-center py-8 text-secondary">
          <RefreshCw className="mr-2 h-4 w-4 animate-spin" />
          {t("support.loadingYourReports")}
        </div>
      ) : issues.length > 0 ? (
        <div className="space-y-2">
          {issues.map((issue) => (
            <div
              key={issue.id}
              className="rounded-xl border border-line/60 bg-card p-4 shadow-sm"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="text-sm font-medium text-primary">{issue.subject}</p>
                <div className="flex items-center gap-2">
                  {issue.is_public && (
                    <span
                      title={t("support.knownIssueHint")}
                      className="flex items-center gap-1 rounded-md border border-brand-border bg-brand-soft px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-brand"
                    >
                      <Eye className="h-3 w-3" />
                      {t("support.knownIssueBadge")}
                    </span>
                  )}
                  <span
                    className={`rounded-md border px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide ${ISSUE_STATUS_BADGE[issue.status]}`}
                  >
                    {statusLabel(t, issue.status)}
                  </span>
                </div>
              </div>
              <p className="mt-1 text-xs text-tertiary">
                {t("support.reportedByAgo", { email: issue.reported_by_email, time: timeAgo(t, issue.created_at) })}
              </p>
              <p className="mt-2 text-sm text-secondary">{issue.description}</p>
            </div>
          ))}
        </div>
      ) : (
        <div className="rounded-2xl border border-line/60 bg-card p-8 text-center text-sm text-tertiary">
          {myFilter === "all" ? t("support.noReportsYet") : t("support.noReportsWithStatus", { status: statusLabel(t, myFilter) })}
        </div>
      )}
    </div>
  );
}

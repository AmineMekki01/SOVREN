import { useCallback, useEffect, useState } from "react";
import { Flag, Loader2, RefreshCw } from "lucide-react";
import {
  api,
  type IssueReportOut,
  type IssueReportStatus,
  type PublicIssueReportOut,
} from "@/lib/api";
import AdminPageHeader from "@/components/admin/AdminPageHeader";

const ISSUE_STATUS_BADGE: Record<IssueReportStatus, string> = {
  open: "bg-brand/10 text-brand border-brand/20",
  investigating: "bg-warning-soft text-warning border-warning/20",
  resolved: "bg-success-soft text-success border-success/20",
  closed: "bg-hover text-tertiary border-line",
};

const ISSUE_STATUSES: IssueReportStatus[] = ["open", "investigating", "resolved", "closed"];

function StatusFilterChips({
  value,
  onChange,
}: {
  value: IssueReportStatus | "all";
  onChange: (v: IssueReportStatus | "all") => void;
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
          {s}
        </button>
      ))}
    </div>
  );
}

function timeAgo(iso: string | null): string {
  if (!iso) return "Never";
  const diff = Date.now() - new Date(iso).getTime();
  const mins = Math.floor(diff / 60000);
  if (mins < 1) return "Just now";
  if (mins < 60) return `${mins}m ago`;
  const hours = Math.floor(mins / 60);
  if (hours < 24) return `${hours}h ago`;
  const days = Math.floor(hours / 24);
  return `${days}d ago`;
}

export default function AdminSupport() {
  const [issues, setIssues] = useState<IssueReportOut[]>([]);
  const [issuesLoading, setIssuesLoading] = useState(true);
  const [myFilter, setMyFilter] = useState<IssueReportStatus | "all">("all");
  const [subject, setSubject] = useState("");
  const [description, setDescription] = useState("");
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
      const detail = err instanceof Error ? err.message : "Failed to load issue reports";
      setIssueError(detail);
    } finally {
      setIssuesLoading(false);
    }
  }, []);

  const refreshKnownIssues = useCallback(async (status?: IssueReportStatus) => {
    setKnownLoading(true);
    try {
      setKnownIssues(await api.listKnownIssues(status));
      setKnownError("");
    } catch (err: unknown) {
      const detail = err instanceof Error ? err.message : "Failed to load known issues";
      setKnownError(detail);
    } finally {
      setKnownLoading(false);
    }
  }, []);

  useEffect(() => {
    refreshIssues(myFilter === "all" ? undefined : myFilter);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [myFilter]);

  useEffect(() => {
    refreshKnownIssues(knownFilter === "all" ? undefined : knownFilter);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [knownFilter]);

  async function submitIssue(e: React.FormEvent) {
    e.preventDefault();
    if (!subject.trim() || !description.trim()) return;
    setSubmitting(true);
    setIssueError("");
    try {
      const created = await api.createIssueReport({ subject: subject.trim(), description: description.trim() });
      if (myFilter === "all" || myFilter === created.status) {
        setIssues((rows) => [created, ...rows]);
      }
      setSubject("");
      setDescription("");
    } catch (err: unknown) {
      const detail = err instanceof Error ? err.message : "Failed to submit issue report";
      setIssueError(detail);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div>
      <AdminPageHeader
        title="Support"
        description="Known platform-wide issues, and reporting problems directly to Sovren staff"
        icon={Flag}
        iconColor="text-brand"
        iconBg="bg-brand/10"
      />

      {/* Known Issues */}
      <h2 className="mb-3 text-xs font-semibold uppercase tracking-wider text-tertiary">
        Known Issues
      </h2>
      <p className="mb-3 text-sm text-secondary">
        Issues Sovren staff have confirmed and flagged as affecting customers generally.
      </p>
      <StatusFilterChips value={knownFilter} onChange={setKnownFilter} />
      {knownError && (
        <div className="mb-4 rounded-lg border border-danger/30 bg-danger-soft px-4 py-3 text-sm text-danger">
          {knownError}
        </div>
      )}
      {knownLoading ? (
        <div className="flex items-center justify-center py-8 text-secondary">
          <RefreshCw className="mr-2 h-4 w-4 animate-spin" />
          Loading known issues…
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
                  {issue.status}
                </span>
              </div>
              <p className="mt-1 text-xs text-tertiary">{timeAgo(issue.created_at)}</p>
              <p className="mt-2 text-sm text-secondary">{issue.description}</p>
            </div>
          ))}
        </div>
      ) : (
        <div className="mb-8 rounded-2xl border border-line/60 bg-card p-8 text-center text-sm text-tertiary">
          {knownFilter === "all" ? "No known issues right now." : `No known issues with status “${knownFilter}”.`}
        </div>
      )}

      {/* Report an Issue */}
      <h2 className="mb-3 text-xs font-semibold uppercase tracking-wider text-tertiary">
        Report an Issue
      </h2>
      <div className="mb-6 rounded-2xl border border-line/60 bg-card p-5 shadow-sm">
        <p className="mb-4 text-sm text-secondary">
          Something look broken, on our end or unclear whose end it's on? Tell us directly — this
          goes straight to Sovren staff.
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
            placeholder="Short summary (e.g. 'Notion source stuck syncing')"
            maxLength={200}
            className="w-full rounded-lg border border-line/60 bg-canvas px-3 py-2 text-sm text-primary placeholder:text-tertiary focus:outline-none focus:ring-2 focus:ring-brand/30"
          />
          <textarea
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            placeholder="What happened, and when did you first notice it?"
            rows={3}
            maxLength={4000}
            className="w-full resize-none rounded-lg border border-line/60 bg-canvas px-3 py-2 text-sm text-primary placeholder:text-tertiary focus:outline-none focus:ring-2 focus:ring-brand/30"
          />
          <button
            type="submit"
            disabled={submitting || !subject.trim() || !description.trim()}
            className="flex items-center gap-1.5 rounded-lg bg-brand px-4 py-2 text-sm font-medium text-white transition hover:bg-brand/90 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {submitting ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Flag className="h-3.5 w-3.5" />}
            Submit
          </button>
        </form>
      </div>

      <h2 className="mb-3 text-xs font-semibold uppercase tracking-wider text-tertiary">
        Your Reports
      </h2>
      <StatusFilterChips value={myFilter} onChange={setMyFilter} />
      {issuesLoading ? (
        <div className="flex items-center justify-center py-8 text-secondary">
          <RefreshCw className="mr-2 h-4 w-4 animate-spin" />
          Loading your reports…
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
                <span
                  className={`rounded-md border px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide ${ISSUE_STATUS_BADGE[issue.status]}`}
                >
                  {issue.status}
                </span>
              </div>
              <p className="mt-1 text-xs text-tertiary">{timeAgo(issue.created_at)}</p>
              <p className="mt-2 text-sm text-secondary">{issue.description}</p>
            </div>
          ))}
        </div>
      ) : (
        <div className="rounded-2xl border border-line/60 bg-card p-8 text-center text-sm text-tertiary">
          {myFilter === "all" ? "You haven't reported anything yet." : `No reports with status “${myFilter}”.`}
        </div>
      )}
    </div>
  );
}

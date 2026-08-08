import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Ticket, ExternalLink, Loader2 } from "lucide-react";
import type { JiraTicketDraft, JiraTicket } from "@/lib/api";
import { api } from "@/lib/api";
import Field from "@/components/ui/Field";
import Input from "@/components/ui/Input";
import Textarea from "@/components/ui/Textarea";
import Select from "@/components/ui/Select";
import Button from "@/components/ui/Button";
import Tag from "@/components/ui/Tag";

interface TicketDraftCardProps {
  conversationId: string;
  draft: JiraTicketDraft;
  onCreated?: (ticket: JiraTicket) => void;
  onDecline?: () => void;
}

export default function TicketDraftCard({
  conversationId,
  draft,
  onCreated,
  onDecline,
}: TicketDraftCardProps) {
  const { t } = useTranslation();
  const [summary, setSummary] = useState(draft.summary);
  const [description, setDescription] = useState(draft.description);
  const [projectKey, setProjectKey] = useState(draft.project_key || "");
  const [issueType, setIssueType] = useState(draft.issue_type);
  const [creating, setCreating] = useState(false);
  const [created, setCreated] = useState<JiraTicket | null>(null);
  const [error, setError] = useState("");

  const handleCreate = async () => {
    setCreating(true);
    setError("");
    try {
      const ticket = await api.createJiraTicket(conversationId, {
        summary,
        description,
        project_key: projectKey || null,
        issue_type: issueType,
      });
      setCreated(ticket);
      onCreated?.(ticket);
    } catch (err: any) {
      const msg = err?.detail || err?.message || t("chat.jira.createFailed");
      setError(msg);
    } finally {
      setCreating(false);
    }
  };

  if (created) {
    return (
      <div className="max-w-lg border border-success/40 bg-success-soft p-4">
        <div className="mb-2 flex items-center gap-2">
          <Ticket className="h-4 w-4 text-success" />
          <span className="font-medium text-success">{t("chat.jira.ticketCreated")}</span>
        </div>
        <p className="mb-2 text-sm text-primary">
          <span className="font-semibold">{created.key}</span>: {created.summary}
        </p>
        <a
          href={created.url}
          target="_blank"
          rel="noopener noreferrer"
          className="inline-flex items-center gap-1.5 text-sm text-brand hover:text-brand-hover"
        >
          {t("chat.jira.openInJira")} <ExternalLink className="h-3.5 w-3.5" />
        </a>
      </div>
    );
  }

  return (
    <div className="max-w-lg border border-line bg-card">
      <div className="flex items-center gap-2 border-b border-line px-3 py-2">
        <span className="eyebrow text-brand">{t("chat.jira.createTicket")}</span>
        <Tag variant="neutral" className="ml-auto">
          {t("chat.jira.notFiled")}
        </Tag>
      </div>

      <div className="flex flex-col gap-3 bg-soft p-3">
        <Field label={t("chat.jira.summary")}>
          <Input value={summary} onChange={(e) => setSummary(e.target.value)} />
        </Field>

        <Field label={t("chat.jira.description")}>
          <Textarea value={description} onChange={(e) => setDescription(e.target.value)} rows={4} />
        </Field>

        <div className="grid grid-cols-2 gap-3">
          <Field label={t("chat.jira.projectKey")}>
            <Input
              value={projectKey}
              onChange={(e) => setProjectKey(e.target.value)}
              placeholder={t("chat.jira.projectKeyPlaceholder")}
            />
          </Field>
          <Field label={t("chat.jira.issueType")}>
            <Select value={issueType} onChange={(e) => setIssueType(e.target.value)}>
              <option value="Task">Task</option>
              <option value="Bug">Bug</option>
              <option value="Story">Story</option>
              <option value="Incident">Incident</option>
            </Select>
          </Field>
        </div>

        {error && <p className="text-sm text-danger">{error}</p>}

        <div className="flex items-center gap-2 border-t border-line pt-3">
          <Button variant="primary" onClick={handleCreate} disabled={creating}>
            {creating ? (
              <>
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
                {t("chat.jira.creating")}
              </>
            ) : (
              <>
                <Ticket className="h-3.5 w-3.5" />
                {t("chat.jira.createTicketButton")}
              </>
            )}
          </Button>
          <Button variant="ghost" onClick={onDecline} disabled={creating} className="ml-auto">
            {t("chat.jira.cancel")}
          </Button>
        </div>
      </div>
    </div>
  );
}

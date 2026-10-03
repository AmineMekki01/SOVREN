import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { api, type AgentSetting, type DbUser, type Notification } from "@/lib/api";
import Button from "@/components/ui/Button";
import Tag from "@/components/ui/Tag";
import AnnounceModal from "@/pages/admin/agents/modals/AnnounceModal";

interface Props {
  selected: AgentSetting;
  users: DbUser[];
  showAnnounceModal: boolean;
  onOpenAnnounceModal: () => void;
  onCloseAnnounceModal: () => void;
}

function emailToDisplay(users: DbUser[], email: string): string {
  const u = users.find((u) => u.email === email);
  if (!u) return email;
  const display = [u.first_name, u.last_name].filter(Boolean).join(" ");
  return display ? `${display} — ${email}` : email;
}

function formatTimestamp(iso: string): string {
  const d = new Date(iso);
  if (isNaN(d.getTime())) return iso;
  return d.toLocaleString(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
}

export default function DeployTab({ selected, users, showAnnounceModal, onOpenAnnounceModal, onCloseAnnounceModal }: Props) {
  const { t } = useTranslation("adminAgents");
  const visibility = selected.visibility || "all";
  const allowedUsers = selected.allowed_users || [];
  const betaUsers = selected.beta_users || [];
  const [lastAnnouncement, setLastAnnouncement] = useState<Notification | null>(null);

  useEffect(() => {
    if (!selected.is_published) {
      setLastAnnouncement(null);
      return;
    }
    let cancelled = false;
    api.listNotifications({ category: "user", agent_slug: selected.slug, limit: 1 })
      .then((rows) => {
        if (!cancelled) setLastAnnouncement(rows[0] ?? null);
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [selected.slug, selected.is_published, showAnnounceModal]);

  const visibilityLabel =
    visibility === "admin_only"
      ? t("deployTab.visibilityAdminOnly")
      : visibility === "restricted"
        ? t("deployTab.visibilityRestricted")
        : t("deployTab.visibilityAll");

  return (
    <div className="max-w-[760px] space-y-4">
      <div className="border border-line bg-card px-4 py-3">
        <p className="eyebrow">{t("deployTab.currentAccessTitle")}</p>

        <div className="mt-3">
          <p className="eyebrow">{t("deployTab.visibility")}</p>
          <p className="mt-0.5 text-sm font-semibold text-primary">{visibilityLabel}</p>
        </div>

        {visibility === "restricted" && (
          <div className="mt-3 border-t border-line pt-3">
            <p className="eyebrow">{t("deployTab.allowedUsers")}</p>
            {allowedUsers.length === 0 ? (
              <p className="mt-0.5 text-sm text-tertiary">{t("deployTab.noRestrictedUsers")}</p>
            ) : (
              <ul className="mt-1 space-y-0.5">
                {allowedUsers.map((email) => (
                  <li key={email} className="text-sm text-primary">
                    {emailToDisplay(users, email)}
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}

        {betaUsers.length > 0 && (
          <div className="mt-3 border-t border-line pt-3">
            <div className="mb-1 flex items-center gap-2">
              <p className="eyebrow">{t("deployTab.betaTesters")}</p>
              <Tag variant="warning" dot>{t("deployTab.staged")}</Tag>
            </div>
            <p className="mb-1 text-[11px] text-tertiary">{t("deployTab.betaOverrideNote")}</p>
            <ul className="mt-1 space-y-0.5">
              {betaUsers.map((email) => (
                <li key={email} className="text-sm text-primary">
                  {emailToDisplay(users, email)}
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>

      {selected.is_published && selected.visibility === "all" && (
        <div className="border border-line bg-card px-4 py-3">
          <div className="flex items-center justify-between">
            <p className="eyebrow">{t("deployTab.announcements")}</p>
            <Button size="sm" onClick={onOpenAnnounceModal}>{t("deployTab.sendAnnouncement")}</Button>
          </div>
          {lastAnnouncement ? (
            <div className="mt-2">
              <p className="text-sm font-medium text-primary">{lastAnnouncement.title}</p>
              <p className="text-xs text-tertiary">
                {t("deployTab.lastAnnouncedAt", { date: formatTimestamp(lastAnnouncement.created_at) })}
              </p>
            </div>
          ) : (
            <p className="mt-2 text-sm text-tertiary">{t("deployTab.noAnnouncementYet")}</p>
          )}
        </div>
      )}

      {showAnnounceModal && selected.is_published && selected.visibility === "all" && (
        <AnnounceModal
          agentSlug={selected.slug}
          agentName={selected.name || selected.slug}
          onCancel={onCloseAnnounceModal}
          onSent={onCloseAnnounceModal}
        />
      )}
    </div>
  );
}

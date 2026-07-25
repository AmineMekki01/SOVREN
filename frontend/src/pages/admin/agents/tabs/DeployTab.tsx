import { useTranslation } from "react-i18next";
import type { AgentSetting, DbUser } from "@/lib/api";

interface Props {
  selected: AgentSetting;
  users: DbUser[];
}

function emailToDisplay(users: DbUser[], email: string): string {
  const u = users.find((u) => u.email === email);
  if (!u) return email;
  const display = [u.first_name, u.last_name].filter(Boolean).join(" ");
  return display ? `${display} — ${email}` : email;
}

export default function DeployTab({ selected, users }: Props) {
  const { t } = useTranslation("adminAgents");
  const visibility = selected.visibility || "all";
  const allowedUsers = selected.allowed_users || [];
  const betaUsers = selected.beta_users || [];

  const visibilityLabel =
    visibility === "admin_only"
      ? t("deployTab.visibilityAdminOnly")
      : visibility === "restricted"
        ? t("deployTab.visibilityRestricted")
        : t("deployTab.visibilityAll");

  return (
    <div className="space-y-4">
      <div className="rounded-lg border border-line bg-canvas px-4 py-3">
        <span className="text-[11px] font-medium uppercase tracking-wide text-tertiary">
          {t("deployTab.currentAccessTitle")}
        </span>

        <div className="mt-2">
          <span className="text-xs font-medium text-secondary">{t("deployTab.visibility")}</span>
          <p className="mt-0.5 text-sm text-primary">{visibilityLabel}</p>
        </div>

        {visibility === "restricted" && (
          <div className="mt-3">
            <span className="text-xs font-medium text-secondary">{t("deployTab.allowedUsers")}</span>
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
          <div className="mt-3">
            <div className="flex items-center gap-2 mb-1">
              <span className="text-xs font-medium text-secondary">{t("deployTab.betaTesters")}</span>
              <span className="inline-flex items-center gap-1 rounded-full bg-warning-soft px-2 py-0.5 text-[11px] font-medium text-warning border border-warning/20">
                {t("deployTab.staged")}
              </span>
            </div>
            <p className="text-[11px] text-tertiary mb-1">{t("deployTab.betaOverrideNote")}</p>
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
    </div>
  );
}

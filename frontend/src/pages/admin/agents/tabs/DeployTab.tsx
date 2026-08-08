import { useTranslation } from "react-i18next";
import type { AgentSetting, DbUser } from "@/lib/api";
import Tag from "@/components/ui/Tag";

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
              <Tag variant="warning">{t("deployTab.staged")}</Tag>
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
    </div>
  );
}

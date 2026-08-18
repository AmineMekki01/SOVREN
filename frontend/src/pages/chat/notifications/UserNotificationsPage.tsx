import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { ArrowLeft } from "lucide-react";
import NotificationsList from "@/pages/admin/notifications/NotificationsList";

export default function UserNotificationsPage() {
  const { t } = useTranslation();

  return (
    <div className="mx-auto max-w-2xl px-6 py-8">
      <Link to="/" className="mb-6 inline-flex items-center gap-2 text-sm text-secondary hover:text-primary">
        <ArrowLeft className="h-4 w-4" />
        {t("notifications.backToChat")}
      </Link>
      <h1 className="mb-1 text-lg font-semibold text-primary">{t("notifications.bellLabel")}</h1>
      <p className="mb-6 text-sm text-tertiary">{t("notifications.pageDescription")}</p>
      <NotificationsList category="user" />
    </div>
  );
}

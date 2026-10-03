import { useTranslation } from "react-i18next";
import AdminPageHeader from "@/pages/admin/shared/AdminPageHeader";
import NotificationsList from "@/pages/admin/notifications/NotificationsList";

export default function PlatformNotificationsPage() {
  const { t } = useTranslation("admin");
  return (
    <div className="space-y-6">
      <AdminPageHeader title={t("notificationsPage.title")} description={t("notificationsPage.platformDescription")} />
      <NotificationsList category="platform" />
    </div>
  );
}

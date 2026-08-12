import { request } from "@/lib/api-client";

export interface Notification {
  id: string;
  type: string;
  title: string;
  body: string;
  read_at: string | null;
  created_at: string;
}

export const notificationsApi = {
  listNotifications: () => request<Notification[]>("/notifications"),
  markNotificationRead: (id: string) => request<{ status: string }>(`/notifications/${id}/read`, { method: "POST" }),
};

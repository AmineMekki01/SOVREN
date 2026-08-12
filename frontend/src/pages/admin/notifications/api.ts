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
  listNotifications: (params?: { limit?: number; offset?: number }) => {
    const qs = params ? `?${new URLSearchParams(Object.entries(params).filter(([, v]) => v !== undefined).map(([k, v]) => [k, String(v)])).toString()}` : "";
    return request<Notification[]>(`/notifications${qs}`);
  },
  markNotificationRead: (id: string) => request<{ status: string }>(`/notifications/${id}/read`, { method: "POST" }),
  markAllNotificationsRead: () => request<{ status: string }>("/notifications/mark-all-read", { method: "POST" }),
};

import { request } from "@/lib/api-client";

export interface Notification {
  id: string;
  category: "admin" | "user";
  type: string;
  title: string;
  body: string;
  agent_slug: string | null;
  conversation_id?: string | null;
  read_at: string | null;
  created_at: string;
}

function toQueryString(params?: Record<string, string | number | undefined>): string {
  if (!params) return "";
  const entries = Object.entries(params).filter(([, v]) => v !== undefined) as [string, string | number][];
  if (entries.length === 0) return "";
  return `?${new URLSearchParams(entries.map(([k, v]) => [k, String(v)])).toString()}`;
}

export const notificationsApi = {
  listNotifications: (params?: { limit?: number; offset?: number; category?: "admin" | "user"; agent_slug?: string }) =>
    request<Notification[]>(`/notifications${toQueryString(params)}`),
  markNotificationRead: (id: string) => request<{ status: string }>(`/notifications/${id}/read`, { method: "POST" }),
  markAllNotificationsRead: (params?: { category?: "admin" | "user" }) =>
    request<{ status: string }>(`/notifications/mark-all-read${toQueryString(params)}`, { method: "POST" }),
  broadcastNotification: (body: { title: string; body: string; agent_slug?: string }) =>
    request<{ status: string; recipients: number }>("/notifications/broadcast", {
      method: "POST",
      body: JSON.stringify(body),
    }),
};

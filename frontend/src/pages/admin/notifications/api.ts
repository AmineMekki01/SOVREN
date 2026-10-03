import { request } from "@/lib/api-client";

export interface Notification {
  id: string;
  category: "admin" | "user" | "platform";
  type: string;
  priority: "normal" | "important" | "critical";
  action: "none" | "usage" | "agents" | "conversation" | "agent" | "platform_access_requests" | "platform_issue_reports";
  title: string;
  body: string;
  agent_slug: string | null;
  conversation_id?: string | null;
  read_at: string | null;
  resolved_at: string | null;
  expires_at: string | null;
  created_at: string;
}

export interface NotificationInbox {
  items: Notification[];
  unread_count: number;
  next_cursor: string | null;
}

export interface NotificationPreferences {
  in_app_announcements: boolean;
  email_announcements: boolean;
  email_credit_alerts: boolean;
}

function toQueryString(params?: Record<string, string | number | undefined>): string {
  if (!params) return "";
  const entries = Object.entries(params).filter(([, v]) => v !== undefined) as [string, string | number][];
  if (entries.length === 0) return "";
  return `?${new URLSearchParams(entries.map(([k, v]) => [k, String(v)])).toString()}`;
}

export const notificationsApi = {
  getNotificationInbox: (params?: {
    category?: "admin" | "user" | "platform";
    unread_only?: boolean;
    limit?: number;
    cursor?: string;
  }) => request<NotificationInbox>(`/notifications/inbox${toQueryString({
    ...params,
    unread_only: params?.unread_only ? "true" : undefined,
  })}`),
  getNotificationCount: (category?: "admin" | "user" | "platform") =>
    request<{ unread_count: number }>(`/notifications/count${toQueryString({ category })}`),
  getNotification: (id: string) => request<Notification>(`/notifications/${encodeURIComponent(id)}`),
  listNotifications: (params?: { limit?: number; offset?: number; category?: "admin" | "user" | "platform"; agent_slug?: string }) =>
    request<Notification[]>(`/notifications${toQueryString(params)}`),
  markNotificationRead: (id: string) => request<{ status: string }>(`/notifications/${id}/read`, { method: "POST" }),
  markAllNotificationsRead: (params?: { category?: "admin" | "user" | "platform" }) =>
    request<{ status: string }>(`/notifications/mark-all-read${toQueryString(params)}`, { method: "POST" }),
  getNotificationPreferences: () => request<NotificationPreferences>("/notifications/preferences"),
  updateNotificationPreferences: (body: NotificationPreferences) =>
    request<NotificationPreferences>("/notifications/preferences", {
      method: "PUT",
      body: JSON.stringify(body),
    }),
  previewBroadcast: () => request<{ recipients: number }>("/notifications/broadcast/preview"),
  broadcastNotification: (body: { title: string; body: string; agent_slug?: string }, idempotencyKey?: string) =>
    request<{ status: string; recipients: number }>("/notifications/broadcast", {
      method: "POST",
      body: JSON.stringify(body),
      headers: idempotencyKey ? { "Idempotency-Key": idempotencyKey } : undefined,
    }),
};

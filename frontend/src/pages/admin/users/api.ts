import { request } from "@/lib/api-client";

export interface DbUser {
  id: string;
  email: string;
  first_name: string | null;
  last_name: string | null;
  occupation: string | null;
  role: string;
  is_active?: boolean;
  invite_status?: "pending" | "expired" | null;
  created_at: string;
}

export const usersApi = {
  listUsers: () => request<DbUser[]>("/admin/users"),
  inviteUser: (body: { email: string; role: "user" | "admin" | "ai_admin" | "analyst" }) =>
    request<DbUser>("/admin/users/invite", { method: "POST", body: JSON.stringify(body) }),
  updateUser: (id: string, body: { role?: "user" | "admin" | "ai_admin" | "analyst"; is_active?: boolean }) =>
    request<DbUser>(`/admin/users/${encodeURIComponent(id)}`, { method: "PATCH", body: JSON.stringify(body) }),
  resendInvite: (id: string) =>
    request<DbUser>(`/admin/users/${encodeURIComponent(id)}/resend-invite`, { method: "POST" }),
  cancelInvite: (id: string) =>
    request<void>(`/admin/users/${encodeURIComponent(id)}`, { method: "DELETE" }),
};

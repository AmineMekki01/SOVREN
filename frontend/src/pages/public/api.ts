import { request } from "@/lib/api-client";

export interface User {
  id: string;
  email: string;
  role: "user" | "admin" | "ai_admin" | "analyst";
  is_platform_staff?: boolean;
  is_active?: boolean;
  preferred_language?: "fr" | "en";
  tenant_name?: string | null;
  tenant_slug?: string | null;
  created_at: string;
}

export interface AuthResponse {
  access_token: string;
  token_type: string;
  user: User;
}

export interface AccessRequestCreate {
  company: string;
  full_name: string;
  email: string;
  job_title?: string | null;
  message?: string | null;
  locale: "fr" | "en";
}

export const publicApi = {
  login: (email: string, password: string) =>
    request<AuthResponse>("/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    }),
  acceptInvite: (token: string, password: string) =>
    request<AuthResponse>("/auth/accept-invite", {
      method: "POST",
      body: JSON.stringify({ token, password }),
    }),
  exchangeSsoCode: (code: string) =>
    request<AuthResponse>("/auth/sso/exchange", {
      method: "POST",
      body: JSON.stringify({ code }),
    }),
  me: () => request<User>("/auth/me"),
  logout: () => request<void>("/auth/logout", { method: "POST" }),
  updatePreferredLanguage: (preferred_language: "fr" | "en") =>
    request<User>("/auth/me/preferences", {
      method: "PATCH",
      body: JSON.stringify({ preferred_language }),
    }),
  resolveLoginMethod: (email: string) =>
    request<{ method: "sso" | "password"; sso_login_url?: string }>("/auth/login/resolve", {
      method: "POST",
      body: JSON.stringify({ email }),
    }),

  // Self-serve user data export/erasure
  exportMyData: () => request<Record<string, unknown>>("/users/me/export-data"),
  clearMyData: (password: string) =>
    request<void>("/users/me/data", { method: "DELETE", body: JSON.stringify({ password }) }),

  requestAccess: (body: AccessRequestCreate) =>
    request<{ received: boolean }>("/access-requests", {
      method: "POST",
      body: JSON.stringify(body),
    }),
};

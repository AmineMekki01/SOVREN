import { request } from "@/lib/api-client";

export interface SSOSettingsOut {
  provider_name: string;
  client_id: string;
  client_secret_set: boolean;
  issuer_url: string;
  enabled: boolean;
}

export const ssoApi = {
  getSsoSettings: () => request<SSOSettingsOut>("/admin/sso-settings"),
  updateSsoSettings: (body: {
    provider_name: string;
    client_id: string;
    client_secret?: string | null;
    issuer_url: string;
    enabled: boolean;
  }) =>
    request<SSOSettingsOut>("/admin/sso-settings", {
      method: "PUT",
      body: JSON.stringify(body),
    }),
  testSsoConnection: (issuer_url: string) =>
    request<{
      ok: boolean;
      authorization_endpoint?: string;
      token_endpoint?: string;
      jwks_uri?: string;
    }>("/admin/sso-settings/test", { method: "POST", body: JSON.stringify({ issuer_url }) }),
};

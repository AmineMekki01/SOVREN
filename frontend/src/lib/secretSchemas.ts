export interface SecretField {
  key: string;
  label: string;
  sensitive: boolean;
  required: boolean;
}

export const SECRET_TYPES = ["jira", "s3", "notion", "gdrive", "slack", "custom"] as const;
export type SecretType = (typeof SECRET_TYPES)[number];

export const SECRET_TYPE_LABELS: Record<SecretType, string> = {
  jira: "Jira",
  s3: "S3 / AWS",
  notion: "Notion",
  gdrive: "Google Drive",
  slack: "Slack",
  custom: "Custom",
};

export const SECRET_TYPE_SCHEMAS: Partial<Record<SecretType, SecretField[]>> = {
  jira: [
    { key: "base_url", label: "Base URL", sensitive: false, required: true },
    { key: "email", label: "Account Email", sensitive: false, required: true },
    { key: "api_token", label: "API Token", sensitive: true, required: true },
  ],
  s3: [
    { key: "access_key", label: "Access Key ID", sensitive: true, required: true },
    { key: "secret_key", label: "Secret Access Key", sensitive: true, required: true },
    { key: "region", label: "Region", sensitive: false, required: false },
    { key: "endpoint_url", label: "Endpoint URL", sensitive: false, required: false },
  ],
  notion: [
    { key: "token", label: "Integration Token", sensitive: true, required: true },
  ],
  gdrive: [
    { key: "service_account_json", label: "Service Account JSON", sensitive: true, required: true },
    { key: "delegated_user", label: "Delegated User", sensitive: false, required: false },
  ],
  slack: [
    { key: "bot_token", label: "Bot Token", sensitive: true, required: true },
    { key: "signing_secret", label: "Signing Secret", sensitive: true, required: true },
  ],
};

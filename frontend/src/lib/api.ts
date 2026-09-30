// Barrel: re-assembles every domain's api.ts slice into the single `api`
// object every page already imports, and re-exports the types that used to
// live here directly so no consumer's import path has to change.
import { coreApi } from "@/lib/api-client";
import { agentTemplatesApi } from "@/pages/admin/agent-templates/api";
import { agentsApi } from "@/pages/admin/agents/api";
import { agentApiKeysApi } from "@/pages/admin/api-keys/api";
import { analyticsApi } from "@/pages/admin/analytics/api";
import { auditLogApi } from "@/pages/admin/audit-log/api";
import { connectorsApi } from "@/pages/admin/connectors/api";
import { adminHealthApi } from "@/pages/admin/health/api";
import { knowledgeSourcesApi } from "@/pages/admin/knowledge-sources/api";
import { llmModelsApi } from "@/pages/admin/llm-models/api";
import { notificationsApi } from "@/pages/admin/notifications/api";
import { secretsApi } from "@/pages/admin/secrets/api";
import { skillsApi } from "@/pages/admin/skills/api";
import { ssoApi } from "@/pages/admin/sso/api";
import { supportApi } from "@/pages/admin/support/api";
import { tracesApi } from "@/pages/admin/traces/api";
import { toolDefinitionsApi } from "@/pages/admin/tools/api";
import { uploadSettingsApi} from "@/pages/admin/upload-settings/api";
import { usageApi } from "@/pages/admin/usage/api";
import { usersApi } from "@/pages/admin/users/api";
import { chatApi } from "@/pages/chat/api";
import { platformAccessRequestsApi } from "@/pages/platform/access-requests/api";
import { platformHealthApi } from "@/pages/platform/health/api";
import { platformIssueReportsApi } from "@/pages/platform/issue-reports/api";
import { platformLlmSettingsApi } from "@/pages/platform/llm-settings/api";
import { platformTenantsApi } from "@/pages/platform/tenants/api";
import { platformUsageApi } from "@/pages/platform/usage/api";
import { platformAttachmentRetentionApi } from "@/pages/platform/attachment-retention/api";
import { publicApi } from "@/pages/public/api";

export const api = {
  ...coreApi,
  ...agentTemplatesApi,
  ...agentsApi,
  ...agentApiKeysApi,
  ...analyticsApi,
  ...auditLogApi,
  ...connectorsApi,
  ...adminHealthApi,
  ...knowledgeSourcesApi,
  ...llmModelsApi,
  ...notificationsApi,
  ...secretsApi,
  ...skillsApi,
  ...ssoApi,
  ...supportApi,
  ...tracesApi,
  ...toolDefinitionsApi,
  ...uploadSettingsApi,
  ...usageApi,
  ...usersApi,
  ...chatApi,
  ...platformAccessRequestsApi,
  ...platformHealthApi,
  ...platformIssueReportsApi,
  ...platformLlmSettingsApi,
  ...platformTenantsApi,
  ...platformUsageApi,
  ...platformAttachmentRetentionApi,
  ...publicApi,
};

// `ApiError` is used with `instanceof` at call sites, so it must stay a
// real value export (not `export type`), same for `getToken`.
export { ApiError, getToken, setToken, streamRequest, tryRefresh } from "@/lib/api-client";
export type { Agent } from "@/lib/api-client";

export * from "@/pages/admin/agent-templates/api";
export * from "@/pages/admin/agents/api";
export * from "@/pages/admin/api-keys/api";
export * from "@/pages/admin/analytics/api";
export * from "@/pages/admin/audit-log/api";
export * from "@/pages/admin/connectors/api";
export * from "@/pages/admin/health/api";
export * from "@/pages/admin/knowledge-sources/api";
export * from "@/pages/admin/llm-models/api";
export * from "@/pages/admin/notifications/api";
export * from "@/pages/admin/secrets/api";
export * from "@/pages/admin/skills/api";
export * from "@/pages/admin/sso/api";
export * from "@/pages/admin/support/api";
export * from "@/pages/admin/traces/api";
export * from "@/pages/admin/tools/api";
export * from "@/pages/admin/upload-settings/api";
export * from "@/pages/admin/usage/api";
export * from "@/pages/admin/users/api";
export * from "@/pages/chat/api";
export * from "@/pages/platform/access-requests/api";
export * from "@/pages/platform/health/api";
export * from "@/pages/platform/issue-reports/api";
export * from "@/pages/platform/llm-settings/api";
export * from "@/pages/platform/tenants/api";
export * from "@/pages/platform/usage/api";
export * from "@/pages/platform/attachment-retention/api";
export * from "@/pages/public/api";

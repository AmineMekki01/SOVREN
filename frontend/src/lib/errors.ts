export type ErrorCode =
  | "authentication_required"
  | "permission_denied"
  | "tenant_context_missing"
  | "agent_unavailable"
  | "knowledge_no_match"
  | "knowledge_unavailable"
  | "provider_unavailable"
  | "credit_exhausted"
  | "run_cancelled"
  | "run_timed_out"
  | "run_limit_reached"
  | "tool_approval_required"
  | "tool_failed"
  | "invalid_request"
  | "internal_error";

export interface PublicErrorPayload {
  detail: string;
  code: ErrorCode;
  retryable: boolean;
}

export const connectionError: PublicErrorPayload = {
  detail: "Connection lost while streaming.",
  code: "provider_unavailable",
  retryable: true,
};

export function normalizePublicError(
  value: Partial<PublicErrorPayload> | null | undefined,
  fallback: PublicErrorPayload = connectionError,
): PublicErrorPayload {
  return {
    detail: typeof value?.detail === "string" ? value.detail : fallback.detail,
    code: typeof value?.code === "string" ? value.code : fallback.code,
    retryable: typeof value?.retryable === "boolean" ? value.retryable : fallback.retryable,
  };
}

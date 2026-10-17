export interface CommandApproval {
  id: string; user_id: string; workspace_id: string; conversation_id: string; operation_id: string;
  command: string; directory: string; task: string; reason: string;
  rule_label: string; rule_kind: "prefix" | "exact"; expires_at: number;
}
export type CommandDecision = "once" | "always" | "deny";

export function desktopNeedsRestart(error: unknown): boolean {
  return /No handler registered for ['"]local-coding-(?:info|connect|process|cancel|command-decision|clear-command-rules)['"]/.test(
    error instanceof Error ? error.message : String(error),
  );
}

export function desktopErrorMessage(error: unknown, t: (key: string) => string): string {
  return desktopNeedsRestart(error)
    ? t("coding.localRestartRequired")
    : error instanceof Error ? error.message : String(error);
}

import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { useAuth } from "@/stores/auth";
import { getFreshToken } from "@/lib/api-client";
import { codingApi } from "./api";
import { desktopErrorMessage, desktopNeedsRestart, type CommandApproval, type CommandDecision } from "./desktopBridge";

// Cover the 330-second relay allowance and bounded connection/result overhead.
const OPERATION_TOKEN_LIFETIME = 420;
// Authenticate/reconcile once a minute; poll for work more often without
// re-checking identity. The default API limit is 60 requests/minute.
const SESSION_CHECK_MS = 60_000;
const IDLE_POLL_MS = 3_000;
const BUSY_POLL_MS = 250;
const MAX_BACKOFF_MS = 30_000;

/** The desktop initiates outbound requests; no localhost server is exposed. */
export function useLocalCodingBridge() {
  const { t } = useTranslation();
  const userId = useAuth(state => state.user?.id);
  const [error, setError] = useState("");
  const [approvals, setApprovals] = useState<CommandApproval[]>([]);
  const [deciding, setDeciding] = useState<string | null>(null);
  const decide = useCallback(async (request: CommandApproval, decision: CommandDecision) => {
    const bridge = window.electronAPI?.localCoding;
    if (!bridge?.decideCommand) { setError(t("coding.localRestartRequired")); return; }
    setDeciding(request.id); setError("");
    try {
      const token = await getFreshToken(OPERATION_TOKEN_LIFETIME);
      if (!token) throw new Error(t("coding.localSessionUnavailable"));
      await bridge.decideCommand({token, request_id: request.id, decision});
      setApprovals(rows => rows.filter(row => row.id !== request.id));
    } catch (e) { setError(desktopErrorMessage(e, t)); }
    finally { setDeciding(null); }
  }, [userId, t]);
  useEffect(() => {
    const bridge = window.electronAPI?.localCoding;
    if (!bridge || !userId) return;
    let active = true;
    setApprovals([]);
    let lastSessionCheck = 0;
    let deviceId: string | undefined;
    let failures = 0;

    const loadSession = async () => {
      const token = await getFreshToken(OPERATION_TOKEN_LIFETIME);
      if (!active) return null;
      if (!token) throw new Error(t("coding.localSessionUnavailable"));
      const info = await bridge.info({token});
      if (!active) return null;
      deviceId = info.device_id;
      lastSessionCheck = Date.now();
      setApprovals((info.approvals || []).filter(row => row.user_id === userId));
      return info;
    };
    const refreshAfterApproval = () => {
      void loadSession().catch(e => { if (active) setError(desktopErrorMessage(e, t)); });
    };
    const unsubscribe = bridge.onApprovalsChanged?.(refreshAfterApproval);
    let timer: ReturnType<typeof setTimeout> | undefined;
    let restartRequired = false;
    let operationError = false;
    async function poll() {
      let processed = false;
      try {
        if (!deviceId || Date.now() - lastSessionCheck >= SESSION_CHECK_MS) await loadSession();
        if (!deviceId) throw new Error(t("coding.localSessionUnavailable"));
        const jobs = await codingApi.pendingLocal(deviceId);
        processed = jobs.length > 0;
        for (const job of jobs) {
          const token = await getFreshToken(OPERATION_TOKEN_LIFETIME);
          if (!active) break;
          if (!token) throw new Error(t("coding.localSessionUnavailable"));
          const result = await bridge!.process({token, operation_id: job.id}).catch(error => {
            operationError = true;
            throw error;
          });
          if (result.cancelled) {
            operationError = true;
            throw new Error(t("coding.localOperationInterrupted"));
          }
          if (result.completed) operationError = false;
        }
        failures = 0;
        if (active && !operationError) setError("");
      } catch (e) {
        failures += 1;
        restartRequired = desktopNeedsRestart(e);
        if (active) setError(desktopErrorMessage(e, t));
      } finally {
        if (active && !restartRequired) {
          const delay = failures
            ? Math.min(MAX_BACKOFF_MS, IDLE_POLL_MS * 2 ** Math.min(failures, 3))
            : processed ? BUSY_POLL_MS : IDLE_POLL_MS;
          timer = setTimeout(() => { void poll(); }, delay);
        }
      }
    }
    void poll();
    return () => {
      active = false;
      unsubscribe?.();
      if (timer) clearTimeout(timer);
      void bridge.cancel().catch(() => {});
    };
  }, [userId]);
  return { error, approvals, deciding, decide };
}

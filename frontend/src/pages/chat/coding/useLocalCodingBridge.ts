import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { useAuth } from "@/stores/auth";
import { getFreshToken } from "@/lib/api-client";
import { codingApi } from "./api";
import { desktopErrorMessage, desktopNeedsRestart, type CommandApproval, type CommandDecision } from "./desktopBridge";

// Cover the 330-second relay allowance and bounded connection/result overhead.
const OPERATION_TOKEN_LIFETIME = 420;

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
    const refreshApprovals = async () => {
      try {
        const token = await getFreshToken(OPERATION_TOKEN_LIFETIME);
        if (!active) return;
        if (!token) throw new Error(t("coding.localSessionUnavailable"));
        const info = await bridge.info({token});
        if (active) setApprovals((info.approvals || []).filter(row => row.user_id === userId));
      } catch (e) { if (active) setError(desktopErrorMessage(e, t)); }
    };
    const unsubscribe = bridge.onApprovalsChanged?.(() => { void refreshApprovals(); });
    let timer: ReturnType<typeof setTimeout> | undefined;
    let restartRequired = false;
    let operationError = false;
    async function poll() {
      try {
        const token = await getFreshToken(OPERATION_TOKEN_LIFETIME);
        if (!active) return;
        if (!token) throw new Error(t("coding.localSessionUnavailable"));
        const {device_id, approvals: pending} = await bridge!.info({token});
        if (!active) return;
        setApprovals((pending || []).filter(row => row.user_id === userId));
        const jobs = await codingApi.pendingLocal(device_id);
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
        if (active && !operationError) setError("");
      } catch (e) {
        restartRequired = desktopNeedsRestart(e);
        if (active) setError(desktopErrorMessage(e, t));
      } finally {
        if (active && !restartRequired) timer = setTimeout(() => { void poll(); }, 1500);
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

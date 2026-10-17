import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { useAuth } from "@/stores/auth";
import { getToken } from "@/lib/api-client";
import { codingApi } from "./api";
import { desktopErrorMessage, desktopNeedsRestart, type CommandApproval, type CommandDecision } from "./desktopBridge";

/** The desktop initiates outbound requests; no localhost server is exposed. */
export function useLocalCodingBridge() {
  const { t } = useTranslation();
  const userId = useAuth(state => state.user?.id);
  const [error, setError] = useState("");
  const [approvals, setApprovals] = useState<CommandApproval[]>([]);
  const [deciding, setDeciding] = useState<string | null>(null);
  const decide = useCallback(async (request: CommandApproval, decision: CommandDecision) => {
    const bridge = window.electronAPI?.localCoding;
    const token = getToken();
    if (!token || !bridge?.decideCommand) { setError(t("coding.localRestartRequired")); return; }
    setDeciding(request.id); setError("");
    try {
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
      const token = getToken();
      if (!token) return;
      try {
        const info = await bridge.info({token});
        if (active) setApprovals((info.approvals || []).filter(row => row.user_id === userId));
      } catch (e) { if (active) setError(desktopErrorMessage(e, t)); }
    };
    const unsubscribe = bridge.onApprovalsChanged?.(() => { void refreshApprovals(); });
    let timer: ReturnType<typeof setTimeout> | undefined;
    let restartRequired = false;
    async function poll() {
      try {
        const token = getToken();
        const {device_id, approvals: pending} = await bridge!.info(token ? {token} : undefined);
        if (!active) return;
        setApprovals((pending || []).filter(row => row.user_id === userId));
        const jobs = await codingApi.pendingLocal(device_id);
        for (const job of jobs) {
          const token = getToken();
          if (!active || !token) break;
          await bridge!.process({token, operation_id: job.id});
        }
        if (active) setError("");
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

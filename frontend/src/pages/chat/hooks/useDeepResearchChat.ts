import { useCallback, useRef, useState } from "react";

import { chatApi } from "@/pages/chat/api";
import { normalizePublicError, type PublicErrorPayload } from "@/lib/errors";
import type { SourceInfo } from "@/pages/chat/hooks/useChatStream";

export interface DeepResearchStep {
  step: string;
  detail: string;
}

export interface DeepResearchCallbacks {
  onStep?: (step: DeepResearchStep) => void;
  onClarification?: (question: string, messageId?: string) => void;
  onToken: (delta: string) => void;
  onSources?: (sources: SourceInfo[]) => void;
  onDone?: (messageId: string, title?: string, hasTrace?: boolean) => void;
  onError?: (error: PublicErrorPayload) => void;
}

export function useDeepResearchChat() {
  const [streaming, setStreaming] = useState(false);
  const [clarification, setClarification] = useState<string | null>(null);
  const [steps, setSteps] = useState<DeepResearchStep[]>([]);
  const wsRef = useRef<WebSocket | null>(null);
  const callbacksRef = useRef<DeepResearchCallbacks | null>(null);

  const stop = useCallback(() => {
    if (wsRef.current) {
      wsRef.current.close();
      wsRef.current = null;
    }
    setStreaming(false);
    setClarification(null);
  }, []);

  const send = useCallback(
    async (conversationId: string, content: string, agent: string, _mode: string, callbacks: DeepResearchCallbacks) => {
      setStreaming(true);
      setClarification(null);
      setSteps([]);
      callbacksRef.current = callbacks;

      let ticket: string;
      try {
        ({ ticket } = await chatApi.getWsTicket());
      } catch {
        setStreaming(false);
        callbacks.onError?.({
          detail: "Could not start deep research: failed to authenticate.",
          code: "authentication_required",
          retryable: false,
        });
        return;
      }
      const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
      const wsUrl = `${protocol}//${window.location.host}/api/ws/chat/${conversationId}?ticket=${ticket}`;

      const ws = new WebSocket(wsUrl);
      wsRef.current = ws;

      ws.onmessage = (event) => {
        try {
          const data = JSON.parse(event.data);
          const type = data.type;
          const cb = callbacksRef.current ?? callbacks;

          if (type === "step") {
            const stepInfo = { step: data.step, detail: data.detail || "" };
            setSteps((prev) => [...prev, stepInfo]);
            cb.onStep?.(stepInfo);
          } else if (type === "clarification") {
            setClarification(data.question);
            cb.onClarification?.(data.question, data.message_id);
          } else if (type === "sources") {
            cb.onSources?.(data.sources || []);
          } else if (type === "token") {
            cb.onToken(data.delta || "");
          } else if (type === "done") {
            setStreaming(false);
            cb.onDone?.(data.message_id || "", data.title, data.has_trace);
            ws.close();
            wsRef.current = null;
          } else if (type === "error") {
            setStreaming(false);
            cb.onError?.(normalizePublicError(data));
            ws.close();
            wsRef.current = null;
          }
        } catch {
        }
      };

      ws.onerror = () => {
        setStreaming(false);
        (callbacksRef.current ?? callbacks).onError?.({
          detail: "WebSocket connection error",
          code: "provider_unavailable",
          retryable: true,
        });
        wsRef.current = null;
      };

      ws.onclose = () => {
        setStreaming(false);
        wsRef.current = null;
      };

      ws.onopen = () => {
        ws.send(JSON.stringify({
          type: "message",
          content,
          agent,
          mode: _mode,
        }));
      };
    },
    [],
  );

  const sendClarificationResponse = useCallback(
    async (answer: string, agent: string, callbacks?: DeepResearchCallbacks) => {
      const ws = wsRef.current;
      if (!ws || ws.readyState !== WebSocket.OPEN) return;

      setClarification(null);
      setSteps([]);
      setStreaming(true);

      if (callbacks) {
        callbacksRef.current = callbacks;
      }

      ws.send(JSON.stringify({
        type: "clarification_response",
        content: answer,
        agent,
      }));
    },
    [],
  );

  return {
    send,
    stop,
    sendClarificationResponse,
    streaming,
    clarification,
    steps,
  };
}

import { useCallback, useRef, useState } from "react";

import { getToken } from "@/lib/api";
import { connectionError, normalizePublicError, type PublicErrorPayload } from "@/lib/errors";
import type { ContractReview, NewPendingQuestionPayload, WorkflowRunTrace } from "@/pages/chat/api";

export interface SourceInfo {
  rank: number;
  title: string;
  id: string;
  url: string | null;
}

export interface StepPayload {
  step: string;
  tool?: string;
  detail?: string | null;
}

export interface StreamCallbacks {
  onAgent?: (agent: string) => void;
  onToken: (delta: string) => void;
  onSources?: (sources: SourceInfo[]) => void;
  onChart?: (charts: Record<string, unknown>) => void;
  onContractReview?: (review: ContractReview) => void;
  onStep?: (payload: StepPayload) => void;
  onTitle?: (title: string) => void;
  onDone?: (payload: {
    message_id: string; title: string | null; user_message_id?: string;
    has_trace?: boolean; workflow_runs?: WorkflowRunTrace[];
    new_pending_question?: NewPendingQuestionPayload;
  }) => void;
  onError?: (error: PublicErrorPayload) => void;
}

async function _parseSSEStream(
  res: Response,
  callbacks: StreamCallbacks,
  setStreaming: (v: boolean) => void,
) {
  if (!res.ok || !res.body) {
    let error: PublicErrorPayload = {
      detail: `Request failed (${res.status})`,
      code: res.status === 401 ? "authentication_required" : "internal_error",
      retryable: res.status >= 500,
    };
    try {
      const body = await res.json();
      error = normalizePublicError(body, error);
    } catch {
    }
    callbacks.onError?.(error);
    setStreaming(false);
    return;
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });

      const blocks = buffer.split(/\r?\n\r?\n/);
      buffer = blocks.pop() ?? "";

      for (const block of blocks) {
        let event = "message";
        let data = "";
        for (const line of block.split(/\r?\n/)) {
          if (line.startsWith("event:")) event = line.slice(6).trim();
          else if (line.startsWith("data:")) data += line.slice(5).trim();
        }
        if (!data) continue;

        try {
          const payload = JSON.parse(data);
          if (event === "agent") callbacks.onAgent?.(payload.agent);
          else if (event === "token") {
            callbacks.onToken(payload.delta);
          }
          else if (event === "sources") callbacks.onSources?.(payload.sources);
          else if (event === "chart") callbacks.onChart?.(payload.charts);
          else if (event === "contract_review") callbacks.onContractReview?.(payload.contract_review);
          else if (event === "step") callbacks.onStep?.(payload as StepPayload);
          else if (event === "title") callbacks.onTitle?.(payload.title);
          else if (event === "done") {
            callbacks.onDone?.(payload);
            setStreaming(false);
          }
          else if (event === "error") callbacks.onError?.(normalizePublicError(payload));
        } catch (e) {
          console.error("[SSE] JSON parse error:", e, "data=", data);
        }
      }
    }
  } catch (err) {
    if ((err as Error).name !== "AbortError") {
      callbacks.onError?.(connectionError);
    }
  } finally {
    setStreaming(false);
  }
}

export function useChatStream() {
  const [streaming, setStreaming] = useState(false);
  const abortRef = useRef<AbortController | null>(null);
  const busyRef = useRef(false);

  const stop = useCallback(() => {
    abortRef.current?.abort();
    abortRef.current = null;
    busyRef.current = false;
    setStreaming(false);
  }, []);

  const send = useCallback(
    async (
      conversationId: string,
      content: string,
      agent: string | null,
      forceAgent: boolean,
      mode: string,
      callbacks: StreamCallbacks,
      attachmentIds: string[] = [],
      draft: boolean = false
    ) => {
      if (busyRef.current) return;
      busyRef.current = true;
      const controller = new AbortController();
      abortRef.current = controller;
      setStreaming(true);

      try {
        const res = await fetch(`/api/chat/${conversationId}/stream`, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            Authorization: `Bearer ${getToken()}`,
          },
          body: JSON.stringify({
            content,
            agent,
            force_agent: forceAgent,
            mode,
            attachment_ids: attachmentIds,
            draft,
          }),
          signal: controller.signal,
        });

        await _parseSSEStream(res, callbacks, setStreaming);
      } catch (err) {
        if ((err as Error).name !== "AbortError") {
          callbacks.onError?.(connectionError);
        }
      } finally {
        setStreaming(false);
        abortRef.current = null;
        busyRef.current = false;
      }
    },
    []
  );

  const regenerate = useCallback(
    async (
      conversationId: string,
      mode: string,
      callbacks: StreamCallbacks,
    ) => {
      if (busyRef.current) return;
      busyRef.current = true;
      const controller = new AbortController();
      abortRef.current = controller;
      setStreaming(true);

      try {
        const res = await fetch(`/api/chat/${conversationId}/regenerate`, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            Authorization: `Bearer ${getToken()}`,
          },
          body: JSON.stringify({ mode }),
          signal: controller.signal,
        });

        await _parseSSEStream(res, callbacks, setStreaming);
      } catch (err) {
        if ((err as Error).name !== "AbortError") {
          callbacks.onError?.(connectionError);
        }
      } finally {
        setStreaming(false);
        abortRef.current = null;
        busyRef.current = false;
      }
    },
    []
  );

  const editMessage = useCallback(
    async (
      conversationId: string,
      messageId: string,
      content: string,
      mode: string,
      callbacks: StreamCallbacks,
    ) => {
      if (busyRef.current) return;
      busyRef.current = true;
      const controller = new AbortController();
      abortRef.current = controller;
      setStreaming(true);

      try {
        const res = await fetch(`/api/chat/${conversationId}/messages/${messageId}/edit`, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            Authorization: `Bearer ${getToken()}`,
          },
          body: JSON.stringify({ content, mode }),
          signal: controller.signal,
        });

        await _parseSSEStream(res, callbacks, setStreaming);
      } catch (err) {
        if ((err as Error).name !== "AbortError") {
          callbacks.onError?.(connectionError);
        }
      } finally {
        setStreaming(false);
        abortRef.current = null;
        busyRef.current = false;
      }
    },
    []
  );

  const answerPendingQuestion = useCallback(
    async (
      conversationId: string,
      answer: string,
      callbacks: StreamCallbacks,
    ) => {
      if (busyRef.current) return;
      busyRef.current = true;
      const controller = new AbortController();
      abortRef.current = controller;
      setStreaming(true);

      try {
        const res = await fetch(`/api/chat/${conversationId}/pending-question/answer`, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            Authorization: `Bearer ${getToken()}`,
          },
          body: JSON.stringify({ answer }),
          signal: controller.signal,
        });

        await _parseSSEStream(res, callbacks, setStreaming);
      } catch (err) {
        if ((err as Error).name !== "AbortError") {
          callbacks.onError?.(connectionError);
        }
      } finally {
        setStreaming(false);
        abortRef.current = null;
        busyRef.current = false;
      }
    },
    []
  );

  return { send, stop, streaming, regenerate, editMessage, answerPendingQuestion };
}

import { useCallback, useRef, useState } from "react";

import { streamRequest } from "@/lib/api";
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
  id?: string;
  operation?: string;
  path?: string;
  command?: string;
  cwd?: string;
  query?: string;
  glob?: string;
  instructions?: { path: string; sha256: string }[];
  instructions_complete?: boolean;
  reason?: string;
  approval_source?: "once" | "saved_rule" | "denied";
  status?: "running" | "completed" | "failed" | "blocked";
  executed?: boolean;
  output?: string;
  duration_ms?: number;
  exit_code?: number;
  total_lines?: number;
  files?: { path: string; status: string }[];
  truncated?: boolean;
  image_data?: string;
  artifact_url?: string;
  artifact_id?: string;
  artifact_record_id?: string;
  job_id?: string;
  job_state?: string;
  url?: string;
  tool_input?: { code?: string; task?: string; result_ids?: string[] };
  input_truncated?: boolean;
  redacted?: boolean;
  chart_ids?: string[];
  data_files?: string[];
  saved_results?: { id: string; label: string; description: string; code_sha256: string; files: { id: string; version: string }[] }[];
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

async function _parseSSEStream(res: Response, callbacks: StreamCallbacks) {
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
    return;
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let terminated = false;

  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });

      const blocks = buffer.split(/\r?\n\r?\n/);
      buffer = blocks.pop() ?? "";

      for (const block of blocks) {
        let event = "message";
        const dataLines: string[] = [];
        for (const line of block.split(/\r?\n/)) {
          if (line.startsWith("event:")) event = line.slice(6).trim();
          else if (line.startsWith("data:")) dataLines.push(line.slice(5).replace(/^ /, ""));
        }
        if (dataLines.length === 0) continue;
        const data = dataLines.join("\n");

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
            terminated = true;
            callbacks.onDone?.(payload);
          }
          else if (event === "error") {
            terminated = true;
            callbacks.onError?.(normalizePublicError(payload));
          }
        } catch (e) {
          console.error("[SSE] JSON parse error:", e, "data=", data);
        }
      }
    }
  } catch (err) {
    if ((err as Error).name === "AbortError") return;
    callbacks.onError?.(connectionError);
    return;
  } finally {
    try {
      await reader.cancel();
    } catch {
    }
  }

  if (!terminated) {
    callbacks.onError?.(connectionError);
  }
}

export function useChatStream() {
  const [streaming, setStreaming] = useState(false);
  const abortRef = useRef<AbortController | null>(null);
  const busyRef = useRef(false);

  const stop = useCallback(() => {
    abortRef.current?.abort();
    setStreaming(false);
  }, []);

  const runStream = useCallback(
    async (path: string, body: unknown, callbacks: StreamCallbacks) => {
      if (busyRef.current && !abortRef.current?.signal.aborted) return;
      busyRef.current = true;
      const controller = new AbortController();
      abortRef.current = controller;
      setStreaming(true);

      try {
        const res = await streamRequest(path, body, controller.signal);
        await _parseSSEStream(res, callbacks);
      } catch (err) {
        if ((err as Error).name !== "AbortError") {
          callbacks.onError?.(connectionError);
        }
      } finally {
        if (abortRef.current === controller) {
          abortRef.current = null;
          busyRef.current = false;
          setStreaming(false);
        }
      }
    },
    []
  );

  const send = useCallback(
    (
      conversationId: string,
      content: string,
      agent: string | null,
      forceAgent: boolean,
      mode: string,
      callbacks: StreamCallbacks,
      attachmentIds: string[] = [],
      draft: boolean = false,
      model?: string,
      reasoningLevel?: string
    ) =>
      runStream(
        `/chat/${conversationId}/stream`,
        {
          content, agent, force_agent: forceAgent, mode, attachment_ids: attachmentIds, draft,
          ...(model ? {model} : {}),
          ...(reasoningLevel ? {reasoning_level: reasoningLevel} : {}),
        },
        callbacks,
      ),
    [runStream]
  );

  const regenerate = useCallback(
    (conversationId: string, mode: string, callbacks: StreamCallbacks) =>
      runStream(`/chat/${conversationId}/regenerate`, { mode }, callbacks),
    [runStream]
  );

  const editMessage = useCallback(
    (conversationId: string, messageId: string, content: string, mode: string, callbacks: StreamCallbacks) =>
      runStream(`/chat/${conversationId}/messages/${messageId}/edit`, { content, mode }, callbacks),
    [runStream]
  );

  const answerPendingQuestion = useCallback(
    (conversationId: string, answer: string, callbacks: StreamCallbacks) =>
      runStream(`/chat/${conversationId}/pending-question/answer`, { answer }, callbacks),
    [runStream]
  );

  return { send, stop, streaming, regenerate, editMessage, answerPendingQuestion };
}

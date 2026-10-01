import { beforeEach, describe, expect, it, vi } from "vitest";
import { act, renderHook } from "@testing-library/react";
import { setToken } from "@/lib/api";
import { useChatStream } from "./useChatStream";

function sseRawResponse(bodyText: string, overrides: Partial<Response> = {}): Response {
  const encoder = new TextEncoder();
  const chunk = encoder.encode(bodyText);
  let sent = false;

  return {
    ok: true,
    status: 200,
    body: {
      getReader: () => ({
        read: async () => {
          if (sent) return { done: true, value: undefined };
          sent = true;
          return { done: false, value: chunk };
        },
      }),
    },
    ...overrides,
  } as unknown as Response;
}

function sseResponse(events: { event: string; data: unknown }[], overrides: Partial<Response> = {}): Response {
  const body = events.map((e) => `event: ${e.event}\ndata: ${JSON.stringify(e.data)}\n\n`).join("");
  return sseRawResponse(body, overrides);
}

describe("useChatStream", () => {
  beforeEach(() => {
    vi.stubGlobal("fetch", vi.fn());
    localStorage.clear();
    setToken(null);
  });

  it("dispatches token and done callbacks from a successful SSE stream", async () => {
    vi.mocked(fetch).mockResolvedValue(
      sseResponse([
        { event: "agent", data: { agent: "hr" } },
        { event: "token", data: { delta: "Hello" } },
        { event: "token", data: { delta: " world" } },
        { event: "done", data: { message_id: "msg-1", title: "Greeting" } },
      ])
    );
    const { result } = renderHook(() => useChatStream());
    const onAgent = vi.fn();
    const onToken = vi.fn();
    const onDone = vi.fn();

    await act(async () => {
      await result.current.send("conv-1", "hi", "hr", false, "auto", { onAgent, onToken, onDone });
    });

    expect(onAgent).toHaveBeenCalledWith("hr");
    expect(onToken).toHaveBeenNthCalledWith(1, "Hello");
    expect(onToken).toHaveBeenNthCalledWith(2, " world");
    expect(onDone).toHaveBeenCalledWith({ message_id: "msg-1", title: "Greeting" });
    expect(result.current.streaming).toBe(false);
  });

  it("answerPendingQuestion posts the answer to the pending-question endpoint and streams the reply", async () => {
    vi.mocked(fetch).mockResolvedValue(
      sseResponse([
        { event: "token", data: { delta: "Got it -- Paris it is." } },
        { event: "done", data: { message_id: "msg-2", title: null } },
      ])
    );
    const { result } = renderHook(() => useChatStream());
    const onToken = vi.fn();
    const onDone = vi.fn();

    await act(async () => {
      await result.current.answerPendingQuestion("conv-1", "Paris", { onToken, onDone });
    });

    expect(fetch).toHaveBeenCalledWith(
      "/api/chat/conv-1/pending-question/answer",
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({ answer: "Paris" }),
      }),
    );
    expect(onToken).toHaveBeenCalledWith("Got it -- Paris it is.");
    expect(onDone).toHaveBeenCalledWith({ message_id: "msg-2", title: null });
  });

  it("dispatches sources, chart, step, and title callbacks", async () => {
    vi.mocked(fetch).mockResolvedValue(
      sseResponse([
        { event: "sources", data: { sources: [{ rank: 1, title: "Doc", id: "d1", url: null }] } },
        { event: "chart", data: { charts: { c1: { data: [], layout: {} } } } },
        { event: "step", data: { step: "tool_call", tool: "web_search", detail: "vendor liability caps" } },
        { event: "title", data: { title: "New title" } },
        { event: "done", data: { message_id: "msg-1" } },
      ])
    );
    const { result } = renderHook(() => useChatStream());
    const callbacks = {
      onToken: vi.fn(),
      onSources: vi.fn(),
      onChart: vi.fn(),
      onStep: vi.fn(),
      onTitle: vi.fn(),
    };

    await act(async () => {
      await result.current.send("conv-1", "hi", "hr", false, "auto", callbacks);
    });

    expect(callbacks.onSources).toHaveBeenCalledWith([{ rank: 1, title: "Doc", id: "d1", url: null }]);
    expect(callbacks.onChart).toHaveBeenCalledWith({ c1: { data: [], layout: {} } });
    expect(callbacks.onStep).toHaveBeenCalledWith({ step: "tool_call", tool: "web_search", detail: "vendor liability caps" });
    expect(callbacks.onTitle).toHaveBeenCalledWith("New title");
  });

  it("calls onError with the response detail on a non-OK response", async () => {
    vi.mocked(fetch).mockResolvedValue({
      ok: false,
      status: 500,
      body: null,
      json: vi.fn().mockResolvedValue({
        detail: "Internal error",
        code: "internal_error",
        retryable: true,
      }),
    } as unknown as Response);
    const { result } = renderHook(() => useChatStream());
    const onError = vi.fn();

    await act(async () => {
      await result.current.send("conv-1", "hi", "hr", false, "auto", { onToken: vi.fn(), onError });
    });

    expect(onError).toHaveBeenCalledWith({
      detail: "Internal error",
      code: "internal_error",
      retryable: true,
    });
    expect(result.current.streaming).toBe(false);
  });

  it("dispatches an error event from the stream", async () => {
    vi.mocked(fetch).mockResolvedValue(
      sseResponse([{
        event: "error",
        data: { detail: "Model overloaded", code: "provider_unavailable", retryable: true },
      }])
    );
    const { result } = renderHook(() => useChatStream());
    const onError = vi.fn();

    await act(async () => {
      await result.current.send("conv-1", "hi", "hr", false, "auto", { onToken: vi.fn(), onError });
    });

    expect(onError).toHaveBeenCalledWith({
      detail: "Model overloaded",
      code: "provider_unavailable",
      retryable: true,
    });
  });

  it("stop() aborts an in-flight request", async () => {
    vi.mocked(fetch).mockReturnValue(new Promise(() => {}));
    const { result } = renderHook(() => useChatStream());

    await act(async () => {
      void result.current.send("conv-1", "hi", "hr", false, "auto", { onToken: vi.fn() });
      await Promise.resolve();
      result.current.stop();
    });

    expect(result.current.streaming).toBe(false);
  });

  it("ignores a same-tick double-fire so only one request per action reaches the server", async () => {
    vi.mocked(fetch).mockReturnValue(new Promise(() => {}));
    const { result } = renderHook(() => useChatStream());

    await act(async () => {
      void result.current.regenerate("conv-1", "auto", { onToken: vi.fn() });
      void result.current.regenerate("conv-1", "auto", { onToken: vi.fn() });
      void result.current.editMessage("conv-1", "msg-1", "edited", "auto", { onToken: vi.fn() });
      void result.current.answerPendingQuestion("conv-1", "Paris", { onToken: vi.fn() });
      await Promise.resolve();
    });

    expect(fetch).toHaveBeenCalledTimes(1);
  });

  it("allows a new call once the in-flight one finishes", async () => {
    vi.mocked(fetch).mockResolvedValue(
      sseResponse([{ event: "done", data: { message_id: "msg-1" } }])
    );
    const { result } = renderHook(() => useChatStream());

    await act(async () => {
      await result.current.regenerate("conv-1", "auto", { onToken: vi.fn() });
    });
    await act(async () => {
      await result.current.regenerate("conv-1", "auto", { onToken: vi.fn() });
    });

    expect(fetch).toHaveBeenCalledTimes(2);
  });

  it("refreshes the token and retries the stream once on a 401", async () => {
    vi.mocked(fetch)
      .mockResolvedValueOnce({ ok: false, status: 401, json: async () => ({ detail: "expired" }) } as unknown as Response)
      .mockResolvedValueOnce({ ok: true, status: 200, json: async () => ({ access_token: "fresh" }) } as unknown as Response)
      .mockResolvedValueOnce(sseResponse([{ event: "done", data: { message_id: "m1", title: null } }]));
    const { result } = renderHook(() => useChatStream());
    const onDone = vi.fn();
    const onError = vi.fn();

    await act(async () => {
      await result.current.send("conv-1", "hi", null, false, "auto", { onToken: vi.fn(), onDone, onError });
    });

    expect(onDone).toHaveBeenCalledWith({ message_id: "m1", title: null });
    expect(onError).not.toHaveBeenCalled();
    expect(vi.mocked(fetch).mock.calls.map((c) => String(c[0]))).toEqual([
      "/api/chat/conv-1/stream",
      "/api/auth/refresh",
      "/api/chat/conv-1/stream",
    ]);
    const [, retryOptions] = vi.mocked(fetch).mock.calls[2];
    expect((retryOptions?.headers as Record<string, string>).Authorization).toBe("Bearer fresh");
  });

  it("surfaces a connection error when the stream ends without a done or error event", async () => {
    vi.mocked(fetch).mockResolvedValue(
      sseResponse([{ event: "token", data: { delta: "partial answer" } }])
    );
    const { result } = renderHook(() => useChatStream());
    const onError = vi.fn();

    await act(async () => {
      await result.current.send("conv-1", "hi", null, false, "auto", { onToken: vi.fn(), onError });
    });

    expect(onError).toHaveBeenCalledWith({
      detail: "Connection lost while streaming.",
      code: "provider_unavailable",
      retryable: true,
    });
    expect(result.current.streaming).toBe(false);
  });

  it("keeps reading events after done until EOF (title arrives last)", async () => {
    vi.mocked(fetch).mockResolvedValue(
      sseResponse([
        { event: "token", data: { delta: "answer" } },
        { event: "done", data: { message_id: "m1", title: "T" } },
        { event: "title", data: { title: "T" } },
      ])
    );
    const { result } = renderHook(() => useChatStream());
    const onDone = vi.fn();
    const onTitle = vi.fn();
    const onError = vi.fn();

    await act(async () => {
      await result.current.send("conv-1", "hi", null, false, "auto", { onToken: vi.fn(), onDone, onTitle, onError });
    });

    expect(onDone).toHaveBeenCalledWith({ message_id: "m1", title: "T" });
    expect(onTitle).toHaveBeenCalledWith("T");
    expect(onError).not.toHaveBeenCalled();
    expect(result.current.streaming).toBe(false);
  });

  it("joins multi-line data fields with a newline per the SSE spec", async () => {
    vi.mocked(fetch).mockResolvedValue(
      sseRawResponse(
        'event: token\ndata: {"delta":\ndata: "joined"}\n\nevent: done\ndata: {"message_id":"m1"}\n\n'
      )
    );
    const { result } = renderHook(() => useChatStream());
    const onToken = vi.fn();
    const onDone = vi.fn();

    await act(async () => {
      await result.current.send("conv-1", "hi", null, false, "auto", { onToken, onDone });
    });

    expect(onToken).toHaveBeenCalledWith("joined");
    expect(onDone).toHaveBeenCalledWith({ message_id: "m1" });
  });

  it("lets a new send take the slot after stop() and keeps its abort control", async () => {
    let secondAborted = false;
    const hangingUntilAbort = (_url: unknown, opts?: RequestInit) =>
      new Promise<Response>((_resolve, reject) => {
        opts?.signal?.addEventListener("abort", () => {
          const err = new Error("aborted");
          err.name = "AbortError";
          reject(err);
        });
      });
    vi.mocked(fetch)
      .mockImplementationOnce(hangingUntilAbort)
      .mockImplementationOnce((_url, opts) => {
        opts?.signal?.addEventListener("abort", () => {
          secondAborted = true;
        });
        return hangingUntilAbort(_url, opts);
      });
    const { result } = renderHook(() => useChatStream());

    await act(async () => {
      void result.current.send("conv-1", "a", null, false, "auto", { onToken: vi.fn() });
      await Promise.resolve();
      result.current.stop();
      void result.current.send("conv-1", "b", null, false, "auto", { onToken: vi.fn() });
      await new Promise((r) => setTimeout(r, 0));
      // If the first request's late cleanup stomped the slot, this stop()
      // would find no controller and the second request would be unstoppable.
      result.current.stop();
      await new Promise((r) => setTimeout(r, 0));
    });

    expect(fetch).toHaveBeenCalledTimes(2);
    expect(secondAborted).toBe(true);
    expect(result.current.streaming).toBe(false);
  });
});

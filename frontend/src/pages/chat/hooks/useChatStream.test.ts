import { beforeEach, describe, expect, it, vi } from "vitest";
import { act, renderHook } from "@testing-library/react";
import { useChatStream } from "./useChatStream";

function sseResponse(events: { event: string; data: unknown }[], overrides: Partial<Response> = {}): Response {
  const body = events.map((e) => `event: ${e.event}\ndata: ${JSON.stringify(e.data)}\n\n`).join("");
  const encoder = new TextEncoder();
  const chunk = encoder.encode(body);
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

describe("useChatStream", () => {
  beforeEach(() => {
    vi.stubGlobal("fetch", vi.fn());
    localStorage.clear();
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
});

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, renderHook } from "@testing-library/react";
import { useDeepResearchChat } from "./useDeepResearchChat";
import { chatApi } from "@/pages/chat/api";

vi.mock("@/pages/chat/api", () => ({
  chatApi: { getWsTicket: vi.fn() },
}));

class MockWebSocket {
  static instances: MockWebSocket[] = [];
  static OPEN = 1;
  static CLOSED = 3;

  url: string;
  readyState = MockWebSocket.OPEN;
  sent: string[] = [];
  onopen: (() => void) | null = null;
  onmessage: ((event: { data: string }) => void) | null = null;
  onerror: (() => void) | null = null;
  onclose: ((event: { code: number; reason: string }) => void) | null = null;

  constructor(url: string) {
    this.url = url;
    MockWebSocket.instances.push(this);
  }

  send(data: string) {
    this.sent.push(data);
  }

  close() {
    this.readyState = MockWebSocket.CLOSED;
    this.onclose?.({ code: 1000, reason: "" });
  }

  emit(data: unknown) {
    this.onmessage?.({ data: JSON.stringify(data) });
  }
}

describe("useDeepResearchChat", () => {
  beforeEach(() => {
    MockWebSocket.instances = [];
    vi.stubGlobal("WebSocket", MockWebSocket);
    localStorage.clear();
    vi.mocked(chatApi.getWsTicket).mockResolvedValue({ ticket: "test-ticket" });
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("opens a WebSocket and sends the initial message on open", async () => {
    const { result } = renderHook(() => useDeepResearchChat());

    await act(async () => {
      await result.current.send("conv-1", "research this", "deep-agent", "auto", { onToken: vi.fn() });
    });
    const ws = MockWebSocket.instances[0];
    act(() => {
      ws.onopen?.();
    });

    expect(ws.sent).toEqual([
      JSON.stringify({ type: "message", content: "research this", agent: "deep-agent", mode: "auto" }),
    ]);
    expect(result.current.streaming).toBe(true);
  });

  it("dispatches step and token events, accumulating steps", async () => {
    const { result } = renderHook(() => useDeepResearchChat());
    const onStep = vi.fn();
    const onToken = vi.fn();

    await act(async () => {
      await result.current.send("conv-1", "research this", "deep-agent", "auto", { onStep, onToken });
    });
    const ws = MockWebSocket.instances[0];

    act(() => {
      ws.emit({ type: "step", step: "planning", detail: "Breaking down the question" });
    });
    act(() => {
      ws.emit({ type: "token", delta: "Here is" });
    });

    expect(onStep).toHaveBeenCalledWith({ step: "planning", detail: "Breaking down the question" });
    expect(onToken).toHaveBeenCalledWith("Here is");
    expect(result.current.steps).toEqual([{ step: "planning", detail: "Breaking down the question" }]);
  });

  it("dispatches a clarification event and exposes it on the hook", async () => {
    const { result } = renderHook(() => useDeepResearchChat());
    const onClarification = vi.fn();

    await act(async () => {
      await result.current.send("conv-1", "research this", "deep-agent", "auto", {
        onToken: vi.fn(),
        onClarification,
      });
    });
    const ws = MockWebSocket.instances[0];

    act(() => {
      ws.emit({ type: "clarification", question: "Which region?", message_id: "msg-1" });
    });

    expect(onClarification).toHaveBeenCalledWith("Which region?", "msg-1");
    expect(result.current.clarification).toBe("Which region?");
  });

  it("dispatches done, sets streaming false, and closes the socket", async () => {
    const { result } = renderHook(() => useDeepResearchChat());
    const onDone = vi.fn();

    await act(async () => {
      await result.current.send("conv-1", "research this", "deep-agent", "auto", { onToken: vi.fn(), onDone });
    });
    const ws = MockWebSocket.instances[0];

    act(() => {
      ws.emit({ type: "done", message_id: "msg-1", title: "Research summary", has_trace: true });
    });

    expect(onDone).toHaveBeenCalledWith("msg-1", "Research summary", true);
    expect(result.current.streaming).toBe(false);
  });

  it("dispatches error, sets streaming false, and closes the socket", async () => {
    const { result } = renderHook(() => useDeepResearchChat());
    const onError = vi.fn();

    await act(async () => {
      await result.current.send("conv-1", "research this", "deep-agent", "auto", { onToken: vi.fn(), onError });
    });
    const ws = MockWebSocket.instances[0];

    act(() => {
      ws.emit({
        type: "error",
        detail: "Budget exceeded",
        code: "credit_exhausted",
        retryable: false,
      });
    });

    expect(onError).toHaveBeenCalledWith({
      detail: "Budget exceeded",
      code: "credit_exhausted",
      retryable: false,
    });
    expect(result.current.streaming).toBe(false);
  });

  it("stop() closes the socket and resets streaming/clarification", async () => {
    const { result } = renderHook(() => useDeepResearchChat());

    await act(async () => {
      await result.current.send("conv-1", "research this", "deep-agent", "auto", { onToken: vi.fn() });
    });
    const ws = MockWebSocket.instances[0];
    act(() => {
      ws.emit({ type: "clarification", question: "Which region?" });
    });
    expect(result.current.clarification).toBe("Which region?");

    act(() => {
      result.current.stop();
    });

    expect(result.current.streaming).toBe(false);
    expect(result.current.clarification).toBeNull();
    expect(ws.readyState).toBe(MockWebSocket.CLOSED);
  });

  it("sendClarificationResponse sends the answer over the open socket", async () => {
    const { result } = renderHook(() => useDeepResearchChat());

    await act(async () => {
      await result.current.send("conv-1", "research this", "deep-agent", "auto", { onToken: vi.fn() });
    });
    const ws = MockWebSocket.instances[0];

    await act(async () => {
      await result.current.sendClarificationResponse("Europe", "deep-agent");
    });

    expect(ws.sent).toContain(
      JSON.stringify({ type: "clarification_response", content: "Europe", agent: "deep-agent" })
    );
    expect(result.current.streaming).toBe(true);
  });

  it("surfaces an error and resets streaming when fetching the WS ticket fails, without opening a socket", async () => {
    vi.mocked(chatApi.getWsTicket).mockRejectedValue(new Error("401"));
    const { result } = renderHook(() => useDeepResearchChat());
    const onError = vi.fn();

    await act(async () => {
      await result.current.send("conv-1", "research this", "deep-agent", "auto", { onToken: vi.fn(), onError });
    });

    expect(MockWebSocket.instances).toHaveLength(0);
    expect(onError).toHaveBeenCalledWith({
      detail: "Could not start deep research: failed to authenticate.",
      code: "authentication_required",
      retryable: false,
    });
    expect(result.current.streaming).toBe(false);
  });
});

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError, request, setToken } from "./api-client";

function mockResponse(overrides: Partial<Response> & { jsonBody?: unknown } = {}): Response {
  const { jsonBody, ...rest } = overrides;
  return {
    ok: true,
    status: 200,
    statusText: "OK",
    json: vi.fn().mockResolvedValue(jsonBody),
    ...rest,
  } as unknown as Response;
}

describe("request", () => {
  beforeEach(() => {
    localStorage.clear();
    setToken(null);
    vi.stubGlobal("fetch", vi.fn());
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("adds an Authorization header when a token is set", async () => {
    setToken("abc123");
    vi.mocked(fetch).mockResolvedValue(mockResponse({ jsonBody: { ok: true } }));

    await request("/ping");

    const [, options] = vi.mocked(fetch).mock.calls[0];
    expect((options?.headers as Record<string, string>).Authorization).toBe("Bearer abc123");
  });

  it("omits the Authorization header when no token is set", async () => {
    vi.mocked(fetch).mockResolvedValue(mockResponse({ jsonBody: { ok: true } }));

    await request("/ping");

    const [, options] = vi.mocked(fetch).mock.calls[0];
    expect((options?.headers as Record<string, string>).Authorization).toBeUndefined();
  });

  it("sets Content-Type: application/json for a plain body, and omits it for FormData", async () => {
    vi.mocked(fetch).mockResolvedValue(mockResponse({ jsonBody: {} }));

    await request("/plain", { body: JSON.stringify({ a: 1 }) });
    let [, options] = vi.mocked(fetch).mock.calls[0];
    expect((options?.headers as Record<string, string>)["Content-Type"]).toBe("application/json");

    vi.mocked(fetch).mockClear();
    vi.mocked(fetch).mockResolvedValue(mockResponse({ jsonBody: {} }));
    await request("/form", { body: new FormData() });
    [, options] = vi.mocked(fetch).mock.calls[0];
    expect((options?.headers as Record<string, string>)["Content-Type"]).toBeUndefined();
  });

  it("throws ApiError built from the response's JSON detail on a non-OK response", async () => {
    vi.mocked(fetch).mockResolvedValue(
      mockResponse({
        ok: false,
        status: 422,
        statusText: "Unprocessable",
        jsonBody: { detail: "bad input", code: "invalid_request", retryable: false },
      })
    );

    await expect(request("/fails")).rejects.toMatchObject(
      new ApiError(422, "bad input", "bad input", "invalid_request", false)
    );
  });

  it("renders a FastAPI validation-error list as readable field: message text", async () => {
    vi.mocked(fetch).mockResolvedValue(
      mockResponse({
        ok: false,
        status: 422,
        statusText: "Unprocessable",
        jsonBody: {
          detail: "The request is invalid.",
          code: "invalid_request",
          retryable: false,
          issues: [
            {
              type: "value_error",
              loc: ["body", "definition", "nodes", 1],
              msg: "Value error, node 'step_1' has type=agent but no agent_slug",
            },
          ],
        },
      })
    );

    await expect(request("/fails")).rejects.toMatchObject({
      message: "definition.nodes[1]: node 'step_1' has type=agent but no agent_slug",
    });
  });

  it("keeps structured error context separate from the display message", async () => {
    vi.mocked(fetch).mockResolvedValue(
      mockResponse({
        ok: false,
        status: 409,
        statusText: "Conflict",
        jsonBody: {
          detail: "The latest evaluation failed.",
          code: "invalid_request",
          retryable: false,
          context: { run_id: "run-1", failing_metrics: ["faithfulness"] },
        },
      })
    );

    await expect(request("/publish")).rejects.toMatchObject({
      message: "The latest evaluation failed.",
      code: "invalid_request",
      retryable: false,
      detail: { run_id: "run-1", failing_metrics: ["faithfulness"] },
    });
  });

  it("falls back to statusText when the error response body isn't JSON", async () => {
    const res = mockResponse({ ok: false, status: 500, statusText: "Internal Server Error" });
    (res.json as ReturnType<typeof vi.fn>).mockRejectedValue(new Error("not json"));
    vi.mocked(fetch).mockResolvedValue(res);

    await expect(request("/fails")).rejects.toMatchObject(
      new ApiError(500, "Internal Server Error", "Internal Server Error", undefined, true)
    );
  });

  it("resolves to undefined for a 204 response without calling .json()", async () => {
    const res = mockResponse({ status: 204 });
    vi.mocked(fetch).mockResolvedValue(res);

    const result = await request("/no-content");

    expect(result).toBeUndefined();
    expect(res.json).not.toHaveBeenCalled();
  });

  it("resolves the parsed JSON body for a normal successful response", async () => {
    vi.mocked(fetch).mockResolvedValue(mockResponse({ jsonBody: { hello: "world" } }));

    const result = await request<{ hello: string }>("/ok");

    expect(result).toEqual({ hello: "world" });
  });

  it("keeps the access token out of localStorage", async () => {
    setToken("in-memory-only");
    expect(localStorage.getItem("token")).toBeNull();
  });

  it("refreshes once and retries when a request 401s", async () => {
    setToken("expired");
    vi.mocked(fetch)
      .mockResolvedValueOnce(mockResponse({ ok: false, status: 401, jsonBody: { detail: "expired" } }))
      .mockResolvedValueOnce(mockResponse({ jsonBody: { access_token: "fresh", user: {} } }))
      .mockResolvedValueOnce(mockResponse({ jsonBody: { data: "ok" } }));

    await expect(request("/agents")).resolves.toEqual({ data: "ok" });

    const paths = vi.mocked(fetch).mock.calls.map((c) => String(c[0]));
    expect(paths[1]).toContain("/auth/refresh");
    const [, retryOptions] = vi.mocked(fetch).mock.calls[2];
    expect((retryOptions?.headers as Record<string, string>).Authorization).toBe("Bearer fresh");
  });

  it("does not loop when the refresh itself 401s", async () => {
    setToken("expired");
    vi.mocked(fetch).mockResolvedValue(
      mockResponse({ ok: false, status: 401, statusText: "Unauthorized", jsonBody: { detail: "expired" } })
    );

    await expect(request("/agents")).rejects.toBeInstanceOf(ApiError);
    expect(vi.mocked(fetch).mock.calls.length).toBeLessThanOrEqual(2);
  });
});

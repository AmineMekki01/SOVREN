import { describe, expect, it, vi } from "vitest";
import { platformHealthApi } from "./api";
import { request } from "@/lib/api-client";

vi.mock("@/lib/api-client", () => ({
  request: vi.fn(),
}));

describe("platformHealthApi", () => {
  it("getPlatformStatus GETs /platform/status", () => {
    platformHealthApi.getPlatformStatus();

    expect(request).toHaveBeenCalledWith("/platform/status");
  });
});

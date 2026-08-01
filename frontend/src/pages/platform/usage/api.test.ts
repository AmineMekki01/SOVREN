import { describe, expect, it, vi } from "vitest";
import { platformUsageApi } from "./api";
import { request } from "@/lib/api-client";

vi.mock("@/lib/api-client", () => ({
  request: vi.fn(),
}));

describe("platformUsageApi", () => {
  it("getPlatformUsageSummary GETs the bare endpoint when no params are given", () => {
    platformUsageApi.getPlatformUsageSummary();

    expect(request).toHaveBeenCalledWith("/platform/usage/summary");
  });

  it("getPlatformUsageSummary appends only the provided params", () => {
    platformUsageApi.getPlatformUsageSummary({ tenant_id: "tenant-1" });

    expect(request).toHaveBeenCalledWith("/platform/usage/summary?tenant_id=tenant-1");
  });

  it("getPlatformUsageSummary appends all provided params, filtering out undefined ones", () => {
    platformUsageApi.getPlatformUsageSummary({
      start_date: "2026-01-01",
      end_date: undefined,
      tenant_id: "tenant-1",
    });

    const [path] = vi.mocked(request).mock.calls.at(-1)!;
    expect(path).toContain("start_date=2026-01-01");
    expect(path).toContain("tenant_id=tenant-1");
    expect(path).not.toContain("end_date");
  });

  it("getPlatformUsageTimeseries GETs the bare endpoint when no params are given", () => {
    platformUsageApi.getPlatformUsageTimeseries();

    expect(request).toHaveBeenCalledWith("/platform/usage/timeseries");
  });

  it("getPlatformUsageTimeseries appends days and tenant_id when given", () => {
    platformUsageApi.getPlatformUsageTimeseries({ days: 14, tenant_id: "tenant-2" });

    const [path] = vi.mocked(request).mock.calls.at(-1)!;
    expect(path).toContain("days=14");
    expect(path).toContain("tenant_id=tenant-2");
  });
});

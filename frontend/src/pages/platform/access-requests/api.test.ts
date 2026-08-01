import { describe, expect, it, vi } from "vitest";
import { platformAccessRequestsApi } from "./api";
import { request } from "@/lib/api-client";

vi.mock("@/lib/api-client", () => ({
  request: vi.fn(),
}));

describe("platformAccessRequestsApi", () => {
  it("listAccessRequests GETs the unfiltered endpoint when no status is given", () => {
    platformAccessRequestsApi.listAccessRequests();

    expect(request).toHaveBeenCalledWith("/platform/access-requests");
  });

  it("listAccessRequests appends a status query param when given", () => {
    platformAccessRequestsApi.listAccessRequests("contacted");

    expect(request).toHaveBeenCalledWith("/platform/access-requests?status=contacted");
  });

  it("updateAccessRequestStatus PATCHes the given id with the new status", () => {
    platformAccessRequestsApi.updateAccessRequestStatus("req-1", "provisioned");

    expect(request).toHaveBeenCalledWith("/platform/access-requests/req-1", {
      method: "PATCH",
      body: JSON.stringify({ status: "provisioned" }),
    });
  });
});

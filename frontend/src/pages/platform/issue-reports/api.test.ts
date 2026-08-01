import { describe, expect, it, vi } from "vitest";
import { platformIssueReportsApi } from "./api";
import { request } from "@/lib/api-client";

vi.mock("@/lib/api-client", () => ({
  request: vi.fn(),
}));

describe("platformIssueReportsApi", () => {
  it("listPlatformIssueReports GETs the unfiltered endpoint when no status is given", () => {
    platformIssueReportsApi.listPlatformIssueReports();

    expect(request).toHaveBeenCalledWith("/platform/issue-reports");
  });

  it("listPlatformIssueReports appends a status query param when given", () => {
    platformIssueReportsApi.listPlatformIssueReports("investigating");

    expect(request).toHaveBeenCalledWith("/platform/issue-reports?status=investigating");
  });

  it("updatePlatformIssueReportVisibility PATCHes is_public", () => {
    platformIssueReportsApi.updatePlatformIssueReportVisibility("issue-1", true);

    expect(request).toHaveBeenCalledWith("/platform/issue-reports/issue-1/visibility", {
      method: "PATCH",
      body: JSON.stringify({ is_public: true }),
    });
  });

  it("updatePlatformIssueReportStatus PATCHes status", () => {
    platformIssueReportsApi.updatePlatformIssueReportStatus("issue-1", "resolved");

    expect(request).toHaveBeenCalledWith("/platform/issue-reports/issue-1", {
      method: "PATCH",
      body: JSON.stringify({ status: "resolved" }),
    });
  });
});

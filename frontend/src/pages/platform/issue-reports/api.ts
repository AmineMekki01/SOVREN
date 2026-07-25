import { request } from "@/lib/api-client";
import type { IssueReportOut, IssueReportStatus } from "@/pages/admin/support/api";

export interface PlatformIssueReportOut extends IssueReportOut {
  tenant_id: string;
  tenant_name: string;
  reported_by_email: string;
  is_public: boolean;
}

export const platformIssueReportsApi = {
  listPlatformIssueReports: (status?: IssueReportStatus) =>
    request<PlatformIssueReportOut[]>(
      `/platform/issue-reports${status ? `?status=${status}` : ""}`
    ),
  updatePlatformIssueReportVisibility: (id: string, is_public: boolean) =>
    request<PlatformIssueReportOut>(`/platform/issue-reports/${id}/visibility`, {
      method: "PATCH",
      body: JSON.stringify({ is_public }),
    }),
  updatePlatformIssueReportStatus: (id: string, status: IssueReportStatus) =>
    request<PlatformIssueReportOut>(`/platform/issue-reports/${id}`, {
      method: "PATCH",
      body: JSON.stringify({ status }),
    }),
};

import { request } from "@/lib/api-client";

export type IssueReportStatus = "open" | "investigating" | "resolved" | "closed";

export interface IssueReportCreate {
  subject: string;
  description: string;
}

export interface IssueReportOut {
  id: string;
  subject: string;
  description: string;
  status: IssueReportStatus;
  reported_by_email: string;
  is_public: boolean;
  created_at: string;
  updated_at: string;
}

/** A "known issue": a report staff flagged public. No tenant identity is
 *  ever included -- marking one tenant's report public must not reveal to
 *  other tenants which customer filed it. */
export interface PublicIssueReportOut {
  id: string;
  subject: string;
  description: string;
  status: IssueReportStatus;
  created_at: string;
  updated_at: string;
}

export const supportApi = {
  listIssueReports: (status?: IssueReportStatus) =>
    request<IssueReportOut[]>(`/issue-reports${status ? `?status=${status}` : ""}`),
  createIssueReport: (body: IssueReportCreate) =>
    request<IssueReportOut>("/issue-reports", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  listKnownIssues: (status?: IssueReportStatus) =>
    request<PublicIssueReportOut[]>(
      `/issue-reports/known${status ? `?status=${status}` : ""}`
    ),
};

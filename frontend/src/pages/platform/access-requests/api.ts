import { request } from "@/lib/api-client";

export type AccessRequestStatus = "new" | "contacted" | "provisioned" | "declined";

export interface AccessRequestOut {
  id: string;
  company: string;
  full_name: string;
  email: string;
  job_title: string | null;
  message: string | null;
  locale: string;
  status: AccessRequestStatus;
  created_at: string;
}

export const platformAccessRequestsApi = {
  listAccessRequests: (status?: AccessRequestStatus) =>
    request<AccessRequestOut[]>(
      `/platform/access-requests${status ? `?status=${status}` : ""}`
    ),
  updateAccessRequestStatus: (id: string, status: AccessRequestStatus) =>
    request<AccessRequestOut>(`/platform/access-requests/${id}`, {
      method: "PATCH",
      body: JSON.stringify({ status }),
    }),
};

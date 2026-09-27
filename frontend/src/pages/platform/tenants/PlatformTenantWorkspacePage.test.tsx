import { describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import PlatformTenantWorkspacePage from "./PlatformTenantWorkspacePage";
import { api } from "@/lib/api";
import type { TenantOut } from "@/lib/api";

vi.mock("@/lib/api", () => ({
  api: {
    listTenants: vi.fn(),
    listPlatformAttachmentRetention: vi.fn(),
    getTenantCreditPreview: vi.fn(),
    updateTenantBilling: vi.fn(),
    updateTenantWorkflowHttpSettings: vi.fn(),
    updateTenantStatus: vi.fn(),
    purgeTenant: vi.fn(),
    getPlatformUsageSummary: vi.fn(),
    getPlatformUsageTimeseries: vi.fn(),
  },
}));

const tenant: TenantOut = {
  id: "tenant-1", slug: "acme", name: "Acme Ltd", status: "active", created_at: "2026-01-01T00:00:00Z", sovereignty_profile: "eu_sovereign",
  metrics: { users: 12, conversations: 340, messages: 5000, documents: 88, tokens_30d: 900_000, cost_30d_usd: 42.5, credits_used_30d: 500, credits_value_eur_30d: 5, last_activity_at: null },
  billing: { contract_price_eur: 200, seats: 5, mrr_eur: 200, cogs_30d_eur: 40, margin_eur: 160, margin_pct: 80, fx_rate: 1.08 },
};

function renderWorkspace() {
  vi.mocked(api.listTenants).mockResolvedValue([tenant]);
  vi.mocked(api.listPlatformAttachmentRetention).mockResolvedValue([]);
  return render(<MemoryRouter initialEntries={["/platform/tenants/tenant-1"]}><Routes><Route path="/platform/tenants/:tenantId" element={<PlatformTenantWorkspacePage />} /></Routes></MemoryRouter>);
}

describe("PlatformTenantWorkspacePage", () => {
  it("places tenant operations inside the selected tenant workspace", async () => {
    const user = userEvent.setup();
    renderWorkspace();
    expect(await screen.findByText("Acme Ltd")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Tenant settings" }));
    expect(screen.getByRole("button", { name: "Suspend tenant" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Delete tenant" })).toBeInTheDocument();
  });

  it("requires confirmation before suspending the selected tenant", async () => {
    const user = userEvent.setup();
    vi.mocked(api.updateTenantStatus).mockResolvedValue({ ...tenant, status: "suspended" });
    renderWorkspace();
    await screen.findByText("Acme Ltd");
    await user.click(screen.getByRole("button", { name: "Tenant settings" }));
    await user.click(screen.getByRole("button", { name: "Suspend tenant" }));
    expect(api.updateTenantStatus).not.toHaveBeenCalled();
    await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Suspend tenant" }));
    expect(api.updateTenantStatus).toHaveBeenCalledWith("tenant-1", "suspended");
  });

  it("lets platform staff approve a workflow timeout for this tenant only", async () => {
    const user = userEvent.setup();
    vi.mocked(api.updateTenantWorkflowHttpSettings).mockResolvedValue({ ...tenant, workflow_http_timeout_max_seconds: 300 });
    renderWorkspace();
    await screen.findByText("Acme Ltd");
    await user.click(screen.getByRole("button", { name: "Tenant settings" }));
    await user.clear(screen.getByRole("spinbutton", { name: "Approved workflow HTTP timeout" }));
    await user.type(screen.getByRole("spinbutton", { name: "Approved workflow HTTP timeout" }), "300");
    await user.click(screen.getByRole("button", { name: "Save limit" }));
    expect(api.updateTenantWorkflowHttpSettings).toHaveBeenCalledWith("tenant-1", 300);
  });

  it("shows tenant-scoped operational usage separately from billing", async () => {
    const user = userEvent.setup();
    vi.mocked(api.getPlatformUsageSummary).mockResolvedValue({
      total_tokens: 900_000, total_cost_usd: 42.5, total_billed_cost_eur: 78.2, total_requests: 340,
      input_tokens: 700_000, output_tokens: 200_000,
      credits_used: 7820, credits_value_eur: 78.2, unpriced_records: 0, by_provider: [],
      by_tenant: [{ tenant_id: "tenant-1", tenant_slug: "acme", tenant_name: "Acme Ltd", tokens: 900_000, cost: 42.5, provider_cost_eur: 39.1, billed_cost_eur: 78.2, requests: 340, credits: 7820, credits_value_eur: 78.2 }],
    });
    vi.mocked(api.getPlatformUsageTimeseries).mockResolvedValue([
      { date: "2026-09-18", total_tokens: 300_000, total_cost_usd: 14.5, request_count: 100 },
    ]);
    renderWorkspace();

    await screen.findByText("Acme Ltd");
    await user.click(screen.getByRole("button", { name: "Usage" }));

    expect(await screen.findByText("Usage and provider cost")).toBeInTheDocument();
    expect(screen.getByText("$42.50")).toBeInTheDocument();
    expect(screen.getByText("7,820 (€78.20)")).toBeInTheDocument();
    expect(screen.getByTestId("tenant-usage-chart")).toBeInTheDocument();
    await waitFor(() => expect(api.getPlatformUsageSummary).toHaveBeenCalledWith(expect.objectContaining({ tenant_id: "tenant-1" })));
    expect(api.getPlatformUsageTimeseries).toHaveBeenCalledWith({ tenant_id: "tenant-1", days: 30 });
  });
});

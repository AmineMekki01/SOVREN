import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import PlatformTenantsPage from "./PlatformTenantsPage";
import { api } from "@/lib/api";
import type { TenantOut } from "@/lib/api";

vi.mock("@/lib/api", () => ({
  api: {
    listTenants: vi.fn(),
    updateTenantStatus: vi.fn(),
    updateTenantBilling: vi.fn(),
    purgeTenant: vi.fn(),
  },
}));

function makeTenant(overrides: Partial<TenantOut> = {}): TenantOut {
  return {
    id: "tenant-1",
    slug: "acme",
    name: "Acme Ltd",
    status: "active",
    created_at: "2026-01-01T00:00:00Z",
    sovereignty_profile: "eu_sovereign",
    metrics: {
      users: 12,
      conversations: 340,
      messages: 5000,
      documents: 88,
      tokens_30d: 900_000,
      cost_30d_usd: 42.5,
      credits_used_30d: 500,
      credits_value_eur_30d: 5.0,
      last_activity_at: "2026-01-15T00:00:00Z",
    },
    billing: {
      contract_price_eur: 200,
      seats: 5,
      mrr_eur: 200,
      cogs_30d_eur: 40,
      margin_eur: 160,
      margin_pct: 80,
      fx_rate: 1.08,
    },
    ...overrides,
  };
}

describe("PlatformTenantsPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("shows the empty state when there are no tenants", async () => {
    vi.mocked(api.listTenants).mockResolvedValue([]);
    render(<PlatformTenantsPage />);

    expect(await screen.findByText("tenants.noTenantsYet")).toBeInTheDocument();
  });

  it("renders a row per tenant with name, slug, and MRR", async () => {
    vi.mocked(api.listTenants).mockResolvedValue([makeTenant()]);
    render(<PlatformTenantsPage />);

    expect(await screen.findByText("Acme Ltd")).toBeInTheDocument();
    expect(screen.getByText("acme")).toBeInTheDocument();
    expect(screen.getByText(/€200\.00tenants\.perMonth/)).toBeInTheDocument();
  });

  it("shows an error message when loading fails", async () => {
    vi.mocked(api.listTenants).mockRejectedValue(new Error("network down"));
    render(<PlatformTenantsPage />);

    expect(await screen.findByText("network down")).toBeInTheDocument();
  });

  it("expanding a row reveals usage metrics, collapsed by default", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listTenants).mockResolvedValue([makeTenant()]);
    render(<PlatformTenantsPage />);

    await screen.findByText("Acme Ltd");
    expect(screen.queryByText("tenants.usersLabel")).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "tenants.detailsToggle" }));

    expect(screen.getByTitle("tenants.usersLabel")).toBeInTheDocument();
  });

  it("expanded row shows Sovren credits used and their EUR value, grouped under Economics", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listTenants).mockResolvedValue([makeTenant()]);
    render(<PlatformTenantsPage />);

    await screen.findByText("Acme Ltd");
    await user.click(screen.getByRole("button", { name: "tenants.detailsToggle" }));

    expect(screen.getByText("tenants.usageSectionLabel")).toBeInTheDocument();
    expect(screen.getByText("tenants.economicsSectionLabel")).toBeInTheDocument();
    expect(screen.getByTitle("tenants.creditsUsedTooltip")).toBeInTheDocument();
    expect(screen.getByText("tenants.creditsUsedLabel")).toBeInTheDocument();
  });

  it("collapsed row shows a profitability indicator without expanding", async () => {
    vi.mocked(api.listTenants).mockResolvedValue([makeTenant()]);
    render(<PlatformTenantsPage />);

    await screen.findByText("Acme Ltd");
    // makeTenant: margin_eur=160 (positive) -> profitable indicator
    expect(screen.getByTitle("tenants.profitable")).toBeInTheDocument();
  });

  it("shows a losing-money indicator when margin is negative", async () => {
    vi.mocked(api.listTenants).mockResolvedValue([
      makeTenant({ billing: { contract_price_eur: 50, seats: 5, mrr_eur: 50, cogs_30d_eur: 100, margin_eur: -50, margin_pct: -100, fx_rate: 1.08 } }),
    ]);
    render(<PlatformTenantsPage />);

    await screen.findByText("Acme Ltd");
    expect(screen.getByTitle("tenants.losingMoney")).toBeInTheDocument();
  });

  it("clicking Suspend opens a confirmation modal without calling the API", async () => {
    const user = userEvent.setup();
    const tenant = makeTenant();
    vi.mocked(api.listTenants).mockResolvedValue([tenant]);
    render(<PlatformTenantsPage />);

    await screen.findByText("Acme Ltd");
    await user.click(screen.getByRole("button", { name: "tenants.suspend" }));

    expect(await screen.findByText("tenants.suspendModalDescription")).toBeInTheDocument();
    expect(api.updateTenantStatus).not.toHaveBeenCalled();
  });

  it("confirming the suspend modal calls the API with the suspended status", async () => {
    const user = userEvent.setup();
    const tenant = makeTenant();
    vi.mocked(api.listTenants).mockResolvedValue([tenant]);
    vi.mocked(api.updateTenantStatus).mockResolvedValue({ ...tenant, status: "suspended" });
    render(<PlatformTenantsPage />);

    await screen.findByText("Acme Ltd");
    await user.click(screen.getByRole("button", { name: "tenants.suspend" }));
    await user.click(await screen.findByRole("button", { name: "tenants.suspendModalConfirmButton" }));

    expect(api.updateTenantStatus).toHaveBeenCalledWith("tenant-1", "suspended");
    expect(await screen.findByText("tenants.suspended")).toBeInTheDocument();
  });

  it("cancelling the suspend modal leaves the tenant active", async () => {
    const user = userEvent.setup();
    const tenant = makeTenant();
    vi.mocked(api.listTenants).mockResolvedValue([tenant]);
    render(<PlatformTenantsPage />);

    await screen.findByText("Acme Ltd");
    await user.click(screen.getByRole("button", { name: "tenants.suspend" }));
    await user.click(await screen.findByRole("button", { name: "tenants.suspendModalCancel" }));

    expect(api.updateTenantStatus).not.toHaveBeenCalled();
    expect(screen.queryByText("tenants.suspendModalDescription")).not.toBeInTheDocument();
    expect(screen.getByText("tenants.active")).toBeInTheDocument();
  });

  it("reactivating a suspended tenant calls the API directly, without a confirmation modal", async () => {
    const user = userEvent.setup();
    const tenant = makeTenant({ status: "suspended" });
    vi.mocked(api.listTenants).mockResolvedValue([tenant]);
    vi.mocked(api.updateTenantStatus).mockResolvedValue({ ...tenant, status: "active" });
    render(<PlatformTenantsPage />);

    await screen.findByText("Acme Ltd");
    await user.click(screen.getByRole("button", { name: "tenants.reactivate" }));

    expect(api.updateTenantStatus).toHaveBeenCalledWith("tenant-1", "active");
    expect(await screen.findByText("tenants.active")).toBeInTheDocument();
  });

  it("shows the Active status badge for a normal tenant", async () => {
    vi.mocked(api.listTenants).mockResolvedValue([makeTenant()]);
    render(<PlatformTenantsPage />);

    expect(await screen.findByText("tenants.active")).toBeInTheDocument();
    expect(screen.queryByText("tenants.today")).not.toBeInTheDocument();
  });

  it("opening the pricing editor shows the Sovren-credit equivalent of the contract price", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listTenants).mockResolvedValue([makeTenant()]);
    render(<PlatformTenantsPage />);

    await screen.findByText("Acme Ltd");
    await user.click(screen.getByRole("button", { name: "tenants.pricing" }));

    // makeTenant: contract_price_eur=200 -> 200/0.01 = 20000 credits (EUR-native, no fx involved)
    expect(await screen.findByText("tenants.creditsEquivalent")).toBeInTheDocument();
  });

  it("opening the pricing editor and saving calls updateTenantBilling and reloads", async () => {
    const user = userEvent.setup();
    const tenant = makeTenant();
    vi.mocked(api.listTenants).mockResolvedValue([tenant]);
    vi.mocked(api.updateTenantBilling).mockResolvedValue(tenant);
    render(<PlatformTenantsPage />);

    await screen.findByText("Acme Ltd");
    await user.click(screen.getByRole("button", { name: "tenants.pricing" }));
    await user.click(screen.getByRole("button", { name: "tenants.save" }));

    expect(api.updateTenantBilling).toHaveBeenCalledWith("tenant-1", {
      contract_price_eur: 200,
    });
    expect(api.listTenants).toHaveBeenCalledTimes(2);
  });

  it("the purge confirm button stays disabled until the tenant's slug is typed exactly", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listTenants).mockResolvedValue([makeTenant()]);
    render(<PlatformTenantsPage />);

    await screen.findByText("Acme Ltd");
    await user.click(screen.getByRole("button", { name: "tenants.delete" }));

    const confirmButton = screen.getByRole("button", { name: "tenants.deleteModalConfirmButton" });
    expect(confirmButton).toBeDisabled();

    const input = screen.getByLabelText("tenants.deleteModalConfirmLabel");
    await user.type(input, "wrong-slug");
    expect(confirmButton).toBeDisabled();

    await user.clear(input);
    await user.type(input, "acme");
    expect(confirmButton).toBeEnabled();
  });

  it("confirming the purge calls the API and marks the tenant as queued for deletion", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listTenants).mockResolvedValue([makeTenant()]);
    vi.mocked(api.purgeTenant).mockResolvedValue({ task_id: "task-1", status: "queued" });
    render(<PlatformTenantsPage />);

    await screen.findByText("Acme Ltd");
    await user.click(screen.getByRole("button", { name: "tenants.delete" }));
    await user.type(screen.getByLabelText("tenants.deleteModalConfirmLabel"), "acme");
    await user.click(screen.getByRole("button", { name: "tenants.deleteModalConfirmButton" }));

    expect(api.purgeTenant).toHaveBeenCalledWith("tenant-1", "acme");
    expect(await screen.findByText("tenants.deleteQueued")).toBeInTheDocument();
  });
});

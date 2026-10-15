import { expectAccessible } from "@/test/axe";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import PlatformTenantsPage from "./PlatformTenantsPage";
import { api } from "@/lib/api";
import type { TenantOut } from "@/lib/api";

vi.mock("@/lib/api", () => ({ api: { listTenants: vi.fn() } }));

function makeTenant(overrides: Partial<TenantOut> = {}): TenantOut {
  return {
    id: "tenant-1", slug: "acme", name: "Acme Ltd", status: "active", created_at: "2026-01-01T00:00:00Z", sovereignty_profile: "eu_sovereign",
    metrics: { users: 12, conversations: 340, messages: 5000, documents: 88, tokens_30d: 900_000, cost_30d_usd: 42.5, credits_used_30d: 500, credits_value_eur_30d: 5, last_activity_at: "2026-01-15T00:00:00Z" },
    billing: { contract_price_eur: 200, seats: 5, mrr_eur: 200, cogs_30d_eur: 40, margin_eur: 160, margin_pct: 80, fx_rate: 1.08 },
    ...overrides,
  };
}

describe("PlatformTenantsPage", () => {
  it("has no automated accessibility violations in the loaded page", async () => {
    vi.mocked(api.listTenants).mockResolvedValue([makeTenant()]);
    const { container } = render(<PlatformTenantsPage />);
    await screen.findByText("Acme Ltd");
    await expectAccessible(container);
  });
  beforeEach(() => vi.clearAllMocks());

  it("shows the empty state when there are no tenants", async () => {
    vi.mocked(api.listTenants).mockResolvedValue([]);
    render(<PlatformTenantsPage />);
    expect(await screen.findByText("tenants.noTenantsYet")).toBeInTheDocument();
  });

  it("renders aggregate tenant information and an open-workspace link", async () => {
    vi.mocked(api.listTenants).mockResolvedValue([makeTenant()]);
    render(<PlatformTenantsPage />);
    expect(await screen.findByText("Acme Ltd")).toBeInTheDocument();
    expect(screen.getByText("acme")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open workspace" })).toHaveAttribute("href", "/platform/tenants/tenant-1");
  });

  it("does not expose mutation controls in the directory", async () => {
    vi.mocked(api.listTenants).mockResolvedValue([makeTenant()]);
    render(<PlatformTenantsPage />);
    await screen.findByText("Acme Ltd");
    expect(screen.queryByText("Suspend tenant")).not.toBeInTheDocument();
    expect(screen.queryByText("Delete tenant")).not.toBeInTheDocument();
    expect(screen.queryByText("Review change")).not.toBeInTheDocument();
  });

  it("shows an error message when loading fails", async () => {
    vi.mocked(api.listTenants).mockRejectedValue(new Error("network down"));
    render(<PlatformTenantsPage />);
    expect(await screen.findByText("network down")).toBeInTheDocument();
  });
});

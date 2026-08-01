import { describe, expect, it, vi } from "vitest";
import { platformTenantsApi } from "./api";
import { request } from "@/lib/api-client";

vi.mock("@/lib/api-client", () => ({
  request: vi.fn(),
}));

describe("platformTenantsApi", () => {
  it("listTenants GETs /platform/tenants", () => {
    platformTenantsApi.listTenants();

    expect(request).toHaveBeenCalledWith("/platform/tenants");
  });

  it("updateTenantStatus PATCHes the given id with the new status", () => {
    platformTenantsApi.updateTenantStatus("tenant-1", "suspended");

    expect(request).toHaveBeenCalledWith("/platform/tenants/tenant-1", {
      method: "PATCH",
      body: JSON.stringify({ status: "suspended" }),
    });
  });

  it("updateTenantBilling PATCHes the billing body", () => {
    const body = {
      platform_fee_eur: 100,
      seat_price_eur: 20,
      plus_allowance_eur_per_seat: 6,
      pro_allowance_eur_per_seat: 3,
    };

    platformTenantsApi.updateTenantBilling("tenant-1", body);

    expect(request).toHaveBeenCalledWith("/platform/tenants/tenant-1/billing", {
      method: "PATCH",
      body: JSON.stringify(body),
    });
  });

  it("purgeTenant POSTs the confirmation slug", () => {
    platformTenantsApi.purgeTenant("tenant-1", "acme");

    expect(request).toHaveBeenCalledWith("/platform/tenants/tenant-1/purge", {
      method: "POST",
      body: JSON.stringify({ confirm_slug: "acme" }),
    });
  });
});

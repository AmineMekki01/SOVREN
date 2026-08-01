import { describe, expect, it, vi } from "vitest";
import { publicApi } from "./api";
import { request } from "@/lib/api-client";

vi.mock("@/lib/api-client", () => ({
  request: vi.fn(),
}));

describe("publicApi", () => {
  it("login POSTs email and password to /auth/login", () => {
    publicApi.login("amine@example.com", "hunter2");

    expect(request).toHaveBeenCalledWith("/auth/login", {
      method: "POST",
      body: JSON.stringify({ email: "amine@example.com", password: "hunter2" }),
    });
  });

  it("acceptInvite POSTs token and password to /auth/accept-invite", () => {
    publicApi.acceptInvite("invite-token", "hunter2");

    expect(request).toHaveBeenCalledWith("/auth/accept-invite", {
      method: "POST",
      body: JSON.stringify({ token: "invite-token", password: "hunter2" }),
    });
  });

  it("me GETs /auth/me", () => {
    publicApi.me();

    expect(request).toHaveBeenCalledWith("/auth/me");
  });

  it("updatePreferredLanguage PATCHes /auth/me/preferences", () => {
    publicApi.updatePreferredLanguage("fr");

    expect(request).toHaveBeenCalledWith("/auth/me/preferences", {
      method: "PATCH",
      body: JSON.stringify({ preferred_language: "fr" }),
    });
  });

  it("resolveLoginMethod POSTs email to /auth/login/resolve", () => {
    publicApi.resolveLoginMethod("amine@example.com");

    expect(request).toHaveBeenCalledWith("/auth/login/resolve", {
      method: "POST",
      body: JSON.stringify({ email: "amine@example.com" }),
    });
  });

  it("exportMyData GETs /users/me/export-data", () => {
    publicApi.exportMyData();

    expect(request).toHaveBeenCalledWith("/users/me/export-data");
  });

  it("clearMyData DELETEs /users/me/data with the password", () => {
    publicApi.clearMyData("hunter2");

    expect(request).toHaveBeenCalledWith("/users/me/data", {
      method: "DELETE",
      body: JSON.stringify({ password: "hunter2" }),
    });
  });

  it("requestAccess POSTs the form body to /access-requests", () => {
    const body = {
      company: "Acme",
      full_name: "Jane Doe",
      email: "jane@acme.com",
      job_title: null,
      message: null,
      locale: "en" as const,
    };

    publicApi.requestAccess(body);

    expect(request).toHaveBeenCalledWith("/access-requests", {
      method: "POST",
      body: JSON.stringify(body),
    });
  });
});

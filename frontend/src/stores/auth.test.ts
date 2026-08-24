import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useAuth } from "./auth";
import { api } from "@/lib/api";
import type { AuthResponse, User } from "@/lib/api";

vi.mock("@/lib/api", () => ({
  api: {
    login: vi.fn(),
    acceptInvite: vi.fn(),
    exchangeSsoCode: vi.fn(),
    logout: vi.fn(),
    me: vi.fn(),
    updatePreferredLanguage: vi.fn(),
  },
}));

function makeUser(overrides: Partial<User> = {}): User {
  return {
    id: "user-1",
    email: "amine@example.com",
    role: "user",
    created_at: "2026-01-01T00:00:00Z",
    ...overrides,
  };
}

function makeAuthResponse(overrides: Partial<AuthResponse> = {}): AuthResponse {
  return {
    access_token: "token-123",
    token_type: "bearer",
    user: makeUser(),
    ...overrides,
  };
}

describe("useAuth", () => {
  beforeEach(() => {
    localStorage.clear();
    vi.clearAllMocks();
  });

  afterEach(() => {
    localStorage.clear();
    useAuth.setState({ user: null, token: null, loading: true });
  });

  it("login stores the token and user on success", async () => {
    const response = makeAuthResponse();
    vi.mocked(api.login).mockResolvedValue(response);

    await useAuth.getState().login("amine@example.com", "hunter2");

    expect(api.login).toHaveBeenCalledWith("amine@example.com", "hunter2");
    expect(useAuth.getState().token).toBe("token-123");
    expect(useAuth.getState().user).toEqual(response.user);
    expect(localStorage.getItem("token")).toBe("token-123");
  });

  it("acceptInvite stores the token and user on success", async () => {
    const response = makeAuthResponse({ access_token: "invite-token" });
    vi.mocked(api.acceptInvite).mockResolvedValue(response);

    await useAuth.getState().acceptInvite("invite-abc", "newpass");

    expect(api.acceptInvite).toHaveBeenCalledWith("invite-abc", "newpass");
    expect(useAuth.getState().token).toBe("invite-token");
    expect(localStorage.getItem("token")).toBe("invite-token");
  });

  it("ssoExchange redeems the code and stores the token and user", async () => {
    const response = makeAuthResponse({ access_token: "exchanged-token" });
    vi.mocked(api.exchangeSsoCode).mockResolvedValue(response);

    await useAuth.getState().ssoExchange("one-time-code");

    expect(api.exchangeSsoCode).toHaveBeenCalledWith("one-time-code");
    expect(useAuth.getState().token).toBe("exchanged-token");
    expect(useAuth.getState().user).toEqual(response.user);
    expect(localStorage.getItem("token")).toBe("exchanged-token");
  });

  it("logout revokes the token server-side, then clears local state", async () => {
    useAuth.setState({ token: "some-token", user: makeUser() });
    localStorage.setItem("token", "some-token");
    vi.mocked(api.logout).mockResolvedValue(undefined);

    await useAuth.getState().logout();

    expect(api.logout).toHaveBeenCalled();
    expect(useAuth.getState().token).toBeNull();
    expect(useAuth.getState().user).toBeNull();
    expect(localStorage.getItem("token")).toBeNull();
  });

  it("logout still clears local state even if the revocation call fails", async () => {
    useAuth.setState({ token: "some-token", user: makeUser() });
    localStorage.setItem("token", "some-token");
    vi.mocked(api.logout).mockRejectedValue(new Error("offline"));

    await useAuth.getState().logout();

    expect(useAuth.getState().token).toBeNull();
    expect(localStorage.getItem("token")).toBeNull();
  });

  it("restore with no stored token just sets loading to false", async () => {
    await useAuth.getState().restore();

    expect(useAuth.getState().loading).toBe(false);
    expect(useAuth.getState().user).toBeNull();
  });

  it("restore with a valid stored token fetches and stores the user", async () => {
    localStorage.setItem("token", "stored-token");
    const user = makeUser({ id: "user-3" });
    vi.mocked(api.me).mockResolvedValue(user);

    await useAuth.getState().restore();

    expect(useAuth.getState().user).toEqual(user);
    expect(useAuth.getState().token).toBe("stored-token");
    expect(useAuth.getState().loading).toBe(false);
  });

  it("restore with an invalid stored token clears it", async () => {
    localStorage.setItem("token", "stale-token");
    vi.mocked(api.me).mockRejectedValue(new Error("401"));

    await useAuth.getState().restore();

    expect(useAuth.getState().user).toBeNull();
    expect(useAuth.getState().token).toBeNull();
    expect(useAuth.getState().loading).toBe(false);
    expect(localStorage.getItem("token")).toBeNull();
  });

  it("isAdmin, isAIAdmin, and isAnalyst reflect the current user's role", () => {
    useAuth.setState({ user: makeUser({ role: "admin" }) });
    expect(useAuth.getState().isAdmin()).toBe(true);
    expect(useAuth.getState().isAIAdmin()).toBe(false);
    expect(useAuth.getState().isAnalyst()).toBe(false);

    useAuth.setState({ user: makeUser({ role: "ai_admin" }) });
    expect(useAuth.getState().isAdmin()).toBe(false);
    expect(useAuth.getState().isAIAdmin()).toBe(true);
    expect(useAuth.getState().isAnalyst()).toBe(false);

    useAuth.setState({ user: makeUser({ role: "analyst" }) });
    expect(useAuth.getState().isAdmin()).toBe(false);
    expect(useAuth.getState().isAIAdmin()).toBe(false);
    expect(useAuth.getState().isAnalyst()).toBe(true);

    useAuth.setState({ user: null });
    expect(useAuth.getState().isAdmin()).toBe(false);
  });

  it("updatePreferredLanguage optimistically updates the user and swallows API errors", async () => {
    useAuth.setState({ user: makeUser({ preferred_language: "en" }) });
    vi.mocked(api.updatePreferredLanguage).mockRejectedValue(new Error("network down"));

    await expect(useAuth.getState().updatePreferredLanguage("fr")).resolves.toBeUndefined();

    expect(useAuth.getState().user?.preferred_language).toBe("fr");
    expect(api.updatePreferredLanguage).toHaveBeenCalledWith("fr");
  });

  it("updatePreferredLanguage is a no-op when there is no user", async () => {
    useAuth.setState({ user: null });

    await useAuth.getState().updatePreferredLanguage("fr");

    expect(api.updatePreferredLanguage).not.toHaveBeenCalled();
  });
});

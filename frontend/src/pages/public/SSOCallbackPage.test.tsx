import { StrictMode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import SSOCallbackPage from "./SSOCallbackPage";
import { useAuth } from "@/stores/auth";
import { useLang } from "@/lib/i18n";

const mockNavigate = vi.hoisted(() => vi.fn());

vi.mock("react-router-dom", async (importOriginal) => {
  const actual = await importOriginal<typeof import("react-router-dom")>();
  return { ...actual, useNavigate: () => mockNavigate };
});

vi.mock("@/lib/i18n", () => ({
  useLang: vi.fn(),
}));

function renderAt(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <SSOCallbackPage />
    </MemoryRouter>
  );
}

describe("SSOCallbackPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(useLang).mockReturnValue({
      lang: "en",
      setLang: vi.fn(),
      t: ((pair: Record<"fr" | "en", unknown>) => pair.en) as ReturnType<typeof useLang>["t"],
    });
    useAuth.setState({ user: null, token: null, loading: false });
  });

  it("shows an error and never navigates when there is no code in the URL", () => {
    renderAt("/sso/callback");

    expect(screen.getByText("Invalid login link.")).toBeInTheDocument();
    expect(mockNavigate).not.toHaveBeenCalled();
  });

  it("exchanges the code and navigates home, replacing history, on success", async () => {
    useAuth.setState({
      ssoExchange: vi.fn().mockResolvedValue(undefined),
    });
    renderAt("/sso/callback?code=abc123");

    await vi.waitFor(() => expect(mockNavigate).toHaveBeenCalledWith("/", { replace: true }));
    expect(useAuth.getState().ssoExchange).toHaveBeenCalledWith("abc123");
  });

  it("redeems the single-use code once even though StrictMode mounts twice", async () => {
    // The second redemption of a spent code 401s, which used to surface as a
    // login failure on top of a session that had actually succeeded.
    useAuth.setState({ ssoExchange: vi.fn().mockResolvedValue(undefined) });

    render(
      <StrictMode>
        <MemoryRouter initialEntries={["/sso/callback?code=once-only"]}>
          <SSOCallbackPage />
        </MemoryRouter>
      </StrictMode>
    );

    await vi.waitFor(() => expect(mockNavigate).toHaveBeenCalled());
    expect(useAuth.getState().ssoExchange).toHaveBeenCalledTimes(1);
  });

  it("shows an error when exchanging the code fails", async () => {
    useAuth.setState({
      ssoExchange: vi.fn().mockRejectedValue(new Error("expired")),
    });
    renderAt("/sso/callback?code=bad-code");

    expect(await screen.findByText("Login failed.")).toBeInTheDocument();
    expect(mockNavigate).not.toHaveBeenCalled();
  });
});

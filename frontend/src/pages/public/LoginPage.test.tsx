import { expectAccessible } from "@/test/axe";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import LoginPage from "./LoginPage";
import { useAuth } from "@/stores/auth";
import { useLang } from "@/lib/i18n";
import { api } from "@/lib/api";

const mockNavigate = vi.hoisted(() => vi.fn());

vi.mock("react-router-dom", async (importOriginal) => {
  const actual = await importOriginal<typeof import("react-router-dom")>();
  return { ...actual, useNavigate: () => mockNavigate };
});

vi.mock("@/lib/i18n", () => ({
  useLang: vi.fn(),
}));

vi.mock("@/lib/api", () => ({
  api: {
    resolveLoginMethod: vi.fn(),
  },
}));

function renderPage() {
  return render(
    <MemoryRouter>
      <LoginPage />
    </MemoryRouter>
  );
}

describe("LoginPage", () => {
  it("has no automated accessibility violations in the loaded page", async () => {
    const { container } = renderPage();
    await expectAccessible(container);
  });
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(useLang).mockReturnValue({
      lang: "en",
      setLang: vi.fn(),
      t: ((pair: Record<"fr" | "en", unknown>) => pair.en) as ReturnType<typeof useLang>["t"],
    });
    useAuth.setState({ user: null, token: null, loading: false, login: vi.fn() });
  });

  it("submitting the email step with a password-method account reveals the password field", async () => {
    const user = userEvent.setup();
    vi.mocked(api.resolveLoginMethod).mockResolvedValue({ method: "password" });
    renderPage();

    await user.type(screen.getByLabelText("Email"), "amine@example.com");
    await user.click(screen.getByRole("button", { name: "Continue" }));

    expect(api.resolveLoginMethod).toHaveBeenCalledWith("amine@example.com");
    expect(await screen.findByLabelText("Password")).toBeInTheDocument();
  });

  it("submitting the email step with an SSO-method account redirects to the SSO URL", async () => {
    const user = userEvent.setup();
    vi.mocked(api.resolveLoginMethod).mockResolvedValue({
      method: "sso",
      sso_login_url: "https://sso.example.com/start",
    });
    const originalLocation = window.location;
    // @ts-expect-error -- jsdom's window.location isn't otherwise assignable
    delete window.location;
    window.location = { ...originalLocation, href: "" } as unknown as typeof window.location;
    renderPage();

    await user.type(screen.getByLabelText("Email"), "amine@example.com");
    await user.click(screen.getByRole("button", { name: "Continue" }));

    await vi.waitFor(() => expect(window.location.href).toBe("https://sso.example.com/start"));
    window.location = originalLocation as unknown as typeof window.location;
  });

  it("shows an error when resolving the login method fails", async () => {
    const user = userEvent.setup();
    vi.mocked(api.resolveLoginMethod).mockRejectedValue(new Error("network down"));
    renderPage();

    await user.type(screen.getByLabelText("Email"), "amine@example.com");
    await user.click(screen.getByRole("button", { name: "Continue" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("network down");
  });

  it("submitting the password step logs in and navigates home", async () => {
    const user = userEvent.setup();
    vi.mocked(api.resolveLoginMethod).mockResolvedValue({ method: "password" });
    const login = vi.fn().mockResolvedValue(undefined);
    useAuth.setState({ login });
    renderPage();

    await user.type(screen.getByLabelText("Email"), "amine@example.com");
    await user.click(screen.getByRole("button", { name: "Continue" }));
    await user.type(await screen.findByLabelText("Password"), "hunter2hunter2");
    await user.click(screen.getByRole("button", { name: "Sign in" }));

    expect(login).toHaveBeenCalledWith("amine@example.com", "hunter2hunter2");
    await vi.waitFor(() => expect(mockNavigate).toHaveBeenCalledWith("/", { replace: true }));
  });

  it("returns to the route the user originally asked for after login", async () => {
    const user = userEvent.setup();
    vi.mocked(api.resolveLoginMethod).mockResolvedValue({ method: "password" });
    const login = vi.fn().mockResolvedValue(undefined);
    useAuth.setState({ login });
    render(
      <MemoryRouter initialEntries={[{ pathname: "/login", state: { from: { pathname: "/conv-42" } } }]}>
        <Routes>
          <Route path="/login" element={<LoginPage />} />
        </Routes>
      </MemoryRouter>
    );

    await user.type(screen.getByLabelText("Email"), "amine@example.com");
    await user.click(screen.getByRole("button", { name: "Continue" }));
    await user.type(await screen.findByLabelText("Password"), "hunter2hunter2");
    await user.click(screen.getByRole("button", { name: "Sign in" }));

    await vi.waitFor(() => expect(mockNavigate).toHaveBeenCalledWith("/conv-42", { replace: true }));
  });

  it("shows an error when login fails", async () => {
    const user = userEvent.setup();
    vi.mocked(api.resolveLoginMethod).mockResolvedValue({ method: "password" });
    const login = vi.fn().mockRejectedValue(new Error("bad credentials"));
    useAuth.setState({ login });
    renderPage();

    await user.type(screen.getByLabelText("Email"), "amine@example.com");
    await user.click(screen.getByRole("button", { name: "Continue" }));
    await user.type(await screen.findByLabelText("Password"), "hunter2hunter2");
    await user.click(screen.getByRole("button", { name: "Sign in" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("bad credentials");
  });
});

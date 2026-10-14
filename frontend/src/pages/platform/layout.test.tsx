import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import PlatformLayout from "./layout";
import { useAuth } from "@/stores/auth";
import { useLang } from "@/lib/i18n";
import type { User } from "@/lib/api";
import userEvent from "@testing-library/user-event";

vi.mock("@/lib/i18n", () => ({
  useLang: vi.fn(),
}));

function makeUser(overrides: Partial<User> = {}): User {
  return {
    id: "user-1",
    email: "staff@sovren.example",
    role: "admin",
    is_platform_staff: true,
    created_at: "2026-01-01T00:00:00Z",
    ...overrides,
  };
}

function renderAt(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path="/" element={<div>home page</div>} />
        <Route path="/platform" element={<PlatformLayout />}>
          <Route index element={<div>platform index content</div>} />
          <Route path="tenants" element={<div>tenant list content</div>} />
        </Route>
      </Routes>
    </MemoryRouter>
  );
}

describe("PlatformLayout", () => {
  beforeEach(() => {
    window.innerWidth = 1024;
    vi.mocked(useLang).mockReturnValue({
      lang: "en",
      setLang: vi.fn(),
      t: ((pair: Record<"fr" | "en", unknown>) => pair.en) as ReturnType<typeof useLang>["t"],
    });
    useAuth.setState({ user: makeUser(), token: "tok", loading: false });
  });
  afterEach(() => { window.innerWidth = 1024; });

  it("opens platform navigation at 320 pixels and closes after following a link", async () => {
    window.innerWidth = 320;
    const user = userEvent.setup();
    renderAt("/platform");
    await user.click(screen.getByRole("button", { name: "navigation.openMenu" }));
    expect(screen.getByRole("dialog", { name: "navigation.platform" })).toBeInTheDocument();
    await user.click(screen.getByRole("link", { name: "platformNav.tenants" }));
    expect(screen.getByText("tenant list content")).toBeInTheDocument();
    expect(screen.queryByRole("dialog", { name: "navigation.platform" })).not.toBeInTheDocument();
  });

  it("redirects home when the user is not platform staff", () => {
    useAuth.setState({ user: makeUser({ is_platform_staff: false }) });
    renderAt("/platform");

    expect(screen.getByText("home page")).toBeInTheDocument();
    expect(screen.queryByText("platform index content")).not.toBeInTheDocument();
  });

  it("renders the sidebar nav and the routed content for platform staff", () => {
    renderAt("/platform");

    expect(screen.getByText("platform index content")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /platformNav.tenants/ })).toHaveAttribute(
      "href",
      "/platform/tenants"
    );
    expect(screen.getByRole("link", { name: /platformNav.usage/ })).toHaveAttribute(
      "href",
      "/platform/usage"
    );
  });

  it("renders not-yet-built nav items without a link", () => {
    renderAt("/platform");

    expect(screen.queryByRole("link", { name: /platformNav.billing/ })).not.toBeInTheDocument();
    expect(screen.getByText("platformNav.billing")).toBeInTheDocument();
  });
});

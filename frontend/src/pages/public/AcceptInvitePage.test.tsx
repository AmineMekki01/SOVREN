import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import AcceptInvitePage from "./AcceptInvitePage";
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
      <AcceptInvitePage />
    </MemoryRouter>
  );
}

describe("AcceptInvitePage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(useLang).mockReturnValue({
      lang: "en",
      setLang: vi.fn(),
      t: ((pair: Record<"fr" | "en", unknown>) => pair.en) as ReturnType<typeof useLang>["t"],
    });
    useAuth.setState({ user: null, token: null, loading: false, acceptInvite: vi.fn() });
  });

  it("shows an error and never calls acceptInvite when the URL has no token", async () => {
    const user = userEvent.setup();
    const acceptInvite = vi.fn();
    useAuth.setState({ acceptInvite });
    renderAt("/accept-invite");

    await user.type(screen.getByLabelText("Password"), "hunter2hunter2");
    await user.type(screen.getByLabelText("Confirm password"), "hunter2hunter2");
    await user.click(screen.getByRole("button", { name: "Activate my account" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Invalid invite link.");
    expect(acceptInvite).not.toHaveBeenCalled();
  });

  it("shows an error when the passwords don't match", async () => {
    const user = userEvent.setup();
    renderAt("/accept-invite?token=abc123");

    await user.type(screen.getByLabelText("Password"), "hunter2hunter2");
    await user.type(screen.getByLabelText("Confirm password"), "different-pass");
    await user.click(screen.getByRole("button", { name: "Activate my account" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Passwords don't match.");
  });

  it("accepts the invite and navigates home on success", async () => {
    const user = userEvent.setup();
    const acceptInvite = vi.fn().mockResolvedValue(undefined);
    useAuth.setState({ acceptInvite });
    renderAt("/accept-invite?token=abc123");

    await user.type(screen.getByLabelText("Password"), "hunter2hunter2");
    await user.type(screen.getByLabelText("Confirm password"), "hunter2hunter2");
    await user.click(screen.getByRole("button", { name: "Activate my account" }));

    expect(acceptInvite).toHaveBeenCalledWith("abc123", "hunter2hunter2");
    await vi.waitFor(() => expect(mockNavigate).toHaveBeenCalledWith("/"));
  });

  it("shows an error when accepting the invite fails", async () => {
    const user = userEvent.setup();
    useAuth.setState({ acceptInvite: vi.fn().mockRejectedValue(new Error("invite expired")) });
    renderAt("/accept-invite?token=abc123");

    await user.type(screen.getByLabelText("Password"), "hunter2hunter2");
    await user.type(screen.getByLabelText("Confirm password"), "hunter2hunter2");
    await user.click(screen.getByRole("button", { name: "Activate my account" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("invite expired");
  });
});

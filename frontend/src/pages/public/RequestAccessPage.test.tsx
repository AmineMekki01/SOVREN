import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import RequestAccessPage from "./RequestAccessPage";
import { useLang } from "@/lib/i18n";
import { api } from "@/lib/api";

vi.mock("@/lib/i18n", () => ({
  useLang: vi.fn(),
}));

vi.mock("@/lib/api", () => ({
  api: {
    requestAccess: vi.fn(),
  },
}));

function renderPage() {
  return render(
    <MemoryRouter>
      <RequestAccessPage />
    </MemoryRouter>
  );
}

async function fillRequiredFields(user: ReturnType<typeof userEvent.setup>) {
  await user.type(screen.getByLabelText("Company"), "Acme Ltd");
  await user.type(screen.getByLabelText("Full name"), "Jane Doe");
  await user.type(screen.getByLabelText("Work email"), "jane@acme.com");
}

describe("RequestAccessPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(useLang).mockReturnValue({
      lang: "en",
      setLang: vi.fn(),
      t: ((pair: Record<"fr" | "en", unknown>) => pair.en) as ReturnType<typeof useLang>["t"],
    });
  });

  it("submits the form with the required fields and null for empty optional fields", async () => {
    const user = userEvent.setup();
    vi.mocked(api.requestAccess).mockResolvedValue({ received: true });
    renderPage();

    await fillRequiredFields(user);
    await user.click(screen.getByRole("button", { name: "Send request" }));

    expect(api.requestAccess).toHaveBeenCalledWith({
      company: "Acme Ltd",
      full_name: "Jane Doe",
      email: "jane@acme.com",
      job_title: null,
      message: null,
      locale: "en",
    });
  });

  it("includes optional fields when filled in", async () => {
    const user = userEvent.setup();
    vi.mocked(api.requestAccess).mockResolvedValue({ received: true });
    renderPage();

    await fillRequiredFields(user);
    await user.type(screen.getByLabelText(/Role/), "CTO");
    await user.type(screen.getByLabelText(/What you're trying to do/), "Evaluate the product");
    await user.click(screen.getByRole("button", { name: "Send request" }));

    expect(api.requestAccess).toHaveBeenCalledWith(
      expect.objectContaining({ job_title: "CTO", message: "Evaluate the product" })
    );
  });

  it("shows the success state after a successful submission", async () => {
    const user = userEvent.setup();
    vi.mocked(api.requestAccess).mockResolvedValue({ received: true });
    renderPage();

    await fillRequiredFields(user);
    await user.click(screen.getByRole("button", { name: "Send request" }));

    expect(await screen.findByText("Request received.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Back to home" })).toHaveAttribute("href", "/home");
  });

  it("shows an error message when the submission fails", async () => {
    const user = userEvent.setup();
    vi.mocked(api.requestAccess).mockRejectedValue(new Error("server exploded"));
    renderPage();

    await fillRequiredFields(user);
    await user.click(screen.getByRole("button", { name: "Send request" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("server exploded");
  });
});

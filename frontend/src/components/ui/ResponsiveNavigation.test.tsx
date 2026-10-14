import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Link, MemoryRouter, useLocation } from "react-router-dom";
import ResponsiveNavigation, { NavigationTrigger, useNavigationDrawer } from "./ResponsiveNavigation";

function Harness() {
  const location = useLocation();
  const navigation = useNavigationDrawer(location.pathname);
  return <div>
    <ResponsiveNavigation id="test-navigation" label="Workspace navigation" open={navigation.open} desktop={navigation.desktop} onClose={() => navigation.setOpen(false)}>
      <label>Conversation search<input defaultValue="" /></label>
      <Link to="/admin/agents/hr/tools">Tools page</Link>
    </ResponsiveNavigation>
    <main data-testid="workspace-content">
      <NavigationTrigger id="test-navigation" open={navigation.open} onClick={() => navigation.setOpen(true)} />
      <label>Message draft<input defaultValue="" /></label>
      <p>{location.pathname}</p>
    </main>
  </div>;
}

function resize(width: number) {
  act(() => { window.innerWidth = width; fireEvent(window, new Event("resize")); });
}

describe("responsive workspace navigation", () => {
  beforeEach(() => { window.innerWidth = 320; });
  afterEach(() => { window.innerWidth = 1024; vi.restoreAllMocks(); });

  it("opens a mobile dialog, isolates the background, traps focus and restores it on Escape", async () => {
    const user = userEvent.setup();
    render(<MemoryRouter><Harness /></MemoryRouter>);
    const trigger = screen.getByRole("button", { name: "navigation.openMenu" });
    expect(screen.queryByRole("link", { name: "Tools page" })).not.toBeInTheDocument();
    await user.click(trigger);
    const drawer = screen.getByRole("dialog", { name: "Workspace navigation" });
    const close = within(drawer).getByRole("button", { name: "navigation.closeMenu" });
    expect(close).toHaveFocus();
    expect(screen.getByTestId("workspace-content")).toHaveAttribute("inert");
    const last = within(drawer).getByRole("link", { name: "Tools page" });
    last.focus();
    await user.tab();
    expect(close).toHaveFocus();
    await user.keyboard("{Shift>}{Tab}{/Shift}");
    expect(last).toHaveFocus();
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(screen.getByTestId("workspace-content")).not.toHaveAttribute("inert");
    expect(trigger).toHaveFocus();
    expect(document.body.style.overflow).not.toBe("hidden");
  });

  it("closes on the overlay and after navigation", async () => {
    const user = userEvent.setup();
    const { container } = render(<MemoryRouter><Harness /></MemoryRouter>);
    await user.click(screen.getByRole("button", { name: "navigation.openMenu" }));
    await user.click(container.querySelector<HTMLButtonElement>("[data-navigation-overlay]")!);
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "navigation.openMenu" }));
    await user.click(screen.getByRole("link", { name: "Tools page" }));
    expect(screen.getByText("/admin/agents/hr/tools")).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("preserves navigation search, selected route and message draft across viewport changes", async () => {
    window.innerWidth = 1280;
    const user = userEvent.setup();
    render(<MemoryRouter initialEntries={["/conversation-1"]}><Harness /></MemoryRouter>);
    const search = screen.getByLabelText("Conversation search");
    await user.type(search, "refund policy");
    await user.type(screen.getByLabelText("Message draft"), "Keep this unsent text");
    resize(320);
    expect(screen.getByText("/conversation-1")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "navigation.openMenu" }));
    expect(screen.getByLabelText("Conversation search")).toBe(search);
    expect(search).toHaveValue("refund policy");
    resize(1280);
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(screen.getByLabelText("Message draft")).toHaveValue("Keep this unsent text");
    expect(search).toHaveValue("refund policy");
    expect(screen.getByTestId("workspace-content")).not.toHaveAttribute("inert");
    resize(320);
    expect(screen.getByRole("button", { name: "navigation.openMenu" })).toHaveAttribute("aria-expanded", "false");
  });
});

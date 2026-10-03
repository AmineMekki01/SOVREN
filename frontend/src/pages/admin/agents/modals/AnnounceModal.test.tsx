import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import AnnounceModal from "./AnnounceModal";
import { api } from "@/lib/api";

vi.mock("@/lib/api", () => ({
  api: {
    broadcastNotification: vi.fn(),
  },
}));

describe("AnnounceModal", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("prefills the title with the agent name", () => {
    render(<AnnounceModal agentSlug="legal_contract" agentName="Legal Agent" onCancel={vi.fn()} onSent={vi.fn()} />);

    expect(screen.getByLabelText("announceModal.titleLabel")).toHaveValue("Legal Agent");
  });

  it("confirms, sends with the agent_slug, and calls onSent", async () => {
    const user = userEvent.setup();
    const onSent = vi.fn();
    vi.spyOn(window, "confirm").mockReturnValue(true);
    vi.mocked(api.broadcastNotification).mockResolvedValue({ status: "ok", recipients: 5 });
    render(<AnnounceModal agentSlug="legal_contract" agentName="Legal Agent" onCancel={vi.fn()} onSent={onSent} />);

    await user.type(screen.getByLabelText("announceModal.bodyLabel"), "It reviews contracts now.");
    await user.click(screen.getByRole("button", { name: "announceModal.send" }));

    expect(window.confirm).toHaveBeenCalledWith("announceModal.confirm");
    await waitFor(() =>
      expect(api.broadcastNotification).toHaveBeenCalledWith({
        title: "Legal Agent", body: "<p>It reviews contracts now.</p>", agent_slug: "legal_contract",
      }, expect.any(String))
    );
    expect(onSent).toHaveBeenCalled();
  });

  it("declining the confirm does not send", async () => {
    const user = userEvent.setup();
    vi.spyOn(window, "confirm").mockReturnValue(false);
    render(<AnnounceModal agentSlug="legal_contract" agentName="Legal Agent" onCancel={vi.fn()} onSent={vi.fn()} />);

    await user.type(screen.getByLabelText("announceModal.bodyLabel"), "Body");
    await user.click(screen.getByRole("button", { name: "announceModal.send" }));

    expect(api.broadcastNotification).not.toHaveBeenCalled();
  });

  it("shows an error and stays open when sending fails", async () => {
    const user = userEvent.setup();
    const onSent = vi.fn();
    vi.spyOn(window, "confirm").mockReturnValue(true);
    vi.mocked(api.broadcastNotification).mockRejectedValue(new Error("Server error"));
    render(<AnnounceModal agentSlug="legal_contract" agentName="Legal Agent" onCancel={vi.fn()} onSent={onSent} />);

    await user.type(screen.getByLabelText("announceModal.bodyLabel"), "Body");
    await user.click(screen.getByRole("button", { name: "announceModal.send" }));

    expect(await screen.findByText("Server error")).toBeInTheDocument();
    expect(onSent).not.toHaveBeenCalled();
  });

  it("clicking cancel calls onCancel", async () => {
    const user = userEvent.setup();
    const onCancel = vi.fn();
    render(<AnnounceModal agentSlug="legal_contract" agentName="Legal Agent" onCancel={onCancel} onSent={vi.fn()} />);

    await user.click(screen.getByRole("button", { name: "announceModal.cancel" }));

    expect(onCancel).toHaveBeenCalled();
  });

  it("cancelling with a typed body confirms before discarding", async () => {
    const user = userEvent.setup();
    const onCancel = vi.fn();
    const confirmSpy = vi.spyOn(window, "confirm").mockReturnValue(true);
    render(<AnnounceModal agentSlug="legal_contract" agentName="Legal Agent" onCancel={onCancel} onSent={vi.fn()} />);

    await user.type(screen.getByLabelText("announceModal.bodyLabel"), "Body");
    await user.click(screen.getByRole("button", { name: "announceModal.cancel" }));

    expect(confirmSpy).toHaveBeenCalledWith("announceModal.discardConfirm");
    expect(onCancel).toHaveBeenCalled();
  });

  it("declining the discard confirm keeps the modal open, without calling onCancel", async () => {
    const user = userEvent.setup();
    const onCancel = vi.fn();
    vi.spyOn(window, "confirm").mockReturnValue(false);
    render(<AnnounceModal agentSlug="legal_contract" agentName="Legal Agent" onCancel={onCancel} onSent={vi.fn()} />);

    await user.type(screen.getByLabelText("announceModal.bodyLabel"), "Body");
    await user.click(screen.getByRole("button", { name: "announceModal.cancel" }));

    expect(onCancel).not.toHaveBeenCalled();
    expect(screen.getByLabelText("announceModal.bodyLabel")).toBeInTheDocument();
  });

  it("cancelling with the title changed from the agent name also confirms before discarding", async () => {
    const user = userEvent.setup();
    const onCancel = vi.fn();
    vi.spyOn(window, "confirm").mockReturnValue(true);
    render(<AnnounceModal agentSlug="legal_contract" agentName="Legal Agent" onCancel={onCancel} onSent={vi.fn()} />);

    await user.type(screen.getByLabelText("announceModal.titleLabel"), " update");
    await user.click(screen.getByRole("button", { name: "announceModal.cancel" }));

    expect(window.confirm).toHaveBeenCalledWith("announceModal.discardConfirm");
    expect(onCancel).toHaveBeenCalled();
  });
});

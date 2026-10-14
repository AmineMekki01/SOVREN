import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import Composer from "./Composer";
import type { Agent } from "@/lib/api";

function makeAgent(overrides: Partial<Agent> = {}): Agent {
  return {
    slug: "hr",
    name: "HR",
    description: "Handles HR questions",
    tools: [],
    allow_uploads: true,
    agent_type: "standard",
    is_router: false,
    is_orchestrator: false,
    memory_enabled: false,
    suggested_prompts: [],
    ...overrides,
  };
}

function makeAttachment(overrides = {}) {
  return {
    id: "att-1",
    filename: "notes.txt",
    mime_type: "text/plain",
    file_size: 5,
    extracted_text: "hello",
    extraction_status: "ready",
    created_at: "2026-01-01T00:00:00Z",
    ...overrides,
  };
}

function defaultProps() {
  return {
    agents: [makeAgent({ slug: "hr", name: "HR" }), makeAgent({ slug: "finance", name: "Finance" })],
    selectedAgent: "hr",
    disabled: false,
    streaming: false,
    focusKey: 0,
    onSend: vi.fn(),
    onStop: vi.fn(),
    conversationEpoch: 0,
    uploadLimits: { enabled: true, max_file_size_mb: 25, max_files_per_message: 5 },
    ensureConversation: vi.fn().mockResolvedValue("conv-1"),
    uploadFile: vi.fn().mockResolvedValue(makeAttachment()),
    pollAttachment: vi.fn(),
  };
}

describe("Composer", () => {
  it("keeps Enter as a newline for touch keyboards and sends with the visible button", async () => {
    vi.stubGlobal("matchMedia", (query: string) => ({ matches: query === "(pointer: coarse)" }));
    try {
      const user = userEvent.setup();
      const onSend = vi.fn();
      render(<Composer {...defaultProps()} onSend={onSend} />);
      await user.type(screen.getByRole("textbox"), "First line{Enter}Second line");
      expect(onSend).not.toHaveBeenCalled();
      expect(screen.getByRole("textbox")).toHaveValue("First line\nSecond line");
      await user.click(screen.getByRole("button", { name: "chat.composer.sendMessage" }));
      expect(onSend).toHaveBeenCalledWith("First line\nSecond line", null, []);
    } finally { vi.unstubAllGlobals(); }
  });
  it("typing and clicking send calls onSend with the trimmed content", async () => {
    const user = userEvent.setup();
    const onSend = vi.fn();
    render(<Composer {...defaultProps()} onSend={onSend} />);

    await user.type(screen.getByRole("textbox"), "  hello there  ");
    await user.click(screen.getByRole("button", { name: "chat.composer.sendMessage" }));

    expect(onSend).toHaveBeenCalledWith("hello there", null, []);
  });

  it("pressing Enter sends the message and Shift+Enter inserts a newline instead", async () => {
    const user = userEvent.setup();
    const onSend = vi.fn();
    render(<Composer {...defaultProps()} onSend={onSend} />);

    const textarea = screen.getByRole("textbox");
    await user.type(textarea, "line one");
    await user.keyboard("{Shift>}{Enter}{/Shift}");
    await user.type(textarea, "line two");

    expect(onSend).not.toHaveBeenCalled();
    expect(textarea).toHaveValue("line one\nline two");

    await user.keyboard("{Enter}");

    expect(onSend).toHaveBeenCalledWith("line one\nline two", null, []);
  });

  it("the send button is disabled when the textarea is empty", () => {
    render(<Composer {...defaultProps()} />);

    expect(screen.getByRole("button", { name: "chat.composer.sendMessage" })).toBeDisabled();
  });

  it("shows a stop button instead of send while streaming", async () => {
    const user = userEvent.setup();
    const onStop = vi.fn();
    render(<Composer {...defaultProps()} streaming onStop={onStop} />);

    expect(screen.queryByRole("button", { name: "chat.composer.sendMessage" })).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "chat.composer.stopStreaming" }));

    expect(onStop).toHaveBeenCalled();
  });

  it("typing @ shows agent suggestions filtered by prefix, and clicking one forces that agent", async () => {
    const user = userEvent.setup();
    const onSend = vi.fn();
    render(<Composer {...defaultProps()} onSend={onSend} />);

    await user.type(screen.getByRole("textbox"), "@fin");

    expect(screen.getByText("Finance")).toBeInTheDocument();
    expect(screen.queryByText("HR")).not.toBeInTheDocument();

    await user.click(screen.getByText("Finance"));
    await user.type(screen.getByRole("textbox"), "help me");
    await user.click(screen.getByRole("button", { name: "chat.composer.sendMessage" }));

    expect(onSend).toHaveBeenCalledWith("help me", "finance", []);
  });

  it("attaching a file shows a chip, and removing it clears the attachment", async () => {
    const user = userEvent.setup();
    const onSend = vi.fn();
    const { container } = render(<Composer {...defaultProps()} onSend={onSend} />);

    const file = new File(["hello"], "notes.txt", { type: "text/plain" });
    const fileInput = container.querySelector<HTMLInputElement>('input[type="file"]')!;
    await user.upload(fileInput, file);

    expect(screen.getByText("notes.txt")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "chat.composer.removeFile" }));

    expect(screen.queryByText("notes.txt")).not.toBeInTheDocument();
  });

  it("selecting multiple files in one dialog attaches all of them and allows sending them together", async () => {
    const user = userEvent.setup();
    const onSend = vi.fn();
    const { container } = render(<Composer {...defaultProps()} onSend={onSend} />);

    const fileA = new File(["a"], "a.txt", { type: "text/plain" });
    const fileB = new File(["b"], "b.txt", { type: "text/plain" });
    const fileInput = container.querySelector<HTMLInputElement>('input[type="file"]')!;
    expect(fileInput).toHaveAttribute("multiple");

    await user.upload(fileInput, [fileA, fileB]);

    expect(screen.getByText("a.txt")).toBeInTheDocument();
    expect(screen.getByText("b.txt")).toBeInTheDocument();

    await user.type(screen.getByRole("textbox"), "here are both files");
    await user.click(screen.getByRole("button", { name: "chat.composer.sendMessage" }));

    await vi.waitFor(() => expect(onSend).toHaveBeenCalledWith("here are both files", null, expect.any(Array)));
    const attachments = onSend.mock.calls[0][2];
    expect(attachments).toHaveLength(2);
    expect(attachments[0]).toMatchObject({ id: "att-1", filename: "notes.txt" });
  });

  it("attaching files in two separate dialogs accumulates rather than replacing", async () => {
    const user = userEvent.setup();
    const { container } = render(<Composer {...defaultProps()} />);

    const fileA = new File(["a"], "a.txt", { type: "text/plain" });
    const fileB = new File(["b"], "b.txt", { type: "text/plain" });
    const fileInput = container.querySelector<HTMLInputElement>('input[type="file"]')!;

    await user.upload(fileInput, fileA);
    await user.upload(fileInput, fileB);

    expect(screen.getByText("a.txt")).toBeInTheDocument();
    expect(screen.getByText("b.txt")).toBeInTheDocument();
  });

  it("keeps a file selected after the user writes a prompt first", async () => {
    const user = userEvent.setup();
    const onSend = vi.fn();
    const { container } = render(<Composer {...defaultProps()} onSend={onSend} />);
    const prompt =
      "Generate a detailed analysis of this, including graphs and a comprehensive diagnostic of all fields, with clear findings";
    const file = new File(["region,revenue\nEU,120"], "analysis.csv", {
      type: "text/csv",
    });

    await user.type(screen.getByRole("textbox"), prompt);
    await user.upload(
      container.querySelector<HTMLInputElement>('input[type="file"]')!,
      file,
    );

    expect(screen.getByText("analysis.csv")).toBeInTheDocument();

    const sendBtn = screen.getByRole("button", { name: "chat.composer.sendMessage" });
    await user.click(sendBtn);
    await vi.waitFor(() =>
      expect(onSend).toHaveBeenCalledWith(
        prompt,
        null,
        [expect.objectContaining({ id: "att-1", filename: "notes.txt" })],
      )
    );
  });

  it("hides the attach button when the active agent does not allow uploads", () => {
    render(
      <Composer
        {...defaultProps()}
        agents={[makeAgent({ slug: "hr", allow_uploads: false })]}
      />
    );

    expect(screen.queryByRole("button", { name: "chat.composer.attachFile" })).not.toBeInTheDocument();
  });

  it("in clarification mode, submitting calls onClarificationResponse instead of onSend", async () => {
    const user = userEvent.setup();
    const onSend = vi.fn();
    const onClarificationResponse = vi.fn();
    render(
      <Composer
        {...defaultProps()}
        onSend={onSend}
        awaitingClarification
        onClarificationResponse={onClarificationResponse}
      />
    );

    await user.type(screen.getByRole("textbox"), "yes, that one");
    await user.click(screen.getByRole("button", { name: "chat.composer.sendClarification" }));

    expect(onClarificationResponse).toHaveBeenCalledWith("yes, that one");
    expect(onSend).not.toHaveBeenCalled();
  });

  it("rejects an oversized file client-side as a failed chip that blocks send", async () => {
    const user = userEvent.setup();
    const onSend = vi.fn();
    const uploadFile = vi.fn();
    const props = { ...defaultProps(), onSend, uploadFile, uploadLimits: { enabled: true, max_file_size_mb: 1, max_files_per_message: 5 } };
    const { container } = render(<Composer {...props} />);

    const big = new File([new Uint8Array(1.5 * 1024 * 1024)], "big.pdf", { type: "application/pdf" });
    await user.upload(container.querySelector<HTMLInputElement>('input[type="file"]')!, big);

    expect(screen.getByText("big.pdf")).toBeInTheDocument();
    expect(screen.getByText("chat.composer.fixFailedAttachments")).toBeInTheDocument();

    await user.type(screen.getByRole("textbox"), "take it anyway");
    expect(screen.getByRole("button", { name: "chat.composer.sendMessage" })).toBeDisabled();
    expect(uploadFile).not.toHaveBeenCalled();
    expect(onSend).not.toHaveBeenCalled();
  });

  it("fails an upload at attach time, blocks send, and retries on demand", async () => {
    const user = userEvent.setup();
    const onSend = vi.fn();
    const uploadFile = vi.fn()
      .mockRejectedValueOnce(new Error("network down"))
      .mockResolvedValueOnce(makeAttachment({ id: "att-retry" }));
    const props = { ...defaultProps(), onSend, uploadFile };
    const { container } = render(<Composer {...props} />);

    const file = new File(["hello"], "notes.txt", { type: "text/plain" });
    await user.upload(container.querySelector<HTMLInputElement>('input[type="file"]')!, file);

    // The upload starts immediately at attach and fails there — the chip
    // goes red without waiting for a send attempt.
    expect(await screen.findByText("chat.composer.fixFailedAttachments")).toBeInTheDocument();
    expect(screen.getByText("notes.txt")).toBeInTheDocument();

    await user.type(screen.getByRole("textbox"), "with file");
    expect(screen.getByRole("button", { name: "chat.composer.sendMessage" })).toBeDisabled();
    expect(onSend).not.toHaveBeenCalled();

    await user.click(screen.getByRole("button", { name: "chat.composer.retryUpload" }));
    await vi.waitFor(() =>
      expect(screen.getByRole("button", { name: "chat.composer.sendMessage" })).toBeEnabled()
    );
    await user.click(screen.getByRole("button", { name: "chat.composer.sendMessage" }));

    await vi.waitFor(() =>
      expect(onSend).toHaveBeenCalledWith(
        "with file",
        null,
        [expect.objectContaining({ id: "att-retry" })],
      )
    );
  });

  it("uploads at attach time and waits out extraction before sending", async () => {
    const user = userEvent.setup();
    const onSend = vi.fn();
    const uploadFile = vi.fn().mockResolvedValue(makeAttachment({ extraction_status: "extracting" }));
    const pollAttachment = vi.fn()
      .mockResolvedValueOnce(makeAttachment({ extraction_status: "extracting" }))
      .mockResolvedValueOnce(makeAttachment({ extraction_status: "ready" }));
    const props = { ...defaultProps(), onSend, uploadFile, pollAttachment };
    const { container } = render(<Composer {...props} />);

    const file = new File(["hello"], "notes.txt", { type: "text/plain" });
    await user.upload(container.querySelector<HTMLInputElement>('input[type="file"]')!, file);

    // Upload kicked off at attach, not on send.
    await vi.waitFor(() => expect(uploadFile).toHaveBeenCalled());

    await user.type(screen.getByRole("textbox"), "with file");
    await user.click(screen.getByRole("button", { name: "chat.composer.sendMessage" }));

    await vi.waitFor(() => expect(onSend).toHaveBeenCalledWith(
      "with file",
      null,
      [expect.objectContaining({ id: "att-1", extractionStatus: "ready" })],
    ), { timeout: 6000 });
    expect(pollAttachment).toHaveBeenCalled();
  });

  it("clears staged files when the conversation changes", async () => {
    const user = userEvent.setup();
    const props = { ...defaultProps(), conversationEpoch: 0 };
    const { container, rerender } = render(<Composer {...props} />);

    await user.upload(
      container.querySelector<HTMLInputElement>('input[type="file"]')!,
      new File(["hello"], "notes.txt", { type: "text/plain" }),
    );
    expect(screen.getByText("notes.txt")).toBeInTheDocument();

    rerender(<Composer {...props} conversationEpoch={1} />);
    expect(screen.queryByText("notes.txt")).not.toBeInTheDocument();
  });

  it("enforces the per-message file count client-side", async () => {
    const user = userEvent.setup();
    const props = { ...defaultProps(), uploadLimits: { enabled: true, max_file_size_mb: 25, max_files_per_message: 2 } };
    const { container } = render(<Composer {...props} />);
    const input = container.querySelector<HTMLInputElement>('input[type="file"]')!;

    await user.upload(input, [new File(["a"], "a.txt"), new File(["b"], "b.txt"), new File(["c"], "c.txt")]);

    expect(screen.getByText("a.txt")).toBeInTheDocument();
    expect(screen.getByText("b.txt")).toBeInTheDocument();
    expect(screen.getByText("c.txt")).toBeInTheDocument();
    expect(screen.getByText("chat.composer.fixFailedAttachments")).toBeInTheDocument();
  });

  it("hides the attach button for deep research agents", () => {
    render(
      <Composer
        {...defaultProps()}
        agents={[makeAgent({ slug: "researcher", agent_type: "deep_research" })]}
        selectedAgent="researcher"
      />
    );

    expect(screen.queryByRole("button", { name: "chat.composer.attachFile" })).not.toBeInTheDocument();
  });

  it("disables the textarea and send button while a pending question is unanswered", async () => {
    const user = userEvent.setup();
    const onSend = vi.fn();
    render(<Composer {...defaultProps()} onSend={onSend} awaitingPendingQuestion />);

    expect(screen.getByRole("textbox")).toBeDisabled();
    expect(screen.getByRole("textbox")).toHaveAttribute("placeholder", "chat.askUserCard.composerDisabledHint");

    await user.keyboard("{Enter}");
    expect(onSend).not.toHaveBeenCalled();
  });
});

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

function defaultProps() {
  return {
    agents: [makeAgent({ slug: "hr", name: "HR" }), makeAgent({ slug: "finance", name: "Finance" })],
    selectedAgent: "hr",
    disabled: false,
    streaming: false,
    focusKey: 0,
    onSend: vi.fn(),
    onStop: vi.fn(),
  };
}

describe("Composer", () => {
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

    expect(onSend).toHaveBeenCalledWith("here are both files", null, [fileA, fileB]);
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

    await user.click(screen.getByRole("button", { name: "chat.composer.sendMessage" }));
    expect(onSend).toHaveBeenCalledWith(prompt, null, [file]);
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

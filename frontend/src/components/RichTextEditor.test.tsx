import { describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import RichTextEditor from "./RichTextEditor";

describe("RichTextEditor", () => {
  it("is findable by its label text", () => {
    render(<RichTextEditor id="body" ariaLabel="Message" value="" onChange={vi.fn()} />);

    expect(screen.getByLabelText("Message")).toBeInTheDocument();
  });

  it("typing emits HTML as the onChange value", async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();
    render(<RichTextEditor id="body" ariaLabel="Message" value="" onChange={onChange} />);

    await user.click(screen.getByRole("textbox"));
    await user.type(screen.getByRole("textbox"), "hello");

    await waitFor(() => expect(onChange).toHaveBeenLastCalledWith("<p>hello</p>"));
  });

  it("clicking Bold after selecting all wraps the text in <strong>", async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();
    render(<RichTextEditor id="body" ariaLabel="Message" value="" onChange={onChange} />);

    await user.click(screen.getByRole("textbox"));
    await user.type(screen.getByRole("textbox"), "hello");
    await user.keyboard("{Control>}a{/Control}");
    await user.click(screen.getByRole("button", { name: "Bold" }));

    await waitFor(() => expect(onChange).toHaveBeenLastCalledWith("<p><strong>hello</strong></p>"));
  });

  it("clicking Align center after selecting all centers the paragraph", async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();
    render(<RichTextEditor id="body" ariaLabel="Message" value="" onChange={onChange} />);

    await user.click(screen.getByRole("textbox"));
    await user.type(screen.getByRole("textbox"), "hello");
    await user.keyboard("{Control>}a{/Control}");
    await user.click(screen.getByRole("button", { name: "Align center" }));

    await waitFor(() =>
      expect(onChange).toHaveBeenLastCalledWith('<p style="text-align: center;">hello</p>')
    );
  });

  it("clicking the surrounding surface (not just the text itself) focuses the editor for typing", async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();
    render(<RichTextEditor id="body" ariaLabel="Message" value="<p>hi</p>" onChange={onChange} />);

    await user.click(screen.getByTestId("rich-text-editor-surface"));
    await waitFor(() => expect(screen.getByRole("textbox")).toHaveClass("ProseMirror-focused"));
    await user.keyboard("!");

    await waitFor(() => expect(onChange).toHaveBeenLastCalledWith("<p>hi!</p>"));
  });

  it("initializes the editor from the value prop's HTML", () => {
    render(<RichTextEditor id="body" ariaLabel="Message" value="<p><strong>bold text</strong></p>" onChange={vi.fn()} />);

    const strong = screen.getByText("bold text");
    expect(strong.tagName).toBe("STRONG");
  });

  it("resetting value to empty externally clears the editor", async () => {
    const onChange = vi.fn();
    const { rerender } = render(<RichTextEditor id="body" ariaLabel="Message" value="<p>some text</p>" onChange={onChange} />);
    expect(screen.getByText("some text")).toBeInTheDocument();

    rerender(<RichTextEditor id="body" ariaLabel="Message" value="" onChange={onChange} />);

    await waitFor(() => expect(screen.queryByText("some text")).not.toBeInTheDocument());
  });
});

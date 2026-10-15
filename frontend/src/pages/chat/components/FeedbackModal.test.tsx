import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import FeedbackModal from "./FeedbackModal";
import { api } from "@/lib/api";

vi.mock("@/lib/api", () => ({
  api: {
    submitMessageFeedback: vi.fn(),
    uploadFeedbackScreenshot: vi.fn(),
  },
}));

describe("FeedbackModal", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("defaults the thumbs toggle to the initialThumbsUp prop", () => {
    render(
      <FeedbackModal
        conversationId="conv-1"
        messageId="msg-1"
        initialThumbsUp={false}
        onClose={vi.fn()}
        onSubmitted={vi.fn()}
      />
    );

    expect(screen.getByText("chat.feedbackModal.notHelpful").closest("button")).toHaveClass(
      "border-danger"
    );
  });

  it("submitting sends the current thumbs state and comment, then closes", async () => {
    const user = userEvent.setup();
    const onClose = vi.fn();
    const onSubmitted = vi.fn();
    vi.mocked(api.submitMessageFeedback).mockResolvedValue({} as never);
    render(
      <FeedbackModal
        conversationId="conv-1"
        messageId="msg-1"
        initialThumbsUp={true}
        onClose={onClose}
        onSubmitted={onSubmitted}
      />
    );

    await user.type(
      screen.getByPlaceholderText("chat.feedbackModal.commentPlaceholder"),
      "Great answer"
    );
    await user.click(screen.getByText("chat.feedbackModal.submitFeedback"));

    expect(api.submitMessageFeedback).toHaveBeenCalledWith("conv-1", "msg-1", {
      thumbs_up: true,
      comment: "Great answer",
      screenshot_attachment_id: null,
    });
    expect(onSubmitted).toHaveBeenCalled();
    expect(onClose).toHaveBeenCalled();
  });

  it("switching to thumbs down and submitting sends thumbs_up: false", async () => {
    const user = userEvent.setup();
    vi.mocked(api.submitMessageFeedback).mockResolvedValue({} as never);
    render(
      <FeedbackModal
        conversationId="conv-1"
        messageId="msg-1"
        initialThumbsUp={true}
        onClose={vi.fn()}
        onSubmitted={vi.fn()}
      />
    );

    await user.click(screen.getByText("chat.feedbackModal.notHelpful"));
    await user.click(screen.getByText("chat.feedbackModal.submitFeedback"));

    expect(api.submitMessageFeedback).toHaveBeenCalledWith(
      "conv-1",
      "msg-1",
      expect.objectContaining({ thumbs_up: false })
    );
  });

  it("shows an error message when submission fails", async () => {
    const user = userEvent.setup();
    vi.mocked(api.submitMessageFeedback).mockRejectedValue(new Error("server exploded"));
    render(
      <FeedbackModal
        conversationId="conv-1"
        messageId="msg-1"
        initialThumbsUp={true}
        onClose={vi.fn()}
        onSubmitted={vi.fn()}
      />
    );

    await user.click(screen.getByText("chat.feedbackModal.submitFeedback"));

    expect(await screen.findByText("server exploded")).toBeInTheDocument();
  });

  it("uploading a screenshot calls the API and previews the image", async () => {
    const user = userEvent.setup();
    vi.mocked(api.uploadFeedbackScreenshot).mockResolvedValue({
      id: "att-1",
      filename: "shot.png",
      mime_type: "image/png",
      file_size: 100,
      extracted_text: null,
      created_at: "2026-01-01T00:00:00Z",
    });
    render(
      <FeedbackModal
        conversationId="conv-1"
        messageId="msg-1"
        initialThumbsUp={true}
        onClose={vi.fn()}
        onSubmitted={vi.fn()}
      />
    );

    const file = new File(["fake-image"], "shot.png", { type: "image/png" });
    const input = screen.getByLabelText("chat.feedbackModal.clickToUploadScreenshot") as HTMLInputElement;
    await user.upload(input, file);

    expect(await screen.findByAltText("chat.feedbackModal.screenshotPreviewAlt")).toBeInTheDocument();
    expect(api.uploadFeedbackScreenshot).toHaveBeenCalledWith(file);
  });

  it("rejects a non-image file without uploading", async () => {
    render(
      <FeedbackModal
        conversationId="conv-1"
        messageId="msg-1"
        initialThumbsUp={true}
        onClose={vi.fn()}
        onSubmitted={vi.fn()}
      />
    );

    const file = new File(["not an image"], "notes.txt", { type: "text/plain" });
    const input = screen.getByLabelText("chat.feedbackModal.clickToUploadScreenshot");
    fireEvent.change(input, { target: { files: [file] } });

    expect(screen.getByText("chat.feedbackModal.onlyImagesAllowed")).toBeInTheDocument();
    expect(api.uploadFeedbackScreenshot).not.toHaveBeenCalled();
  });
});

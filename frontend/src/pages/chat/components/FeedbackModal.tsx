import { useState } from "react";
import { useTranslation } from "react-i18next";
import { ThumbsUp, ThumbsDown, X, ImageIcon } from "lucide-react";
import { api } from "@/lib/api";
import Modal from "@/components/ui/Modal";
import Button from "@/components/ui/Button";
import Textarea from "@/components/ui/Textarea";

interface FeedbackModalProps {
  conversationId: string;
  messageId: string;
  initialThumbsUp: boolean;
  onClose: () => void;
  onSubmitted: () => void;
}

export default function FeedbackModal({
  conversationId,
  messageId,
  initialThumbsUp,
  onClose,
  onSubmitted,
}: FeedbackModalProps) {
  const { t } = useTranslation();
  const [thumbsUp, setThumbsUp] = useState(initialThumbsUp);
  const [comment, setComment] = useState("");
  const [screenshotPreview, setScreenshotPreview] = useState<string | null>(null);
  const [screenshotAttachmentId, setScreenshotAttachmentId] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [uploadingScreenshot, setUploadingScreenshot] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleScreenshotChange = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    if (!file.type.startsWith("image/")) {
      setError(t("chat.feedbackModal.onlyImagesAllowed"));
      return;
    }
    if (file.size > 10 * 1024 * 1024) {
      setError(t("chat.feedbackModal.imageTooLarge"));
      return;
    }
    setError(null);

    // Preview
    const reader = new FileReader();
    reader.onloadend = () => setScreenshotPreview(reader.result as string);
    reader.readAsDataURL(file);

    // Upload immediately
    setUploadingScreenshot(true);
    try {
      const attachment = await api.uploadFeedbackScreenshot(file);
      setScreenshotAttachmentId(attachment.id);
    } catch (err) {
      setError(t("chat.feedbackModal.uploadFailed"));
      setScreenshotPreview(null);
    } finally {
      setUploadingScreenshot(false);
    }
  };

  const handleSubmit = async () => {
    setSubmitting(true);
    setError(null);
    try {
      await api.submitMessageFeedback(conversationId, messageId, {
        thumbs_up: thumbsUp,
        comment: comment.trim() || null,
        screenshot_attachment_id: screenshotAttachmentId,
      });
      onSubmitted();
      onClose();
    } catch (err) {
      const msg = err instanceof Error ? err.message : t("chat.feedbackModal.submitFailed");
      setError(msg);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <Modal open onClose={onClose} title={t("chat.feedbackModal.title")} className="w-full max-w-md">
      <div className="p-5">
        {/* Thumbs toggle */}
        <div className="mb-4 flex gap-3">
          <button
            onClick={() => setThumbsUp(true)}
            aria-pressed={thumbsUp}
            className={`flex flex-1 items-center justify-center gap-2 border-2 px-4 py-3 transition ${
              thumbsUp
                ? "border-success bg-success-soft text-success"
                : "border-line bg-card text-secondary hover:border-secondary/40"
            }`}
          >
            <ThumbsUp className="h-5 w-5" />
            <span className="text-sm font-medium">{t("chat.feedbackModal.helpful")}</span>
          </button>
          <button
            onClick={() => setThumbsUp(false)}
            aria-pressed={!thumbsUp}
            className={`flex flex-1 items-center justify-center gap-2 border-2 px-4 py-3 transition ${
              !thumbsUp
                ? "border-danger bg-danger-soft text-danger"
                : "border-line bg-card text-secondary hover:border-secondary/40"
            }`}
          >
            <ThumbsDown className="h-5 w-5" />
            <span className="text-sm font-medium">{t("chat.feedbackModal.notHelpful")}</span>
          </button>
        </div>

        {/* Comment */}
        <div className="mb-4">
          <label className="eyebrow mb-1.5 block">{t("chat.feedbackModal.commentLabel")}</label>
          <Textarea
            aria-label={t("chat.feedbackModal.commentLabel")}
            value={comment}
            onChange={(e) => setComment(e.target.value)}
            placeholder={t("chat.feedbackModal.commentPlaceholder")}
            rows={3}
          />
        </div>

        {/* Screenshot */}
        <div className="mb-4">
          <label className="eyebrow mb-1.5 block">{t("chat.feedbackModal.screenshotLabel")}</label>
          {screenshotPreview ? (
            <div className="relative border border-line bg-soft p-2">
              <img
                src={screenshotPreview}
                alt={t("chat.feedbackModal.screenshotPreviewAlt")}
                className="max-h-40 w-full object-contain"
              />
              <button aria-label={t("common:actions.close")}
                onClick={() => {
                  setScreenshotPreview(null);
                  setScreenshotAttachmentId(null);
                }}
                className="absolute right-3 top-3 bg-canvas p-1 text-secondary hover:text-primary"
              >
                <X className="h-4 w-4" />
              </button>
              {uploadingScreenshot && (
                <div className="absolute inset-0 flex items-center justify-center bg-black/40">
                  <span role="status" className="text-sm text-white">{t("chat.feedbackModal.uploading")}</span>
                </div>
              )}
            </div>
          ) : (
            <label className="flex cursor-pointer items-center justify-center gap-2 border border-dashed border-line bg-soft px-4 py-6 transition hover:border-brand/40">
              <ImageIcon className="h-5 w-5 text-tertiary" />
              <span className="text-sm text-secondary">{t("chat.feedbackModal.clickToUploadScreenshot")}</span>
              <input
                type="file"
                aria-label={t("chat.feedbackModal.clickToUploadScreenshot")}
                accept="image/*"
                onChange={handleScreenshotChange}
                className="hidden"
              />
            </label>
          )}
        </div>

        {error && (
          <div role="alert" className="mb-3 border border-danger/30 bg-danger-soft px-3 py-2 text-sm text-danger">
            {error}
          </div>
        )}

        {/* Submit */}
        <div className="flex gap-2">
          <Button variant="secondary" onClick={onClose} className="flex-1 justify-center">
            {t("chat.feedbackModal.cancel")}
          </Button>
          <Button
            variant="primary"
            onClick={handleSubmit}
            disabled={submitting || uploadingScreenshot}
            className="flex-1 justify-center"
          >
            {submitting ? t("chat.feedbackModal.submitting") : t("chat.feedbackModal.submitFeedback")}
          </Button>
        </div>
      </div>
    </Modal>
  );
}

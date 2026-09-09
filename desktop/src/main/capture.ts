import { desktopCapturer, nativeImage, clipboard } from "electron";

/**
 * Captures the primary screen and returns a PNG data URL.
 *
 * Uses desktopCapturer (main-process only) to grab the display, then
 * converts the thumbnail to a PNG data URL. Also copies the image to the
 * clipboard so the user can paste it into the chat composer as a fallback
 * if the direct-injection path isn't wired yet.
 */
export async function captureScreen(): Promise<string | null> {
  const sources = await desktopCapturer.getSources({
    types: ["screen"],
    thumbnailSize: { width: 1920, height: 1080 },
  });

  if (sources.length === 0) return null;

  const source = sources[0];
  const image = source.thumbnail;
  if (image.isEmpty()) return null;

  // Copy to clipboard as a fallback paste path.
  clipboard.writeImage(image);

  return image.toDataURL();
}

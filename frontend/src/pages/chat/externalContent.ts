import { defaultUrlTransform, type UrlTransform } from "react-markdown";

export class ContentOpenError extends Error {
  constructor(public readonly code: "popup-blocked" | "invalid-url") {
    super(code);
  }
}

/** Document destinations are navigations, never executable or data URLs. */
export function safeDocumentUrl(value: string | null | undefined): string | undefined {
  if (!value?.trim()) return undefined;
  try {
    const url = new URL(value, window.location.origin);
    if (!["https:", "http:"].includes(url.protocol) || url.username || url.password) return undefined;
    return url.href;
  } catch {
    return undefined;
  }
}

/** Must run synchronously inside the user's click, before any await. */
export function openContentWindow(title: string): Window {
  const target = window.open("", "_blank");
  if (!target) throw new ContentOpenError("popup-blocked");
  try {
    target.opener = null;
    const referrer = target.document.createElement("meta");
    referrer.name = "referrer";
    referrer.content = "no-referrer";
    target.document.head.appendChild(referrer);
    target.document.title = title;
    target.document.body.textContent = title;
    return target;
  } catch (error) {
    target.close();
    throw error;
  }
}

/** Only saved charts can be image resources; links keep Markdown's URL checks. */
export const chatUrlTransform: UrlTransform = (url, key, node) => {
  if (key === "src" && node.tagName === "img") return url.startsWith("chart:") ? url : "";
  return defaultUrlTransform(url);
};

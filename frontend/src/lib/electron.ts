/**
 * Detects whether the frontend is running inside the Electron desktop shell.
 * The desktop preload exposes `window.electronAPI` via contextBridge; the web
 * build never has it. Use this to branch desktop-only behavior (e.g. opening
 * admin links in the system browser instead of in-app navigation).
 */
export function isElectron(): boolean {
  return typeof window !== "undefined" && !!window.electronAPI?.isElectron;
}

/**
 * Opens a URL in the system browser when running inside Electron, falls back
 * to a normal window.open in the web build. Used for admin/platform routes
 * that the desktop shell deliberately doesn't render in-app.
 */
export async function openExternal(url: string): Promise<void> {
  if (isElectron()) {
    await window.electronAPI!.openExternal(url);
  } else {
    window.open(url, "_blank", "noopener,noreferrer");
  }
}

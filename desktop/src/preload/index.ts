import { contextBridge, ipcRenderer } from "electron";

/**
 * Main window preload: exposes a minimal, typed API to the frontend so it
 * can detect it's running inside Electron (not a browser) and delegate
 * admin-link clicks and navigation to the system browser.
 *
 * Context isolation is on — the renderer has no direct access to Node or
 * Electron APIs, only what this bridge explicitly exposes.
 */
contextBridge.exposeInMainWorld("electronAPI", {
  isElectron: true,
  openExternal: (url: string) => ipcRenderer.invoke("open-external", url),
  focusMain: (path?: string) => ipcRenderer.invoke("focus-main", path),
  onNavigate: (callback: (path: string) => void) => {
    ipcRenderer.on("navigate", (_event, path: string) => callback(path));
  },
  onScreenshotCaptured: (callback: (dataUrl: string) => void) => {
    ipcRenderer.on("screenshot-captured", (_event, dataUrl: string) => callback(dataUrl));
  },
});

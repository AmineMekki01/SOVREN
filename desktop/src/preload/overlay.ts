import { contextBridge, ipcRenderer } from "electron";

/**
 * Overlay window preload: exposes a single `sendAction` call so the radial
 * menu can tell the main process which slice was clicked. The main process
 * handles the action (new chat, screenshot, focus, quit) and hides the
 * overlay.
 */
contextBridge.exposeInMainWorld("overlayAPI", {
  sendAction: (action: string) => ipcRenderer.send("overlay-action", action),
});

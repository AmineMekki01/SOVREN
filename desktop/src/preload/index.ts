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
  localCoding: {
    info: (args?: {token?: string}) => ipcRenderer.invoke("local-coding-info", args),
    connect: (args: {token: string; project_id: string; agent_slug: string; worktree_from?:string}) => ipcRenderer.invoke("local-coding-connect", args),
    process: (args: {token: string; operation_id: string}) => ipcRenderer.invoke("local-coding-process", args),
    cancel: () => ipcRenderer.invoke("local-coding-cancel"),
    runtime: (args: {token:string;workspace_id:string;conversation_id:string;action:string;origins?:string[];share_images?:boolean;job_id?:string;artifact_id?:string}) => ipcRenderer.invoke('local-coding-runtime', args),
    decideCommand: (args: {token: string; request_id: string; decision: "once" | "always" | "deny"}) => ipcRenderer.invoke("local-coding-command-decision", args),
    clearCommandRules: (args: {token: string; workspace_id: string}) => ipcRenderer.invoke("local-coding-clear-command-rules", args),
    onApprovalsChanged: (callback: () => void) => {
      const listener = () => callback();
      ipcRenderer.on("local-coding-approvals-changed", listener);
      return () => { ipcRenderer.removeListener("local-coding-approvals-changed", listener); };
    },
  },
  openExternal: (url: string) => ipcRenderer.invoke("open-external", url),
  focusMain: (path?: string) => ipcRenderer.invoke("focus-main", path),
  onNavigate: (callback: (path: string) => void) => {
    ipcRenderer.on("navigate", (_event, path: string) => callback(path));
  },
  onScreenshotCaptured: (callback: (dataUrl: string) => void) => {
    ipcRenderer.on("screenshot-captured", (_event, dataUrl: string) => callback(dataUrl));
  },
});

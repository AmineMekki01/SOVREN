// Type declarations for the Electron context bridge exposed by the preload
// scripts. The frontend imports these via the global `window` object.
export {};

declare global {
  interface Window {
    electronAPI?: {
      isElectron: true;
      localCoding: {
        info: (args?: {token?: string}) => Promise<{device_id: string; command_approval_ui?: boolean; worktree_support?:boolean; handoff_support?:boolean; approvals?: import("../main/command-approvals").CommandApproval[]}>;
        connect: (args: {token: string; project_id: string; agent_slug: string; worktree_from?:string}) => Promise<unknown>;
        process: (args: {token: string; operation_id: string}) => Promise<{completed?: boolean; busy?: boolean}>;
        cancel: () => Promise<void>;
        decideCommand?: (args: {token: string; request_id: string; decision: "once" | "always" | "deny"}) => Promise<{accepted: boolean}>;
        clearCommandRules?: (args: {token: string; workspace_id: string}) => Promise<{cleared: boolean}>;
        onApprovalsChanged?: (callback: () => void) => (() => void);
      };
      openExternal: (url: string) => Promise<void>;
      focusMain: (path?: string) => Promise<void>;
      onNavigate: (callback: (path: string) => void) => void;
      onScreenshotCaptured: (callback: (dataUrl: string) => void) => void;
    };
    overlayAPI?: {
      sendAction: (action: string) => void;
    };
  }
}

/// <reference types="vite/client" />

// Electron desktop shell context bridge. Present only when the frontend is
// loaded inside the desktop app; absent in the web build.
interface Window {
  electronAPI?: {
    isElectron: true;
    localCoding?: {
      info: (args?: {token?: string}) => Promise<{device_id: string; command_approval_ui?: boolean; worktree_support?:boolean; handoff_support?:boolean; approvals?: import("./pages/chat/coding/desktopBridge").CommandApproval[]}>;
      connect: (args: {token: string; project_id: string; agent_slug: string; worktree_from?:string}) => Promise<import("./pages/chat/coding/api").CodingRepository | null>;
      process: (args: {token: string; operation_id: string}) => Promise<{completed?: boolean; busy?: boolean; cancelled?: boolean}>;
      cancel: () => Promise<void>;
      runtime?: (args: {token:string;workspace_id:string;conversation_id:string;action:string;origins?:string[];share_images?:boolean;job_id?:string;artifact_id?:string}) => Promise<import('./pages/chat/coding/CodingRuntimePanel').RuntimeInfo>;
      decideCommand?: (args: {token: string; request_id: string; decision: "once" | "always" | "deny"}) => Promise<{accepted: boolean}>;
      clearCommandRules?: (args: {token: string; workspace_id: string}) => Promise<{cleared: boolean}>;
      onApprovalsChanged?: (callback: () => void) => (() => void);
    };
    openExternal: (url: string) => Promise<void>;
    focusMain: (path?: string) => Promise<void>;
    onNavigate: (callback: (path: string) => void) => void;
    onScreenshotCaptured: (callback: (dataUrl: string) => void) => void;
  };
}

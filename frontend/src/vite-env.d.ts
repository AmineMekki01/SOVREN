/// <reference types="vite/client" />

// Electron desktop shell context bridge. Present only when the frontend is
// loaded inside the desktop app; absent in the web build.
interface Window {
  electronAPI?: {
    isElectron: true;
    openExternal: (url: string) => Promise<void>;
    focusMain: (path?: string) => Promise<void>;
    onNavigate: (callback: (path: string) => void) => void;
    onScreenshotCaptured: (callback: (dataUrl: string) => void) => void;
  };
}

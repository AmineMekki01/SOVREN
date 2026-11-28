// Type declarations for the Electron context bridge exposed by the preload
// scripts. The frontend imports these via the global `window` object.
export {};

declare global {
  interface Window {
    electronAPI?: {
      isElectron: true;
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

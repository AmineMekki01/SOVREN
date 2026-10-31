import { app, BrowserWindow, shell, ipcMain, nativeImage, Menu } from "electron";
import { join } from "node:path";
import { createTray } from "./tray.js";
import { OverlayManager } from "./overlay.js";
import { captureScreen } from "./capture.js";
import { registerShortcuts, unregisterShortcuts } from "./shortcuts.js";
import { registerLocalCoding } from "./local-coding.js";

// The frontend dev server URL. In dev, the Electron app loads the frontend
// from the Vite dev server (running in Docker, mapped to localhost:5173).
// In prod, it loads the built frontend bundle.
const FRONTEND_DEV_URL = process.env.VITE_DEV_SERVER_URL || "http://localhost:5173";
const isDev = !app.isPackaged;

let mainWindow: BrowserWindow | null = null;
let overlay: OverlayManager | null = null;
let pendingDeepLink: string | null = null;
const deepLinkConversation = /^[a-f\d]{8}-[a-f\d]{4}-[a-f\d]{4}-[a-f\d]{4}-[a-f\d]{12}$/i;

function conversationPath(url: string): string | null {
  try {
    const parsed = new URL(url);
    if (parsed.protocol !== "sovren:" || parsed.hostname !== "conversation") return null;
    const id = parsed.pathname.split("/").filter(Boolean)[0];
    return id && deepLinkConversation.test(id) ? `/${id}` : null;
  } catch { return null; }
}

function openDeepLink(url: string) {
  const path = conversationPath(url);
  if (!path) return;
  if (mainWindow && !mainWindow.webContents.isLoading()) {
    mainWindow.show();
    mainWindow.focus();
    mainWindow.webContents.send("navigate", path);
  } else {
    pendingDeepLink = path;
  }
}

app.setAsDefaultProtocolClient?.("sovren");
app.on("open-url", (event, url) => { event.preventDefault(); openDeepLink(url); });

function createMainWindow(): BrowserWindow {
  const win = new BrowserWindow({
    width: 1200,
    height: 800,
    minWidth: 900,
    minHeight: 600,
    titleBarStyle: "hiddenInset",
    trafficLightPosition: { x: 12, y: 14 },
    backgroundColor: "#0a0a0b",
    webPreferences: {
      preload: join(__dirname, "../preload/index.js"),
      contextIsolation: true,
      nodeIntegration: false,
      spellcheck: false,
    },
  });

  // Admin/platform routes open in the system browser, not in-app — the
  // desktop client is chat-only by design.
  win.webContents.on("will-navigate", (event, url) => {
    const parsed = new URL(url);
    if (parsed.pathname.startsWith("/admin") || parsed.pathname.startsWith("/platform")) {
      event.preventDefault();
      shell.openExternal(url);
    }
  });

  // Also catch client-side navigations (React Router pushState) to admin
  // routes — will-navigate only fires for full page loads.
  win.webContents.on("did-navigate-in-page", (event, url) => {
    const parsed = new URL(url);
    if (parsed.pathname.startsWith("/admin") || parsed.pathname.startsWith("/platform")) {
      shell.openExternal(url);
      win.webContents.goBack();
    }
  });

  if (isDev) {
    win.loadURL(FRONTEND_DEV_URL);
    win.webContents.openDevTools({ mode: "detach" });
  } else {
    win.loadFile(join(__dirname, "../../frontend/dist/index.html"));
  }

  // Diagnostics: log every load stage so a black screen is diagnosable.
  win.webContents.on("did-start-loading", () => console.log("[main] loading:", FRONTEND_DEV_URL));
  win.webContents.on("did-fail-load", (_e, code, desc, url) =>
    console.error("[main] load failed:", code, desc, url),
  );
  win.webContents.on("render-process-gone", (_e, details) =>
    console.error("[main] renderer gone:", details),
  );
  win.webContents.on("did-finish-load", () => {
    if (pendingDeepLink) {
      win.webContents.send("navigate", pendingDeepLink);
      pendingDeepLink = null;
    }
  });

  return win;
}

app.whenReady().then(() => {
  registerLocalCoding(() => mainWindow, FRONTEND_DEV_URL);
  mainWindow = createMainWindow();
  overlay = new OverlayManager();

  createTray(mainWindow, overlay);
  registerShortcuts(() => overlay?.toggle());

  // IPC: open a URL in the system browser (used by the frontend for admin links)
  ipcMain.handle("open-external", (_event, url: string) => {
    shell.openExternal(url);
  });

  // IPC: focus the main window and optionally navigate
  ipcMain.handle("focus-main", (_event, path?: string) => {
    if (mainWindow) {
      if (mainWindow.isMinimized()) mainWindow.restore();
      mainWindow.show();
      mainWindow.focus();
      if (path) {
        mainWindow.webContents.send("navigate", path);
      }
    }
  });

  // IPC: capture the screen, return PNG data URL
  ipcMain.handle("capture-screen", async () => {
    return captureScreen();
  });

  // IPC: overlay action selected
  ipcMain.on("overlay-action", (_event, action: string) => {
    overlay?.hide();
    switch (action) {
      case "new-chat":
        mainWindow?.show();
        mainWindow?.focus();
        mainWindow?.webContents.send("navigate", "/");
        break;
      case "screenshot":
        captureScreen().then((dataUrl) => {
          if (dataUrl && mainWindow) {
            mainWindow.show();
            mainWindow.focus();
            mainWindow.webContents.send("screenshot-captured", dataUrl);
          }
        });
        break;
      case "focus":
        mainWindow?.show();
        mainWindow?.focus();
        break;
      case "quit":
        app.quit();
        break;
    }
  });

  app.on("activate", () => {
    if (BrowserWindow.getAllWindows().length === 0) {
      mainWindow = createMainWindow();
    } else {
      mainWindow?.show();
    }
  });
});

app.on("window-all-closed", () => {
  // On macOS the app stays alive in the menu bar; elsewhere quit.
  if (process.platform !== "darwin") {
    app.quit();
  }
});

app.on("before-quit", () => {
  unregisterShortcuts();
  overlay?.destroy();
});

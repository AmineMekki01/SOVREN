import { app, BrowserWindow, Menu, Tray, nativeImage, shell } from "electron";
import { join } from "node:path";
import type { OverlayManager } from "./overlay.js";

export function createTray(mainWindow: BrowserWindow, overlay: OverlayManager): Tray {
  // macOS template icon: a simple monochrome circle that adapts to light/dark.
  // Replace with a proper branded icon before shipping.
  const iconPath = join(__dirname, "../../resources/tray-icon.png");
  let icon = nativeImage.createFromPath(iconPath);
  if (icon.isEmpty()) {
    icon = nativeImage.createEmpty();
  }
  icon.setTemplateImage(true);

  const tray = new Tray(icon);
  tray.setToolTip("Sovren");

  const contextMenu = Menu.buildFromTemplate([
    {
      label: "Show Sovren",
      click: () => {
        mainWindow.show();
        mainWindow.focus();
      },
    },
    {
      label: "New Chat",
      accelerator: "CmdOrCtrl+N",
      click: () => {
        mainWindow.show();
        mainWindow.focus();
        mainWindow.webContents.send("navigate", "/");
      },
    },
    { type: "separator" },
    {
      label: "Quick Command",
      accelerator: "CmdOrCtrl+Shift+Space",
      click: () => overlay.toggle(),
    },
    { type: "separator" },
    {
      label: "Admin Console",
      click: () => {
        const url = process.env.VITE_DEV_SERVER_URL || "http://localhost:5173";
        shell.openExternal(`${url}/admin`);
      },
    },
    { type: "separator" },
    {
      label: "Quit",
      accelerator: "CmdOrCtrl+Q",
      click: () => app.quit(),
    },
  ]);

  tray.setContextMenu(contextMenu);

  // Click the tray icon to show the main window (macOS)
  tray.on("click", () => {
    mainWindow.show();
    mainWindow.focus();
  });

  return tray;
}

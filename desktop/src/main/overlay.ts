import { BrowserWindow, screen } from "electron";
import { join } from "node:path";

const OVERLAY_SIZE = 360;

/**
 * Manages the frameless, transparent, always-on-top overlay window — the
 * "wheel/disk" that appears at the cursor when the global hotkey fires.
 *
 * One window, created lazily, shown/hidden (not recreated) on each toggle
 * so the React state inside it survives across invocations.
 */
export class OverlayManager {
  private win: BrowserWindow | null = null;

  private ensureWindow(): BrowserWindow {
    if (this.win && !this.win.isDestroyed()) return this.win;

    const win = new BrowserWindow({
      width: OVERLAY_SIZE,
      height: OVERLAY_SIZE,
      frame: false,
      transparent: true,
      resizable: false,
      maximizable: false,
      fullscreenable: false,
      minimizable: false,
      alwaysOnTop: true,
      skipTaskbar: true,
      hasShadow: false,
      show: false,
      hiddenInMissionControl: true,
      webPreferences: {
        preload: join(__dirname, "../preload/overlay.js"),
        contextIsolation: true,
        nodeIntegration: false,
        spellcheck: false,
      },
    });

    // Dismiss on blur — clicking outside the wheel closes it.
    win.on("blur", () => win.hide());

    const rendererUrl = process.env.ELECTRON_RENDERER_URL;
    if (rendererUrl) {
      win.loadURL(`${rendererUrl}/overlay/`);
    } else {
      win.loadFile(join(__dirname, "../renderer/overlay/index.html"));
    }

    this.win = win;
    return win;
  }

  toggle(): void {
    const win = this.ensureWindow();
    if (win.isVisible()) {
      win.hide();
      return;
    }
    // Position centered on the cursor so the wheel appears where the user
    // is looking, not at a fixed screen corner.
    const cursor = screen.getCursorScreenPoint();
    const display = screen.getDisplayNearestPoint(cursor);
    const x = Math.round(cursor.x - OVERLAY_SIZE / 2);
    const y = Math.round(cursor.y - OVERLAY_SIZE / 2);

    // Clamp to the active display's bounds so the wheel never lands
    // half-off-screen on the edge of a monitor.
    const clampedX = Math.max(
      display.bounds.x,
      Math.min(x, display.bounds.x + display.bounds.width - OVERLAY_SIZE),
    );
    const clampedY = Math.max(
      display.bounds.y,
      Math.min(y, display.bounds.y + display.bounds.height - OVERLAY_SIZE),
    );

    win.setBounds({ x: clampedX, y: clampedY, width: OVERLAY_SIZE, height: OVERLAY_SIZE });
    win.show();
    win.focus();
  }

  hide(): void {
    if (this.win && !this.win.isDestroyed() && this.win.isVisible()) {
      this.win.hide();
    }
  }

  destroy(): void {
    this.win?.destroy();
    this.win = null;
  }
}

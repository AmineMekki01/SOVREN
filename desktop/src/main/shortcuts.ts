import { globalShortcut } from "electron";

const ACCELERATOR = "CommandOrControl+Shift+Space";

/**
 * Registers the global hotkey (Cmd+Shift+Space) that summons the overlay
 * wheel from anywhere on the system. Returns nothing — the callback is
 * invoked on each press until unregisterShortcuts() is called.
 */
export function registerShortcuts(onToggle: () => void): void {
  globalShortcut.register(ACCELERATOR, onToggle);
}

export function unregisterShortcuts(): void {
  if (globalShortcut.isRegistered(ACCELERATOR)) {
    globalShortcut.unregister(ACCELERATOR);
  }
}

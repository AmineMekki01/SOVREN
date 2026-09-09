import { resolve } from "node:path";
import { fileURLToPath } from "node:url";
import react from "@vitejs/plugin-react";
import { defineConfig, externalizeDepsPlugin } from "electron-vite";

const dirname = path.dirname(fileURLToPath(import.meta.url));
import path from "node:path";

export default defineConfig({
  main: {
    plugins: [externalizeDepsPlugin()],
    build: {
      rollupOptions: {
        input: { index: resolve(dirname, "src/main/index.ts") },
      },
    },
  },
  preload: {
    plugins: [externalizeDepsPlugin()],
    build: {
      rollupOptions: {
        input: {
          index: resolve(dirname, "src/preload/index.ts"),
          overlay: resolve(dirname, "src/preload/overlay.ts"),
        },
      },
    },
  },
  renderer: {
    root: "src/renderer",
    server: {
      // The Docker frontend dev server already occupies 5173. Move
      // electron-vite's renderer (which serves only the overlay) to 5174
      // so the two don't collide and the main window loads the real app.
      port: 5174,
    },
    build: {
      rollupOptions: {
        input: {
          overlay: resolve(dirname, "src/renderer/overlay/index.html"),
        },
      },
    },
    plugins: [react()],
  },
});

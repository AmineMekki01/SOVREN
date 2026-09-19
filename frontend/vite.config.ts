/// <reference types="vitest/config" />
import path from "node:path";
import { fileURLToPath } from "node:url";

import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

const dirname = path.dirname(fileURLToPath(import.meta.url));

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: {
    alias: {
      "@": path.resolve(dirname, "./src"),
    },
  },
  server: {
    host: true,
    port: 5173,
    watch: process.env.VITE_USE_POLLING === "true"
      ? { usePolling: true, interval: 300 }
      : undefined,
    proxy: {
      "/api": {
        target: process.env.VITE_PROXY_TARGET || "http://localhost:8000",
        changeOrigin: true,
        ws: true,
      },
    },
  },
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: ["./src/test/setup.ts"],
    // Spawning multiple workers concurrently (the default) reliably times
    // out in this Docker Desktop / macOS bind-mount setup -- every worker
    // hits the ~60s startup timeout simultaneously once the suite has more
    // than a couple of files, even though each file runs fine in isolation.
    // Running files sequentially in a single worker avoids the concurrent
    // I/O contention and is still fast (whole suite in well under 30s).
    fileParallelism: false,
  },
});

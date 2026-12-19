import path from "node:path";
import { fileURLToPath } from "node:url";

import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

const __dirname = path.dirname(fileURLToPath(import.meta.url));

function normalizeModuleId(id: string) {
  return id.replace(/\\/g, "/");
}

export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: {
      "@": path.resolve(__dirname, "src"),
    },
  },
  server: {
    port: 5173,
    host: "0.0.0.0",
    allowedHosts: ["localhost", "127.0.0.1", ".cpolar.top"],
    proxy: {
      "/api": {
        target: "http://127.0.0.1:8000",
        changeOrigin: true,
      },
    },
  },
  test: {
    environment: "jsdom",
    setupFiles: "./src/test/setup.ts",
    css: true,
  },
  build: {
    chunkSizeWarningLimit: 1000,
    rollupOptions: {
      output: {
        manualChunks(id) {
          const normalizedId = normalizeModuleId(id);
          if (normalizedId.includes("/node_modules/echarts") || normalizedId.includes("/node_modules/zrender")) {
            return "echarts-vendor";
          }
          if (
            normalizedId.includes("/node_modules/react") ||
            normalizedId.includes("/node_modules/react-dom") ||
            normalizedId.includes("/node_modules/scheduler")
          ) {
            return "react-vendor";
          }
        },
      },
    },
  },
});

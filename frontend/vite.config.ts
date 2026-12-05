/// <reference types="vitest/config" />
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    proxy: { "/api": "http://127.0.0.1:8000" },
  },
  build: {
    target: "es2020",
    // MapLibre (~1.2 MB, 337 KB gzip) is split out by the lazy import of TripMap,
    // so it loads after the panel renders.
    chunkSizeWarningLimit: 1300,
  },
  test: { environment: "node", include: ["src/**/*.test.ts"] },
});

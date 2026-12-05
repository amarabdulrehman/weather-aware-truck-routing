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
    rollupOptions: {
      output: {
        // MapLibre is ~800 KB: keep it in its own lazily loaded chunk so the
        // form and panel render before the map bundle arrives.
        manualChunks: { maplibre: ["maplibre-gl", "react-map-gl/maplibre"] },
      },
    },
  },
  test: { environment: "node", include: ["src/**/*.test.ts"] },
});

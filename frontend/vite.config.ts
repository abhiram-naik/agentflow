/// <reference types="vitest/config" />
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react()],
  server: {
    // During `npm run dev`, send API calls to the FastAPI server on :8000.
    proxy: { "/api": "http://localhost:8000" },
  },
  // React Flow + Markdown make one ~600 kB bundle (190 kB gzipped); fine for a single-page tool.
  build: { chunkSizeWarningLimit: 800 },
  test: { environment: "node" },
});

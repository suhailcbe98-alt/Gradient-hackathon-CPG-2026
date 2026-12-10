import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// In development the API runs on :8000 and Vite proxies /api to it, so the browser
// sees one origin (as in production, where FastAPI serves this build).
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: { "/api": { target: process.env.SHELFGUARD_API ?? "http://127.0.0.1:8000", changeOrigin: false } },
  },
  build: {
    sourcemap: true,
    rolldownOptions: {
      output: {
        codeSplitting: {
          groups: [{ name: "react", test: /node_modules[\/](react|react-dom|react-router|scheduler)[\/]/ }],
        },
      },
    },
  },
});

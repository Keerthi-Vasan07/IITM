import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Dev: `npm run dev` proxies /api to the Flask server on :5000.
export default defineConfig({
  base: "/management/",
  plugins: [react()],
  server: { port: 5173, proxy: { "/management": "http://127.0.0.1:8000" } },
  build: { outDir: "dist", sourcemap: false },
  // UI smoke tests: `npm test` (needs the Flask API running; see README)
  test: { environment: "jsdom", globals: true, setupFiles: ["./src/__tests__/setup.js"], testTimeout: 20000 },
});

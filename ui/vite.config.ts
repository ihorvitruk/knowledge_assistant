import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// `npm run dev` serves the UI on :5173 and passes /api to the API (`knowledge_assistant serve`) on :8000,
// so the browser sees one address and needs no CORS. `npm run build` makes dist/, which `serve` shows at /.
export default defineConfig({
  plugins: [react()],
  server: {
    host: "127.0.0.1",
    proxy: { "/api": "http://127.0.0.1:8000" },
  },
  test: { environment: "jsdom", globals: false },
});

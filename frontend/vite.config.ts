import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// In dev the dashboard runs on :5173 and proxies /api to the FastAPI backend.
// Backend on another port?  RENT_API=http://127.0.0.1:8001 npm run dev
const target = process.env.RENT_API || "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: { "/api": target },
  },
});

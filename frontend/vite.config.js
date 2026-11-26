import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// dashboard on 5174, API (python -m backend) on 8100
export default defineConfig({
  plugins: [react()],
  server: { port: 5174, proxy: { "/api": "http://127.0.0.1:8100" } },
  preview: { port: 5174, proxy: { "/api": "http://127.0.0.1:8100" } },
});

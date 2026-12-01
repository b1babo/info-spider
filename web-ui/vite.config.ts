import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// 开发服务器：/api 与 /health 代理到本地 Info-Spider 服务器（默认 7666）
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/api": { target: "http://127.0.0.1:7666", changeOrigin: true },
      "/health": { target: "http://127.0.0.1:7666", changeOrigin: true },
    },
  },
  build: { outDir: "dist" },
});

import { defineConfig, loadEnv } from "vite";
import react from "@vitejs/plugin-react";
import { resolve } from "path";

// .env 在仓库根目录（INFO_SPIDER_SERVER_* / INFO_SPIDER_WEBUI_*），
// loadEnv(prefix='') 会把 .env 与 process.env 合并 —— 经 main.py --web 启动
// （环境变量已注入）或手动 npm run dev（直接读文件）都能拿到同一组配置。
const env = loadEnv("", resolve(import.meta.dirname, ".."), "");

// 通配绑定（0.0.0.0/::/空）归一化为 localhost 供代理回连；IPv6 字面量加方括号
function connectHost(h = ""): string {
  h = h.trim();
  if (!h || h === "0.0.0.0" || h === "::") return "localhost";
  return h.includes(":") && !h.startsWith("[") ? `[${h}]` : h;
}

const serverPort = env.INFO_SPIDER_SERVER_PORT || "7666";
const backendUrl = `http://${connectHost(env.INFO_SPIDER_SERVER_HOST)}:${serverPort}`;
const webuiPort = parseInt(env.INFO_SPIDER_WEBUI_PORT || "5173", 10);
const webuiHost = env.INFO_SPIDER_WEBUI_HOST || "127.0.0.1";

// 开发服务器：/api 与 /health 代理到 Info-Spider 后端
export default defineConfig({
  plugins: [react()],
  server: {
    host: webuiHost,
    port: webuiPort,
    strictPort: true, // 端口被占直接报错，不悄悄换端口
    proxy: {
      "/api": { target: backendUrl, changeOrigin: true },
      "/health": { target: backendUrl, changeOrigin: true },
    },
  },
  build: { outDir: "dist" },
});

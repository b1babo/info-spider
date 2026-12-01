"""SPA 预览服务器：静态文件 + index.html 回退（支持 History API 真实路径刷新/直达）。

用法：python3 serve.py  →  http://127.0.0.1:4322
无扩展名的路径（如 /sessions/sess_xxx）不存在时回退到 index.html。
"""
import http.server
import os

ROOT = os.path.dirname(os.path.abspath(__file__))
HOST, PORT = "127.0.0.1", 4322


class Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=ROOT, **kwargs)

    def send_head(self):
        path = self.translate_path(self.path.split("?")[0])
        if not os.path.exists(path) and "." not in os.path.basename(self.path):
            self.path = "/index.html"  # SPA 回退
        return super().send_head()


if __name__ == "__main__":
    server = http.server.ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"serving {ROOT} on http://{HOST}:{PORT}")
    server.serve_forever()

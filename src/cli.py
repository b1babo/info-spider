"""
CLI —— 纯 HTTP 客户端（服务器模式）。

python main.py --server start | stop | status      # start 后台守护，立即返回（--server-foreground 前台）
python main.py --web start | stop | status        # 前端开发服务器（web-ui，Vite）
python main.py --actors | --actor NAME | --profiles | --check-profile NAME | --sessions
python main.py --run ACTOR [--profile P] [--url U] [--params '{}']      → session_id
python main.py --session SID --action NAME [--action-params '{}']
python main.py --session SID --close
python main.py --resources [--platform x] [--query 关键词] [--limit 20] [--sort likes]
python main.py --resource 12
python main.py --stats
"""
import argparse
import json
import logging
import os
import platform
import shutil
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx

from src.config import load_config, load_env_file

logger = logging.getLogger(__name__)

def server_pid_file(port: int) -> Path:
    """按端口区分 PID 文件，避免多实例（不同 config/端口）互相覆盖"""
    return Path(__file__).resolve().parents[1] / f".actor_server.{port}.pid"


def _resolve_server_addr(args):
    """命令行标志 > .env > config.yaml，返回 (config, host, port)"""
    config = load_config(args.config)
    host = (args.server_host or os.environ.get("INFO_SPIDER_SERVER_HOST")
            or config.server.host)
    port = (args.server_port or
            int(os.environ.get("INFO_SPIDER_SERVER_PORT") or config.server.port))
    return config, host, int(port)

# 前端开发服务器（web-ui/）：Vite dev server，/api 与 /health 代理到后端
WEB_DIR = Path(__file__).resolve().parents[1] / "web-ui"
WEB_PID_FILE = WEB_DIR.parent / ".web_ui.pid"
WEB_LOG = WEB_DIR.parent / "logs" / "web_ui.log"


def _webui_port_default() -> int:
    """--web-port 默认值：.env 的 INFO_SPIDER_WEBUI_PORT > 5173（load_env_file 之后调用）"""
    return int(os.environ.get("INFO_SPIDER_WEBUI_PORT") or 5173)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Info-Spider - Actor × Session 浏览器自动化系统"
    )

    # 服务器
    parser.add_argument("--server", choices=["start", "stop", "status"],
                        help="服务器操作: start/stop/status（start 为后台启动，立即返回）")
    parser.add_argument("--server-foreground", action="store_true",
                        help="配合 --server start：前台阻塞运行（默认后台守护）")
    parser.add_argument("--server-host", type=str, default=None)
    parser.add_argument("--server-port", type=int, default=None)
    parser.add_argument("--web", choices=["start", "stop", "status"],
                        help="前端开发服务器（web-ui/，Vite dev server）")
    parser.add_argument("--web-port", type=int, default=None,
                        help="前端端口（默认取 .env 的 INFO_SPIDER_WEBUI_PORT，再默认 5173）")

    # 发现
    parser.add_argument("--actors", action="store_true", help="列出所有能力")
    parser.add_argument("--actor", type=str, help="查看某个能力的 action 清单")
    parser.add_argument("--profiles", action="store_true", help="列出所有连接配置")
    parser.add_argument("--check-profile", type=str, help="检测连接（CDP 探测）")

    # 会话
    parser.add_argument("--sessions", action="store_true", help="列出活跃会话")
    parser.add_argument("--run", type=str, metavar="ACTOR",
                        help="实例化会话: --run ACTOR --profile P --params '{\"username\": \"...\"}'")
    parser.add_argument("--profile", type=str, help="连接配置名（唯一兼容时省略）")
    parser.add_argument("--url", type=str, help="目标 URL（仅 run_schema 声明 url 的 actor，如 web_page_actor）")
    parser.add_argument("--params", type=str, help="run 初始化参数 JSON（username/query/subreddit 等语义参数）")
    parser.add_argument("--session", type=str, metavar="SESSION_ID",
                        help="配合 --action / --close 使用")
    parser.add_argument("--action", type=str, help="要执行的业务 action")
    parser.add_argument("--action-params", type=str, help="action 参数，JSON")
    parser.add_argument("--close", action="store_true", help="关闭 --session 指定的会话")

    # 数据
    parser.add_argument("--resources", action="store_true", help="查询资源库")
    parser.add_argument("--platform", type=str, help="平台 slug 过滤")
    parser.add_argument("--query", type=str, help="关键词搜索")
    parser.add_argument("--sort", type=str, default="last_seen",
                        choices=["last_seen", "created", "likes", "views"])
    parser.add_argument("--limit", type=int, default=20)
    parser.add_argument("--resource", type=int, metavar="PK", help="查看资源详情（含历史快照）")
    parser.add_argument("--stats", action="store_true", help="总览统计")

    # 兼容配置路径
    parser.add_argument("--config", type=str, default="config.yaml")
    return parser


def server_url(args) -> str:
    """优先级：--server-host/port 标志 > .env（INFO_SPIDER_SERVER_*）> 默认"""
    host = args.server_host or os.environ.get("INFO_SPIDER_SERVER_HOST") or "127.0.0.1"
    port = args.server_port or int(os.environ.get("INFO_SPIDER_SERVER_PORT") or 7666)
    return f"http://{host}:{port}"


def check_server(url: str) -> bool:
    try:
        return httpx.get(f"{url}/health", timeout=5).status_code == 200
    except Exception:
        return False


def die(msg: str):
    logger.error(msg)
    sys.exit(1)


def api(url_base: str, method: str, path: str, **kwargs) -> dict:
    """调 API；非 2xx 直接打印 detail 并退出（path 自动加 /api 前缀）"""
    if not path.startswith("/api"):
        path = "/api" + path
    try:
        resp = httpx.request(method, f"{url_base}{path}", timeout=120, **kwargs)
    except Exception as e:
        die(f"请求失败: {e}")
    if resp.status_code >= 400:
        try:
            detail = resp.json().get("detail", resp.text)
        except Exception:
            detail = resp.text
        die(f"HTTP {resp.status_code}: {detail}")
    return resp.json()


def pretty_json(obj):
    print(json.dumps(obj, ensure_ascii=False, indent=2))


# ---------- 服务器 ----------

def handle_server(args):
    url = server_url(args)

    if args.server == "start":
        if check_server(url):
            logger.info(f"服务器已在运行: {url}")
            return
        config, host, port = _resolve_server_addr(args)

        if args.server_foreground:  # 前台阻塞（后台模式的内部实现路径）
            pid_file = server_pid_file(port)
            logger.info(f"正在前台启动服务器 http://{host}:{port} （PID 文件: {pid_file.name}，Ctrl+C 停止）")
            with open(pid_file, "w") as f:
                f.write(str(os.getpid()))
            try:
                from src.server.app import run_server
                run_server(config, host=host, port=port)
            except KeyboardInterrupt:
                logger.info("\n服务器已停止")
            finally:
                pid_file.unlink(missing_ok=True)
            return

        # 后台守护：起独立子进程（前台模式跑在子进程里），就绪探测后立即返回
        root = Path(__file__).resolve().parents[1]
        log = root / "logs" / "server.log"
        log.parent.mkdir(exist_ok=True)
        cmd = [sys.executable, "main.py", "--server", "start", "--server-foreground",
               "--config", args.config, "--server-host", str(host),
               "--server-port", str(port)]
        with open(log, "ab") as log_f:
            proc = subprocess.Popen(
                cmd, cwd=root, stdout=log_f, stderr=subprocess.STDOUT,
                start_new_session=(os.name != "nt"),
            )
        logger.info(f"正在后台启动服务器 http://{host}:{port} （PID {proc.pid}，日志 {log.name}）")
        for _ in range(40):
            if check_server(url):
                logger.info(f"✓ 服务器已就绪: {url}")
                return
            time.sleep(0.5)
        logger.info(f"（端口尚未就绪，稍后用 --server status 查看；详情见 {log.name}）")

    elif args.server == "status":
        if not check_server(url):
            logger.info(f"✗ 服务器未运行: {url}")
            return
        result = api(url, "GET", "/sessions")
        sessions = result.get("sessions", [])
        logger.info(f"✓ 服务器运行中: {url} · 活跃会话 {len(sessions)}")
        for s in sessions:
            logger.info(f"  - {s['session_id']}: {s['actor']} @ {s['profile']} ({s['status']})")

    elif args.server == "stop":
        _, _, port = _resolve_server_addr(args)
        pid_file = server_pid_file(port)
        if not pid_file.exists():
            die(f"服务器未运行（未找到 {pid_file.name}）")
        pid = int(pid_file.read_text().split()[0])
        logger.info(f"正在停止服务器 (PID: {pid})...")
        try:
            if platform.system() == "Windows":
                subprocess.run(["taskkill", "/F", "/PID", str(pid)], check=True)
            else:
                os.kill(pid, signal.SIGTERM)
            for _ in range(10):
                try:
                    os.kill(pid, 0)
                    time.sleep(0.5)
                except ProcessLookupError:
                    break
            logger.info("服务器已停止")
        except (ProcessLookupError, subprocess.CalledProcessError):
            logger.info("服务器进程不存在")
        finally:
            pid_file.unlink(missing_ok=True)


# ---------- 前端开发服务器（web-ui/）----------

def _proc_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except (ProcessLookupError, PermissionError):
        return False


def _port_open(port: int, timeout: float = 0.5) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(timeout)
        return s.connect_ex(("127.0.0.1", port)) == 0


def handle_web(args):
    port = args.web_port or _webui_port_default()

    if args.web == "start":
        if WEB_PID_FILE.exists():
            try:
                pid = int(WEB_PID_FILE.read_text().split()[0])
                if _proc_alive(pid):
                    logger.info(f"前端开发服务器已在运行（PID {pid}）: http://127.0.0.1:{port}")
                    return
            except (ValueError, IndexError):
                pass
            WEB_PID_FILE.unlink(missing_ok=True)  # PID 文件残留但进程已死
        if _port_open(port):
            logger.info(f"端口 {port} 已被占用（可能已在跑前端；或用 --web-port 换端口）")
            return
        if not (WEB_DIR / "package.json").exists():
            die(f"未找到前端目录: {WEB_DIR}")
        if not (WEB_DIR / "node_modules").exists():
            die("前端依赖未安装：先执行 cd web-ui && npm install")
        npm = shutil.which("npm")
        if not npm:
            die("未找到 npm —— 需要 Node.js 环境")
        cmd = [npm, "run", "dev", "--", "--port", str(port), "--strictPort"]
        WEB_LOG.parent.mkdir(exist_ok=True)
        with open(WEB_LOG, "ab") as log_f:
            proc = subprocess.Popen(
                cmd, cwd=WEB_DIR, stdout=log_f, stderr=subprocess.STDOUT,
                start_new_session=(os.name != "nt"),  # POSIX 下独立进程组，便于整组停止
            )
        WEB_PID_FILE.write_text(f"{proc.pid}\n")
        logger.info(f"正在启动前端开发服务器 http://127.0.0.1:{port} （PID {proc.pid}，日志 {WEB_LOG.name}）")
        for _ in range(30):
            if _port_open(port):
                backend_port = os.environ.get("INFO_SPIDER_SERVER_PORT") or 7666
                logger.info(f"✓ 前端已就绪: http://127.0.0.1:{port} （/api 代理到后端 {backend_port}）")
                if not check_server(server_url(args)):
                    logger.info("  ⚠ 后端未运行 —— 数据接口不可用，先执行 python main.py --server start")
                return
            time.sleep(0.5)
        logger.info("（端口尚未就绪，稍后可用 --web status 查看；详情见 logs/web_ui.log）")

    elif args.web == "status":
        pid = None
        if WEB_PID_FILE.exists():
            try:
                pid = int(WEB_PID_FILE.read_text().split()[0])
            except (ValueError, IndexError):
                pass
        if pid and _proc_alive(pid):
            state = "就绪" if _port_open(port) else "启动中"
            logger.info(f"✓ 前端运行中（PID {pid}，{state}）: http://127.0.0.1:{port}")
        elif _port_open(port):
            logger.info(f"端口 {port} 有服务，但无 PID 文件（可能是手动 npm run dev 起的）")
        else:
            logger.info(f"✗ 前端未运行（目录 {WEB_DIR}）")

    elif args.web == "stop":
        if not WEB_PID_FILE.exists():
            die(f"前端未运行（未找到 {WEB_PID_FILE.name}）")
        try:
            pid = int(WEB_PID_FILE.read_text().split()[0])
        except (ValueError, IndexError):
            WEB_PID_FILE.unlink(missing_ok=True)
            die("PID 文件损坏，已删除")
        logger.info(f"正在停止前端开发服务器 (PID: {pid})...")
        try:
            if os.name == "nt":
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)], check=True)
            else:
                os.killpg(os.getpgid(pid), signal.SIGTERM)  # npm → vite 整个进程组
            for _ in range(10):
                if not _proc_alive(pid):
                    break
                time.sleep(0.5)
            logger.info("前端已停止")
        except (ProcessLookupError, subprocess.CalledProcessError):
            logger.info("前端进程不存在")
        finally:
            WEB_PID_FILE.unlink(missing_ok=True)


# ---------- 发现 ----------

def handle_discovery(args, url):
    if args.actors:
        result = api(url, "GET", "/actors")["actors"]
        print(f"\n=== 可用能力 ({len(result)}) ===")
        for a in result:
            print(f"  • {a['name']}  [{a['mode']}]  {len(a['actions'])} 个 action")
            print(f"    {a['description']}")
        return True

    if args.actor:
        a = api(url, "GET", f"/actors/{args.actor}")
        print(f"\n=== {a['name']}  [{a['mode']}] ===")
        print(f"  {a['description']}  (class: {a['class']})")
        print(f"  启动: python main.py --run {a['name']} --profile <P> --url <U>\n")
        for ac in a["actions"]:
            print(f"  ▸ {ac['name']}  {ac['description']}")
            for p in ac.get("params", {}).get("params", []):
                req = "必填" if p.get("required") else f"默认 {p.get('default', '—')}"
                print(f"      {p.get('name')}: {p.get('type')} ({req}) {p.get('description', '')}")
        return True

    if args.profiles:
        result = api(url, "GET", "/profiles")["profiles"]
        print(f"\n=== 连接配置 ({len(result)}) ===")
        for p in result:
            cap = p.get("max_sessions", 1)
            occupied = f"{p.get('busy_count', 0)}/{cap}"
            busy = f" · 占用 {occupied}({', '.join(p.get('busy_sessions', []))})" if p.get("busy_count") else ""
            print(f"  • {p['name']}  [{p['mode']}]  {p['health']}{busy}")
            print(f"    {p['target']}")
        return True

    if args.check_profile:
        pretty_json(api(url, "POST", f"/profiles/{args.check_profile}/check"))
        return True

    return False


# ---------- 会话 ----------

def handle_sessions(args, url):
    if args.sessions:
        result = api(url, "GET", "/sessions")["sessions"]
        print(f"\n=== 活跃会话 ({len(result)}) ===")
        for s in result:
            print(f"  • {s['session_id']}  {s['actor']} @ {s['profile']} ({s['status']})")
            print(f"    url: {s['url']} · 已执行: {', '.join(s['actions_done']) or '—'}")
        return True

    if args.run:
        params = json.loads(args.params) if args.params else {}
        body = {"profile": args.profile, "url": args.url, "params": params}
        s = api(url, "POST", f"/actors/{args.run}/run", json=body)
        print(f"\n会话已创建!")
        print(f"  session_id: {s['session_id']}")
        print(f"  actor: {s['actor']} · profile: {s['profile']} · url: {s['url']}")
        print(f"\n下一步调 action:")
        print(f"  python main.py --session {s['session_id']} --action <name> [--action-params '{{}}']")
        print(f"收尾:")
        print(f"  python main.py --session {s['session_id']} --close")
        return True

    if args.session:
        if args.close:
            pretty_json(api(url, "POST", f"/sessions/{args.session}/close"))
            return True
        if args.action:
            params = json.loads(args.action_params) if args.action_params else {}
            result = api(url, "POST", f"/sessions/{args.session}/actions/{args.action}",
                         json={"params": params})
            print(f"\n执行 {args.action} → {result.get('status', '?')}")
            pretty_json(result)
            return True
        pretty_json(api(url, "GET", f"/sessions/{args.session}"))
        return True

    return False


# ---------- 数据 ----------

def handle_data(args, url):
    if args.resources:
        q = f"?platform={args.platform or ''}&q={args.query or ''}&sort={args.sort}&limit={args.limit}"
        result = api(url, "GET", "/resources" + q)
        print(f"\n=== 资源库: 共 {result['total']} 条（显示前 {len(result['items'])}） ===")
        for r in result["items"]:
            a = r["analytics"]
            print(f"  • [{r['pk']}] {r['platform']} · {r['author']['name']} · ♥{a['likes']}")
            print(f"    {(r['content'] or r['description'])[:80]}")
            print(f"    {r['url']}")
        return True

    if args.resource:
        pretty_json(api(url, "GET", f"/resources/{args.resource}"))
        return True

    if args.stats:
        pretty_json(api(url, "GET", "/stats"))
        return True

    return False


def main():
    from src import logging_setup
    logging_setup.setup_logging()

    args = build_parser().parse_args()

    load_env_file()  # .env → os.environ（不覆盖已有环境变量）
    url = server_url(args)

    if args.server:
        handle_server(args)
        return

    if args.web:
        handle_web(args)
        return

    # 其余命令都是 HTTP 客户端：先确认服务器在线
    if not check_server(url):
        die(f"服务器未运行: {url} —— 先执行 python main.py --server start")

    if handle_discovery(args, url):
        return
    if handle_sessions(args, url):
        return
    if handle_data(args, url):
        return

    logger.info("使用说明:")
    logger.info("  启动服务器: python main.py --server start")
    logger.info("  启动前端:   python main.py --web start")
    logger.info("  查看能力:   python main.py --actors")
    logger.info("  新建会话:   python main.py --run twitter_user_actor --profile twitter --url https://x.com/elonmusk")
    logger.info("  调 action:  python main.py --session sess_xxx --action scroll_and_extract --action-params '{}'")


if __name__ == "__main__":
    main()
